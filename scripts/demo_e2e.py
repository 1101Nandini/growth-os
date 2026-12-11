"""Run the local assessment demo against FastAPI and the real Redis worker."""

import argparse
import os
import re
from statistics import median
import time
import uuid

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--frontend-url", default="http://localhost:3000")
    parser.add_argument("--operator-key", default=os.getenv("OPERATOR_API_KEY", "replace-this-before-demo"))
    parser.add_argument("--provider", choices=("mock", "gemini"), default="mock")
    parser.add_argument("--all-api", action="store_true", help="Exercise every published API operation on the disposable stack")
    args = parser.parse_args()

    timings = []
    with httpx.Client(base_url=f"{args.base_url.rstrip('/')}/api/v1/", timeout=100) as http:
        def request(method: str, path: str, payload: dict | None = None, *, expected=None, headers=None):
            started = time.perf_counter()
            response = http.request(method, path, headers={"X-Operator-Key": args.operator_key, **(headers or {})}, json=payload)
            timings.append((method, path, time.perf_counter() - started))
            valid_status = response.is_success if expected is None else response.status_code == expected
            if not valid_status:
                raise RuntimeError(f"{method} {path.split('/')[0]}: unexpected response {response.status_code}")
            return response.json() if "application/json" in response.headers.get("content-type", "") else response.text

        health = request("GET", "health")
        assert health["postgres"] and health["redis"] and health["checkpointer"], health
        assert health["ai_provider"] == args.provider and health["integrations_mode"] == "MOCK", health
        if args.provider == "gemini":
            assert health["embedding_provider"] == "gemini", health

        client = request("POST", "clients", {
            "name": "FinOps Flow", "slug": f"demo-finops-{uuid.uuid4().hex[:8]}",
            "industry": "B2B Fintech SaaS", "autonomy_policy": "full_review",
        })
        path = f"clients/{client['id']}"
        onboarding = request("POST", f"{path}/onboard", {
            "founder_name": "Elena Rostova", "founder_title": "Founder & CEO",
            "founder_profile_text": "Former controller building treasury reconciliation for mid-market CFOs.",
            "target_audience": "CFOs and VP Finance at mid-market companies",
            "services_offered": "Multi-entity financial close and FX payout automation",
            "campaign_goal": "Generate qualified leads from CFOs using an educational content series on intercompany close.",
        })
        assert onboarding["status"] == "completed", onboarding
        campaign_id = onboarding["state_summary"]["campaign_id"]
        auto_cycle = onboarding["growth_cycle"]
        assert auto_cycle and not auto_cycle["failures"], onboarding
        print(f"1. Onboarded {client['slug']} with a brand profile and active campaign.", flush=True)

        cycle = request("POST", f"{path}/workflows/cycle")
        replay = request("POST", f"{path}/workflows/cycle")
        assert not cycle["failures"] and not replay["failures"], (cycle, replay)
        runs = {run["workflow"]: run["id"] for run in cycle["runs"]}
        assert set(runs) == {"content", "personal_brand", "lead_generation"}
        assert runs == {run["workflow"]: run["id"] for run in auto_cycle["runs"]}
        assert runs == {run["workflow"]: run["id"] for run in replay["runs"]}

        finished = {}
        cycle_started = time.monotonic()
        deadline = cycle_started + 120
        while time.monotonic() < deadline and len(finished) != len(runs):
            for workflow, run_id in runs.items():
                if workflow in finished:
                    continue
                run = request("GET", f"workflows/runs/{run_id}")
                if run["status"] not in {"pending", "running"}:
                    finished[workflow] = run
                    print(f"   {workflow}: {run['status']} after {time.monotonic() - cycle_started:.1f}s", flush=True)
            if len(finished) != len(runs):
                time.sleep(0.5)
        assert len(finished) == len(runs), finished
        assert finished["lead_generation"]["status"] == "completed", finished["lead_generation"]
        for workflow in ("content", "personal_brand"):
            run = finished[workflow]
            assert run["status"] == "waiting_approval", run
            calls = [call for call in run["llm_calls"] if call["agent_name"] == "content_creator"]
            assert any(call["provider"] == args.provider and call["output_tokens"] > 0 for call in calls), calls
            print(f"   {workflow} generator: " + ", ".join(f"{c['model']} ({c['latency_ms']} ms)" for c in calls), flush=True)
            if args.provider == "gemini" and workflow == "content":
                asset_id = run["state_summary"]["asset_id"]
                invalid = request("POST", f"assets/{asset_id}/edit-approve", {
                    "body": "Our unsupported guarantee is that clients achieve 340% ARR growth and $2.4M in pipeline.",
                }, expected=422)
                assert "detail" in invalid, invalid
                earlier = request("GET", f"assets/{asset_id}/versions")[0]
                revision = request("POST", f"assets/{asset_id}/regenerate", {
                    "feedback": "Rewrite as a concise checklist with exactly three practical steps for the intercompany close. Avoid emojis.",
                })
                updated = request("GET", f"assets/{asset_id}/versions")[0]
                assert updated["body"] != earlier["body"] and updated["id"] == revision["current_version_id"], revision
                print("3. Deterministic gate blocked an unsupported claim and Gemini generated a different revision.", flush=True)
            approved = request("POST", f"assets/{run['state_summary']['asset_id']}/approve", {})
            assert approved["status"] in {"scheduled", "published"}, approved
        print(f"2. Worker ran all three tracks for {cycle['week']}; repeated dispatch reused the run IDs.", flush=True)

        if args.provider == "mock":
            verify_mock_claim_scenario(request, path)

        for endpoint in (path, f"{path}/brand-kit", f"{path}/brand-profile", f"{path}/brand-proposals",
                         f"{path}/campaigns", f"{path}/insights", f"{path}/feedback", "clients",
                         "observability/overview", "observability/llm-calls", "observability/costs", "observability/outbox"):
            request("GET", endpoint)
        outreach = [a for a in request("GET", f"{path}/assets") if a["channel"] == "email"]
        assert outreach and all(a["status"] == "in_review" for a in outreach), outreach
        email = request("POST", f"assets/{outreach[0]['id']}/approve", {})
        assert email["status"] in {"scheduled", "published"}, email
        contacted = None
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            request("POST", "admin/cron/publish_tick")
            leads = request("GET", f"{path}/leads")
            contacted = next((lead for lead in leads if lead["status"] == "contacted"), None)
            if contacted:
                break
            time.sleep(0.4)
        assert contacted is not None, "Mock outbox never confirmed delivery"
        request("GET", f"{path}/leads/{contacted['id']}")
        reply = request("POST", f"{path}/leads/{contacted['id']}/replies", {
            "body": "This is relevant. Let's book a 15-minute intro next week!",
        })
        assert reply["lead_status"] == "hot", reply
        scorecard = request("GET", f"{path}/campaigns/{campaign_id}/scorecard")
        assert any(kpi["metric"] == "qualified_leads" and kpi["actual"] >= 1 for kpi in scorecard["kpis"]), scorecard
        digest = request("POST", f"{path}/digests/generate")
        request("GET", f"{path}/digests/latest")
        snapshot = request("GET", f"digest/{digest['magic_token']}", headers={"Accept": "application/json"})
        assert any(lead["id"] == contacted["id"] for lead in snapshot["payload"]["hot_leads"])
        print("4. Mock outreach delivered, positive reply counted, and the signed digest showed the hot lead.", flush=True)

        if args.all_api:
            verify_additional_api(request, args.operator_key, client, campaign_id, runs, digest, outreach[0]["id"])
            paths = http.get(f"{args.base_url.rstrip('/')}/openapi.json").raise_for_status().json()["paths"]
            operations = {
                (verb.upper(), route.removeprefix("/api/v1/"))
                for route, verbs in paths.items() if route.startswith("/api/v1/")
                for verb in verbs if verb in {"get", "post", "put", "patch", "delete"}
            }
            missing = []
            for method, route in sorted(operations):
                pattern = re.sub(r"\{[^{}]+\}", "[^/]+", route)
                if not any(verb == method and re.fullmatch(pattern, path) for verb, path, _ in timings):
                    missing.append(f"{method} {route}")
            assert not missing, f"Unchecked API operations: {missing}"
            print(f"API coverage: {len(operations)} OpenAPI operations exercised.", flush=True)

    verify_frontend(args.frontend_url, client)
    print("5. Operator console, tenant-scoped portal preview, and sign-out passed.")
    reads = [seconds for method, _, seconds in timings if method == "GET"]
    print(f"Timing: {len(timings)} API calls, read median {median(reads) * 1000:.1f} ms, "
          f"onboarding {next(seconds for _, path, seconds in timings if path.endswith('/onboard')):.1f}s")
    print("DEMO PASSED")


