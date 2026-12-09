import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.client import Client
from app.schemas.client import ClientCreate


class ClientRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, payload: ClientCreate) -> Client:
        client = Client(**payload.model_dump())
        self.session.add(client)
        await self.session.commit()
        await self.session.refresh(client)
        return client

    async def list(self) -> list[Client]:
        result = await self.session.execute(select(Client).order_by(Client.created_at.desc()))
        return list(result.scalars().all())

    async def get(self, client_id: uuid.UUID):
        result = await self.session.execute(select(Client).where(Client.id == client_id))
        return result.scalar_one_or_none()
