from datetime import datetime, timezone
import logging
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.core.database import SessionLocal, get_db
from app.core.security import magic_links
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.asset import Asset
from app.models.feedback import Digest, Feedback
from app.repositories.base import TenantRepository
from app.schemas.feedback import DigestFeedbackRequest
from app.services.approvals import regenerate_asset
from app.services.digest import generate_client_digest, render_digest_html

logger = logging.getLogger(__name__)
router = APIRouter(tags=["digest"])


async def _run_feedback_regeneration(
    *,
    client_id: uuid.UUID,
    asset_id: uuid.UUID,
    feedback_text: str,
    source: str,
) -> None:
    try:
        async with SessionLocal() as bg_db:
            await regenerate_asset(
                db=bg_db,
                client_id=client_id,
                asset_id=asset_id,
                feedback_text=feedback_text,
                source=source,
            )
    except Exception:
        logger.exception("Background %s regeneration failed for asset %s", source, asset_id)


@router.post("/clients/{client_id}/digests/generate")
async def generate_digest_endpoint(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    digest = await generate_client_digest(db, tenant.client_id)
    return {
        "digest_id": str(digest.id),
        "week_label": digest.week_label,
        "magic_token": digest.magic_token,
        "url": f"/api/v1/digest/{digest.magic_token}",
    }


@router.get("/clients/{client_id}/digests/latest")
async def get_latest_digest(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    digest = (
        await db.execute(
            select(Digest).where(Digest.client_id == tenant.client_id).order_by(Digest.created_at.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if digest is None:
        digest = await generate_client_digest(db, tenant.client_id)
    return {
        "digest_id": str(digest.id),
        "week_label": digest.week_label,
        "magic_token": digest.magic_token,
        "url": f"/api/v1/digest/{digest.magic_token}",
        "payload": digest.payload,
    }


async def _resolve_digest(db: AsyncSession, token: str) -> Digest:
    client_id, digest_id = magic_links.verify(token)
    token_hash = magic_links.hash_token(token)
    digest = (
        await db.execute(
            select(Digest).where(
                Digest.id == digest_id,
                Digest.client_id == client_id,
                Digest.magic_token_hash == token_hash,
            )
        )
    ).scalar_one_or_none()
    if digest is None:
        raise HTTPException(status_code=404, detail="Digest not found")
    return digest


@router.get("/digest/{token}")
async def view_digest(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    digest = await _resolve_digest(db, token)
    if digest.viewed_at is None:
        digest.viewed_at = datetime.now(timezone.utc)
        await db.commit()
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return JSONResponse({"digest_id": str(digest.id), "week_label": digest.week_label, "payload": digest.payload})
    return HTMLResponse(render_digest_html(digest))


@router.post("/digest/{token}/feedback")
async def submit_digest_feedback(
    token: str,
    payload: DigestFeedbackRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    digest = await _resolve_digest(db, token)
    repo = TenantRepository(db, digest.client_id)

    if payload.asset_id is not None:
        # Strict scope check: token can only touch assets belonging to its own client_id
        asset = await repo.assert_owned(Asset, payload.asset_id, detail="Asset not found")
        if payload.vote == "regenerate" or (payload.vote == "down" and payload.note):
            settings = get_settings()
            if asset.regen_count >= settings.max_regenerations_per_asset:
                raise HTTPException(
                    status_code=400,
                    detail=f"Max regenerations ({settings.max_regenerations_per_asset}) reached for this asset.",
                )
            background_tasks.add_task(
                _run_feedback_regeneration,
                client_id=digest.client_id,
                asset_id=asset.id,
                feedback_text=(payload.note or "").strip() or "Please regenerate with improved clarity and brand fit.",
                source="digest",
            )
            return JSONResponse(
                status_code=202,
                content={
                    "status": "regeneration_queued",
                    "asset_id": str(asset.id),
                    "message": "Feedback recorded — generating a revised draft for your review queue.",
                },
            )

    fb = Feedback(
        client_id=digest.client_id,
        level="asset" if payload.asset_id else "brand",
        target_type="asset" if payload.asset_id else "digest",
        target_id=payload.asset_id or digest.id,
        source="digest",
        raw_text=payload.note or f"Client digest vote: {payload.vote}",
        parsed={"vote": payload.vote},
        status="applied",
    )
    db.add(fb)
    await db.commit()
    return {"status": "recorded", "feedback_id": str(fb.id)}
