from typing import Any, Protocol, TypeVar
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMResponse(BaseModel):
    parsed: Any
    raw_text: str
    input_tokens: int
    output_tokens: int
    model: str
    provider: str
    latency_ms: int


class AIProvider(Protocol):
    provider_name: str

    async def generate_structured(
        self,
        *,
        prompt: str,
        schema: type[T],
        system_instruction: str | None = None,
        model: str | None = None,
        timeout_s: float = 45.0,
    ) -> LLMResponse: ...
