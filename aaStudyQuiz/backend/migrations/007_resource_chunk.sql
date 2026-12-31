-- T027 (schema): resource_chunk - embedded chunks of ingested resources.
-- Dimension (1024) MUST match app/config.py's embedding_dimensions and
-- nv-embedqa-e5-v5's actual output size. Changing the embedding model later
-- requires a new migration AND re-embedding every existing chunk.
CREATE TABLE resource_chunk (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_resource_id  UUID NOT NULL REFERENCES source_resource(id),
    chunk_index         INTEGER NOT NULL,
    locator             TEXT NOT NULL,  -- e.g. "page 4", "slide 12" - becomes Question.citation.locator
    chunk_text          TEXT NOT NULL,
    embedding           vector(1024) NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

    UNIQUE (source_resource_id, chunk_index)
);

-- HNSW index for cosine-similarity search (pgvector >=0.5.0, supported on Supabase)
CREATE INDEX idx_resource_chunk_embedding
    ON resource_chunk USING hnsw (embedding vector_cosine_ops);

CREATE INDEX idx_resource_chunk_source ON resource_chunk(source_resource_id);
