-- T009: TaxonomyCategory - versioned, exam-blueprint-aligned taxonomy (Constitution IV)
CREATE TABLE taxonomy_category (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                  TEXT NOT NULL,
    parent_id             UUID REFERENCES taxonomy_category(id),
    exam_blueprint_weight NUMERIC(5, 4),  -- nullable; optional per FR-009, not the default mode
    version               INTEGER NOT NULL DEFAULT 1,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (name, parent_id)
);
