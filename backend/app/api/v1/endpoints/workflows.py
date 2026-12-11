import uuid
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import require_operator
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.observability import LLMCall
from app.models.workflow import WorkflowRun, WorkflowStep
from app.schemas.workflow import LLMCallRead, WorkflowRunRead, WorkflowStartRequest, WorkflowStepRead
from app.workers.scheduler import run_growth_cycle
from app.workflows.service import WorkflowService

router = APIRouter(tags=["workflows"])


@router.post("/clients/{client_id}/workflows/cycle")
async def queue_growth_cycle(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    result = await run_growth_cycle(db, client_id=tenant.client_id)
    if not result["eligible_clients"]:
        raise HTTPException(status_code=409, detail="Onboard a brand and activate a current campaign first")
    return result


@router.post("/clients/{client_id}/workflows/start", response_model=WorkflowRunRead)
async def start_workflow(
    payload: WorkflowStartRequest,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    idem = payload.idempotency_key or f"{payload.workflow_name}:{tenant.client_id}:{uuid.uuid4()}"
    input_payload = {
        "service": "personal_brand" if payload.workflow_name == "personal_brand" else "content",
        "channel": payload.channel,
        "asset_type": payload.asset_type,
        "brief": payload.brief,
        **(payload.extra or {}),
        "source_brief": payload.brief,
    }
    svc = WorkflowService()
    run = await svc.start_run(
        db=db,
        client_id=tenant.client_id,
        workflow_name=payload.workflow_name,
        campaign_id=payload.campaign_id,
        input_payload=input_payload,
        idempotency_key=idem,
        run_inline=payload.run_inline,
    )
    return await _build_run_read(db, run)


@router.get("/workflows/runs", response_model=list[WorkflowRunRead])
async def list_runs(
    client_id: uuid.UUID | None = Query(default=None),
    x_client_id: uuid.UUID | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(WorkflowRun).order_by(WorkflowRun.created_at.desc()).limit(50)
    effective_client = x_client_id or client_id
    if effective_client is not None:
        stmt = stmt.where(WorkflowRun.client_id == effective_client)
    runs = list((await db.execute(stmt)).scalars().all())
    return [await _build_run_read(db, r) for r in runs]


@router.get("/workflows/runs/{run_id}", response_model=WorkflowRunRead)
async def get_run(
    run_id: uuid.UUID,
    x_client_id: uuid.UUID | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(WorkflowRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    if x_client_id and x_client_id != run.client_id:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    return await _build_run_read(db, run)


@router.post("/workflows/runs/{run_id}/retry", response_model=WorkflowRunRead)
async def retry_run(
    run_id: uuid.UUID,
    x_client_id: uuid.UUID | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(WorkflowRun, run_id)
    if run is None or (x_client_id and x_client_id != run.client_id):
        raise HTTPException(status_code=404, detail="Workflow run not found")
    svc = WorkflowService()
    updated = await svc.execute_run(run.id, run.client_id, is_crash_recovery=True)
    return await _build_run_read(db, updated)


@router.post("/workflows/runs/{run_id}/recover", response_model=WorkflowRunRead)
async def recover_run(
    run_id: uuid.UUID,
    x_client_id: uuid.UUID | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(WorkflowRun, run_id)
    if run is None or (x_client_id and x_client_id != run.client_id):
        raise HTTPException(status_code=404, detail="Workflow run not found")
    svc = WorkflowService()
    updated = await svc.execute_run(run.id, run.client_id, is_crash_recovery=True)
    return await _build_run_read(db, updated)


async def _build_run_read(db: AsyncSession, run: WorkflowRun) -> WorkflowRunRead:
    steps = list(
        (
            await db.execute(
                select(WorkflowStep).where(WorkflowStep.run_id == run.id).order_by(WorkflowStep.started_at.asc())
            )
        ).scalars().all()
    )
    calls = list(
        (
            await db.execute(
                select(LLMCall).where(LLMCall.run_id == run.id).order_by(LLMCall.created_at.asc())
            )
        ).scalars().all()
    )
    return WorkflowRunRead(
        id=run.id,
        client_id=run.client_id,
        campaign_id=run.campaign_id,
        workflow_name=run.workflow_name,
        thread_id=run.thread_id,
        idempotency_key=run.idempotency_key,
        status=run.status,
        input_payload=run.input_payload,
        state_summary=run.state_summary,
        interrupt_payload=run.interrupt_payload,
        attempts=run.attempts,
        heartbeat_at=run.heartbeat_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        error=run.error,
        created_at=run.created_at,
        steps=[WorkflowStepRead.model_validate(s) for s in steps],
        llm_calls=[LLMCallRead.model_validate(c) for c in calls],
    )
