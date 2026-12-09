import uuid
from datetime import date, datetime, timedelta, timezone
from app.core.database import SessionLocal
from app.models.campaign import Campaign
from app.models.feedback import Metric
from app.services.scorecard import compute_campaign_scorecard
from tests.conftest import OP_HEADERS


async def test_budget_exhaustion_pauses_workflow(api_client, make_test_client):
    # Budget = $0.00 -> must pause before calling LLM
    client = await make_test_client("Zero Budget Co", policy="autopilot", budget=0.0)
    resp = await api_client.post(
        f"/api/v1/clients/{client['id']}/workflows/start",
        headers=OP_HEADERS,
        json={"workflow_name": "content", "brief": "Should pause on budget"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "paused_budget"


async def test_scorecard_verdicts(make_test_client):
    client = await make_test_client("Scorecard Co")
    cid = uuid.UUID(client["id"])
    today = date.today()
    now = datetime.now(timezone.utc)

    async with SessionLocal() as db:
        camp_early = Campaign(
            client_id=cid,
            name="Early Camp",
            service="content",
            goal="Leads",
            kpis=[{"metric": "qualified_leads", "target": 10.0, "baseline": 0.0, "category": "outcome"}],
            status="active",
            starts_on=today - timedelta(days=1),
            ends_on=today + timedelta(days=29),
        )
        camp_exceed = Campaign(
            client_id=cid,
            name="Exceed Camp",
            service="content",
            goal="Leads",
            kpis=[{"metric": "qualified_leads", "target": 10.0, "baseline": 2.0, "category": "outcome"}],
            status="active",
            starts_on=today - timedelta(days=15),
            ends_on=today + timedelta(days=15),
        )
        camp_under = Campaign(
            client_id=cid,
            name="Under Camp",
            service="content",
            goal="Leads",
            kpis=[{"metric": "qualified_leads", "target": 20.0, "baseline": 5.0, "category": "outcome"}],
            status="active",
            starts_on=today - timedelta(days=20),
            ends_on=today + timedelta(days=10),
        )
        db.add_all([camp_early, camp_exceed, camp_under])
        await db.flush()
        db.add(Metric(client_id=cid, campaign_id=camp_exceed.id, name="qualified_leads", category="outcome", value=9.0, captured_at=now))
        db.add(Metric(client_id=cid, campaign_id=camp_under.id, name="qualified_leads", category="outcome", value=2.0, captured_at=now))
        await db.commit()

        sc_early = await compute_campaign_scorecard(db, camp_early)
        sc_exceed = await compute_campaign_scorecard(db, camp_exceed)
        sc_under = await compute_campaign_scorecard(db, camp_under)

    assert sc_early.verdict == "too_early"
    assert sc_exceed.verdict == "exceeding"
    assert sc_under.verdict == "underperforming"
