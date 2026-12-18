import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
import httpx
import yaml
from google.genai.errors import APIError
from app.agents.feedback_insights import FeedbackInsightsAgent
from app.agents.quality_evaluator import QualityEvaluatorAgent
from app.ai.harness import AgentHarness
from app.ai.mock import MockProvider
from app.schemas.content import StatementAudit
from app.services.quality_gate import run_deterministic_checks

EVALS_DIR = Path(__file__).resolve().parent
GOLDEN_DIR = EVALS_DIR / "golden"
RESULTS_DIR = EVALS_DIR / "results"
SUITES = ("quality_gate", "factuality", "feedback_parser", "reply_classifier")


class EvalHarness(AgentHarness):
    """Use the application call path without tenant data or a database."""

    async def check_budget(self, db, client_id):
        return None

    async def _log_llm_call(self, **call):
        self.last_call = {key: call[key] for key in ("provider", "model", "prompt_version")}


class QualityReplayProvider(MockProvider):
    provider_name = "replay"

    def __init__(self, audit):
        self.audit = StatementAudit.model_validate(audit)

    async def generate_structured(self, **kwargs):
        response = await super().generate_structured(**kwargs)
        response.parsed.statement_audits = [self.audit]
        response.raw_text = response.parsed.model_dump_json()
        return response


def load_cases(suite):
    return yaml.safe_load((GOLDEN_DIR / f"{suite}.yaml").read_text(encoding="utf-8"))


async def run_model_case(name, details, call, **kwargs):
    try:
        return await call(**kwargs)
    except (APIError, httpx.TransportError, TimeoutError) as exc:
        status = getattr(exc, "code", None)
        if status is not None and status not in {408, 429, 500, 502, 503, 504}:
            raise
        await asyncio.sleep(2)
    try:
        return await call(**kwargs)
    except (APIError, httpx.TransportError, TimeoutError) as exc:
        status = getattr(exc, "code", None)
        if status is not None and status not in {408, 429, 500, 502, 503, 504}:
            raise
        details.append({"case": name, "passed": False, "error": type(exc).__name__, "http_status": status})
        return None


async def run_all_evals(*, agent_filter: str | None = None, use_live: bool = False) -> dict:
    from app.ai.gemini import GeminiProvider
    from app.config import settings

    if use_live and not settings.gemini_api_key:
        raise ValueError("Set GEMINI_API_KEY to run live evals.")
    provider = GeminiProvider() if use_live else MockProvider()
    harness = EvalHarness(provider)
    feedback = FeedbackInsightsAgent(harness)
    context = {"db": None, "client_id": uuid.uuid4(), "run_id": None}
    suites: list[dict] = []

    if agent_filter in (None, "quality_gate"):
        cases = load_cases("quality_gate")
        passed = 0
        details = []
        for c in cases:
            res = run_deterministic_checks(
                body=c["body"],
                hooks=c.get("hooks"),
                channel=c["channel"],
                brand_profile=c["brand_profile"],
            )
            ok = res.has_critical == c["expect_has_critical"]
            codes = [issue.code for issue in res.issues]
            if c.get("expect_issue_code"):
                ok = ok and c["expect_issue_code"] in codes
            passed += int(ok)
            details.append({
                "case": c["name"], "passed": ok, "has_critical": res.has_critical,
                "expected_critical": c["expect_has_critical"], "issue_codes": codes,
            })
        suites.append({"suite": "quality_gate", "mode": "deterministic", "total": len(cases), "passed": passed, "details": details})

    if agent_filter in (None, "factuality"):
        cases = load_cases("factuality")
        details = []
        for case in cases:
            judge_harness = harness if use_live else EvalHarness(QualityReplayProvider(case["replay_audit"]))
            result = await run_model_case(
                case["name"], details, QualityEvaluatorAgent(judge_harness).evaluate,
                **context, draft={"body": case["body"]}, channel="linkedin",
                brand_profile={"proof_points": case.get("proof_points", [])},
                kb_chunks=[], source_brief=case.get("brief"),
            )
            if result is None:
                continue
            det, judged = result
            critical = det.has_critical or judged.risk_level == "critical"
            expected = case["expect_assessment"]
            audits = [audit.model_dump() for audit in judged.statement_audits]
            ok = (
                critical == case["expect_critical"]
                and [audit["assessment"] for audit in audits] == [expected]
                and (not critical or judged.factuality == 0)
            )
            details.append({
                "case": case["name"], "passed": ok, "expected_assessment": expected,
                "expected_critical": case["expect_critical"], "critical": critical,
                "factuality": judged.factuality, "statement_audits": audits, "issues": judged.issues,
                "deterministic_issue_codes": [issue.code for issue in det.issues],
                **judge_harness.last_call,
            })
        suites.append({
            "suite": "factuality", "mode": "live" if use_live else "replay",
            "total": len(cases), "passed": sum(case["passed"] for case in details), "details": details,
        })

    if agent_filter in (None, "feedback_parser"):
        cases = load_cases("feedback_parser")
        passed = 0
        details = []
        for c in cases:
            parsed = await run_model_case(c["name"], details, feedback.parse_feedback, **context, raw_text=c["raw_text"])
            if parsed is None:
                continue
            expected = {
                "level": c["expect_level"],
                "brand_candidate": c["expect_brand_candidate"],
                "asset_instruction": c["expect_asset_instruction"],
                "campaign_instruction": c.get("expect_campaign_instruction", False),
            }
            actual = {
                "level": parsed.primary_level,
                "brand_candidate": bool(parsed.brand_rule_candidate),
                "asset_instruction": bool(parsed.asset_instruction),
                "campaign_instruction": bool(parsed.campaign_instruction),
            }
            ok = expected == actual
            passed += int(ok)
            details.append({
                "case": c["name"], "passed": ok, "expected": expected, "actual": actual,
                "parsed": parsed.model_dump(), **harness.last_call,
            })
        suites.append({"suite": "feedback_parser", "mode": "live" if use_live else "mock", "total": len(cases), "passed": passed, "details": details})

    if agent_filter in (None, "reply_classifier"):
        cases = load_cases("reply_classifier")
        passed = 0
        details = []
        for c in cases:
            cls = await run_model_case(c["name"], details, feedback.classify_reply, **context, reply_text=c["body"])
            if cls is None:
                continue
            ok = cls.classification == c["expect_class"]
            passed += int(ok)
            details.append({
                "case": c["name"], "passed": ok, "classification": cls.classification,
                "expected_classification": c["expect_class"], **harness.last_call,
            })
        suites.append({"suite": "reply_classifier", "mode": "live" if use_live else "mock", "total": len(cases), "passed": passed, "details": details})

    total_cases = sum(s["total"] for s in suites)
    total_passed = sum(s["passed"] for s in suites)
    report = {
        "run_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "provider": provider.provider_name,
        "total": total_cases,
        "passed": total_passed,
        "pass_rate": round((total_passed / max(1, total_cases)) * 100.0, 1),
        "suites": suites,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "latest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
