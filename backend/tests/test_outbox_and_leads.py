import uuid
from sqlalchemy import select
from app.core.database import SessionLocal
from app.integrations.publisher import social_publisher
from app.models.feedback import Insight
from app.models.lead import Lead
from app.models.outbox import OutboxEvent
from app.services.publishing import process_pending_outbox, reconcile_uncertain_outbox
from tests.conftest import OP_HEADERS


async def test_outbox_timeout_reconciliation_prevents_double_publish(api_client, make_test_client):
    client = await make_test_client("Outbox Co", policy="autopilot")
    cid = client["id"]

    run_resp = await api_client.post(
        f"/api/v1/clients/{cid}/workflows/start",
        headers=OP_HEADERS,
        json={"workflow_name": "content", "brief": "Simple grounded leadership post"},
    )
    asset_id = uuid.UUID(run_resp.json()["state_summary"]["asset_id"])

    async with SessionLocal() as db:
        ev = (await db.execute(select(OutboxEvent).where(OutboxEvent.asset_id == asset_id))).scalar_one()
        social_publisher.simulate_timeout_keys.add(ev.idempotency_key)
        stats = await process_pending_outbox(db)
        assert stats["uncertain"] >= 1
        await db.refresh(ev)
        assert ev.status == "uncertain"

        rec = await reconcile_uncertain_outbox(db)
        assert rec["confirmed_sent"] >= 1
        await db.refresh(ev)
        assert ev.status == "sent"
        assert ev.external_id is not None


async def test_lead_gen_scoring_and_reply_classification(api_client, make_test_client):
    client = await make_test_client("Leads Co", policy="autopilot")
    cid = client["id"]

    run_resp = await api_client.post(
        f"/api/v1/clients/{cid}/workflows/start",
        headers=OP_HEADERS,
        json={"workflow_name": "lead_generation"},
    )
    assert run_resp.status_code == 200
    assert run_resp.json()["status"] == "completed"

    leads_resp = await api_client.get(f"/api/v1/clients/{cid}/leads", headers=OP_HEADERS)
    leads = leads_resp.json()
    assert len(leads) >= 2
    # Tiny Retail Co (missing email / low confidence) must be disqualified
    assert any(l["status"] == "disqualified" for l in leads)
    qualified = [l for l in leads if l["status"] != "disqualified"]
    assert len(qualified) >= 1

    # Objection reply creates Insight(kind='objection')
    target = qualified[0]
    rep_obj = await api_client.post(
        f"/api/v1/clients/{cid}/leads/{target['id']}/replies",
        headers=OP_HEADERS,
        json={"body": "Interesting, but seems expensive and how do you prevent compliance issues?"},
    )
    assert rep_obj.status_code == 200
    assert rep_obj.json()["classification"] == "objection"
    assert rep_obj.json()["insight_created_id"] is not None

    async with SessionLocal() as db:
        ins = await db.get(Insight, uuid.UUID(rep_obj.json()["insight_created_id"]))
        assert ins is not None and ins.kind == "objection"

    # Unsubscribe reply suppresses future follow-ups
    if len(qualified) > 1:
        rep_unsub = await api_client.post(
            f"/api/v1/clients/{cid}/leads/{qualified[1]['id']}/replies",
            headers=OP_HEADERS,
            json={"body": "Please unsubscribe and remove me from your list."},
        )
        assert rep_unsub.json()["lead_status"] == "unsubscribed"
        async with SessionLocal() as db:
            l2 = await db.get(Lead, uuid.UUID(qualified[1]["id"]))
            assert l2 is not None and l2.next_followup_at is None
