import uuid
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from app.agents.strategist import StrategistAgent
from app.ai.harness import AgentHarness
from app.core.database import get_db
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.campaign import Campaign
from app.repositories.base import TenantRepository
from app.schemas.campaign import CampaignCreate, CampaignRead, ScorecardRead
from app.services.scorecard import compute_campaign_scorecard

router = APIRouter(prefix="/clients/{client_id}/campaigns", tags=["campaigns"])


class ReplanRequest(BaseModel):
    instruction: str = Field(min_length=3)


@router.get("", response_model=list[CampaignRead])
async def list_campaigns(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    return await repo.list_scoped(Campaign, order_by=Campaign.created_at.desc())


@router.post("", response_model=CampaignRead, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    payload: CampaignCreate,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    camp = repo.create_scoped(
        Campaign,
        name=payload.name,
        service=payload.service,
        goal=payload.goal,
        kpis=[k.model_dump() for k in payload.kpis],
        starts_on=payload.starts_on,
        ends_on=payload.ends_on,
        status="active",
    )
    await db.commit()
    await db.refresh(camp)
    return camp


@router.get("/{campaign_id}/scorecard", response_model=ScorecardRead)
async def get_campaign_scorecard(
    campaign_id: uuid.UUID,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    camp = await repo.assert_owned(Campaign, campaign_id, detail="Campaign not found")
    return await compute_campaign_scorecard(db, camp)


@router.post("/{campaign_id}/replan", response_model=CampaignRead)
async def replan_campaign(
    campaign_id: uuid.UUID,
    payload: ReplanRequest,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    camp = await repo.assert_owned(Campaign, campaign_id, detail="Campaign not found")
    h = AgentHarness()
    ctx = await h.build_context(db, tenant.client_id, camp.goal)
    new_plan = await StrategistAgent(h).replan(
        db=db,
        client_id=tenant.client_id,
        run_id=None,
        service=camp.service,
        goal=camp.goal,
        brand_profile=ctx["brand_profile"],
        campaign_instruction=payload.instruction,
        insights=ctx["insights"],
    )
    camp.plan = new_plan.model_dump()
    await db.commit()
    await db.refresh(camp)
    return camp
