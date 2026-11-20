-- Paragraphs an amendment names that no published version of the baseline carries yet.
-- An AI-drafted RBI amendment is entered at issue with these; RBI publishes its updated
-- version only when the change takes effect, and the rows go once that version is applied
-- (regex_job.amend turns them into change_paragraph rows, checked against RBI's text).
-- Runs on Cloudflare D1 and on plain SQLite, after 0002_changes.sql. Safe to re-apply.
CREATE TABLE IF NOT EXISTS change_awaiting (
  change_id     INTEGER NOT NULL REFERENCES change(id),
  document_id   INTEGER NOT NULL REFERENCES document(id),   -- the baseline
  para_id       TEXT NOT NULL,                              -- may not exist yet, for an insert
  operation     TEXT NOT NULL CHECK (operation IN ('substitute', 'insert', 'delete')),
  scope         TEXT NOT NULL CHECK (scope IN ('paragraph', 'footnote', 'phrase')),
  source_clause TEXT,
  effective     TEXT NOT NULL,
  PRIMARY KEY (change_id, para_id)
);
