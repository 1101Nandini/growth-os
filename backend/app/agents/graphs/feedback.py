import uuid
from typing import Any
from langgraph.graph import END, START, StateGraph
from app.agents.feedback_insights import FeedbackInsightsAgent
from app.agents.state import FeedbackWorkflowState
from app.agents.strategist import StrategistAgent
from app.ai.harness import AgentHarness
from app.core.database import SessionLocal
from app.models.brand import BrandRuleProposal
from app.models.campaign import Campaign
from app.models.feedback import Feedback
from app.schemas.feedback import ParsedFeedback
from app.workflows.step_tracker import traced_node


def build_feedback_graph(*, checkpointer: Any = None, harness: AgentHarness | None = None):
    h = harness or AgentHarness()
    fb_agent = FeedbackInsightsAgent(h)
    strategist = StrategistAgent(h)

    @traced_node("parse_feedback")
    async def parse_feedback_node(state: FeedbackWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        fb_id = uuid.UUID(state["feedback_id"])
        async with SessionLocal() as db:
            fb = await db.get(Feedback, fb_id)
            if fb is None or fb.client_id != client_id:
                raise ValueError("Feedback not found for this client")
            if fb.target_type == "asset":
                parsed = ParsedFeedback(
                    primary_level="asset",
                    sentiment="neutral",
                    asset_instruction=fb.raw_text,
                    reasoning="Feedback was submitted for one draft.",
                )
            else:
                parsed = await fb_agent.parse_feedback(
                    db=db,
                    client_id=client_id,
                    run_id=run_id,
                    raw_text=fb.raw_text,
                )
            fb.level = fb.target_type
            fb.parsed = parsed.model_dump()
            await db.commit()
        return {"parsed": parsed.model_dump()}

    @traced_node("apply_scoped_actions")
    async def apply_scoped_actions(state: FeedbackWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        fb_id = uuid.UUID(state["feedback_id"])
        parsed = state.get("parsed") or {}
        actions: list[str] = []
        proposal_id: str | None = None

        async with SessionLocal() as db:
            fb = await db.get(Feedback, fb_id)
            if fb is None or fb.client_id != client_id:
                raise ValueError("Feedback not found for this client")
            # Persisted target scope wins even if an older checkpoint parsed it differently.
            if fb.target_type == "brand" and parsed.get("brand_rule_candidate"):
                prop = BrandRuleProposal(
                    client_id=client_id,
                    feedback_id=fb_id,
                    rule_text=parsed["brand_rule_candidate"],
                    category=parsed.get("brand_rule_category", "voice_rule"),
                    status="pending",
                )
                db.add(prop)
                await db.flush()
                proposal_id = str(prop.id)
                actions.append(f"brand_rule_proposal_created:{proposal_id}")

            if fb.target_type == "campaign" and fb.target_id and parsed.get("campaign_instruction"):
                camp = await db.get(Campaign, fb.target_id)
                if camp is not None and camp.client_id == client_id:
                    ctx = await h.build_context(db, client_id, camp.goal)
                    new_plan = await strategist.replan(
                        db=db,
                        client_id=client_id,
                        run_id=run_id,
                        service=camp.service,
                        goal=camp.goal,
                        brand_profile=ctx["brand_profile"],
                        campaign_instruction=parsed["campaign_instruction"],
                        insights=ctx["insights"],
                    )
                    camp.plan = new_plan.model_dump()
                    actions.append(f"campaign_replanned:{camp.id}")

            fb.status = "proposal_created" if proposal_id else "applied"
            await db.commit()
        return {"actions_taken": actions, "proposal_id": proposal_id}

    builder = StateGraph(FeedbackWorkflowState)
    builder.add_node("parse_feedback", parse_feedback_node)
    builder.add_node("apply_scoped_actions", apply_scoped_actions)
    builder.add_edge(START, "parse_feedback")
    builder.add_edge("parse_feedback", "apply_scoped_actions")
    builder.add_edge("apply_scoped_actions", END)
    return builder.compile(checkpointer=checkpointer)
