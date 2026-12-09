import asyncio
import time
from typing import TypeVar
import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel
from app.ai.provider import AIProvider, LLMResponse
from app.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)

# Short cooldown for models returning 429/500/503/timeout so fallback is instant on subsequent calls
_MODEL_COOLDOWN_UNTIL: dict[str, float] = {}


class GeminiProvider:
    """Gemini adapter with structured JSON schema enforcement and multi-model automatic fallback chain."""

    provider_name = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        fallback_models: list[str] | None = None,
    ):
        key = api_key or settings.gemini_api_key
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        self.client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
        )
        self.default_model = model or settings.gemini_model
        self.fallback_models = (
            list(fallback_models)
            if fallback_models is not None
            else list(settings.gemini_fallback_models)
        )

    def _build_candidate_chain(self, primary: str) -> list[str]:
        ordered = [primary]
        for fb in self.fallback_models:
            if fb and fb not in ordered:
                ordered.append(fb)
        now_mono = time.monotonic()
        # Move cooled-down models behind healthy fallback models
        return sorted(ordered, key=lambda m: 1 if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) > now_mono else 0)

    @staticmethod
    def _thinking_config(model: str) -> types.ThinkingConfig | None:
        if model.startswith("gemini-3.8-flash"):
            return types.ThinkingConfig(thinking_level="low")
        if model.startswith("gemini-3") and "flash" in model:
            return types.ThinkingConfig(thinking_level="minimal")
        if model.startswith("gemini-2.5-flash"):
            return types.ThinkingConfig(thinking_budget=0)
        return None

    async def generate_structured(
        self,
        *,
        prompt: str,
        schema: type[T],
        system_instruction: str | None = None,
        model: str | None = None,
        timeout_s: float = 45.0,
    ) -> LLMResponse:
        target_model = model or self.default_model
        candidates = self._build_candidate_chain(target_model)

        started = time.perf_counter()
        last_exc: Exception | None = None
        for idx, candidate in enumerate(candidates):
            has_next = idx + 1 < len(candidates)
            remaining = timeout_s - (time.perf_counter() - started)
            if remaining <= 0:
                raise TimeoutError("Gemini request exceeded its total time budget") from last_exc
            config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.4,
                thinking_config=self._thinking_config(candidate),
            )
            try:
                per_call_timeout = min(remaining, 10.0) if has_next else remaining
                response = await asyncio.wait_for(
                    self.client.aio.models.generate_content(
                        model=candidate,
                        contents=prompt,
                        config=config,
                    ),
                    timeout=per_call_timeout,
                )
                latency_ms = int((time.perf_counter() - started) * 1000)
                raw_text = response.text or ""
                if not raw_text.strip():
                    raise ValueError(f"Model {candidate} returned an empty structured response")
                parsed = schema.model_validate_json(raw_text)
                usage = getattr(response, "usage_metadata", None)
                input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
                output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0) + int(getattr(usage, "thoughts_token_count", 0) or 0)
                return LLMResponse(
                    parsed=parsed,
                    raw_text=raw_text,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    model=getattr(response, "model_version", None) or candidate,
                    provider=self.provider_name,
                    latency_ms=latency_ms,
                )
            except (genai_errors.APIError, httpx.TransportError, TimeoutError, ValueError) as exc:
                last_exc = exc
                status_code = getattr(exc, "code", None)
                if status_code in {400, 401, 403}:
                    raise
                if isinstance(exc, (TimeoutError, httpx.TransportError)) or status_code in {404, 408, 429, 500, 502, 503, 504}:
                    _MODEL_COOLDOWN_UNTIL[candidate] = time.monotonic() + 300.0
                if has_next:
                    logger.warning(
                        "gemini_model_fallback",
                        failed_model=candidate,
                        next_model=candidates[idx + 1],
                        attempt=idx + 1,
                        total_candidates=len(candidates),
                        error=str(exc)[:300],
                    )
                    continue
                raise
        raise last_exc or RuntimeError("All Gemini fallback models failed")


class GeminiWithFallback:
    provider_name = "gemini"

    def __init__(self, primary: AIProvider, fallback: AIProvider):
        self.primary = primary
        self.fallback = fallback

    async def generate_structured(
        self,
        *,
        prompt: str,
        schema: type[T],
        system_instruction: str | None = None,
        model: str | None = None,
        timeout_s: float = 45.0,
    ) -> LLMResponse:
        started = time.perf_counter()
        request = {"prompt": prompt, "schema": schema, "system_instruction": system_instruction}
        try:
            return await self.primary.generate_structured(
                **request, model=model, timeout_s=min(12.0, timeout_s / 2)
            )
        except (genai_errors.APIError, httpx.TransportError, TimeoutError) as exc:
            status = getattr(exc, "code", None)
            if status is not None and status not in {408, 429, 500, 502, 503, 504}:
                raise
            remaining = timeout_s - (time.perf_counter() - started)
            if remaining <= 0:
                raise
            logger.warning(
                "text_provider_fallback",
                primary=self.primary.provider_name,
                fallback=self.fallback.provider_name,
                reason=status or type(exc).__name__,
            )
            result = await self.fallback.generate_structured(**request, timeout_s=remaining)
            result.latency_ms = int((time.perf_counter() - started) * 1000)
            return result
