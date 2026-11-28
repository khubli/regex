-- Requests to read a private deployment. A visitor whose email is not on the Access allow list
-- fills in the public request page; the owner reads the requests and adds approved emails to
-- Access by hand. Lives in D1 only: the nightly build never writes it and the deploy's data load
-- never deletes it (regex_job.export skips it), so requests survive every deploy.
CREATE TABLE IF NOT EXISTS access_request (
  id           INTEGER PRIMARY KEY,
  created_at   TEXT NOT NULL,                 -- ISO timestamp, UTC
  name         TEXT NOT NULL,
  email        TEXT NOT NULL,                 -- stored lower-case
  organisation TEXT NOT NULL,
  role         TEXT,
  reason       TEXT NOT NULL,
  state        TEXT NOT NULL DEFAULT 'new' CHECK (state IN ('new', 'approved', 'declined')),
  decided_at   TEXT,
  notified     INTEGER NOT NULL DEFAULT 0     -- 1 once the owner was told (an issue was opened)
);
CREATE INDEX IF NOT EXISTS access_request_email ON access_request (email);
CREATE INDEX IF NOT EXISTS access_request_created ON access_request (created_at);
