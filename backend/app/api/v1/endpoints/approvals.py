import uuid
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import require_operator
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.asset import Asset, AssetVersion
from app.models.client import Client
from app.schemas.content import (
    ApproveRequest,
    AssetRead,
    AssetVersionRead,
    EditApproveRequest,
    QueueItemRead,
    RegenerateRequest,
    RejectRequest,
)
from app.services.approvals import (
    approve_asset,
    edit_and_approve_asset,
    regenerate_asset,
    reject_asset,
)

router = APIRouter(tags=["approvals"])


async def _get_asset_with_tenant_guard(db: AsyncSession, asset_id: uuid.UUID, x_client_id: str | None) -> Asset:
    asset = await db.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    if x_client_id is not None:
        try:
            header_cid = uuid.UUID(x_client_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid X-Client-ID") from exc
        if header_cid != asset.client_id:
            raise HTTPException(status_code=404, detail="Asset not found")
    return asset


async def _to_asset_read(db: AsyncSession, asset: Asset) -> AssetRead:
    ver = await db.get(AssetVersion, asset.current_version_id) if asset.current_version_id else None
    return AssetRead(
        id=asset.id,
        client_id=asset.client_id,
        campaign_id=asset.campaign_id,
        workflow_run_id=asset.workflow_run_id,
        lead_id=asset.lead_id,
        service=asset.service,
        asset_type=asset.asset_type,
        channel=asset.channel,
        title=asset.title,
        status=asset.status,
        current_version_id=asset.current_version_id,
        scheduled_at=asset.scheduled_at,
        published_at=asset.published_at,
        external_id=asset.external_id,
        regen_count=asset.regen_count,
        created_at=asset.created_at,
        latest_version=AssetVersionRead.model_validate(ver) if ver else None,
    )


@router.get("/queue", response_model=list[QueueItemRead])
async def list_queue(
    client_id: uuid.UUID | None = Query(default=None),
    x_client_id: uuid.UUID | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Asset).where(Asset.status.in_(["in_review", "draft"])).order_by(Asset.created_at.desc()).limit(50)
    effective_cid = x_client_id or client_id
    if effective_cid is not None:
        stmt = stmt.where(Asset.client_id == effective_cid)
    assets = list((await db.execute(stmt)).scalars().all())
    clients = {c.id: c for c in (await db.execute(select(Client))).scalars().all()}

    items: list[QueueItemRead] = []
    for a in assets:
        c = clients.get(a.client_id)
        if c is None:
            continue
        asset_read = await _to_asset_read(db, a)
        prev_ver = None
        if asset_read.latest_version and asset_read.latest_version.parent_version_id:
            pv = await db.get(AssetVersion, asset_read.latest_version.parent_version_id)
            if pv:
                prev_ver = AssetVersionRead.model_validate(pv)
        items.append(
            QueueItemRead(
                asset=asset_read,
                client_name=c.name,
                client_slug=c.slug,
                autonomy_policy=c.autonomy_policy,
                previous_version=prev_ver,
            )
        )
    return items


@router.get("/clients/{client_id}/assets", response_model=list[AssetRead])
async def list_client_assets(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    assets = list(
        (
            await db.execute(
                select(Asset).where(Asset.client_id == tenant.client_id).order_by(Asset.created_at.desc()).limit(50)
            )
        ).scalars().all()
    )
    return [await _to_asset_read(db, a) for a in assets]


@router.get("/assets/{asset_id}/versions", response_model=list[AssetVersionRead])
async def get_asset_versions(
    asset_id: uuid.UUID,
    x_client_id: str | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    asset = await _get_asset_with_tenant_guard(db, asset_id, x_client_id)
    vers = list(
        (
            await db.execute(
                select(AssetVersion)
                .where(AssetVersion.asset_id == asset.id, AssetVersion.client_id == asset.client_id)
                .order_by(AssetVersion.version.desc())
            )
        ).scalars().all()
    )
    return [AssetVersionRead.model_validate(v) for v in vers]


@router.post("/assets/{asset_id}/approve", response_model=AssetRead)
async def approve_endpoint(
    asset_id: uuid.UUID,
    payload: ApproveRequest,
    x_client_id: str | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    asset = await _get_asset_with_tenant_guard(db, asset_id, x_client_id)
    updated = await approve_asset(
        db=db,
        client_id=asset.client_id,
        asset_id=asset.id,
        selected_hook_index=payload.selected_hook_index,
        notes=payload.notes,
        override_reason=payload.override_reason,
    )
    return await _to_asset_read(db, updated)


@router.post("/assets/{asset_id}/edit-approve", response_model=AssetRead)
async def edit_approve_endpoint(
    asset_id: uuid.UUID,
    payload: EditApproveRequest,
    x_client_id: str | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    asset = await _get_asset_with_tenant_guard(db, asset_id, x_client_id)
    updated = await edit_and_approve_asset(
        db=db,
        client_id=asset.client_id,
        asset_id=asset.id,
        edited_body=payload.body,
        selected_hook=payload.selected_hook,
        call_to_action=payload.call_to_action,
        notes=payload.notes,
        override_reason=payload.override_reason,
    )
    return await _to_asset_read(db, updated)


@router.post("/assets/{asset_id}/reject", response_model=AssetRead)
async def reject_endpoint(
    asset_id: uuid.UUID,
    payload: RejectRequest,
    x_client_id: str | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    asset = await _get_asset_with_tenant_guard(db, asset_id, x_client_id)
    updated = await reject_asset(db=db, client_id=asset.client_id, asset_id=asset.id, notes=payload.notes)
    return await _to_asset_read(db, updated)


@router.post("/assets/{asset_id}/regenerate")
async def regenerate_endpoint(
    asset_id: uuid.UUID,
    payload: RegenerateRequest,
    x_client_id: str | None = Header(default=None, alias="X-Client-ID"),
    _op: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    asset = await _get_asset_with_tenant_guard(db, asset_id, x_client_id)
    return await regenerate_asset(
        db=db,
        client_id=asset.client_id,
        asset_id=asset.id,
        feedback_text=payload.feedback,
        source=payload.source,
    )
