-- Question quality evaluation - optional human ratings (submitted from the
-- post-answer quiz screen) and automated LLM-judge scoring, on the same
-- 4-flag rubric so the two sources are directly comparable. Intended
-- future use (not built yet): comparing average ratings by
-- question.generation_metadata->>'embedding_model' to see which embedding
-- model produced better questions, and eventually feeding flagged
-- questions into an LLM-driven improvement pass.
--
-- Single table with a `source` discriminator rather than two tables: the
-- rubric shape is identical for both sources, and the paired CHECK below
-- keeps provenance unambiguous (human rows carry user_id, model rows carry
-- model_name, never both). Append-only, no uniqueness constraint - the
-- same question can be rated or re-judged more than once, same as
-- `dispute` allowing multiple disputes per question.
CREATE TABLE question_evaluation (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    question_id           UUID NOT NULL REFERENCES question(id),
    source                TEXT NOT NULL CHECK (source IN ('human', 'model')),
    user_id               UUID,   -- set iff source='human'
    model_name            TEXT,   -- set iff source='model'
    prompt_template_id    TEXT,   -- set iff source='model' - required for LLM grading per the
                                   -- Constitution's Content Pipeline Constraints (log model +
                                   -- prompt template for anything an LLM generates OR grades)
    is_administrative     BOOLEAN NOT NULL DEFAULT false,
    has_incorrect_answer  BOOLEAN NOT NULL DEFAULT false,
    too_easy              BOOLEAN NOT NULL DEFAULT false,
    poorly_written        BOOLEAN NOT NULL DEFAULT false,
    quality_score         SMALLINT CHECK (quality_score BETWEEN 1 AND 5),
    reasoning             TEXT,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        (source = 'human' AND user_id IS NOT NULL AND model_name IS NULL AND prompt_template_id IS NULL)
        OR (source = 'model' AND model_name IS NOT NULL AND user_id IS NULL AND prompt_template_id IS NOT NULL)
    )
);

CREATE INDEX idx_question_evaluation_question ON question_evaluation(question_id);
CREATE INDEX idx_question_evaluation_source ON question_evaluation(source);
