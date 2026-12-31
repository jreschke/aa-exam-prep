"""
Ties together pdf_extract.py (T027-extension) and chunk_and_embed.py (T027)
into a single "ingest this PDF" operation. This is what a slide deck or
study guide upload ultimately calls.
"""
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.generation.embeddings import embed_passages
from app.ingestion.chunk_and_embed import EmbedFn
from app.ingestion.pdf_extract import extract_pages, pages_to_located_chunks
from app.models.orm import ResourceChunk


async def ingest_pdf(
    db: AsyncSession,
    source_resource_id: uuid.UUID,
    pdf_path: str,
    embed_fn: EmbedFn = embed_passages,
    max_chars: int = 1500,
    overlap_chars: int = 200,
) -> int:
    """
    Extracts text per-page, chunks with page-aware locators, embeds, and
    stores every chunk as a resource_chunk row. Returns the total number
    of chunks stored. Assumes the caller has already run this resource
    through the license gate (app.ingestion.license_gate) and confirmed
    license_status == 'cleared' - this function doesn't re-check that,
    since it operates purely on a resource_id it's given.
    """
    pages = extract_pages(pdf_path)
    located_chunks = pages_to_located_chunks(pages, max_chars=max_chars, overlap_chars=overlap_chars)

    if not located_chunks:
        return 0

    texts = [text for _, text in located_chunks]
    embeddings = embed_fn(texts)
    assert len(embeddings) == len(located_chunks), "embed_fn must return one vector per chunk"

    for i, ((locator, chunk_text_value), embedding) in enumerate(zip(located_chunks, embeddings)):
        db.add(
            ResourceChunk(
                source_resource_id=source_resource_id,
                chunk_index=i,
                locator=locator,
                chunk_text=chunk_text_value,
                embedding=embedding,
            )
        )

    await db.commit()
    return len(located_chunks)
