import uuid
from typing import Any
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select, text
from app.agents.lead_intelligence import LeadIntelligenceAgent
from app.agents.outreach import OutreachAgent
from app.agents.state import LeadWorkflowState
from app.ai.harness import AgentHarness
from app.core.database import SessionLocal
from app.models.asset import Asset, AssetVersion
from app.models.client import Client
from app.models.lead import Lead
from app.schemas.lead import LeadCandidate
from app.services.lead_scoring import score_lead_deterministic
from app.services.publishing import enqueue_outbox
from app.services.quality_gate import run_deterministic_checks
from app.workflows.step_tracker import traced_node


def build_lead_generation_graph(*, checkpointer: Any = None, harness: AgentHarness | None = None):
    h = harness or AgentHarness()
    lead_agent = LeadIntelligenceAgent(h)
    outreach_agent = OutreachAgent(h)

    @traced_node("load_icp")
    async def load_icp(state: LeadWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        async with SessionLocal() as db:
            ctx = await h.build_context(db, client_id, "ideal customer profile outreach")
            posts_res = await db.execute(
                select(Asset)
                .where(Asset.client_id == client_id, Asset.service.in_(["content", "personal_brand"]))
                .order_by(Asset.created_at.desc())
                .limit(3)
            )
            recent = [{"title": p.title, "channel": p.channel, "status": p.status} for p in posts_res.scalars().all()]
        return {"brand_profile": ctx["brand_profile"], "recent_posts": recent}

    @traced_node("research_and_enrich")
    async def research_and_enrich(state: LeadWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        industries = (state.get("brand_profile", {}).get("icp") or {}).get("industries") or []
        industry = industries[0] if industries else None
        candidates = await lead_agent.research_and_enrich(
            client_id=client_id,
            run_id=run_id,
            industry=industry,
            limit=3,
        )
        return {"candidates": [c.model_dump() for c in candidates]}

    @traced_node("score_leads")
    async def score_leads(state: LeadWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        campaign_id = uuid.UUID(state["campaign_id"]) if state.get("campaign_id") else None
        brand_profile = state.get("brand_profile", {})
        scored: list[dict[str, Any]] = []

        async with SessionLocal() as db:
            await db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"lead-scoring:{client_id}"},
            )
            existing = (await db.scalars(select(Lead).where(Lead.client_id == client_id))).all()
            seen_emails = {lead.email.strip().lower(): lead for lead in existing if lead.email}
            seen_names = {(lead.company_domain, lead.full_name): lead for lead in existing if not lead.email}
            for raw_c in state.get("candidates", []):
                cand = LeadCandidate.model_validate(raw_c)
                email = cand.email.strip().lower() if cand.email else None
                previous = seen_emails.get(email) if email else seen_names.get((cand.company_domain, cand.full_name))
                if previous is not None:
                    if previous.enrichment.get("workflow_run_id") == str(run_id):
                        scored.append(_lead_state(previous))
                    continue
                signals = await lead_agent.extract_fit_signals(
                    db=db,
                    client_id=client_id,
                    run_id=run_id,
                    candidate=cand,
                    brand_profile=brand_profile,
                )
                score, breakdown = score_lead_deterministic(cand, signals)
                # Data quality guard: disqualify prospects missing email or low enrichment confidence
                if not cand.email or cand.enrichment_confidence < 0.5 or score < 40:
                    status = "disqualified"
                else:
                    status = "scored"

                lead = Lead(
                    client_id=client_id,
                    campaign_id=campaign_id,
                    full_name=cand.full_name,
                    title=cand.title,
                    company=cand.company,
                    company_domain=cand.company_domain,
                    email=email,
                    industry=cand.industry,
                    company_size=cand.company_size,
                    enrichment={
                        "summary": cand.enrichment_summary, "recent_news": cand.recent_news,
                        "workflow_run_id": str(run_id),
                    },
                    enrichment_confidence=cand.enrichment_confidence,
                    fit_signals=signals.model_dump(),
                    score=score,
                    score_breakdown=breakdown,
                    status=status,
                )
                db.add(lead)
                await db.flush()
                scored.append(_lead_state(lead))
                if email:
                    seen_emails[email] = lead
                else:
                    seen_names[(lead.company_domain, lead.full_name)] = lead
            await db.commit()
        return {"scored_leads": scored}

    @traced_node("generate_and_gate_outreach")
    async def generate_and_gate_outreach(state: LeadWorkflowState) -> dict[str, Any]:
        client_id = uuid.UUID(state["client_id"])
        run_id = uuid.UUID(state["workflow_run_id"])
        campaign_id = uuid.UUID(state["campaign_id"]) if state.get("campaign_id") else None
        brand_profile = state.get("brand_profile", {})
        recent_posts = state.get("recent_posts", [])
        created_assets: list[dict[str, Any]] = []

        async with SessionLocal() as db:
            client = await db.get(Client, client_id)
            full_review = client is not None and client.autonomy_policy == "full_review"
            existing = (await db.scalars(select(Asset).where(Asset.workflow_run_id == run_id))).all()
            drafted = {str(asset.lead_id) for asset in existing}
            created_assets.extend(
                {"asset_id": str(asset.id), "lead_id": str(asset.lead_id), "subject": asset.title}
                for asset in existing
            )
            for item in state.get("scored_leads", []):
                if item["status"] != "scored" or item["lead_id"] in drafted:
                    continue
                seq = await outreach_agent.generate_sequence(
                    db=db,
                    client_id=client_id,
                    run_id=run_id,
                    lead=item,
                    brand_profile=brand_profile,
                    recent_posts=recent_posts,
                )
                det = run_deterministic_checks(
                    body=seq.email_1,
                    hooks=[seq.subject],
                    channel="email",
                    brand_profile=brand_profile,
                )
                lead = await db.get(Lead, uuid.UUID(item["lead_id"]))
                if lead is None or lead.status != "scored":
                    continue
                needs_review = full_review or not det.passed

                asset = Asset(
                    client_id=client_id,
                    campaign_id=campaign_id,
                    workflow_run_id=run_id,
                    lead_id=lead.id,
                    slot_key=f"outreach_{lead.id}",
                    service="lead_gen",
                    asset_type="outreach_email",
                    channel="email",
                    title=seq.subject[:240],
                    status="draft",
                )
                db.add(asset)
                await db.flush()
                ver = AssetVersion(
                    client_id=client_id,
                    asset_id=asset.id,
                    version=1,
                    hook_variants=[seq.subject],
                    selected_hook=seq.subject,
                    body=seq.email_1,
                    call_to_action=f"Follow-up 1: {seq.followup_1}\n---\nFollow-up 2: {seq.followup_2}",
                    hashtags=[],
                    created_by="agent",
                    prompt_version="outreach.v1",
                    deterministic_checks=det.model_dump(),
                    quality_scores={"score": 88 if det.passed else 50},
                    gate_decision="human_review" if needs_review else "auto_approve",
                    gate_reasons=[i.message for i in det.issues] + (["Client policy requires review."] if full_review else []),
                )
                db.add(ver)
                await db.flush()
                asset.current_version_id = ver.id

                if not needs_review:
                    await enqueue_outbox(
                        db=db,
                        client_id=client_id,
                        asset=asset,
                        version=ver,
                        channel="email",
                        payload={},
                    )
                else:
                    asset.status = "in_review"
                created_assets.append({"asset_id": str(asset.id), "lead_id": str(lead.id), "subject": seq.subject})
                drafted.add(str(lead.id))
            await db.commit()
        return {"outreach_assets": created_assets}

    builder = StateGraph(LeadWorkflowState)
    builder.add_node("load_icp", load_icp)
    builder.add_node("research_and_enrich", research_and_enrich)
    builder.add_node("score_leads", score_leads)
    builder.add_node("generate_and_gate_outreach", generate_and_gate_outreach)
    builder.add_edge(START, "load_icp")
    builder.add_edge("load_icp", "research_and_enrich")
    builder.add_edge("research_and_enrich", "score_leads")
    builder.add_edge("score_leads", "generate_and_gate_outreach")
    builder.add_edge("generate_and_gate_outreach", END)
    return builder.compile(checkpointer=checkpointer)


def _lead_state(lead: Lead) -> dict:
    return {
        "lead_id": str(lead.id), "full_name": lead.full_name, "title": lead.title,
        "company": lead.company, "email": lead.email, "enrichment": lead.enrichment,
        "score": lead.score, "status": lead.status,
    }
