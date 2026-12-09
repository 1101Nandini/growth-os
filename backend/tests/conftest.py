import asyncio
import os
import sys
import uuid
import pytest
import pytest_asyncio

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

# Force deterministic offline providers for tests
os.environ["AI_PROVIDER"] = "mock"
os.environ["EMBEDDING_PROVIDER"] = "hash"

from app.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models.client import Client
from app.workflows.checkpointer import close_checkpointer, init_checkpointer

settings.ai_provider = "mock"
settings.embedding_provider = "hash"

OP_HEADERS = {"X-Operator-Key": settings.operator_api_key}


@pytest.fixture(scope="session")
def event_loop_policy():
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


@pytest_asyncio.fixture(scope="session", autouse=True)
async def lifecycle_session():
    await init_checkpointer()
    yield
    await close_checkpointer()


@pytest_asyncio.fixture
async def api_client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture
async def make_test_client(api_client: AsyncClient):
    created_ids: list[uuid.UUID] = []

    async def _factory(name: str = "Test Co", policy: str = "review_by_exception", budget: float = 100.0) -> dict:
        slug = f"test-{uuid.uuid4().hex[:10]}"
        resp = await api_client.post(
            "/api/v1/clients",
            headers=OP_HEADERS,
            json={
                "name": name,
                "slug": slug,
                "industry": "B2B SaaS",
                "autonomy_policy": policy,
                "monthly_budget_usd": budget,
            },
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        created_ids.append(uuid.UUID(data["id"]))
        return data

    yield _factory

    if created_ids:
        async with SessionLocal() as db:
            await db.execute(delete(Client).where(Client.id.in_(created_ids)))
            await db.commit()