def verify_additional_api(request, operator_key, client, campaign_id, runs, digest, asset_id):
    path = f"clients/{client['id']}"
    request("GET", "auth/demo-tenants", expected=404)
    request("POST", "auth/client-login", {"slug": client["slug"]}, expected=404)
    assert request("POST", "auth/operator-login", {"api_key": operator_key})["ok"]
    preview = request("POST", "auth/client-preview", {"client_id": client["id"]})
    bearer = {"Authorization": f"Bearer {preview['access_token']}"}
    assert request("GET", "portal/me", headers=bearer)["client"]["id"] == client["id"]
    request("POST", f"portal/assets/{asset_id}/feedback", {"vote": "up"}, headers=bearer)
    request("POST", "portal/feedback", {"raw_text": "For future posts, define acronyms before using them."}, headers=bearer)
    request("POST", f"digest/{digest['magic_token']}/feedback", {"vote": "up"})
    assert "<svg" in request("GET", f"admin/logos/{client['slug']}.svg")
    request("PATCH", f"{path}/policy", {"autonomy_policy": "full_review"})
    request("PUT", f"{path}/brand-kit", {"tagline": "Practical treasury operations"})
    request("PUT", f"{path}/brand-profile", {"tone": "Direct and educational"})
    assert request("POST", f"{path}/knowledge", {"content": "Treasury teams reconcile multi-entity balances at month end."})["chunks_stored"] > 0
    request("GET", "queue")
    request("GET", "queue", headers={"X-Client-ID": "invalid"}, expected=422)
    request("GET", "workflows/runs")
    request("GET", "workflows/runs", headers={"X-Client-ID": "invalid"}, expected=422)
    for operation in ("retry", "recover"):
        request("POST", f"workflows/runs/{runs['lead_generation']}/{operation}")
    manual = request("POST", f"{path}/workflows/start", {
        "workflow_name": "personal_brand", "campaign_id": campaign_id,
        "brief": "Write a short founder post on creating a shared close checklist.",
    })
    assert manual["status"] == "waiting_approval", manual
    request("POST", f"assets/{manual['state_summary']['asset_id']}/reject", {"notes": "Verification completed"})
    request("POST", f"{path}/campaigns/{campaign_id}/replan", {"instruction": "Prioritize educational checklists."})
    request("POST", f"{path}/campaigns", {"name": "Second plan", "goal": "Increase qualified leads"})
    for index, operation in enumerate(("confirm", "reject"), start=1):
        response = request("POST", f"{path}/feedback", {
            "raw_text": f"Add this mandatory brand voice rule for all future content: use checklist format in part {index}.",
        })
        assert response["run_status"] == "completed", response
        proposal = response.get("state_summary", {}).get("proposal_id")
        request("POST", f"{path}/brand-proposals/{proposal or uuid.uuid4()}/{operation}",
                expected=200 if proposal else 404)


