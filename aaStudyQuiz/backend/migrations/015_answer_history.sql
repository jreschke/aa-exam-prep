-- A null started_at identifies a pre-history summary. Never infer individual answers.
ALTER TABLE quiz_attempt
    ALTER COLUMN completed_at DROP NOT NULL,
    ADD COLUMN started_at timestamptz,
    ADD COLUMN original_total integer,
    ADD COLUMN original_correct integer,
    ADD COLUMN adjusted_at timestamptz,
    ADD COLUMN original_pool jsonb;
CREATE INDEX attempt_history ON quiz_attempt(user_id, (coalesce(started_at,completed_at)) DESC,id);
ALTER TABLE dispute ADD COLUMN question_version integer;
UPDATE dispute d SET question_version=q.version FROM question q
    WHERE q.id=d.question_id AND d.status='open';

CREATE TABLE quiz_answer (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    attempt_id uuid NOT NULL REFERENCES quiz_attempt ON DELETE CASCADE,
    position integer NOT NULL CHECK (position>0),
    question_id uuid NOT NULL,
    version integer NOT NULL,
    sub_category_id uuid NOT NULL REFERENCES taxonomy_category,
    option_order text[] NOT NULL,
    selected text NOT NULL,
    original_correct boolean NOT NULL,
    answered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    citation jsonb NOT NULL,
    full_pass boolean NOT NULL,
    FOREIGN KEY(question_id,version) REFERENCES question_revision,
    UNIQUE(attempt_id,position),
    UNIQUE(attempt_id,question_id)
);
CREATE INDEX answer_revision ON quiz_answer(question_id,version);
CREATE INDEX answer_topic ON quiz_answer(sub_category_id,attempt_id);
ALTER TABLE quiz_answer ENABLE ROW LEVEL SECURITY;

CREATE TABLE invalid_revision (
    question_id uuid NOT NULL,
    version integer NOT NULL,
    reason text NOT NULL,
    invalidated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(question_id,version),
    FOREIGN KEY(question_id,version) REFERENCES question_revision
);
ALTER TABLE invalid_revision ENABLE ROW LEVEL SECURITY;

-- Capture the last reliable aggregate the first time a topic receives a detailed answer.
ALTER TABLE mastery_record ADD COLUMN history_baseline jsonb;
