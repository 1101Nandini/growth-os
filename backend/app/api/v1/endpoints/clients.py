import uuid
from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.logging import get_logger
from app.core.security import require_operator
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.asset import Asset
from app.models.brand import BrandKit, BrandProfile
from app.models.client import Client
from app.models.lead import Lead
from app.models.observability import LLMCall
from app.models.workflow import WorkflowRun
from app.schemas.client import ClientCreate, ClientRead, ClientSummaryRead, OnboardRequest, PolicyUpdate
from app.workers.scheduler import run_growth_cycle
from app.workflows.service import WorkflowService

router = APIRouter(prefix="/clients", tags=["clients"])
logger = get_logger(__name__)


@router.post("", response_model=ClientRead, status_code=status.HTTP_201_CREATED)
async def create_client(
    payload: ClientCreate,
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    existing = (await db.execute(select(Client).where(Client.slug == payload.slug))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Client slug already exists")
    client = Client(**payload.model_dump())
    db.add(client)
    await db.flush()
    db.add(
        BrandKit(
            client_id=client.id,
            logo_url=f"/api/v1/admin/logos/{client.slug}.svg",
        )
    )
    db.add(
        BrandProfile(
            client_id=client.id,
            version=1,
            voice_rules=["Lead with specific customer problems", "Avoid hype or unverified claims"],
            tone="clear, credible, operator-led",
            banned_words=["synergy", "revolutionary"],
            banned_claims=["guaranteed ROI"],
            icp={"roles": ["Founder", "VP Operations"], "industries": [client.industry or "B2B"]},
            content_pillars=["Operational Insights", "Customer Proof", "Industry Myths"],
            is_active=True,
            change_reason="Initial client scaffold",
        )
    )
    await db.commit()
    await db.refresh(client)
    return client


@router.get("", response_model=list[ClientSummaryRead])
async def list_clients(
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    clients = list((await db.execute(select(Client).order_by(Client.created_at.desc()))).scalars().all())
    month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    kits = {k.client_id: k for k in (await db.execute(select(BrandKit))).scalars().all()}
    pending_map = dict(
        (
            await db.execute(
                select(Asset.client_id, func.count(Asset.id)).where(Asset.status == "in_review").group_by(Asset.client_id)
            )
        ).all()
    )
    pub_map = dict(
        (
            await db.execute(
                select(Asset.client_id, func.count(Asset.id)).where(Asset.status == "published").group_by(Asset.client_id)
            )
        ).all()
    )
    runs_map = dict(
        (
            await db.execute(
                select(WorkflowRun.client_id, func.count(WorkflowRun.id))
                .where(WorkflowRun.status.in_(["pending", "running", "waiting_approval"]))
                .group_by(WorkflowRun.client_id)
            )
        ).all()
    )
    spend_map = dict(
        (
            await db.execute(
                select(LLMCall.client_id, func.coalesce(func.sum(LLMCall.cost_usd), 0))
                .where(LLMCall.created_at >= month_start)
                .group_by(LLMCall.client_id)
            )
        ).all()
    )
    hot_map = dict(
        (
            await db.execute(
                select(Lead.client_id, func.count(Lead.id))
                .where(Lead.status.in_(["hot", "meeting_booked"]))
                .group_by(Lead.client_id)
            )
        ).all()
    )

    out: list[ClientSummaryRead] = []
    for c in clients:
        kit = kits.get(c.id)
        out.append(
            ClientSummaryRead(
                id=c.id,
                name=c.name,
                slug=c.slug,
                industry=c.industry,
                timezone=c.timezone,
                autonomy_policy=c.autonomy_policy,
                monthly_budget_usd=Decimal(str(c.monthly_budget_usd)),
                status=c.status,
                is_demo=c.is_demo,
                logo_url=kit.logo_url if kit else f"/api/v1/admin/logos/{c.slug}.svg",
                primary_color=kit.primary_color if kit else "#0f172a",
                accent_color=kit.accent_color if kit else "#38bdf8",
                pending_approvals=int(pending_map.get(c.id, 0)),
                active_runs=int(runs_map.get(c.id, 0)),
                monthly_spend_usd=Decimal(str(spend_map.get(c.id, 0) or 0)),
                published_assets=int(pub_map.get(c.id, 0)),
                hot_leads=int(hot_map.get(c.id, 0)),
            )
        )
    return out


@router.get("/{client_id}", response_model=ClientRead)
async def get_client(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    client = await db.get(Client, tenant.client_id)
    assert client is not None
    return client


@router.patch("/{client_id}/policy", response_model=ClientRead)
async def update_policy(
    payload: PolicyUpdate,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    client = await db.get(Client, tenant.client_id)
    assert client is not None
    client.autonomy_policy = payload.autonomy_policy
    await db.commit()
    await db.refresh(client)
    return client


@router.post("/{client_id}/onboard")
async def onboard_client(
    payload: OnboardRequest,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    svc = WorkflowService()
    run = await svc.start_run(
        db=db,
        client_id=tenant.client_id,
        workflow_name="onboarding",
        input_payload=payload.model_dump(),
        idempotency_key=f"onboard:{tenant.client_id}:{uuid.uuid4()}",
        run_inline=True,
    )
    response = {
        "run_id": str(run.id),
        "status": run.status,
        "error": run.error,
        "state_summary": run.state_summary,
        "growth_cycle": None,
        "dispatch_error": None,
    }
    if run.status == "completed" and (run.state_summary or {}).get("campaign_id"):
        try:
            response["growth_cycle"] = await run_growth_cycle(db, client_id=tenant.client_id)
        except Exception:
            await db.rollback()
            logger.exception("onboarding_cycle_dispatch_failed", client_id=str(tenant.client_id))
            response["dispatch_error"] = "Campaign created. Queue the weekly cycle again to start its workflows."
    return response
