import uuid
from app.config import settings
from app.services.digest import generate_client_digest
from app.core.database import SessionLocal
from app.models.client import Client
from tests.conftest import OP_HEADERS


async def test_operator_auth_required(api_client):
    resp = await api_client.get("/api/v1/clients")
    assert resp.status_code == 401
    resp2 = await api_client.get("/api/v1/clients", headers={"X-Operator-Key": "wrong-key"})
    assert resp2.status_code == 401


async def test_cross_tenant_isolation(api_client, make_test_client):
    client_a = await make_test_client("Tenant Alpha", policy="full_review")
    client_b = await make_test_client("Tenant Beta", policy="full_review")

    # Client A creates a campaign and runs a content workflow
    camp_resp = await api_client.post(
        f"/api/v1/clients/{client_a['id']}/campaigns",
        headers=OP_HEADERS,
        json={"name": "Alpha Sprint", "service": "content", "goal": "Generate 10 qualified leads"},
    )
    assert camp_resp.status_code == 201
    camp_a_id = camp_resp.json()["id"]

    run_resp = await api_client.post(
        f"/api/v1/clients/{client_a['id']}/workflows/start",
        headers=OP_HEADERS,
        json={"workflow_name": "content", "campaign_id": camp_a_id, "brief": "Write a post for Alpha"},
    )
    assert run_resp.status_code == 200
    run_a = run_resp.json()
    asset_a_id = run_a["state_summary"]["asset_id"]

    # Attempting to access Client A's path with Client B's X-Client-ID header must return 404 (never leak existence)
    cross_headers = {**OP_HEADERS, "X-Client-ID": client_b["id"]}
    assert (await api_client.get(f"/api/v1/clients/{client_a['id']}", headers=cross_headers)).status_code == 404
    assert (
        await api_client.get(f"/api/v1/clients/{client_a['id']}/campaigns/{camp_a_id}/scorecard", headers=cross_headers)
    ).status_code == 404
    assert (await api_client.get(f"/api/v1/workflows/runs/{run_a['id']}", headers=cross_headers)).status_code == 404
    assert (await api_client.get(f"/api/v1/assets/{asset_a_id}/versions", headers=cross_headers)).status_code == 404
    assert (
        await api_client.post(
            f"/api/v1/assets/{asset_a_id}/approve",
            headers=cross_headers,
            json={},
        )
    ).status_code == 404

    # Magic link scoped to Client B cannot modify Client A's asset
    async with SessionLocal() as db:
        digest_b = await generate_client_digest(db, uuid.UUID(client_b["id"]))
    fb_resp = await api_client.post(
        f"/api/v1/digest/{digest_b.magic_token}/feedback",
        json={"asset_id": asset_a_id, "vote": "regenerate", "note": "Cross tenant attempt"},
    )
    assert fb_resp.status_code == 404


async def test_client_portal_strict_tenant_isolation(api_client, make_test_client, monkeypatch):
    client_a = await make_test_client("Portal Alpha", policy="full_review")
    client_b = await make_test_client("Portal Beta", policy="full_review")

    login = {"slug": client_a["slug"]}
    monkeypatch.setattr(settings, "enable_demo_login", False)
    assert (await api_client.post("/api/v1/auth/client-login", json=login)).status_code == 404
    monkeypatch.setattr(settings, "enable_demo_login", True)
    assert (await api_client.post("/api/v1/auth/client-login", json=login)).status_code == 404
    async with SessionLocal() as db:
        tenant = await db.get(Client, uuid.UUID(client_a["id"]))
        tenant.is_demo = True
        await db.commit()

    run_a = (
        await api_client.post(
            f"/api/v1/clients/{client_a['id']}/workflows/start",
            headers=OP_HEADERS,
            json={"workflow_name": "content", "brief": "Alpha exclusive post"},
        )
    ).json()
    asset_a_id = run_a["state_summary"]["asset_id"]

    run_b = (
        await api_client.post(
            f"/api/v1/clients/{client_b['id']}/workflows/start",
            headers=OP_HEADERS,
            json={"workflow_name": "content", "brief": "Beta exclusive secret post"},
        )
    ).json()
    asset_b_id = run_b["state_summary"]["asset_id"]

    preview = {"client_id": client_a["id"]}
    assert (await api_client.post("/api/v1/auth/client-preview", json=preview)).status_code == 401
    login_resp = await api_client.post("/api/v1/auth/client-preview", headers=OP_HEADERS, json=preview)
    assert login_resp.status_code == 200
    token_a = login_resp.json()["access_token"]
    portal_headers_a = {"Authorization": f"Bearer {token_a}"}

    # Unauthenticated /operator-key-only calls to /portal/me must fail with 401
    assert (await api_client.get("/api/v1/portal/me")).status_code == 401
    assert (await api_client.get("/api/v1/portal/me", headers=OP_HEADERS)).status_code == 401

    # Client A's portal returns ONLY Client A's data (zero assets or metadata from Client B)
    me_resp = await api_client.get("/api/v1/portal/me", headers=portal_headers_a)
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["client"]["id"] == client_a["id"]
    returned_asset_ids = {a["id"] for a in me_data["assets"]}
    assert asset_a_id in returned_asset_ids
    assert asset_b_id not in returned_asset_ids

    # Client A's Bearer token CANNOT access internal agency operator routes
    assert (await api_client.get("/api/v1/clients", headers=portal_headers_a)).status_code == 401
    assert (await api_client.get("/api/v1/queue", headers=portal_headers_a)).status_code == 401
    assert (await api_client.get("/api/v1/workflows/runs", headers=portal_headers_a)).status_code == 401
    assert (await api_client.get("/api/v1/observability/overview", headers=portal_headers_a)).status_code == 401

    # Client A CANNOT submit feedback or regenerate Client B's asset -> 404
    cross_fb = await api_client.post(
        f"/api/v1/portal/assets/{asset_b_id}/feedback",
        headers=portal_headers_a,
        json={"vote": "regenerate", "note": "Cross-tenant hijack attempt"},
    )
    assert cross_fb.status_code == 404

    # Client A CAN submit feedback on Client A's own asset
    own_fb = await api_client.post(
        f"/api/v1/portal/assets/{asset_a_id}/feedback",
        headers=portal_headers_a,
        json={"vote": "up", "note": "Looks crisp"},
    )
    assert own_fb.status_code == 200
