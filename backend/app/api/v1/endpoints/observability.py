import uuid
from decimal import Decimal
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.core.database import get_db
from app.core.security import require_operator
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.asset import Asset
from app.models.client import Client
from app.models.feedback import Insight
from app.models.observability import LLMCall
from app.models.outbox import OutboxEvent
from app.models.workflow import WorkflowRun
from app.schemas.feedback import InsightRead
from app.schemas.workflow import LLMCallRead

router = APIRouter(tags=["observability"])


@router.get("/observability/overview")
async def get_overview(
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    active_clients = int((await db.execute(select(func.count(Client.id)).where(Client.status == "active"))).scalar_one() or 0)
    pending_reviews = int((await db.execute(select(func.count(Asset.id)).where(Asset.status == "in_review"))).scalar_one() or 0)
    active_runs = int(
        (
            await db.execute(
                select(func.count(WorkflowRun.id)).where(WorkflowRun.status.in_(["pending", "running", "waiting_approval"]))
            )
        ).scalar_one()
        or 0
    )
    generated_assets = int((await db.execute(select(func.count(Asset.id)))).scalar_one() or 0)
    total_spend = float((await db.execute(select(func.coalesce(func.sum(LLMCall.cost_usd), 0)))).scalar_one() or 0.0)
    return {
        "active_clients": active_clients,
        "pending_reviews": pending_reviews,
        "active_workflows": active_runs,
        "generated_assets": generated_assets,
        "total_spend_usd": round(total_spend, 4),
        "ai_provider": settings.effective_ai_provider,
        "embedding_provider": settings.effective_embedding_provider,
        "integrations_mode": settings.integrations_mode,
    }


@router.get("/observability/llm-calls", response_model=list[LLMCallRead])
async def list_llm_calls(
    client_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(LLMCall).order_by(LLMCall.created_at.desc()).limit(limit)
    if client_id is not None:
        stmt = stmt.where(LLMCall.client_id == client_id)
    return list((await db.execute(stmt)).scalars().all())


@router.get("/observability/costs")
async def get_cost_breakdown(
    group_by: str = Query(default="agent", pattern="^(agent|client)$"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    if group_by == "client":
        rows = (
            await db.execute(
                select(
                    Client.name,
                    func.count(LLMCall.id),
                    func.coalesce(func.sum(LLMCall.input_tokens), 0),
                    func.coalesce(func.sum(LLMCall.output_tokens), 0),
                    func.coalesce(func.sum(LLMCall.cost_usd), 0),
                )
                .join(Client, Client.id == LLMCall.client_id)
                .group_by(Client.name)
            )
        ).all()
        return [
            {
                "group": name,
                "calls": int(cnt),
                "input_tokens": int(tin),
                "output_tokens": int(tout),
                "cost_usd": float(Decimal(str(cost))),
            }
            for name, cnt, tin, tout, cost in rows
        ]

    rows = (
        await db.execute(
            select(
                LLMCall.agent_name,
                func.count(LLMCall.id),
                func.coalesce(func.sum(LLMCall.input_tokens), 0),
                func.coalesce(func.sum(LLMCall.output_tokens), 0),
                func.coalesce(func.sum(LLMCall.cost_usd), 0),
                func.coalesce(func.avg(LLMCall.latency_ms), 0),
            ).group_by(LLMCall.agent_name)
        )
    ).all()
    return [
        {
            "group": agent,
            "calls": int(cnt),
            "input_tokens": int(tin),
            "output_tokens": int(tout),
            "cost_usd": float(Decimal(str(cost))),
            "avg_latency_ms": round(float(lat), 1),
        }
        for agent, cnt, tin, tout, cost, lat in rows
    ]


@router.get("/observability/outbox")
async def list_outbox(
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    events = list((await db.execute(select(OutboxEvent).order_by(OutboxEvent.created_at.desc()).limit(50))).scalars().all())
    return [
        {
            "id": str(e.id),
            "client_id": str(e.client_id),
            "asset_id": str(e.asset_id),
            "channel": e.channel,
            "status": e.status,
            "attempts": e.attempts,
            "external_id": e.external_id,
            "adapter_mode": e.adapter_mode,
            "last_error": e.last_error,
            "created_at": e.created_at,
        }
        for e in events
    ]


@router.get("/clients/{client_id}/insights", response_model=list[InsightRead])
async def list_client_insights(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    return list(
        (
            await db.execute(
                select(Insight)
                .where(Insight.client_id == tenant.client_id, Insight.is_active.is_(True))
                .order_by(Insight.created_at.desc())
            )
        ).scalars().all()
    )
