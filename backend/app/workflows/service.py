import asyncio
import contextlib
import uuid
from datetime import datetime, timezone
from typing import Any
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import HTTPException, status
from langgraph.types import Command
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness
from app.config import settings
from app.core.database import SessionLocal, engine
from app.core.exceptions import BudgetExceededError, RunBusyError
from app.core.logging import get_logger
from app.models.campaign import Campaign
from app.models.workflow import WorkflowRun
from app.repositories.base import TenantRepository
from app.workflows.registry import get_compiled_graph

logger = get_logger(__name__)


async def _enqueue_arq_run(run_id: uuid.UUID, client_id: uuid.UUID) -> None:
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await pool.enqueue_job("run_workflow_job", str(run_id), str(client_id))
    finally:
        await pool.aclose()


async def _heartbeat_loop(run_id: uuid.UUID, stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            async with SessionLocal() as db:
                run = await db.get(WorkflowRun, run_id)
                if run is not None and run.status == "running":
                    run.heartbeat_at = datetime.now(timezone.utc)
                    await db.commit()
        except Exception as exc:
            logger.warning("heartbeat_update_failed", run_id=str(run_id), error=str(exc))
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=5.0)
        except TimeoutError:
            pass


def _summarize_state(values: dict[str, Any] | None) -> dict[str, Any]:
    if not values:
        return {}
    return {
        "asset_id": values.get("asset_id"),
        "current_version_id": values.get("current_version_id"),
        "current_version_num": values.get("current_version_num"),
        "gate_decision": values.get("gate_decision"),
        "gate_reasons": values.get("gate_reasons"),
        "regen_count": values.get("regen_count", 0),
        "outbox_id": values.get("outbox_id"),
        "campaign_id": values.get("campaign_id"),
        "chunks_indexed": values.get("chunks_indexed"),
        "insights_created": values.get("insights_created"),
        "scored_leads_count": len(values.get("scored_leads") or []),
        "actions_taken": values.get("actions_taken"),
        "proposal_id": values.get("proposal_id"),
    }


