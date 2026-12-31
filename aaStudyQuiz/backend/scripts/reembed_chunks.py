"""
One-off: re-embeds every existing resource_chunk row's `embedding` column
using whatever NVIDIA_EMBEDDING_MODEL/NVIDIA_BASE_URL are currently
configured, in place - chunk_text is untouched, so this is reversible by
re-running with the old embedding model. Needed because the vector column
holding embeddings from a different model is a silent-corruption risk, not
a hard error: mismatched embedding spaces still cosine-compare without
raising, they just return meaningless similarity scores.

USAGE:
    python -m scripts.reembed_chunks
"""
import asyncio

from sqlalchemy import select

from app.db import get_db
from app.generation.embeddings import embed_passages
from app.models.orm import ResourceChunk

_BATCH_SIZE = 50


async def main() -> None:
    db_gen = get_db()
    db = await anext(db_gen)

    result = await db.execute(select(ResourceChunk))
    chunks = result.scalars().all()
    print(f"Re-embedding {len(chunks)} chunks...")

    for i in range(0, len(chunks), _BATCH_SIZE):
        batch = chunks[i : i + _BATCH_SIZE]
        embeddings = embed_passages([c.chunk_text for c in batch])
        for chunk, embedding in zip(batch, embeddings):
            chunk.embedding = embedding
        await db.commit()
        print(f"  {min(i + _BATCH_SIZE, len(chunks))}/{len(chunks)}")

    print("done")


if __name__ == "__main__":
    asyncio.run(main())
