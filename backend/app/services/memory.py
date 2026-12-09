import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.embeddings import get_embedding_provider
from app.models.brand import KnowledgeChunk


async def store_knowledge_chunks(
    *,
    db: AsyncSession,
    client_id: uuid.UUID,
    kind: str,
    source: str,
    texts: list[str],
    source_id: uuid.UUID | None = None,
    metadata: dict | None = None,
) -> list[KnowledgeChunk]:
    clean_texts = [t.strip() for t in texts if t and t.strip()]
    if not clean_texts:
        return []
    embedder = get_embedding_provider()
    vectors = await embedder.embed_texts(clean_texts)
    created: list[KnowledgeChunk] = []
    for text, vec in zip(clean_texts, vectors, strict=True):
        chunk = KnowledgeChunk(
            client_id=client_id,
            kind=kind,
            source=source,
            source_id=source_id,
            content=text,
            metadata_json=metadata or {},
            embedding=vec,
            embedding_model=embedder.model_name,
        )
        db.add(chunk)
        created.append(chunk)
    await db.flush()
    return created


def chunk_text(text: str, max_chars: int = 550) -> list[str]:
    paragraphs = [p.strip() for p in text.splitlines() if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 1 <= max_chars:
            current = f"{current}\n{para}".strip()
        else:
            if current:
                chunks.append(current)
            current = para[:max_chars]
    if current:
        chunks.append(current)
    return chunks
