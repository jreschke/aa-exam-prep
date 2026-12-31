"""
Unit test for text chunking (part of T027). The embedding call itself is
abstracted behind a pluggable function and not exercised here - which
provider to use for embeddings is still an open Phase 0 research question
(plan.md flags PrimeKG storage as open; embeddings need the same treatment).
"""
from app.ingestion.chunk_and_embed import chunk_text


def test_short_text_yields_single_chunk():
    text = "This is a short slide with one sentence."
    chunks = chunk_text(text, max_chars=500, overlap_chars=50)
    assert chunks == [text]


def test_long_text_split_into_overlapping_chunks():
    text = "Sentence one. " * 100  # ~1400 chars
    chunks = chunk_text(text, max_chars=300, overlap_chars=50)

    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk) <= 300

    # Consecutive chunks should overlap so no fact gets split across a
    # boundary with zero shared context
    assert chunks[0][-20:] in chunks[1] or chunks[1].startswith(chunks[0][-50:].lstrip())


def test_empty_text_yields_no_chunks():
    assert chunk_text("", max_chars=500, overlap_chars=50) == []


def test_whitespace_only_text_yields_no_chunks():
    # A scanned/image-only PDF page can extract to stray whitespace rather
    # than "" - that's not real content and shouldn't become a chunk sent
    # to the embedding API (which rejects empty-after-trim input).
    assert chunk_text("  \n\n  \t  ", max_chars=500, overlap_chars=50) == []
