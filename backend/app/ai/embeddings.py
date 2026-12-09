import hashlib
import math
import re
from typing import Protocol
from app.config import settings


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


class EmbeddingProvider(Protocol):
    model_name: str
    dimensions: int

    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbeddingProvider:
    """Zero-dependency deterministic 768-dim embedding provider for offline tests and fallback."""

    def __init__(self, dimensions: int = 768):
        self.dimensions = dimensions
        self.model_name = f"hash-{dimensions}"

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dimensions
            tokens = re.findall(r"[a-z0-9]+", text.lower())
            features = list(tokens)
            for tok in tokens:
                if len(tok) >= 3:
                    features.extend(tok[i : i + 3] for i in range(len(tok) - 2))
            if not features:
                features = ["empty"]
            for feat in features:
                digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(digest[:4], "big") % self.dimensions
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                vec[idx] += sign
            vectors.append(_l2_normalize(vec))
        return vectors


class GeminiEmbeddingProvider:
    """Gemini embedding provider using gemini-embedding-001 at 768 dimensions."""

    def __init__(self, api_key: str | None = None, model: str | None = None, dimensions: int = 768):
        from google import genai
        from google.genai import types

        key = api_key or settings.gemini_api_key
        if not key:
            raise RuntimeError("GEMINI_API_KEY required for GeminiEmbeddingProvider")
        self.client = genai.Client(api_key=key)
        self.model_name = model or settings.embedding_model
        self.dimensions = dimensions
        self._types = types

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        resp = await self.client.aio.models.embed_content(
            model=self.model_name,
            contents=texts,
            config=self._types.EmbedContentConfig(output_dimensionality=self.dimensions),
        )
        embeddings = getattr(resp, "embeddings", None) or []
        return [_l2_normalize(list(e.values)) for e in embeddings]


class FastEmbedProvider:
    """Optional local ONNX embedding provider (install with `pip install .[local-embeddings]`)."""

    def __init__(self, model_name: str = "BAAI/bge-base-en-v1.5"):
        try:
            from fastembed import TextEmbedding  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "fastembed is not installed. Install optional extra `local-embeddings` or use `gemini`/`hash`."
            ) from exc
        self._model = TextEmbedding(model_name=model_name)
        self.model_name = model_name
        self.dimensions = 768

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return [_l2_normalize(list(map(float, v))) for v in self._model.embed(texts)]


def get_embedding_provider(mode: str | None = None) -> EmbeddingProvider:
    target = (mode or settings.effective_embedding_provider).lower()
    if target == "gemini":
        return GeminiEmbeddingProvider(dimensions=settings.embedding_dimensions)
    if target == "fastembed":
        return FastEmbedProvider()
    return HashEmbeddingProvider(dimensions=settings.embedding_dimensions)
