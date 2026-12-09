import uuid
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.feedback import Feedback
from app.repositories.base import TenantRepository
from app.schemas.feedback import FeedbackCreate, FeedbackRead
from app.services.approvals import regenerate_asset
from app.workflows.service import WorkflowService

router = APIRouter(prefix="/clients/{client_id}/feedback", tags=["feedback"])


@router.get("", response_model=list[FeedbackRead])
async def list_feedback(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    return await repo.list_scoped(Feedback, order_by=Feedback.created_at.desc())


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    payload: FeedbackCreate,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    if payload.asset_id is not None:
        return await regenerate_asset(
            db=db,
            client_id=tenant.client_id,
            asset_id=payload.asset_id,
            feedback_text=payload.raw_text,
            source=payload.source,
        )

    fb = Feedback(
        client_id=tenant.client_id,
        level="campaign" if payload.campaign_id else "brand",
        target_type="campaign" if payload.campaign_id else "brand",
        target_id=payload.campaign_id,
        source=payload.source,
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
        campaign_id=payload.campaign_id,
        input_payload={
            "feedback_id": str(fb.id),
            "raw_text": payload.raw_text,
            "campaign_id": str(payload.campaign_id) if payload.campaign_id else None,
        },
        idempotency_key=f"feedback:{fb.id}",
        run_inline=True,
    )
    await db.refresh(fb)
    return {"feedback": FeedbackRead.model_validate(fb), "run_status": run.status, "state_summary": run.state_summary}
