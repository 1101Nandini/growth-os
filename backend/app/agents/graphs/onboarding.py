import uuid
from datetime import date, timedelta
from typing import Any
from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select, update
from app.agents.brand_intelligence import BrandIntelligenceAgent
from app.agents.state import OnboardingWorkflowState
from app.agents.strategist import StrategistAgent
from app.ai.harness import AgentHarness
from app.ai.tools import tool_registry
from app.core.database import SessionLocal
from app.models.brand import BrandKit, BrandProfile
from app.models.campaign import Campaign
from app.models.client import Client
from app.schemas.campaign import KPIItem
from app.services.memory import chunk_text, store_knowledge_chunks
from app.workflows.step_tracker import traced_node


def build_onboarding_graph(*, checkpointer: Any = None, harness: AgentHarness | None = None):
    h = harness or AgentHarness()
    brand_agent = BrandIntelligenceAgent(h)
    strategist = StrategistAgent(h)

    @traced_node("fetch_sources")
    async def fetch_sources(state: OnboardingWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        url = state.get("website_url")
        fetched = ""
        if url:
            try:
                fetched = await tool_registry.execute(
                    agent_name="brand_intelligence",
                    tool_name="fetch_website",
                    client_id=client_id,
                    run_id=run_id,
                    url=url,
                )
            except Exception as exc:
                fetched = f"Website fetch skipped ({exc}); using supplied company notes."
        return {"fetched_text": fetched}

    @traced_node("extract_brand_brain")
    async def extract_brand_brain(state: OnboardingWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        async with SessionLocal() as db:
            client = await db.get(Client, client_id)
            draft = await brand_agent.analyze_sources(
                db=db,
                client_id=client_id,
                run_id=run_id,
                client_name=client.name if client else "Client",
                industry=client.industry or "B2B",
                website_text=state.get("fetched_text", ""),
                founder_profile_text=state.get("founder_profile_text", ""),
                call_transcript=state.get("call_transcript", ""),
                target_audience=state.get("target_audience", ""),
                services_offered=state.get("services_offered", ""),
            )
            audit = await brand_agent.audit_profile(
                db=db,
                client_id=client_id,
                run_id=run_id,
                founder_profile_text=state.get("founder_profile_text", ""),
                brand_draft=draft,
            )

            max_ver = int(
                (await db.execute(select(func.coalesce(func.max(BrandProfile.version), 0)).where(BrandProfile.client_id == client_id))).scalar_one()
                or 0
            )
            await db.execute(update(BrandProfile).where(BrandProfile.client_id == client_id).values(is_active=False))
            merged_proofs = list(dict.fromkeys([*(state.get("proof_points") or []), *draft.proof_points]))
            merged_banned = list(dict.fromkeys([*(state.get("banned_words") or []), *draft.banned_words]))
            profile = BrandProfile(
                client_id=client_id,
                version=max_ver + 1,
                voice_rules=draft.voice_rules,
                tone=draft.tone,
                banned_words=merged_banned,
                banned_claims=draft.banned_claims,
                icp={
                    "roles": draft.icp_roles,
                    "industries": draft.icp_industries,
                    "pain_points": draft.icp_pain_points,
                },
                offer=draft.offer,
                positioning=draft.positioning,
                proof_points=merged_proofs,
                content_pillars=draft.content_pillars,
                is_active=True,
                change_reason="Initial onboarding extraction",
            )
            db.add(profile)

            kit = (await db.execute(select(BrandKit).where(BrandKit.client_id == client_id))).scalar_one_or_none()
            default_logo = f"/api/v1/admin/logos/{client.slug if client else 'default'}.svg"
            resolved_logo = state.get("logo_url") or (kit.logo_url if kit else default_logo)
            resolved_tagline = state.get("tagline") or draft.tagline or (kit.tagline if kit else None)
            if kit is None:
                kit = BrandKit(
                    client_id=client_id,
                    logo_url=resolved_logo,
                    primary_color=state.get("primary_color") or "#0f172a",
                    accent_color=state.get("accent_color") or "#38bdf8",
                    tagline=resolved_tagline,
                    handles=state.get("social_handles") or {},
                    founder_name=state.get("founder_name"),
                    founder_title=state.get("founder_title"),
                    founder_bio=audit.about_summary,
                )
                db.add(kit)
            else:
                kit.logo_url = resolved_logo
                if state.get("primary_color"):
                    kit.primary_color = state["primary_color"]
                if state.get("accent_color"):
                    kit.accent_color = state["accent_color"]
                kit.tagline = resolved_tagline
                if state.get("social_handles"):
                    kit.handles = state["social_handles"]
                if state.get("founder_name"):
                    kit.founder_name = state["founder_name"]
                if state.get("founder_title"):
                    kit.founder_title = state["founder_title"]
                kit.founder_bio = audit.about_summary
            await db.commit()
        return {"brand_draft": draft.model_dump(), "profile_audit": audit.model_dump()}

    @traced_node("embed_knowledge")
    async def embed_knowledge(state: OnboardingWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        raw = "\n\n".join(
            part
            for part in [
                state.get("fetched_text", ""),
                state.get("founder_profile_text", ""),
                state.get("call_transcript", ""),
                state.get("services_offered", ""),
                " ".join(state.get("proof_points") or []),
                " ".join((state.get("brand_draft") or {}).get("proof_points", [])),
            ]
            if part
        )
        chunks = chunk_text(raw)[:8]
        async with SessionLocal() as db:
            stored = await store_knowledge_chunks(
                db=db,
                client_id=client_id,
                kind="kb",
                source=state.get("website_url") or "onboarding_notes",
                texts=chunks,
            )
            await db.commit()
        return {"chunks_indexed": len(stored)}

    @traced_node("strategist_plan_campaign")
    async def strategist_plan_campaign(state: OnboardingWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        draft = state.get("brand_draft") or {}
        async with SessionLocal() as db:
            plan = await strategist.create_campaign_plan(
                db=db,
                client_id=client_id,
                run_id=run_id,
                service="content",
                goal=state.get("campaign_goal") or f"Establish authority and generate pipeline for {draft.get('offer', 'core offer')}",
                brand_profile={
                    "positioning": draft.get("positioning"),
                    "content_pillars": draft.get("content_pillars", []),
                    "icp": {"roles": draft.get("icp_roles", []), "industries": draft.get("icp_industries", [])},
                },
                required_outcome="qualified_leads",
            )
            if not any(kpi.metric == "qualified_leads" for kpi in plan.kpis):
                plan.kpis.append(KPIItem(metric="qualified_leads", target=1))
            today = date.today()
            camp = Campaign(
                client_id=client_id,
                name=plan.name,
                service="content",
                goal=plan.objective,
                kpis=[k.model_dump() for k in plan.kpis],
                plan=plan.model_dump(),
                status="active",
                starts_on=today,
                ends_on=today + timedelta(days=plan.timeline_days),
            )
            db.add(camp)
            await db.commit()
            return {"campaign_plan": plan.model_dump(), "campaign_id": str(camp.id)}

    builder = StateGraph(OnboardingWorkflowState)
    builder.add_node("fetch_sources", fetch_sources)
    builder.add_node("extract_brand_brain", extract_brand_brain)
    builder.add_node("embed_knowledge", embed_knowledge)
    builder.add_node("strategist_plan_campaign", strategist_plan_campaign)
    builder.add_edge(START, "fetch_sources")
    builder.add_edge("fetch_sources", "extract_brand_brain")
    builder.add_edge("extract_brand_brain", "embed_knowledge")
    builder.add_edge("extract_brand_brain", "strategist_plan_campaign")
    builder.add_edge(["embed_knowledge", "strategist_plan_campaign"], END)
    return builder.compile(checkpointer=checkpointer)
