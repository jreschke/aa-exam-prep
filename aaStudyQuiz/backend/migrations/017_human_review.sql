-- Human decisions belong to immutable revisions. Source corrections are private
-- to one item, never written through to a shared slide or student snapshot.
CREATE TABLE human_review (
  question_id uuid NOT NULL, version integer NOT NULL,
  actor uuid NOT NULL, action text NOT NULL CHECK(action IN ('human','deleted','flag')),
  reason text NOT NULL CHECK(length(btrim(reason)) > 0),
  source_text text, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY(question_id,version) REFERENCES question_revision(question_id,version)
);
CREATE UNIQUE INDEX human_decision ON human_review(question_id,version) WHERE action <> 'flag';
CREATE INDEX human_flags ON human_review(actor,question_id,version);
ALTER TABLE human_review ENABLE ROW LEVEL SECURITY;
CREATE TRIGGER protect_human_review BEFORE UPDATE OR DELETE ON human_review
  FOR EACH ROW EXECUTE FUNCTION protect_question_history();

CREATE TABLE exam_screen (
  question_id uuid NOT NULL, version integer NOT NULL,
  priority text NOT NULL CHECK(priority IN ('replace','rewrite','check','routine')),
  reasons text[] NOT NULL, PRIMARY KEY(question_id,version),
  FOREIGN KEY(question_id,version) REFERENCES question_revision(question_id,version)
);
ALTER TABLE exam_screen ENABLE ROW LEVEL SECURITY;
ALTER TABLE question DROP CONSTRAINT question_review_state_check;
ALTER TABLE question ADD CONSTRAINT question_review_state_check
 CHECK(review_state IN ('legacy','pending','passed','held','human','deleted'));

CREATE OR REPLACE FUNCTION guard_question_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.review_state := 'pending';
  ELSIF OLD.review_state='deleted' THEN
    IF NEW IS DISTINCT FROM OLD THEN RAISE EXCEPTION 'Deleted question is archived'; END IF;
  ELSIF NEW.version <> OLD.version OR
    (NEW.stem,NEW.options,NEW.explanation,NEW.citation,NEW.taxonomy_category_id,NEW.is_all_none_of_above)
    IS DISTINCT FROM
    (OLD.stem,OLD.options,OLD.explanation,OLD.citation,OLD.taxonomy_category_id,OLD.is_all_none_of_above)
  THEN
    NEW.version := OLD.version + 1;
    NEW.review_state := 'pending';
    IF NEW.status <> 'excluded' THEN NEW.status := 'warned'; END IF;
  ELSIF NEW.review_state <> OLD.review_state AND NEW.review_state IN ('human','deleted') THEN
    IF NOT EXISTS (SELECT 1 FROM human_review WHERE question_id=NEW.id
        AND version=NEW.version AND action=NEW.review_state)
        OR (NEW.review_state='deleted' AND NEW.status <> 'excluded') THEN
      RAISE EXCEPTION 'Missing human decision';
    END IF;
  ELSIF NEW.review_state <> OLD.review_state AND (OLD.review_state='human' OR NOT EXISTS (
    SELECT 1 FROM question_evaluation WHERE question_id=NEW.id AND question_version=NEW.version
      AND decision=NEW.review_state
  )) THEN
    RAISE EXCEPTION 'Missing review for current question version';
  END IF;
  RETURN NEW;
END $$;
ALTER TABLE question ADD CONSTRAINT deleted_stays_hidden CHECK(review_state <> 'deleted' OR status='excluded');
CREATE OR REPLACE FUNCTION invalidate_passage_reviews() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND (OLD.chunk_text,OLD.locator,OLD.source_resource_id)
      IS NOT DISTINCT FROM (NEW.chunk_text,NEW.locator,NEW.source_resource_id) THEN
    RETURN NULL;
  END IF;
  UPDATE question SET version=version+1
    WHERE review_state NOT IN ('pending','deleted') AND (
      (TG_OP <> 'INSERT' AND citation->>'source_resource_id'=OLD.source_resource_id::text
          AND citation->>'locator'=OLD.locator)
      OR (TG_OP <> 'DELETE' AND citation->>'source_resource_id'=NEW.source_resource_id::text
          AND citation->>'locator'=NEW.locator));
  RETURN NULL;
END $$;
