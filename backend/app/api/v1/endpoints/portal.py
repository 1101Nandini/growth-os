import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.v1.endpoints.digest import _run_feedback_regeneration
from app.config import get_settings
from app.core.database import get_db
from app.core.tenancy import TenantContext, require_client_session
from app.models.asset import Asset, AssetVersion
from app.models.brand import BrandKit, BrandProfile, BrandRuleProposal
from app.models.campaign import Campaign
from app.models.client import Client
from app.models.feedback import Feedback, Insight
from app.models.lead import Lead
from app.repositories.base import TenantRepository
from app.schemas.feedback import DigestFeedbackRequest
from app.services.approvals import regenerate_asset
from app.services.scorecard import compute_campaign_scorecard
from app.workflows.service import WorkflowService

router = APIRouter(prefix="/portal", tags=["portal"])


class PortalFeedbackCreate(BaseModel):
    raw_text: str = Field(min_length=2)


@router.get("/me")
async def get_portal_home(
    tenant: TenantContext = Depends(require_client_session),
    db: AsyncSession = Depends(get_db),
):
    """Single-tenant client executive portal payload. Strictly scoped to token's client_id."""
    cid = tenant.client_id
    client = await db.get(Client, cid)
    assert client is not None

    kit = (await db.execute(select(BrandKit).where(BrandKit.client_id == cid))).scalar_one_or_none()
    profile = (
        await db.execute(
            select(BrandProfile)
            .where(BrandProfile.client_id == cid, BrandProfile.is_active.is_(True))
            .order_by(BrandProfile.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    campaigns = list(
        (await db.execute(select(Campaign).where(Campaign.client_id == cid).order_by(Campaign.created_at.desc()))).scalars().all()
    )
    scorecards = [(await compute_campaign_scorecard(db, c)).model_dump(mode="json") for c in campaigns]

    assets = list(
        (
            await db.execute(
                select(Asset)
                .where(Asset.client_id == cid, Asset.service.in_(["content", "personal_brand"]))
                .order_by(Asset.created_at.desc())
                .limit(15)
            )
        ).scalars().all()
    )
    asset_payload = []
    for a in assets:
        ver = await db.get(AssetVersion, a.current_version_id) if a.current_version_id else None
        asset_payload.append(
            {
                "id": str(a.id),
                "title": a.title,
                "service": a.service,
                "channel": a.channel,
                "asset_type": a.asset_type,
                "status": a.status,
                "version": ver.version if ver else 1,
                "hook_variants": ver.hook_variants if ver else [],
                "selected_hook": ver.selected_hook if ver else None,
                "body": ver.body if ver else "",
                "call_to_action": ver.call_to_action if ver else None,
                "created_at": a.created_at.isoformat(),
            }
        )

    hot_leads = list(
        (
            await db.execute(
                select(Lead)
                .where(Lead.client_id == cid, Lead.status.in_(["hot", "meeting_booked"]))
                .order_by(Lead.score.desc())
                .limit(10)
            )
        ).scalars().all()
    )
    contacted_count = int(
        (await db.execute(select(func.count(Lead.id)).where(Lead.client_id == cid, Lead.status == "contacted"))).scalar_one()
        or 0
    )
    insights = list(
        (
            await db.execute(
                select(Insight)
                .where(Insight.client_id == cid, Insight.is_active.is_(True))
                .order_by(Insight.confidence.desc())
                .limit(8)
            )
        ).scalars().all()
    )
    pending_proposals = int(
        (
            await db.execute(
                select(func.count(BrandRuleProposal.id)).where(
                    BrandRuleProposal.client_id == cid,
                    BrandRuleProposal.status == "pending",
                )
            )
        ).scalar_one()
        or 0
    )

    published_cnt = sum(1 for a in assets if a.status == "published")
    scheduled_cnt = sum(1 for a in assets if a.status == "scheduled")
    personal_cnt = sum(1 for a in assets if a.service == "personal_brand")

    return {
        "client": {
            "id": str(client.id),
            "name": client.name,
            "slug": client.slug,
            "industry": client.industry,
            "autonomy_policy": client.autonomy_policy,
            "status": client.status,
        },
        "brand_kit": {
            "logo_url": kit.logo_url if kit else f"/api/v1/admin/logos/{client.slug}.svg",
            "primary_color": kit.primary_color if kit else "#0f172a",
            "secondary_color": kit.secondary_color if kit else "#1e293b",
            "accent_color": kit.accent_color if kit else "#38bdf8",
            "tagline": kit.tagline if kit else None,
            "founder_name": kit.founder_name if kit else None,
            "founder_title": kit.founder_title if kit else None,
        },
        "brand_profile": {
            "version": profile.version if profile else 1,
            "tone": profile.tone if profile else "professional",
            "voice_rules": profile.voice_rules if profile else [],
            "content_pillars": profile.content_pillars if profile else [],
            "positioning": profile.positioning if profile else None,
            "proof_points": profile.proof_points if profile else [],
        },
        "engines": {
            "content_marketing": {"active": True, "published_count": published_cnt, "scheduled_count": scheduled_cnt},
            "personal_brand": {"active": True, "posts_count": personal_cnt},
            "lead_generation": {"active": True, "hot_leads_count": len(hot_leads), "contacted_count": contacted_count},
        },
        "scorecards": scorecards,
        "assets": asset_payload,
        "hot_leads": [
            {
                "id": str(l.id),
                "full_name": l.full_name,
                "title": l.title,
                "company": l.company,
                "score": l.score,
                "status": l.status,
                "summary": (l.enrichment or {}).get("summary"),
            }
            for l in hot_leads
        ],
        "insights": [
            {"id": str(i.id), "kind": i.kind, "statement": i.statement, "confidence": i.confidence}
            for i in insights
        ],
        "pending_proposals_count": pending_proposals,
    }


@router.post("/assets/{asset_id}/feedback")
async def portal_asset_feedback(
    asset_id: uuid.UUID,
    payload: DigestFeedbackRequest,
    background_tasks: BackgroundTasks,
    tenant: TenantContext = Depends(require_client_session),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    asset = await repo.assert_owned(Asset, asset_id, detail="Asset not found")

    if payload.vote == "regenerate" or (payload.vote == "down" and payload.note):
        settings = get_settings()
        if asset.regen_count >= settings.max_regenerations_per_asset:
            raise HTTPException(
                status_code=400,
                detail=f"Max regenerations ({settings.max_regenerations_per_asset}) reached for this asset.",
            )
        background_tasks.add_task(
            _run_feedback_regeneration,
            client_id=tenant.client_id,
            asset_id=asset.id,
            feedback_text=(payload.note or "").strip() or "Please regenerate with improved clarity and brand fit.",
            source="portal",
        )
        return JSONResponse(
            status_code=202,
            content={
                "status": "regeneration_queued",
                "asset_id": str(asset.id),
                "message": "Feedback recorded — generating a revised draft for your review queue.",
            },
        )

    fb = Feedback(
        client_id=tenant.client_id,
        level="asset",
        target_type="asset",
        target_id=asset.id,
        source="portal",
        raw_text=payload.note or f"Client portal vote: {payload.vote}",
        parsed={"vote": payload.vote},
        status="applied",
    )
    db.add(fb)
    await db.commit()
    return {"status": "recorded", "feedback_id": str(fb.id)}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
async def portal_general_feedback(
    payload: PortalFeedbackCreate,
    tenant: TenantContext = Depends(require_client_session),
    db: AsyncSession = Depends(get_db),
):
    fb = Feedback(
        client_id=tenant.client_id,
        level="brand",
        target_type="brand",
        source="portal",
        raw_text=payload.raw_text,
        status="pending",
    )
    db.add(fb)
    await db.commit()
    await db.refresh(fb)

    run = await WorkflowService().start_run(
        db=db,
        client_id=tenant.client_id,
        workflow_name="feedback",
        input_payload={"feedback_id": str(fb.id), "raw_text": payload.raw_text},
        idempotency_key=f"portal-feedback:{fb.id}",
        run_inline=True,
    )
    await db.refresh(fb)
    return {
        "status": fb.status,
        "parsed": fb.parsed,
        "actions_taken": (run.state_summary or {}).get("actions_taken"),
        "brand_rule_proposal_id": (run.state_summary or {}).get("proposal_id"),
    }
