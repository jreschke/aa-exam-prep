-- Temporary, server-only state. No access through the public client API.
CREATE TABLE active_quiz_session (
    session_key text PRIMARY KEY,
    state text NOT NULL,
    expires_at timestamptz NOT NULL
);
ALTER TABLE active_quiz_session ENABLE ROW LEVEL SECURITY;
CREATE INDEX active_quiz_expiry ON active_quiz_session (expires_at);
