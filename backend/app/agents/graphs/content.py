import uuid
from typing import Any
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import func, select
from app.agents.content_creator import ContentCreatorAgent, revision_matches
from app.agents.quality_evaluator import QualityEvaluatorAgent
from app.agents.state import GrowthWorkflowState
from app.agents.strategist import StrategistAgent
from app.ai.harness import AgentHarness
from app.config import settings
from app.core.database import SessionLocal
from app.models.asset import Asset, AssetVersion
from app.models.campaign import Campaign
from app.models.client import Client
from app.services.policy import decide_policy
from app.services.publishing import enqueue_outbox
from app.services.quality_gate import run_deterministic_checks
from app.workflows.step_tracker import traced_node


def build_content_graph(*, checkpointer: Any = None, harness: AgentHarness | None = None):
    h = harness or AgentHarness()
    strategist = StrategistAgent(h)
    creator = ContentCreatorAgent(h)
    evaluator = QualityEvaluatorAgent(h)

    @traced_node("load_context")
    async def load_context(state: GrowthWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        query = state.get("brief") or state.get("service", "content")
        async with SessionLocal() as db:
            ctx = await h.build_context(db, client_id, query)
            client = await db.get(Client, client_id)
            autonomy = client.autonomy_policy if client else "review_by_exception"
            ctx["autonomy_policy"] = autonomy
        return {
            "brand_profile": ctx["brand_profile"],
            "brand_kit": ctx["brand_kit"],
            "retrieved_knowledge": ctx["retrieved_knowledge"],
            "insights": ctx["insights"],
            "campaign_plan": {"autonomy_policy": autonomy},
        }

    @traced_node("plan_or_use_slot")
    async def plan_or_use_slot(state: GrowthWorkflowState) -> dict[str, Any]:
        if state.get("brief"):
            return {"selected_slot": {"topic": state["brief"], "slot_key": state.get("slot_key", "slot_1")}}

        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        service = state.get("service", "content")
        async with SessionLocal() as db:
            camp: Campaign | None = None
            if state.get("campaign_id"):
                camp = await db.get(Campaign, uuid.UUID(state["campaign_id"]))
            if camp and camp.plan and camp.plan.get("content_slots"):
                slot = camp.plan["content_slots"][0]
                return {
                    "selected_slot": slot,
                    "brief": f"{slot.get('pillar', '')}: {slot.get('topic', '')} (hook: {slot.get('hook_angle', 'question')})",
                    "slot_key": slot.get("slot_key", "slot_1"),
                }

            plan = await strategist.create_campaign_plan(
                db=db,
                client_id=client_id,
                run_id=run_id,
                service=service,
                goal=(camp.goal if camp else "Build authority and qualified pipeline"),
                brand_profile=state.get("brand_profile", {}),
                insights=state.get("insights", []),
            )
            if camp:
                camp.plan = plan.model_dump()
                await db.commit()
            slot = plan.content_slots[0].model_dump() if plan.content_slots else {
                "slot_key": "slot_1",
                "topic": plan.objective,
                "pillar": "Core Positioning",
            }
            return {
                "campaign_plan": {**(state.get("campaign_plan") or {}), **plan.model_dump()},
                "selected_slot": slot,
                "brief": f"{slot.get('pillar', '')}: {slot.get('topic', '')}",
                "slot_key": slot.get("slot_key", "slot_1"),
            }

    @traced_node("generate_draft")
    async def generate_draft(state: GrowthWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        service = state.get("service", "content")
        channel = state.get("channel", "linkedin")
        asset_type = state.get("asset_type", "linkedin_post")
        slot_key = state.get("slot_key", "slot_1")

        ctx = {
            "brand_profile": state.get("brand_profile", {}),
            "brand_kit": state.get("brand_kit", {}),
            "retrieved_knowledge": state.get("retrieved_knowledge", []),
            "insights": state.get("insights", []),
        }

        async with SessionLocal() as db:
            draft_obj, prompt_ver = await creator.generate(
                db=db,
                client_id=client_id,
                run_id=run_id,
                service=service,
                asset_type=asset_type,
                channel=channel,
                brief=state.get("brief", "Thought leadership post"),
                context=ctx,
                feedback_instruction=state.get("human_feedback"),
                gate_issues=state.get("gate_reasons") if state.get("regen_count", 0) > 0 else None,
                previous_body=(state.get("draft") or {}).get("body") if state.get("human_feedback") else None,
            )

            # Idempotent asset upsert by (workflow_run_id, slot_key) or existing asset_id
            asset: Asset | None = None
            if state.get("asset_id"):
                asset = await db.get(Asset, uuid.UUID(state["asset_id"]))
            if asset is None:
                res = await db.execute(
                    select(Asset).where(Asset.workflow_run_id == run_id, Asset.slot_key == slot_key)
                )
                asset = res.scalar_one_or_none()
            if asset and asset.current_version_id and state.get("human_feedback"):
                prior = await db.get(AssetVersion, asset.current_version_id)
                if prior is not None and revision_matches(draft_obj, asset, prior):
                    return {"revision_unchanged": True, "regen_count": asset.regen_count}
            if asset is None:
                asset = Asset(
                    client_id=client_id,
                    campaign_id=uuid.UUID(state["campaign_id"]) if state.get("campaign_id") else None,
                    workflow_run_id=run_id,
                    slot_key=slot_key,
                    service=service,
                    asset_type=asset_type,
                    channel=channel,
                    title=draft_obj.title[:240],
                    status="draft",
                )
                db.add(asset)
                await db.flush()

            max_ver_res = await db.execute(
                select(func.coalesce(func.max(AssetVersion.version), 0)).where(AssetVersion.asset_id == asset.id)
            )
            next_ver = int(max_ver_res.scalar_one() or 0) + 1
            parent_id = asset.current_version_id
            fb_id = uuid.UUID(state["feedback_id"]) if state.get("feedback_id") else None

            ver = AssetVersion(
                client_id=client_id,
                asset_id=asset.id,
                version=next_ver,
                hook_variants=draft_obj.hook_variants,
                selected_hook=draft_obj.hook_variants[0] if draft_obj.hook_variants else None,
                body=draft_obj.body,
                call_to_action=draft_obj.call_to_action,
                hashtags=draft_obj.hashtags,
                parent_version_id=parent_id,
                feedback_id=fb_id,
                created_by="agent",
                prompt_version=prompt_ver,
            )
            db.add(ver)
            await db.flush()
            asset.current_version_id = ver.id
            asset.title = draft_obj.title[:240]
            asset.regen_count = state.get("regen_count", 0)
            await db.commit()

            draft_dict = draft_obj.model_dump()
            return {
                "asset_id": str(asset.id),
                "current_version_id": str(ver.id),
                "current_version_num": next_ver,
                "draft": draft_dict,
                "revision_unchanged": False,
                "draft_versions": [{"version": next_ver, **draft_dict}],
                "asset_ids": [str(asset.id)],
            }

    @traced_node("evaluate_quality")
    async def evaluate_quality(state: GrowthWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        channel = state.get("channel", "linkedin")
        draft = state["draft"]
        brand_profile = state.get("brand_profile", {})
        kb_chunks = state.get("retrieved_knowledge", [])
        kb_texts = [c.get("content", "") for c in kb_chunks]

        # Layer 1: Deterministic safety & grounding checks
        det = run_deterministic_checks(
            body=draft["body"],
            hooks=draft.get("hook_variants"),
            channel=channel,
            brand_profile=brand_profile,
            kb_texts=kb_texts,
        )

        # Layer 2: LLM Judge
        async with SessionLocal() as db:
            llm_eval = await evaluator.evaluate(
                db=db,
                client_id=client_id,
                run_id=run_id,
                draft=draft,
                channel=channel,
                brand_profile=brand_profile,
                kb_chunks=kb_chunks,
                feedback_instruction=state.get("human_feedback"),
            )
            client = await db.get(Client, client_id)
            autonomy = client.autonomy_policy if client else "review_by_exception"

            # Layer 3: Policy Decision (critical override enforced inside decide_policy)
            decision = decide_policy(
                autonomy_policy=autonomy,
                det_result=det,
                llm_eval=llm_eval,
                regen_count=state.get("regen_count", 0),
                max_regens=min(2, settings.max_regenerations_per_asset),
            )

            if state.get("current_version_id"):
                ver = await db.get(AssetVersion, uuid.UUID(state["current_version_id"]))
                if ver is not None:
                    ver.deterministic_checks = det.model_dump()
                    ver.quality_scores = llm_eval.model_dump()
                    ver.gate_decision = decision.action
                    ver.gate_reasons = decision.reasons
                    await db.commit()

        next_regen = state.get("regen_count", 0) + (1 if decision.action == "regenerate" else 0)
        return {
            "deterministic_checks": det.model_dump(),
            "quality": llm_eval.model_dump(),
            "quality_issues": decision.reasons,
            "gate_decision": decision.action,
            "gate_reasons": decision.reasons,
            "regen_count": next_regen,
        }

    def route_after_gate(state: GrowthWorkflowState) -> str:
        decision = state.get("gate_decision", "human_review")
        if decision == "regenerate":
            return "generate_draft"
        if decision == "auto_approve":
            return "enqueue_publish_outbox"
        return "human_review"

    @traced_node("human_review")
    async def human_review(state: GrowthWorkflowState) -> dict[str, Any]:
        async with SessionLocal() as db:
            if state.get("asset_id"):
                asset = await db.get(Asset, uuid.UUID(state["asset_id"]))
                if asset is not None:
                    asset.status = "in_review"
                    await db.commit()

        decision = interrupt(
            {
                "type": "asset_approval",
                "asset_id": state.get("asset_id"),
                "version_id": state.get("current_version_id"),
                "version": state.get("current_version_num", 1),
                "gate_reasons": state.get("gate_reasons", []),
                "quality": state.get("quality", {}),
            }
        )
        action = decision.get("action", "approve") if isinstance(decision, dict) else "approve"
        out: dict[str, Any] = {"approval": decision}
        if action == "regenerate":
            out["human_feedback"] = decision.get("feedback") or "Please improve quality and tone."
            out["feedback_id"] = decision.get("feedback_id")
            out["regen_count"] = state.get("regen_count", 0) + 1
        elif action in {"approve", "edit_approve"} and decision.get("version_id"):
            out["current_version_id"] = decision["version_id"]
        return out

    def route_after_human(state: GrowthWorkflowState) -> str:
        approval = state.get("approval") or {}
        action = approval.get("action", "approve")
        if action == "regenerate":
            return "generate_draft"
        if action == "reject":
            return "mark_rejected"
        return "enqueue_publish_outbox"

    @traced_node("enqueue_publish_outbox")
    async def enqueue_publish_outbox(state: GrowthWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        asset_id = uuid.UUID(state["asset_id"])
        ver_id = uuid.UUID(state["current_version_id"])
        async with SessionLocal() as db:
            asset = await db.get(Asset, asset_id)
            ver = await db.get(AssetVersion, ver_id)
            if asset and ver:
                ev = await enqueue_outbox(
                    db=db,
                    client_id=client_id,
                    asset=asset,
                    version=ver,
                    channel=asset.channel,
                    payload={
                        "title": asset.title,
                        "hook": ver.selected_hook or (ver.hook_variants[0] if ver.hook_variants else ""),
                        "body": ver.body,
                        "cta": ver.call_to_action,
                        "hashtags": ver.hashtags,
                    },
                )
                await db.commit()
                return {"outbox_id": str(ev.id)}
        return {}

    @traced_node("mark_rejected")
    async def mark_rejected(state: GrowthWorkflowState) -> dict[str, Any]:
        if state.get("asset_id"):
            async with SessionLocal() as db:
                asset = await db.get(Asset, uuid.UUID(state["asset_id"]))
                if asset:
                    asset.status = "rejected"
                    await db.commit()
        return {}

    builder = StateGraph(GrowthWorkflowState)
    builder.add_node("load_context", load_context)
    builder.add_node("plan_or_use_slot", plan_or_use_slot)
    builder.add_node("generate_draft", generate_draft)
    builder.add_node("evaluate_quality", evaluate_quality)
    builder.add_node("human_review", human_review)
    builder.add_node("enqueue_publish_outbox", enqueue_publish_outbox)
    builder.add_node("mark_rejected", mark_rejected)

    builder.add_edge(START, "load_context")
    builder.add_edge("load_context", "plan_or_use_slot")
    builder.add_edge("plan_or_use_slot", "generate_draft")
    builder.add_conditional_edges(
        "generate_draft",
        lambda state: "human_review" if state.get("revision_unchanged") else "evaluate_quality",
        {"human_review": "human_review", "evaluate_quality": "evaluate_quality"},
    )
    builder.add_conditional_edges(
        "evaluate_quality",
        route_after_gate,
        {
            "generate_draft": "generate_draft",
            "enqueue_publish_outbox": "enqueue_publish_outbox",
            "human_review": "human_review",
        },
    )
    builder.add_conditional_edges(
        "human_review",
        route_after_human,
        {
            "generate_draft": "generate_draft",
            "enqueue_publish_outbox": "enqueue_publish_outbox",
            "mark_rejected": "mark_rejected",
        },
    )
    builder.add_edge("enqueue_publish_outbox", END)
    builder.add_edge("mark_rejected", END)

    return builder.compile(checkpointer=checkpointer)
