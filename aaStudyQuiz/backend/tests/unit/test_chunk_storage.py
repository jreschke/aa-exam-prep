"""
Unit test for embed_and_store_chunks (T027's storage half). Uses a fake
AsyncSession (just records .add() calls) rather than a live Postgres
connection - full DB round-trip (including the vector(1024) column type)
is covered separately by a live-DB integration test once one exists.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.ingestion.chunk_and_embed import embed_and_store_chunks
from app.models.orm import ResourceChunk


def _fake_embed(texts: list[str]) -> list[list[float]]:
    return [[0.1] * 1024 for _ in texts]


@pytest.mark.asyncio
async def test_stores_one_chunk_row_per_chunk():
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()

    count = await embed_and_store_chunks(
        db=db,
        source_resource_id="resource-1",
        text="A" * 3000,  # long enough to split into multiple chunks
        embed_fn=_fake_embed,
        max_chars=1000,
        overlap_chars=100,
    )

    assert count == db.add.call_count
    assert count > 1  # confirms it actually split, not just stored as one chunk
    db.commit.assert_awaited_once()

    stored: list[ResourceChunk] = [call.args[0] for call in db.add.call_args_list]
    assert all(isinstance(c, ResourceChunk) for c in stored)
    assert all(len(c.embedding) == 1024 for c in stored)
    assert [c.chunk_index for c in stored] == list(range(count))


@pytest.mark.asyncio
async def test_locator_prefix_used_for_single_chunk():
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()

    await embed_and_store_chunks(
        db=db,
        source_resource_id="resource-1",
        text="short text",
        embed_fn=_fake_embed,
        locator_prefix="page 4",
    )

    stored = db.add.call_args_list[0].args[0]
    assert stored.locator == "page 4"  # single chunk -> no ", part N" suffix


@pytest.mark.asyncio
async def test_empty_text_stores_nothing():
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()

    count = await embed_and_store_chunks(
        db=db, source_resource_id="resource-1", text="", embed_fn=_fake_embed
    )

    assert count == 0
    db.add.assert_not_called()
