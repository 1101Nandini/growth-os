import asyncio
import sys
import uuid

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
from arq import cron
from arq.connections import RedisSettings
from app.config import settings
from app.core.database import SessionLocal
from app.core.logging import configure_logging, get_logger
from app.workers.scheduler import (
    run_followup_tick,
    run_growth_cycle,
    run_metrics_ingest_tick,
    run_publish_tick,
    run_reconcile_tick,
    run_recovery_tick,
    run_weekly_insights_tick,
)
from app.workflows.checkpointer import close_checkpointer, init_checkpointer
from app.workflows.service import WorkflowService

logger = get_logger(__name__)


async def run_workflow_job(ctx: dict, run_id: str, client_id: str) -> str:
    svc = WorkflowService()
    run = await svc.execute_run(uuid.UUID(run_id), uuid.UUID(client_id), pending_only=True)
    return run.status


async def publish_tick_job(ctx: dict) -> dict:
    async with SessionLocal() as db:
        return await run_publish_tick(db)


async def reconcile_tick_job(ctx: dict) -> dict:
    async with SessionLocal() as db:
        return await run_reconcile_tick(db)


async def recovery_tick_job(ctx: dict) -> dict:
    async with SessionLocal() as db:
        return await run_recovery_tick(db)


async def followup_tick_job(ctx: dict) -> dict:
    async with SessionLocal() as db:
        return await run_followup_tick(db)


async def metrics_tick_job(ctx: dict) -> dict:
    async with SessionLocal() as db:
        return await run_metrics_ingest_tick(db)


async def insights_tick_job(ctx: dict) -> dict:
    async with SessionLocal() as db:
        return await run_weekly_insights_tick(db)


async def growth_cycle_job(ctx: dict) -> dict:
    async with SessionLocal() as db:
        return await run_growth_cycle(db)


async def on_startup(ctx: dict) -> None:
    configure_logging()
    await init_checkpointer()
    async with SessionLocal() as db:
        res = await run_recovery_tick(db)
        logger.info("worker_startup_recovery_complete", **res)


async def on_shutdown(ctx: dict) -> None:
    await close_checkpointer()


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    functions = [run_workflow_job]
    cron_jobs = [
        cron(growth_cycle_job, minute=10, run_at_startup=True),
        cron(publish_tick_job, minute={0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 50, 52, 54, 56, 58}),
        cron(reconcile_tick_job, minute={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55}),
        cron(recovery_tick_job, minute={1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 23, 25, 27, 29, 31, 33, 35, 37, 39, 41, 43, 45, 47, 49, 51, 53, 55, 57, 59}),
        cron(followup_tick_job, minute={0}),
        cron(metrics_tick_job, hour={2}, minute={0}),
        cron(insights_tick_job, weekday=6, hour={3}, minute={0}),
    ]
    on_startup = on_startup
    on_shutdown = on_shutdown
    max_jobs = 10
