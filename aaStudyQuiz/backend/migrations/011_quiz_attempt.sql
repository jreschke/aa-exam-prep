-- Per-session quiz history. Session state itself lives only in Redis and is
-- discarded on completion (FR-019) - this table is the first durable record
-- of "a user finished a quiz," written once when a session completes, so the
-- Home screen can show real recent-activity data instead of nothing.
--
-- Denormalized on purpose: category_label is computed once at write time
-- (from the taxonomy names known at that moment) so reads never need a
-- join, and category_ids is a native array (not a join table) since this
-- table is write-once/read-by-owner-only - never queried *by* category.
CREATE TABLE quiz_attempt (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID NOT NULL,
    mode              TEXT NOT NULL CHECK (mode IN ('category', 'comprehensive')),
    category_ids      UUID[] NOT NULL DEFAULT '{}',  -- distinct sub-categories covered; '{}' for comprehensive
    category_label    TEXT NOT NULL,                 -- precomputed display label, e.g. "Airway Management", "Airway Mgmt + 2 more", "Comprehensive quiz"
    total_questions   INTEGER NOT NULL,
    correct_count     INTEGER NOT NULL,
    completed_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_quiz_attempt_user_completed ON quiz_attempt(user_id, completed_at DESC);
