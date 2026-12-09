import uuid
from decimal import Decimal
from typing import Literal
from fastapi import Depends, Header, HTTPException, Path, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import client_sessions, require_operator
from app.models.client import Client


class TenantContext(BaseModel):
    client_id: uuid.UUID
    client_slug: str
    autonomy_policy: str
    monthly_budget_usd: Decimal
    source: Literal["header", "path", "magic_link", "worker", "client_session"]


async def _load_active_client(db: AsyncSession, client_id: uuid.UUID) -> Client:
    result = await db.execute(select(Client).where(Client.id == client_id, Client.status == "active"))
    client = result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    return client


async def require_client(
    _operator: str = Depends(require_operator),
    x_client_id: str | None = Header(default=None, alias="X-Client-ID"),
    db: AsyncSession = Depends(get_db),
) -> Client:
    if not x_client_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="X-Client-ID header required")
    try:
        client_id = uuid.UUID(x_client_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid X-Client-ID") from exc
    return await _load_active_client(db, client_id)


async def require_tenant(client: Client = Depends(require_client)) -> TenantContext:
    return TenantContext(
        client_id=client.id,
        client_slug=client.slug,
        autonomy_policy=client.autonomy_policy,
        monthly_budget_usd=Decimal(str(client.monthly_budget_usd)),
        source="header",
    )


async def require_path_tenant(
    client_id: uuid.UUID = Path(...),
    _operator: str = Depends(require_operator),
    x_client_id: str | None = Header(default=None, alias="X-Client-ID"),
    db: AsyncSession = Depends(get_db),
) -> TenantContext:
    """Resolve tenant from path parameter and prevent cross-tenant header confusion."""
    if x_client_id is not None:
        try:
            header_uuid = uuid.UUID(x_client_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid X-Client-ID") from exc
        if header_uuid != client_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    client = await _load_active_client(db, client_id)
    return TenantContext(
        client_id=client.id,
        client_slug=client.slug,
        autonomy_policy=client.autonomy_policy,
        monthly_budget_usd=Decimal(str(client.monthly_budget_usd)),
        source="path",
    )


async def require_client_session(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: AsyncSession = Depends(get_db),
) -> TenantContext:
    """Authenticate a tenant user solely from a signed Bearer session token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer client session token",
        )
    token = authorization.split(" ", 1)[1].strip()
    client_id, _slug = client_sessions.verify(token)
    result = await db.execute(select(Client).where(Client.id == client_id, Client.status == "active"))
    client = result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Client session no longer valid")
    return TenantContext(
        client_id=client.id,
        client_slug=client.slug,
        autonomy_policy=client.autonomy_policy,
        monthly_budget_usd=Decimal(str(client.monthly_budget_usd)),
        source="client_session",
    )


async def resolve_worker_tenant(db: AsyncSession, client_id: uuid.UUID) -> TenantContext:
    """Resolve tenant context inside background worker jobs."""
    client = await _load_active_client(db, client_id)
    return TenantContext(
        client_id=client.id,
        client_slug=client.slug,
        autonomy_policy=client.autonomy_policy,
        monthly_budget_usd=Decimal(str(client.monthly_budget_usd)),
        source="worker",
    )
