import hmac
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.core.database import get_db
from app.core.security import client_sessions, require_operator
from app.models.brand import BrandKit
from app.models.client import Client

router = APIRouter(prefix="/auth", tags=["auth"])


class ClientLoginRequest(BaseModel):
    slug: str = Field(min_length=1, max_length=100)


class OperatorLoginRequest(BaseModel):
    api_key: str = Field(min_length=1)


class ClientPreviewRequest(BaseModel):
    client_id: uuid.UUID


@router.get("/demo-tenants")
async def list_demo_tenants(db: AsyncSession = Depends(get_db)):
    """Public demo tenant selector returning non-sensitive identity cards only."""
    if not settings.enable_demo_login:
        raise HTTPException(status_code=404, detail="Demo login is disabled")
    clients = (await db.scalars(
        select(Client).where(Client.status == "active", Client.is_demo.is_(True)).order_by(Client.created_at.asc())
    )).all()
    kits = {k.client_id: k for k in (await db.execute(select(BrandKit))).scalars().all()}
    return [
        {
            "slug": c.slug,
            "name": c.name,
            "industry": c.industry,
            "founder_name": kits[c.id].founder_name if c.id in kits else None,
            "logo_url": kits[c.id].logo_url if c.id in kits else f"/api/v1/admin/logos/{c.slug}.svg",
            "primary_color": kits[c.id].primary_color if c.id in kits else "#0f172a",
            "accent_color": kits[c.id].accent_color if c.id in kits else "#38bdf8",
        }
        for c in clients
    ]


@router.post("/client-login")
async def client_login(payload: ClientLoginRequest, db: AsyncSession = Depends(get_db)):
    """Issue a signed tenant-scoped Bearer token for the Client Executive Portal.

    Assessment note: in production this swaps slug selection for passwordless email magic links / OIDC SSO.
    """
    if not settings.enable_demo_login:
        raise HTTPException(status_code=404, detail="Demo login is disabled")
    client = (await db.execute(select(Client).where(
        Client.slug == payload.slug.strip(), Client.status == "active", Client.is_demo.is_(True)
    ))).scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    return _client_session(client)


@router.post("/client-preview")
async def client_preview(
    payload: ClientPreviewRequest,
    _operator: str = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    client = await db.scalar(select(Client).where(Client.id == payload.client_id, Client.status == "active"))
    if client is None:
        raise HTTPException(status_code=404, detail="Client not found")
    return _client_session(client)


def _client_session(client: Client) -> dict:
    return {
        "access_token": client_sessions.sign(client_id=client.id, slug=client.slug),
        "token_type": "bearer",
        "client_id": str(client.id),
        "slug": client.slug,
        "name": client.name,
    }


@router.post("/operator-login")
async def operator_login(payload: OperatorLoginRequest):
    if not hmac.compare_digest(payload.api_key, settings.operator_api_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid operator API key")
    return {"role": "operator", "ok": True}