class WorkflowService:
    """Business-level wrapper around LangGraph: tenant scoping, idempotency, budgets, locks, and sync."""

    def __init__(self, harness: AgentHarness | None = None):
        self.harness = harness or AgentHarness()

    async def start_run(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        workflow_name: str,
        input_payload: dict[str, Any],
        idempotency_key: str,
        campaign_id: uuid.UUID | None = None,
        run_inline: bool = True,
    ) -> WorkflowRun:
        repo = TenantRepository(db, client_id)
        if campaign_id is not None:
            await repo.assert_owned(Campaign, campaign_id, detail="Campaign not found")

        # Serialize creation of a run for this tenant and key until the transaction commits.
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"run-create:{client_id}:{idempotency_key}"},
        )
        existing = (
            await db.execute(
                select(WorkflowRun).where(
                    WorkflowRun.client_id == client_id,
                    WorkflowRun.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            await db.commit()
            return existing

        # Pre-check budget before creating a new run
        try:
            await self.harness.check_budget(db, client_id)
        except BudgetExceededError as exc:
            run_id = uuid.uuid4()
            paused = WorkflowRun(
                id=run_id,
                client_id=client_id,
                campaign_id=campaign_id,
                workflow_name=workflow_name,
                thread_id=str(run_id),
                idempotency_key=idempotency_key,
                status="paused_budget",
                input_payload=input_payload,
                error=str(exc),
                started_at=datetime.now(timezone.utc),
                finished_at=datetime.now(timezone.utc),
            )
            db.add(paused)
            await db.commit()
            await db.refresh(paused)
            return paused

        run_id = uuid.uuid4()
        run = WorkflowRun(
            id=run_id,
            client_id=client_id,
            campaign_id=campaign_id,
            workflow_name=workflow_name,
            thread_id=str(run_id),
            idempotency_key=idempotency_key,
            status="pending",
            input_payload=input_payload,
        )
        db.add(run)
        await db.commit()
        await db.refresh(run)

        if run_inline:
            return await self.execute_run(run.id, client_id)

        try:
            await _enqueue_arq_run(run.id, client_id)
        except Exception as exc:
            logger.warning("arq_enqueue_fallback_inline", run_id=str(run.id), error=str(exc))
            return await self.execute_run(run.id, client_id)
        return run

    async def execute_run(
        self,
        run_id: uuid.UUID,
        client_id: uuid.UUID,
        *,
        resume_payload: dict[str, Any] | None = None,
        is_crash_recovery: bool = False,
        pending_only: bool = False,
    ) -> WorkflowRun:
        async with engine.connect() as lock_conn:
            acquired = bool(
                (
                    await lock_conn.execute(
                        text("SELECT pg_try_advisory_lock(hashtext(:key))"),
                        {"key": str(run_id)},
                    )
                ).scalar_one()
            )
            if not acquired:
                raise RunBusyError(f"Workflow run {run_id} is currently locked by another worker")

            try:
                return await self._execute_locked(
                    run_id=run_id,
                    client_id=client_id,
                    resume_payload=resume_payload,
                    is_crash_recovery=is_crash_recovery,
                    pending_only=pending_only,
                )
            finally:
                await lock_conn.execute(
                    text("SELECT pg_advisory_unlock(hashtext(:key))"),
                    {"key": str(run_id)},
                )

    async def _execute_locked(
        self,
        *,
        run_id: uuid.UUID,
        client_id: uuid.UUID,
        resume_payload: dict[str, Any] | None,
        is_crash_recovery: bool,
        pending_only: bool,
    ) -> WorkflowRun:
        async with SessionLocal() as db:
            run = (
                await db.execute(
                    select(WorkflowRun)
                    .where(WorkflowRun.id == run_id, WorkflowRun.client_id == client_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if run is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow run not found")

            if pending_only and run.status != "pending":
                return run

            if is_crash_recovery and run.status not in {"running", "pending", "failed", "paused_budget"}:
                return run

            if resume_payload is not None and run.status != "waiting_approval":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Run is in state '{run.status}', expected 'waiting_approval'",
                )

            now = datetime.now(timezone.utc)
            run.status = "running"
            run.attempts += 1
            run.started_at = run.started_at or now
            run.heartbeat_at = now
            run.error = None
            await db.commit()
            workflow_name = run.workflow_name
            thread_id = run.thread_id
            initial_state = {
                **(run.input_payload or {}),
                "workflow_run_id": str(run.id),
                "client_id": str(run.client_id),
                "campaign_id": str(run.campaign_id) if run.campaign_id else None,
            }

        graph = get_compiled_graph(workflow_name, harness=self.harness)
        config = {"configurable": {"thread_id": thread_id}}

        stop_hb = asyncio.Event()
        hb_task = asyncio.create_task(_heartbeat_loop(run_id, stop_hb))

        try:
            if resume_payload is not None:
                graph_input: Any = Command(resume=resume_payload)
            elif is_crash_recovery:
                snapshot = await graph.aget_state(config)
                graph_input = None if snapshot.values or snapshot.next else initial_state
            else:
                graph_input = initial_state

            await graph.ainvoke(graph_input, config=config)
            snapshot = await graph.aget_state(config)
            interrupts = getattr(snapshot, "interrupts", ()) or ()

            async with SessionLocal() as db:
                run = await db.get(WorkflowRun, run_id)
                assert run is not None
                run.state_summary = _summarize_state(getattr(snapshot, "values", {}))
                if interrupts:
                    val = getattr(interrupts[0], "value", {})
                    run.status = "waiting_approval"
                    run.interrupt_payload = val if isinstance(val, dict) else {"value": str(val)}
                elif not snapshot.next:
                    run.status = "completed"
                    run.interrupt_payload = None
                    run.finished_at = datetime.now(timezone.utc)
                else:
                    run.status = "running"
                await db.commit()
                await db.refresh(run)
                return run

        except BudgetExceededError as exc:
            async with SessionLocal() as db:
                run = await db.get(WorkflowRun, run_id)
                assert run is not None
                run.status = "paused_budget"
                run.error = str(exc)
                run.finished_at = datetime.now(timezone.utc)
                await db.commit()
                await db.refresh(run)
                return run
        except Exception as exc:
            logger.exception("workflow_execution_failed", run_id=str(run_id), error=str(exc))
            async with SessionLocal() as db:
                run = await db.get(WorkflowRun, run_id)
                assert run is not None
                run.status = "failed"
                run.error = str(exc)[:1000]
                run.finished_at = datetime.now(timezone.utc)
                await db.commit()
                await db.refresh(run)
                return run
        finally:
            stop_hb.set()
            hb_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await hb_task

    async def resume_run(
        self,
        *,
        run_id: uuid.UUID,
        client_id: uuid.UUID,
        decision: dict[str, Any],
    ) -> WorkflowRun:
        try:
            return await self.execute_run(run_id, client_id, resume_payload=decision)
        except RunBusyError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
