"""
Retrieval interface over pgvector chunks (T029). Resources aren't
explicitly tagged to taxonomy categories in the current schema (no such
column exists on source_resource or resource_chunk) - retrieval instead
relies on semantic similarity between the category name and stored chunks.
This is a reasonable MVP approach for a RAG pipeline, but it does mean
retrieval quality depends on the category name alone being a good enough
query. A likely future improvement: let the generation pipeline pass a
more specific topic/sub-question as the query instead of just the bare
category name - that's a parameter this function already exposes.
"""
import asyncio
import uuid
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.generation.embeddings import embed_query
from app.models.orm import ResourceChunk, SourceResource, TaxonomyCategory


@dataclass
class RetrievedChunk:
    text: str
    source_resource_id: uuid.UUID
    locator: str  # e.g. "slide 12" - becomes part of Question.citation


async def retrieve_relevant_chunks(
    db: AsyncSession, taxonomy_category_id: uuid.UUID, top_k: int = 5, query_override: str | None = None
) -> list[RetrievedChunk]:
    """
    Embeds a query (the taxonomy category's name by default, or
    `query_override` for a more specific topic) and returns the top_k
    resource_chunk rows by cosine similarity, from active, license-cleared
    resources only (Constitution VII).
    """
    if query_override:
        query_text = query_override
    else:
        category = await db.get(TaxonomyCategory, taxonomy_category_id)
        if category is None:
            raise ValueError(f"no taxonomy_category with id {taxonomy_category_id}")
        query_text = category.name

    # In a thread: this is a blocking network call, and this also runs inside live API requests.
    query_embedding = await asyncio.to_thread(embed_query, query_text)

    # pgvector's <=> operator is cosine distance (lower = more similar).
    # Using raw SQL for the ORDER BY since the pgvector SQLAlchemy type's
    # comparator support varies by version; this is stable across pgvector
    # SQLAlchemy versions.
    result = await db.execute(
        select(ResourceChunk)
        .join(SourceResource, ResourceChunk.source_resource_id == SourceResource.id)
        .where(SourceResource.is_active.is_(True), SourceResource.license_status == "cleared")
        .order_by(text("embedding <=> :query_embedding"))
        .limit(top_k),
        {"query_embedding": str(query_embedding)},
    )
    rows = result.scalars().all()

    return [
        RetrievedChunk(text=row.chunk_text, source_resource_id=row.source_resource_id, locator=row.locator)
        for row in rows
    ]

