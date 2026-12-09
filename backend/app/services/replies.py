import uuid
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from app.agents.feedback_insights import FeedbackInsightsAgent
from app.ai.harness import AgentHarness
from app.models.feedback import Insight, Metric
from app.models.lead import Lead, LeadReply
from app.repositories.base import TenantRepository


async def process_inbound_reply(
    *,
    db: AsyncSession,
    client_id: uuid.UUID,
    lead_id: uuid.UUID,
    body: str,
    harness: AgentHarness | None = None,
) -> dict:
    repo = TenantRepository(db, client_id)
    lead = await repo.assert_owned(Lead, lead_id, detail="Lead not found")

    agent = FeedbackInsightsAgent(harness or AgentHarness())
    classified = await agent.classify_reply(
        db=db,
        client_id=client_id,
        run_id=None,
        reply_text=body,
    )

    now = datetime.now(timezone.utc)
    reply = LeadReply(
        client_id=client_id,
        lead_id=lead.id,
        body=body,
        classification=classified.classification,
        objection_summary=classified.objection_summary,
        received_at=now,
    )
    db.add(reply)

    insight_created_id: str | None = None
    if classified.classification == "positive":
        lead.status = "hot"
        lead.next_followup_at = None
        db.add(
            Metric(
                client_id=client_id,
                campaign_id=lead.campaign_id,
                name="qualified_leads",
                category="outcome",
                value=1.0,
                captured_at=now,
            )
        )
    elif classified.classification == "unsubscribe":
        lead.status = "unsubscribed"
        lead.next_followup_at = None
    elif classified.classification == "objection":
        lead.status = "replied"
        lead.next_followup_at = None
        ins = Insight(
            client_id=client_id,
            campaign_id=lead.campaign_id,
            kind="objection",
            statement=f"Prospect objection from {lead.title} ({lead.company}): {classified.objection_summary or body[:160]}",
            evidence={"lead_id": str(lead.id), "reply_snippet": body[:200]},
            confidence=classified.confidence,
            is_active=True,
        )
        db.add(ins)
        await db.flush()
        insight_created_id = str(ins.id)
    else:
        lead.status = "replied"

    await db.commit()
    return {
        "lead_id": str(lead.id),
        "lead_status": lead.status,
        "classification": classified.classification,
        "objection_summary": classified.objection_summary,
        "suggested_next_action": classified.suggested_next_action,
        "insight_created_id": insight_created_id,
    }
