"""
Resource chunking and embedding (T027). Chunking is a pure function and
fully unit-testable. Embedding is via app.generation.embeddings (nv-embedqa-
e5-v5 on NVIDIA's integrate API) - injectable here as `embed_fn` so tests
can substitute a fake, same pattern as the generation pipeline.
"""
import uuid
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.generation.embeddings import embed_passages
from app.models.orm import ResourceChunk


def chunk_text(text: str, max_chars: int = 1500, overlap_chars: int = 200) -> list[str]:
    """
    Splits text into overlapping chunks of at most `max_chars`. Overlap
    ensures a fact near a chunk boundary isn't split with zero shared
    context between the two chunks it straddles - important for citation
    accuracy (Constitution II), since a chunk is what a citation locator
    ultimately points at.
    """
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap_chars
    return chunks


class EmbedFn(Protocol):
    def __call__(self, texts: list[str]) -> list[list[float]]: ...


async def embed_and_store_chunks(
    db: AsyncSession,
    source_resource_id: uuid.UUID,
    text: str,
    embed_fn: EmbedFn = embed_passages,
    locator_prefix: str = "",
    max_chars: int = 1500,
    overlap_chars: int = 200,
    starting_chunk_index: int = 0,
) -> int:
    """
    Chunks `text`, embeds each chunk via `embed_fn`, and stores them in
    resource_chunk (migrations/007). Returns the number of chunks stored.

    `locator_prefix` lets callers with finer-grained source structure (e.g.
    ingest_document.py chunking per-PDF-page) pass something like "page 4"
    so the stored locator is specific rather than just a chunk index -
    citation quality (Constitution II) depends on this being meaningful.
    """
    chunks = chunk_text(text, max_chars=max_chars, overlap_chars=overlap_chars)
    if not chunks:
        return 0

    embeddings = embed_fn(chunks)
    assert len(embeddings) == len(chunks), "embed_fn must return one vector per input chunk"

    for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
        index = starting_chunk_index + i
        locator = f"{locator_prefix}, part {i + 1}" if locator_prefix and len(chunks) > 1 else (
            locator_prefix or f"chunk {index}"
        )
        db.add(
            ResourceChunk(
                source_resource_id=source_resource_id,
                chunk_index=index,
                locator=locator,
                chunk_text=chunk,
                embedding=embedding,
            )
        )

    await db.commit()
    return len(chunks)

