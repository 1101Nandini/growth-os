import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from app.core.database import SessionLocal
from app.models.asset import Asset
from app.models.observability import LLMCall
from app.models.outbox import OutboxEvent
from app.models.workflow import WorkflowRun
from app.workflows.recovery import recover_stale_runs
from app.workflows.service import WorkflowService
from tests.conftest import OP_HEADERS


async def test_interrupt_and_resume_without_regenerating_draft(api_client, make_test_client):
    client = await make_test_client("Recovery Co", policy="full_review")
    cid = uuid.UUID(client["id"])

    # 1. Start workflow -> executes load_context, plan_or_use_slot, generate_draft, evaluate_quality -> interrupts at human_review
    idem = f"recovery-demo-{uuid.uuid4()}"
    resp = await api_client.post(
        f"/api/v1/clients/{cid}/workflows/start",
        headers=OP_HEADERS,
        json={
            "workflow_name": "content",
            "brief": "Why founders need quality gates before publishing",
            "idempotency_key": idem,
        },
    )
    assert resp.status_code == 200
    run = resp.json()
    assert run["status"] == "waiting_approval"
    asset_id = run["state_summary"]["asset_id"]
    assert asset_id is not None

    # Idempotent restart returns exact same run without creating a duplicate
    resp_dup = await api_client.post(
        f"/api/v1/clients/{cid}/workflows/start",
        headers=OP_HEADERS,
        json={"workflow_name": "content", "brief": "Duplicate", "idempotency_key": idem},
    )
    assert resp_dup.json()["id"] == run["id"]

    async with SessionLocal() as db:
        draft_calls_before = int(
            (
                await db.execute(
                    select(func.count(LLMCall.id)).where(
                        LLMCall.run_id == uuid.UUID(run["id"]),
                        LLMCall.agent_name == "content_creator",
                    )
                )
            ).scalar_one()
        )
    assert draft_calls_before == 1

    # 2. Simulate fresh worker restart & resume via operator approval
    approve_resp = await api_client.post(
        f"/api/v1/assets/{asset_id}/approve",
        headers=OP_HEADERS,
        json={"notes": "Looks good after restart"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "scheduled"

    # 3. Verify draft was NOT regenerated on resume & outbox row exists
    async with SessionLocal() as db:
        draft_calls_after = int(
            (
                await db.execute(
                    select(func.count(LLMCall.id)).where(
                        LLMCall.run_id == uuid.UUID(run["id"]),
                        LLMCall.agent_name == "content_creator",
                    )
                )
            ).scalar_one()
        )
        run_row = await db.get(WorkflowRun, uuid.UUID(run["id"]))
        outbox_count = int(
            (await db.execute(select(func.count(OutboxEvent.id)).where(OutboxEvent.asset_id == uuid.UUID(asset_id)))).scalar_one()
        )
    assert draft_calls_after == 1
    assert run_row is not None and run_row.status == "completed"
    assert outbox_count == 1


async def test_stale_heartbeat_crash_recovery(make_test_client):
    client = await make_test_client("Crash Co", policy="autopilot")
    cid = uuid.UUID(client["id"])
    svc = WorkflowService()

    async with SessionLocal() as db:
        run = await svc.start_run(
            db=db,
            client_id=cid,
            workflow_name="content",
            input_payload={"brief": "Crash resilience post", "channel": "linkedin", "asset_type": "linkedin_post"},
            idempotency_key=f"crash-{uuid.uuid4()}",
            run_inline=True,
        )
        assert run.status == "completed"

        # Simulate a crashed mid-run state with stale heartbeat
        run_row = await db.get(WorkflowRun, run.id)
        assert run_row is not None
        run_row.status = "running"
        run_row.heartbeat_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        await db.commit()

        recovered = await recover_stale_runs(db, stale_after_seconds=60, service=svc)
        assert str(run.id) in recovered

        asset_count = int(
            (await db.execute(select(func.count(Asset.id)).where(Asset.workflow_run_id == run.id))).scalar_one()
        )
        assert asset_count == 1
