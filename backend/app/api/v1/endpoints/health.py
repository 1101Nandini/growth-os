import redis.asyncio as aioredis
from fastapi import APIRouter
from sqlalchemy import text
from app.config import settings
from app.core.database import SessionLocal
from app.workflows import checkpointer

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    db_ok = False
    redis_ok = False
    try:
        async with SessionLocal() as db:
            await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    try:
        r = aioredis.from_url(settings.redis_url)
        await r.ping()
        await r.aclose()
        redis_ok = True
    except Exception:
        redis_ok = False

    cp_ok = checkpointer._checkpointer is not None
    return {
        "status": "ok" if (db_ok and redis_ok) else "degraded",
        "service": settings.app_name,
        "postgres": db_ok,
        "redis": redis_ok,
        "checkpointer": cp_ok,
        "ai_provider": settings.effective_ai_provider,
        "text_fallback_provider": "groq" if settings.effective_ai_provider == "gemini" and (settings.groq_api_key or "").strip() else None,
        "embedding_provider": settings.effective_embedding_provider,
        "integrations_mode": settings.integrations_mode,
    }
