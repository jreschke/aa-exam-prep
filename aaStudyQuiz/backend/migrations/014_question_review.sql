-- Run atomically. Only rows already present at migration time can be legacy.
ALTER TABLE question ADD COLUMN review_state text NOT NULL DEFAULT 'legacy'
  CHECK (review_state IN ('legacy','pending','passed','held'));
ALTER TABLE question ALTER COLUMN review_state SET DEFAULT 'pending';

CREATE TABLE question_revision (
  question_id uuid REFERENCES question(id),
  version integer,
  snapshot jsonb NOT NULL,
  captured_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (question_id, version)
);
ALTER TABLE question_revision ENABLE ROW LEVEL SECURITY;
INSERT INTO question_revision(question_id,version,snapshot)
  SELECT id,version,to_jsonb(q) FROM question q;

ALTER TABLE question_evaluation
  ADD COLUMN question_version integer,
  ADD COLUMN decision text CHECK (decision IN ('passed','held')),
  ADD COLUMN passage_hash text,
  ADD COLUMN source_support text,
  ADD COLUMN repair_attempts integer NOT NULL DEFAULT 0,
  ADD FOREIGN KEY (question_id,question_version) REFERENCES question_revision(question_id,version),
  ADD CHECK (decision IS NULL OR (question_version IS NOT NULL AND source='model'
    AND reasoning IS NOT NULL AND (decision='held' OR
      (source_support IS NOT DISTINCT FROM 'supported' AND passage_hash IS NOT NULL
       AND NOT (is_administrative OR has_incorrect_answer OR poorly_written OR too_easy)))));
CREATE UNIQUE INDEX one_decision_per_revision ON question_evaluation(question_id,question_version)
  WHERE decision IS NOT NULL;

CREATE FUNCTION guard_question_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.review_state := 'pending';
  ELSIF NEW.version <> OLD.version OR
    (NEW.stem,NEW.options,NEW.explanation,NEW.citation,NEW.taxonomy_category_id,NEW.is_all_none_of_above)
    IS DISTINCT FROM
    (OLD.stem,OLD.options,OLD.explanation,OLD.citation,OLD.taxonomy_category_id,OLD.is_all_none_of_above)
  THEN
    NEW.version := OLD.version + 1;
    NEW.review_state := 'pending';
    IF NEW.status <> 'excluded' THEN NEW.status := 'warned'; END IF;
  ELSIF NEW.review_state <> OLD.review_state AND NOT EXISTS (
    SELECT 1 FROM question_evaluation WHERE question_id=NEW.id AND question_version=NEW.version
      AND decision=NEW.review_state
  ) THEN
    RAISE EXCEPTION 'Missing review for current question version';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_version BEFORE INSERT OR UPDATE ON question
  FOR EACH ROW EXECUTE FUNCTION guard_question_version();

CREATE FUNCTION capture_question_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP='INSERT' OR OLD.version <> NEW.version THEN
    INSERT INTO question_revision(question_id,version,snapshot) VALUES(NEW.id,NEW.version,to_jsonb(NEW));
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER capture_version AFTER INSERT OR UPDATE ON question
  FOR EACH ROW EXECUTE FUNCTION capture_question_version();

CREATE FUNCTION protect_question_history() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Question revisions are immutable';
END $$;
CREATE TRIGGER protect_revision BEFORE UPDATE OR DELETE ON question_revision
  FOR EACH ROW EXECUTE FUNCTION protect_question_history();

-- A different passage at an unchanged locator must not inherit an approval.
CREATE FUNCTION invalidate_passage_reviews() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND (OLD.chunk_text,OLD.locator,OLD.source_resource_id)
      IS NOT DISTINCT FROM (NEW.chunk_text,NEW.locator,NEW.source_resource_id) THEN
    RETURN NULL;
  END IF;
  UPDATE question SET version=version+1
    WHERE review_state <> 'pending' AND (
      (TG_OP <> 'INSERT' AND citation->>'source_resource_id'=OLD.source_resource_id::text
          AND citation->>'locator'=OLD.locator)
      OR (TG_OP <> 'DELETE' AND citation->>'source_resource_id'=NEW.source_resource_id::text
          AND citation->>'locator'=NEW.locator));
  RETURN NULL;
END $$;
CREATE TRIGGER passage_changed AFTER INSERT OR UPDATE OR DELETE ON resource_chunk
  FOR EACH ROW EXECUTE FUNCTION invalidate_passage_reviews();
