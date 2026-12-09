from types import SimpleNamespace
from pydantic import BaseModel
from app.ai import gemini as gemini_mod
from app.ai.gemini import GeminiProvider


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
