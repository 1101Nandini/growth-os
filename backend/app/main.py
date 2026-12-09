import asyncio
import contextlib
import sys
from contextlib import asynccontextmanager

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1.router import api_router
from app.config import settings
from app.core.database import SessionLocal, engine
from app.core.logging import configure_logging, get_logger
from app.models import Base  # noqa: F401
from app.workers.scheduler import run_publish_tick, run_reconcile_tick, run_recovery_tick
from app.workflows.checkpointer import close_checkpointer, init_checkpointer

logger = get_logger(__name__)


async def _in_process_worker_loop(stop_event: asyncio.Event) -> None:
    """Optional single-service worker loop for Railway (RUN_WORKER_IN_API=true)."""
    while not stop_event.is_set():
        try:
            async with SessionLocal() as db:
                await run_publish_tick(db)
                await run_reconcile_tick(db)
                await run_recovery_tick(db)
        except Exception as exc:
            logger.warning("in_process_worker_tick_error", error=str(exc))
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=20.0)
        except TimeoutError:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    await init_checkpointer()
    stop_worker = asyncio.Event()
    worker_task = None
    if settings.run_worker_in_api:
        worker_task = asyncio.create_task(_in_process_worker_loop(stop_worker))
        logger.info("in_process_worker_started")

    try:
        yield
    finally:
        if worker_task is not None:
            stop_worker.set()
            worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker_task
        await close_checkpointer()
        await engine.dispose()


app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/")
async def root():
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "health": f"{settings.api_v1_prefix}/health",
        "integrations_mode": settings.integrations_mode,
    }
