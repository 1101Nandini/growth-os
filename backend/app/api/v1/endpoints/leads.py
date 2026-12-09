import uuid
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.lead import Lead, LeadReply
from app.repositories.base import TenantRepository
from app.schemas.lead import LeadRead, SimulateReplyRequest
from app.services.replies import process_inbound_reply

router = APIRouter(prefix="/clients/{client_id}/leads", tags=["leads"])


@router.get("", response_model=list[LeadRead])
async def list_leads(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    return await repo.list_scoped(Lead, order_by=Lead.score.desc())


@router.get("/{lead_id}")
async def get_lead_detail(
    lead_id: uuid.UUID,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    lead = await repo.assert_owned(Lead, lead_id, detail="Lead not found")
    replies = list(
        (
            await db.execute(
                select(LeadReply)
                .where(LeadReply.lead_id == lead.id, LeadReply.client_id == tenant.client_id)
                .order_by(LeadReply.received_at.desc())
            )
        ).scalars().all()
    )
    return {
        "lead": LeadRead.model_validate(lead),
        "replies": [
            {
                "id": str(r.id),
                "body": r.body,
                "classification": r.classification,
                "objection_summary": r.objection_summary,
                "received_at": r.received_at,
            }
            for r in replies
        ],
    }


@router.post("/{lead_id}/replies")
async def simulate_reply(
    lead_id: uuid.UUID,
    payload: SimulateReplyRequest,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    return await process_inbound_reply(
        db=db,
        client_id=tenant.client_id,
        lead_id=lead_id,
        body=payload.body,
    )
