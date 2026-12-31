-- T012: PipelineChange - every resolved dispute MUST produce a versioned,
-- traceable pipeline correction record (Constitution VIII), not a silent edit.
CREATE TABLE pipeline_change (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dispute_id         UUID NOT NULL REFERENCES dispute(id),
    changed_component  TEXT NOT NULL CHECK (changed_component IN ('prompt', 'retrieval_index', 'knowledge_base', 'question_direct_edit')),
    description        TEXT NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_pipeline_change_dispute ON pipeline_change(dispute_id);

-- Back-reference so a dispute record can point to its resulting change
ALTER TABLE dispute ADD COLUMN pipeline_change_id UUID REFERENCES pipeline_change(id);