def verify_mock_claim_scenario(request, path: str) -> None:
    blocked = request("POST", f"{path}/workflows/start", {
        "workflow_name": "content",
        "brief": "__TRIGGER_UNSUPPORTED_CLAIM__ Write a bold post about customer ROI",
    })
    assert blocked["status"] == "waiting_approval", blocked
    asset_id = blocked["state_summary"]["asset_id"]
    request("POST", f"assets/{asset_id}/approve", {}, expected=422)
    request("POST", f"assets/{asset_id}/edit-approve", {
        "body": "Our unsupported guarantee is that clients achieve 340% ARR growth and $2.4M in pipeline.",
    }, expected=422)
    revision = request("POST", f"assets/{asset_id}/regenerate", {
        "feedback": "Too promotional. Make it more educational and avoid emojis.",
    })
    assert revision["regen_count"] > 0 and revision["brand_rule_proposal_id"] is None, revision
    before = request("GET", f"{path}/brand-profile")
    current_version = next(profile["version"] for profile in before if profile["is_active"])
    brand_feedback = request("POST", f"{path}/feedback", {
        "raw_text": "Never use emojis in client posts.",
    })
    proposal_id = brand_feedback["state_summary"]["proposal_id"]
    assert proposal_id, brand_feedback
    brand = request("POST", f"{path}/brand-proposals/{proposal_id}/confirm")
    assert brand["version"] == current_version + 1 and brand["is_active"], brand
    assert request("POST", f"assets/{asset_id}/approve", {})["status"] in {"scheduled", "published"}
    print("3. Unsupported claim blocked; revision approved and brand rule versioned.", flush=True)



def verify_frontend(frontend_url: str, onboarded: dict) -> None:
    with httpx.Client(base_url=frontend_url.rstrip("/"), timeout=15) as browser:
        dashboard = browser.get("/").raise_for_status()
        assert 'aria-label="Main navigation"' in dashboard.text and "Add client" in dashboard.text
        assert "Portal preview" in browser.get("/login").raise_for_status().text
        roster = browser.get("/api/proxy/clients").raise_for_status().json()
        assert any(client["id"] == onboarded["id"] for client in roster)
        assert browser.get("/api/portal-proxy/me").status_code == 401

        payload = {"client_id": onboarded["id"]}
        assert browser.post("/api/proxy/auth/client-preview", json=payload).status_code == 404
        session = browser.post("/api/auth/client-preview", json=payload).raise_for_status().json()
        assert "access_token" not in session
        portal = browser.get("/api/portal-proxy/me").raise_for_status().json()
        assert portal["client"]["id"] == session["client_id"] == onboarded["id"]

        browser.post("/api/auth/logout").raise_for_status()
        assert browser.get("/api/portal-proxy/me").status_code == 401


if __name__ == "__main__":
    main()
