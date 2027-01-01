-- Only the backend database role manages grants and approved file revisions.
CREATE TABLE presentation_access (
    user_id uuid PRIMARY KEY,
    approved boolean NOT NULL,
    changed_by uuid NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE presentation_access_event (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id uuid NOT NULL,
    approved boolean NOT NULL,
    changed_by uuid NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE presentation_file (
    source_id uuid NOT NULL REFERENCES source_resource(id),
    version integer NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    title text NOT NULL,
    published boolean NOT NULL DEFAULT false,
    pages integer NOT NULL CHECK (pages > 0),
    passages jsonb NOT NULL,
    PRIMARY KEY (source_id, version)
);
ALTER TABLE presentation_access ENABLE ROW LEVEL SECURITY;
ALTER TABLE presentation_access_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE presentation_file ENABLE ROW LEVEL SECURITY;
