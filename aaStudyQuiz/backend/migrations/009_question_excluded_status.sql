-- Adds 'excluded' as a third question.status value - for a question a
-- validated dispute determined has no salvageable correction (e.g. it was
-- grounded in a non-substantive source, not a factual error that can be
-- fixed in place). app.quiz.repository.get_question_pool already only
-- serves 'warned'/'confirmed', so an 'excluded' question stops being
-- servable the moment this migration + the status update land - no
-- application code change needed there. This was anticipated but
-- unimplemented: see get_question_pool's docstring before this migration.
ALTER TABLE question DROP CONSTRAINT question_status_check;
ALTER TABLE question ADD CONSTRAINT question_status_check CHECK (status IN ('warned', 'confirmed', 'excluded'));
