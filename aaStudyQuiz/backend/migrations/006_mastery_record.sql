-- T013: MasteryRecord - long-term, per-user per-sub-category mastery tracking (Constitution IX / FR-013-015a)
CREATE TABLE mastery_record (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                     UUID NOT NULL,
    sub_category_id             UUID NOT NULL REFERENCES taxonomy_category(id),
    attempts                    INTEGER NOT NULL DEFAULT 0,
    correct_count                INTEGER NOT NULL DEFAULT 0,
    consecutive_full_passes     INTEGER NOT NULL DEFAULT 0,  -- FR-014: reset to 0 on any miss
    last_attempt_at             TIMESTAMPTZ,
    mastery_status               TEXT NOT NULL DEFAULT 'unmastered'
                                    CHECK (mastery_status IN ('unmastered', 'mastered')),
    -- FR-015a: user's own retention preference for this sub-category once mastered
    retention_preference        TEXT NOT NULL DEFAULT 'reduced_rate'
                                    CHECK (retention_preference IN ('reduced_rate', 'excluded')),
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),

    UNIQUE (user_id, sub_category_id)
);

CREATE INDEX idx_mastery_user ON mastery_record(user_id);

-- mastery_status flips to 'mastered' only once consecutive_full_passes >= 2 (FR-014),
-- enforced in application logic (app/mastery/evaluator.py, T050) since "a full pass"
-- requires knowing the full question pool size, not just this row.
