from datetime import datetime, timedelta, timezone
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.logging import get_logger
from app.models.workflow import WorkflowRun
from app.workflows.service import WorkflowService

logger = get_logger(__name__)


async def recover_stale_runs(
    db: AsyncSession,
    *,
    stale_after_seconds: int = 60,
    service: WorkflowService | None = None,
) -> list[str]:
    """Find interrupted 'running' workflows with stale heartbeats and resume from last checkpoint."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=stale_after_seconds)
    stmt = select(WorkflowRun).where(
        or_(
            and_(WorkflowRun.status == "running", WorkflowRun.heartbeat_at < cutoff),
            and_(WorkflowRun.status == "pending", WorkflowRun.created_at < cutoff),
        )
    ).order_by(WorkflowRun.created_at).limit(20)
    stale_runs = list((await db.execute(stmt)).scalars().all())
    svc = service or WorkflowService()
    recovered: list[str] = []
    for run in stale_runs:
        try:
            await svc.execute_run(run.id, run.client_id, is_crash_recovery=True)
            recovered.append(str(run.id))
            logger.info("stale_run_recovered", run_id=str(run.id), client_id=str(run.client_id))
        except Exception as exc:
            logger.warning("stale_run_recovery_failed", run_id=str(run.id), error=str(exc))
    return recovered
