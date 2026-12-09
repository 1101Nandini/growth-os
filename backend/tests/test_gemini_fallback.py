from types import SimpleNamespace
import httpx
from pydantic import BaseModel
import pytest
from app.ai import gemini as gemini_mod
from app.ai.gemini import GeminiProvider, GeminiWithFallback
from app.ai.groq import GroqProvider


class _MiniOut(BaseModel):
    answer: str


async def test_gemini_multi_model_fallback_chain_and_cooldown():
    gemini_mod._MODEL_COOLDOWN_UNTIL.clear()
    provider = GeminiProvider(
        api_key="test-key",
        model="model-primary",
        fallback_models=["model-backup-1", "model-backup-2"],
    )

    calls: list[str] = []

    async def fake_generate_content(*, model, contents, config):
        calls.append(model)
        if model == "model-primary":
            raise TimeoutError("simulated timeout")
        if model == "model-backup-1":
            raise ValueError("simulated empty response")
        return SimpleNamespace(
            text='{"answer": "ok-from-backup-2"}',
            usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=8),
        )

    provider.client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content))
    )

    resp1 = await provider.generate_structured(prompt="hello", schema=_MiniOut)
    assert resp1.model == "model-backup-2"
    assert resp1.parsed.answer == "ok-from-backup-2"
    assert calls == ["model-primary", "model-backup-1", "model-backup-2"]

    # Second call should immediately prefer healthy model-backup-2 ahead of cooled-down model-primary
    calls.clear()
    resp2 = await provider.generate_structured(prompt="hello again", schema=_MiniOut)
    assert resp2.model == "model-backup-2"
    assert "model-primary" not in calls
    gemini_mod._MODEL_COOLDOWN_UNTIL.clear()


@pytest.mark.parametrize("status", [503, 403])
async def test_cross_provider_fallback_only_for_temporary_errors(status):
    async def fail(**kwargs):
        assert kwargs["timeout_s"] == 12
        raise gemini_mod.genai_errors.APIError(
            status, {"error": {"code": status, "message": "Simulated Gemini failure"}}
        )

    calls = []

    def completion(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": '{"answer": "groq"}'}}],
            "usage": {"prompt_tokens": 8, "completion_tokens": 4},
        })

    primary = SimpleNamespace(provider_name="gemini", generate_structured=fail)
    groq = GroqProvider("test-key", "openai/gpt-oss-20b")
    await groq.client.aclose()
    async with httpx.AsyncClient(
        base_url="https://api.groq.com/openai/v1/", transport=httpx.MockTransport(completion)
    ) as client:
        groq.client = client
        provider = GeminiWithFallback(primary, groq)
        if status == 403:
            with pytest.raises(gemini_mod.genai_errors.APIError):
                await provider.generate_structured(prompt="Hello", schema=_MiniOut, timeout_s=25)
            assert not calls
        else:
            response = await provider.generate_structured(prompt="Hello", schema=_MiniOut, timeout_s=25)
            assert response.provider == "groq"
            assert response.model == "openai/gpt-oss-20b"
            assert response.parsed.answer == "groq"
            assert response.output_tokens == 4
            assert len(calls) == 1
