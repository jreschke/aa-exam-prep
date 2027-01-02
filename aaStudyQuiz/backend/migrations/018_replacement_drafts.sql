-- Only the matching original revision can adopt a draft. No student-facing rows.
CREATE TABLE replacement_draft (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  question_id uuid NOT NULL,
  version integer NOT NULL,
  stem text NOT NULL CHECK (length(btrim(stem))>0),
  choices text[] NOT NULL CHECK (cardinality(choices)=4),
  correct smallint NOT NULL CHECK (correct BETWEEN 0 AND 3),
  explanation text NOT NULL CHECK (length(btrim(explanation))>0),
  source_id uuid NOT NULL REFERENCES source_resource(id),
  locator text NOT NULL CHECK (locator ~ '^page [1-9][0-9]*$'),
  file_hash text NOT NULL,
  passage_hash text NOT NULL,
  UNIQUE (question_id,version),
  FOREIGN KEY (question_id,version) REFERENCES question_revision(question_id,version)
);
ALTER TABLE replacement_draft ENABLE ROW LEVEL SECURITY;
CREATE TRIGGER protect_draft BEFORE UPDATE OR DELETE ON replacement_draft
  FOR EACH ROW EXECUTE FUNCTION protect_question_history();
