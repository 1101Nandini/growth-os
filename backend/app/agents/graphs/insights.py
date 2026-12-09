import uuid
from typing import Any, TypedDict
from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select
from app.agents.feedback_insights import FeedbackInsightsAgent
from app.ai.harness import AgentHarness
from app.core.database import SessionLocal
from app.models.asset import Asset, Review
from app.models.feedback import Digest, Insight, Metric
from app.services.digest import generate_client_digest
from app.workflows.step_tracker import traced_node


class InsightsWorkflowState(TypedDict, total=False):
    workflow_run_id: str
    client_id: str
    campaign_id: str | None
    stats: dict[str, Any]
    insights_created: int
    week_label: str


def build_insights_graph(*, checkpointer: Any = None, harness: AgentHarness | None = None):
    h = harness or AgentHarness()
    agent = FeedbackInsightsAgent(h)

    @traced_node("compute_sql_stats")
    async def compute_sql_stats(state: InsightsWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        async with SessionLocal() as db:
            metric_rows = (
                await db.execute(
                    select(Metric.name, func.sum(Metric.value), func.avg(Metric.value))
                    .where(Metric.client_id == client_id)
                    .group_by(Metric.name)
                )
            ).all()
            avg_drift = float(
                (await db.execute(select(func.avg(Review.edit_distance)).where(Review.client_id == client_id))).scalar_one()
                or 0.0
            )
            pub_count = int(
                (
                    await db.execute(
                        select(func.count(Asset.id)).where(Asset.client_id == client_id, Asset.status == "published")
                    )
                ).scalar_one()
                or 0
            )
        stats = {
            "published_assets": pub_count,
            "avg_voice_drift_edit_distance": round(avg_drift, 3),
            "metrics": {name: {"sum": float(s or 0), "avg": round(float(a or 0), 2)} for name, s, a in metric_rows},
        }
        return {"stats": stats}

    @traced_node("derive_insights")
    async def derive_insights_node(state: InsightsWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        camp_id = uuid.UUID(state["campaign_id"]) if state.get("campaign_id") else None
        async with SessionLocal() as db:
            insight_set = await agent.derive_insights(
                db=db,
                client_id=client_id,
                run_id=run_id,
                precomputed_stats=state.get("stats", {}),
            )
            for item in insight_set.insights:
                db.add(
                    Insight(
                        client_id=client_id,
                        campaign_id=camp_id,
                        kind=item.kind,
                        statement=item.statement,
                        evidence=state.get("stats", {}),
                        confidence=item.confidence,
                        is_active=True,
                    )
                )
            await db.commit()
            return {"insights_created": len(insight_set.insights)}

    @traced_node("generate_digest")
    async def generate_digest(state: InsightsWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        async with SessionLocal() as db:
            existing = await db.scalar(select(Digest.id).where(
                Digest.client_id == client_id, Digest.week_label == state["week_label"]
            ).limit(1))
            if existing is None:
                await generate_client_digest(db, client_id, week_label=state["week_label"])
        return {}

    builder = StateGraph(InsightsWorkflowState)
    builder.add_node("compute_sql_stats", compute_sql_stats)
    builder.add_node("derive_insights", derive_insights_node)
    builder.add_node("generate_digest", generate_digest)
    builder.add_edge(START, "compute_sql_stats")
    builder.add_edge("compute_sql_stats", "derive_insights")
    builder.add_conditional_edges("derive_insights", lambda state: "generate_digest" if state.get("week_label") else END)
    builder.add_edge("generate_digest", END)
    return builder.compile(checkpointer=checkpointer)
