import uuid
from typing import Any, TypeVar
from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

ModelT = TypeVar("ModelT")


class TenantRepository:
    """Base repository enforcing strict client_id scoping on every query and insert."""

    def __init__(self, session: AsyncSession, client_id: uuid.UUID):
        self.session = session
        self.client_id = client_id

    def _scoped_select(self, model: type[ModelT]) -> Select[tuple[ModelT]]:
        return select(model).where(model.client_id == self.client_id)  # type: ignore[attr-defined]

    async def get_scoped(self, model: type[ModelT], obj_id: uuid.UUID) -> ModelT | None:
        stmt = self._scoped_select(model).where(model.id == obj_id)  # type: ignore[attr-defined]
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def assert_owned(self, model: type[ModelT], obj_id: uuid.UUID, detail: str = "Resource not found") -> ModelT:
        obj = await self.get_scoped(model, obj_id)
        if obj is None:
            # Always 404 (never 403) so resource existence is never leaked across tenants
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
        return obj

    async def list_scoped(
        self,
        model: type[ModelT],
        *filters: Any,
        order_by: Any = None,
        limit: int = 100,
    ) -> list[ModelT]:
        stmt = self._scoped_select(model)
        if filters:
            stmt = stmt.where(*filters)
        if order_by is not None:
            stmt = stmt.order_by(order_by)
        stmt = stmt.limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    def create_scoped(self, model: type[ModelT], **kwargs: Any) -> ModelT:
        kwargs["client_id"] = self.client_id
        obj = model(**kwargs)
        self.session.add(obj)
        return obj
