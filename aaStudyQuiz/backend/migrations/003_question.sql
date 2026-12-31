-- T010: Question - every item MUST carry a resolvable citation (Constitution II);
-- enforced here at the schema level, not just application logic.
CREATE TABLE question (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    stem                   TEXT NOT NULL,
    options                JSONB NOT NULL,   -- [{id, text, is_correct}, ...]
    explanation            TEXT NOT NULL,
    citation               JSONB NOT NULL,   -- {source_resource_id, locator, primekg_node_ids: []}
    taxonomy_category_id   UUID NOT NULL REFERENCES taxonomy_category(id),
    status                 TEXT NOT NULL DEFAULT 'warned' CHECK (status IN ('warned', 'confirmed')),
    generation_metadata    JSONB NOT NULL,   -- {model, model_version, prompt_template_id}
    is_all_none_of_above   BOOLEAN NOT NULL DEFAULT false,  -- for FR-011 cap tracking
    version                INTEGER NOT NULL DEFAULT 1,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT citation_not_empty CHECK (citation <> '{}'::jsonb)
);

CREATE INDEX idx_question_taxonomy ON question(taxonomy_category_id);
CREATE INDEX idx_question_status ON question(status);
