import asyncio
import uuid

from app.core.database import SessionLocal
from app.workflows import service
from tests.conftest import OP_HEADERS


async def test_growth_cycle_dispatch_is_concurrent_and_tenant_scoped(api_client, make_test_client, monkeypatch):
    queued = []

    async def record_queue(run_id, client_id):
        queued.append((str(run_id), str(client_id)))

    monkeypatch.setattr(service, "_enqueue_arq_run", record_queue)

    async def onboard(name):
        client = await make_test_client(name, policy="full_review")
        path = f"/api/v1/clients/{client['id']}"
        before = await api_client.post(f"{path}/workflows/cycle", headers=OP_HEADERS)
        assert before.status_code == 409
        result = await api_client.post(f"{path}/onboard", headers=OP_HEADERS, json={
            "founder_name": "Ava Cole", "founder_profile_text": "Founder with experience in finance operations",
            "target_audience": "Finance leaders", "services_offered": "Treasury software",
        })
        assert result.json()["status"] == "completed", result.text
        assert result.json()["state_summary"]["campaign_id"]
        cycle = result.json()["growth_cycle"]
        assert not cycle["failures"]
        assert {row["workflow"] for row in cycle["runs"]} == {"content", "personal_brand", "lead_generation"}
        return path, client["id"], {row["id"] for row in cycle["runs"]}

    path_a, tenant_a, onboarded_a = await onboard("Cadence A")
    path_b, tenant_b, onboarded_b = await onboard("Cadence B")
    first, replay, other_tenant = await asyncio.gather(*(
        api_client.post(f"{path}/workflows/cycle", headers=OP_HEADERS) for path in (path_a, path_a, path_b)
    ))
    responses = (first, replay, other_tenant)
    assert all(response.status_code == 200 and not response.json()["failures"] for response in responses)
    first_ids, replay_ids, other_ids = [{row["id"] for row in response.json()["runs"]} for response in responses]
    assert first_ids == replay_ids == onboarded_a
    assert other_ids == onboarded_b
    assert first_ids.isdisjoint(other_ids)
    assert {run_id for run_id, client_id in queued if client_id == tenant_a} == first_ids
    assert {run_id for run_id, client_id in queued if client_id == tenant_b} == other_ids
    assert len(queued) == 6

    run_id = next(row["id"] for row in first.json()["runs"] if row["workflow"] == "personal_brand")
    workflow_service = service.WorkflowService()
    run = await workflow_service.execute_run(uuid.UUID(run_id), uuid.UUID(tenant_a), is_crash_recovery=True)
    assert run.status == "waiting_approval", run.error
    replayed = await workflow_service.execute_run(uuid.UUID(run_id), uuid.UUID(tenant_a), pending_only=True)
    assert replayed.status == "waiting_approval" and replayed.attempts == 1
