import time
import uuid
from datetime import datetime, timezone
from typing import Any
from langgraph.errors import GraphInterrupt
from sqlalchemy import func, select
from app.core.database import SessionLocal
from app.models.workflow import WorkflowStep


async def record_step_start(run_id: uuid.UUID, client_id: uuid.UUID, step_name: str, input_summary: dict[str, Any]) -> uuid.UUID:
    async with SessionLocal() as db:
        cnt_res = await db.execute(
            select(func.count(WorkflowStep.id)).where(
                WorkflowStep.run_id == run_id,
                WorkflowStep.step_name == step_name,
            )
        )
        attempt = int(cnt_res.scalar_one() or 0) + 1
        step = WorkflowStep(
            client_id=client_id,
            run_id=run_id,
            step_name=step_name,
            attempt=attempt,
            status="running",
            input_summary=input_summary,
            output_summary={},
            started_at=datetime.now(timezone.utc),
        )
        db.add(step)
        await db.commit()
        return step.id


async def record_step_end(
    step_id: uuid.UUID,
    *,
    status: str,
    latency_ms: int,
    output_summary: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    async with SessionLocal() as db:
        step = await db.get(WorkflowStep, step_id)
        if step is None:
            return
        step.status = status
        step.latency_ms = latency_ms
        step.output_summary = output_summary or {}
        step.error = error
        step.finished_at = datetime.now(timezone.utc)
        await db.commit()


def traced_node(step_name: str):
    """Decorator that mirrors LangGraph node execution into workflow_steps for observability."""

    def decorator(fn):
        async def wrapper(state: dict[str, Any]) -> dict[str, Any]:
            run_id_str = state.get("workflow_run_id")
            client_id_str = state.get("client_id")
            if not run_id_str or not client_id_str:
                return await fn(state)
            run_id = uuid.UUID(run_id_str)
            client_id = uuid.UUID(client_id_str)
            input_summary = {
                "keys": sorted(list(state.keys())),
                "regen_count": state.get("regen_count", 0),
                "service": state.get("service"),
            }
            step_id = await record_step_start(run_id, client_id, step_name, input_summary)
            t0 = time.perf_counter()
            try:
                result = await fn(state)
                latency_ms = int((time.perf_counter() - t0) * 1000)
                out_summary = {
                    "updated_keys": sorted(list(result.keys())) if isinstance(result, dict) else [],
                    "gate_decision": result.get("gate_decision") if isinstance(result, dict) else None,
                }
                await record_step_end(step_id, status="completed", latency_ms=latency_ms, output_summary=out_summary)
                return result
            except GraphInterrupt:
                latency_ms = int((time.perf_counter() - t0) * 1000)
                await record_step_end(
                    step_id,
                    status="interrupted",
                    latency_ms=latency_ms,
                    output_summary={"waiting": "human_approval"},
                )
                raise
            except Exception as exc:
                latency_ms = int((time.perf_counter() - t0) * 1000)
                await record_step_end(step_id, status="failed", latency_ms=latency_ms, error=str(exc)[:600])
                raise

        return wrapper

    return decorator
