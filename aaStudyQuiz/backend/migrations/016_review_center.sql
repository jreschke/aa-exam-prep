-- Keep reviewer excerpts separate from ratings and inaccessible to public clients.
CREATE TABLE review_evidence (
  evaluation_id uuid PRIMARY KEY REFERENCES question_evaluation(id),
  excerpt text NOT NULL,
  reviewer_reason text NOT NULL,
  matched boolean NOT NULL
);
ALTER TABLE review_evidence ENABLE ROW LEVEL SECURITY;

CREATE TABLE review_request (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  question_id uuid NOT NULL,
  version integer NOT NULL,
  requested_by uuid NOT NULL,
  action text NOT NULL CHECK (action IN ('verify','correct','categorize')),
  state text NOT NULL CHECK (state IN ('queued','running','passed','held','moved','failed','stale')),
  result_version integer,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY(question_id,version) REFERENCES question_revision(question_id,version)
);
ALTER TABLE review_request ENABLE ROW LEVEL SECURITY;
CREATE UNIQUE INDEX active_review_request ON review_request(question_id)
  WHERE state IN ('queued','running');
CREATE INDEX review_requests_by_question ON review_request(question_id,created_at DESC);

CREATE TABLE review_worker (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  last_seen timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE review_worker ENABLE ROW LEVEL SECURITY;
