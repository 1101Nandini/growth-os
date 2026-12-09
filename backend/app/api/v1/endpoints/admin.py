import hashlib
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import require_operator
from app.workers.scheduler import (
    run_followup_tick,
    run_growth_cycle,
    run_metrics_ingest_tick,
    run_publish_tick,
    run_reconcile_tick,
    run_recovery_tick,
    run_weekly_insights_tick,
)

router = APIRouter(prefix="/admin", tags=["admin"])

_PALETTE = [
    ("#0f172a", "#38bdf8"),
    ("#064e3b", "#34d399"),
    ("#4c1d95", "#c084fc"),
    ("#7c2d12", "#fb923c"),
    ("#1e3a8a", "#60a5fa"),
]


@router.post("/cron/{job}")
async def trigger_cron_job(
    job: str,
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    if job == "publish_tick":
        return await run_publish_tick(db)
    if job == "growth_cycle":
        return await run_growth_cycle(db)
    if job == "reconcile_outbox":
        return await run_reconcile_tick(db)
    if job == "recover_stale_runs":
        return await run_recovery_tick(db)
    if job == "followup_tick":
        return await run_followup_tick(db)
    if job == "metrics_ingest":
        return await run_metrics_ingest_tick(db)
    if job == "weekly_insights":
        return await run_weekly_insights_tick(db)
    raise HTTPException(status_code=404, detail=f"Unknown cron job '{job}'")


@router.get("/logos/{slug}.svg")
async def brand_logo_svg(slug: str) -> Response:
    idx = int(hashlib.md5(slug.encode()).hexdigest()[:4], 16) % len(_PALETTE)
    bg, accent = _PALETTE[idx]
    initials = "".join(part[0].upper() for part in slug.split("-") if part)[:2] or "GO"
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80" viewBox="0 0 80 80">'
        f'<rect width="80" height="80" rx="18" fill="{bg}"/>'
        f'<circle cx="62" cy="18" r="8" fill="{accent}"/>'
        f'<text x="40" y="50" text-anchor="middle" font-family="Inter,Arial,sans-serif" '
        f'font-size="28" font-weight="700" fill="#ffffff">{initials}</text>'
        f"</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml")
