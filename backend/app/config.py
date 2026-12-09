from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Growth OS API"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://growth:growth@127.0.0.1:5432/growth_os"
    checkpoint_database_url_override: str | None = None
    redis_url: str = "redis://127.0.0.1:6379/0"

    ai_provider: str = "auto"  # auto | gemini | mock
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-20b"
    gemini_fallback_models: list[str] = Field(
        default_factory=lambda: [
            "gemini-3.5-flash-lite",
            "gemini-2.5-flash",
        ]
    )

    embedding_provider: str = "auto"  # auto | gemini | fastembed | hash
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 768

    operator_api_key: str = "change-me-in-production"
    magic_link_secret: str = "dev-magic-link-secret-change-in-prod"

    global_daily_budget_usd: float = 10.0
    llm_timeout_seconds: float = 25.0
    max_regenerations_per_asset: int = 3

    run_worker_in_api: bool = False
    enable_demo_login: bool = False
    integrations_mode: str = "MOCK"

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    sql_echo: bool = False

    @property
    def async_database_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            return "postgresql+asyncpg://" + url[len("postgres://") :]
        if url.startswith("postgresql://") and "+asyncpg" not in url:
            return "postgresql+asyncpg://" + url[len("postgresql://") :]
        return url

    @property
    def checkpoint_database_url(self) -> str:
        if self.checkpoint_database_url_override:
            return self.checkpoint_database_url_override
        url = self.database_url
        if url.startswith("postgresql+asyncpg://"):
            return "postgresql://" + url[len("postgresql+asyncpg://") :]
        if url.startswith("postgres://"):
            return "postgresql://" + url[len("postgres://") :]
        return url

    @property
    def effective_ai_provider(self) -> str:
        mode = self.ai_provider.lower().strip()
        if mode in {"gemini", "mock"}:
            if mode == "gemini" and not self.gemini_api_key:
                raise RuntimeError("GEMINI_API_KEY is required when AI_PROVIDER=gemini")
            return mode
        return "gemini" if (self.gemini_api_key and self.gemini_api_key.strip()) else "mock"

    @property
    def effective_embedding_provider(self) -> str:
        mode = self.embedding_provider.lower().strip()
        if mode in {"gemini", "fastembed", "hash"}:
            if mode == "gemini" and not self.gemini_api_key:
                return "hash"
            return mode
        return "gemini" if (self.gemini_api_key and self.gemini_api_key.strip()) else "hash"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
