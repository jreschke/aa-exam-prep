"""
Embeddings client (Phase 0 decision, closing the gap flagged in
retrieval.py/chunk_and_embed.py). Uses nv-embedqa-e5-v5 via the same
NVIDIA integrate API as llm_client.py, so ingestion and generation share
one vendor/API key instead of introducing a second embeddings provider.

IMPORTANT: this is a query/passage-asymmetric embedding model - it was
fine-tuned expecting queries and passages to be embedded differently
(input_type="query" vs "passage"). Always use embed_query for the thing
you're searching WITH and embed_passages for the things you're searching
OVER; mixing them up silently degrades retrieval quality without erroring.
"""
from openai import OpenAI

from app.config import settings


def _client() -> OpenAI:
    return OpenAI(api_key=settings.nvidia_api_key, base_url=settings.nvidia_base_url)


def embed_passages(texts: list[str]) -> list[list[float]]:
    """Embed a batch of document chunks for storage (T027)."""
    if not texts:
        return []
    client = _client()
    response = client.embeddings.create(
        model=settings.nvidia_embedding_model,
        input=texts,
        extra_body={"input_type": "passage", "truncate": "END"},
    )
    return [item.embedding for item in response.data]


def embed_query(text: str) -> list[float]:
    """Embed a single search query for retrieval (T029)."""
    client = _client()
    response = client.embeddings.create(
        model=settings.nvidia_embedding_model,
        input=[text],
        extra_body={"input_type": "query", "truncate": "END"},
    )
    return response.data[0].embedding
