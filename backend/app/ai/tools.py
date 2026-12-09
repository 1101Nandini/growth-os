import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any
from app.core.exceptions import ToolPermissionError
from app.core.logging import get_logger
from app.integrations.enrichment import enrichment_provider
from app.integrations.web import WebFetcher

logger = get_logger(__name__)

ToolFn = Callable[..., Awaitable[Any]]


class ToolRegistry:
    """Enforces per-agent tool allowlists and records structured audit logs per invocation."""

    ALLOWED_TOOLS: dict[str, set[str]] = {
        "brand_intelligence": {"fetch_website"},
        "lead_intelligence": {"search_companies", "search_people", "get_company_news", "enrich_person"},
    }

    def __init__(self) -> None:
        self._tools: dict[str, ToolFn] = {}

    def register(self, name: str, fn: ToolFn) -> None:
        self._tools[name] = fn

    async def execute(
        self,
        *,
        agent_name: str,
        tool_name: str,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None = None,
        **kwargs: Any,
    ) -> Any:
        allowed = self.ALLOWED_TOOLS.get(agent_name, set())
        if tool_name not in allowed:
            raise ToolPermissionError(f"Agent '{agent_name}' is not permitted to call tool '{tool_name}'")
        fn = self._tools.get(tool_name)
        if fn is None:
            raise KeyError(f"Tool '{tool_name}' is not registered")

        t0 = time.perf_counter()
        result = await fn(**kwargs)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        logger.info(
            "tool_executed",
            agent=agent_name,
            tool=tool_name,
            client_id=str(client_id),
            run_id=str(run_id) if run_id else None,
            latency_ms=latency_ms,
        )
        return result


tool_registry = ToolRegistry()
_web_fetcher = WebFetcher()


def register_default_tools() -> None:
    tool_registry.register("fetch_website", _web_fetcher.fetch_text)
    tool_registry.register("search_companies", enrichment_provider.search_companies)
    tool_registry.register("search_people", enrichment_provider.search_people)
    tool_registry.register("get_company_news", enrichment_provider.get_company_news)
    tool_registry.register("enrich_person", enrichment_provider.enrich_person)


register_default_tools()
