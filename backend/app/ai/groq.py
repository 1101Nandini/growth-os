import asyncio
import time
from typing import TypeVar

import httpx
from pydantic import BaseModel

from app.ai.provider import LLMResponse

T = TypeVar("T", bound=BaseModel)


class GroqProvider:
    provider_name = "groq"

    def __init__(self, api_key: str, default_model: str):
        self.default_model = default_model
        self.client = httpx.AsyncClient(
            base_url="https://api.groq.com/openai/v1/",
            headers={"Authorization": f"Bearer {api_key}"},
        )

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
        started = time.perf_counter()
        payload = {
            "model": target_model,
            "messages": [
                {"role": "system", "content": system_instruction or "Return the requested structured JSON."},
                {"role": "user", "content": prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
            },
        }
        if target_model.startswith("openai/gpt-oss-"):
            payload["reasoning_effort"] = "low"
        async with asyncio.timeout(timeout_s):
            response = await self.client.post("chat/completions", json=payload, timeout=timeout_s)
            response.raise_for_status()
        result = response.json()
        usage = result.get("usage") or {}
        choices = result.get("choices") or []
        raw_text = (choices[0]["message"].get("content") if choices else None) or ""
        return LLMResponse(
            parsed=schema.model_validate_json(raw_text),
            raw_text=raw_text,
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            model=result.get("model") or target_model,
            provider=self.provider_name,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
