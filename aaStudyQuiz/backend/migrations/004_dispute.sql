-- T011: Dispute - structured, evidence-based correction requests (Constitution III / FR-004)
CREATE TABLE dispute (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    question_id         UUID NOT NULL REFERENCES question(id),
    user_id             UUID NOT NULL,  -- resolved via Supabase Auth JWT, see app/auth.py
    claimed_error       TEXT NOT NULL CHECK (length(trim(claimed_error)) > 0),
    user_source         TEXT NOT NULL CHECK (length(trim(user_source)) > 0),
    status              TEXT NOT NULL DEFAULT 'open'
                            CHECK (status IN ('open', 'resolved_valid', 'resolved_rejected')),
    resolution_notes    TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at         TIMESTAMPTZ
);

CREATE INDEX idx_dispute_question ON dispute(question_id);
CREATE INDEX idx_dispute_status ON dispute(status);
