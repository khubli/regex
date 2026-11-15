-- Baselines by paragraph. Runs on Cloudflare D1 and on plain SQLite.
-- Later migrations add change entries, timelines and the product taxonomy.

CREATE TABLE IF NOT EXISTS source (
  id          INTEGER PRIMARY KEY,
  name        TEXT NOT NULL UNIQUE,          -- rbi, npci
  list_url    TEXT,
  fetch_rules TEXT                           -- JSON
);

CREATE TABLE IF NOT EXISTS document (
  id              INTEGER PRIMARY KEY,
  source_id       INTEGER NOT NULL REFERENCES source(id),
  circular_number TEXT NOT NULL,
  title           TEXT NOT NULL,
  issued_date     TEXT,                      -- ISO date
  type            TEXT NOT NULL CHECK (type IN ('baseline', 'amendment', 'standalone', 'draft')),
  version_label   TEXT,                      -- the regulator's own label: "as issued", "1.0"
  source_url      TEXT,
  r2_key          TEXT,
  content_hash    TEXT NOT NULL,             -- over the extracted paragraphs, not the raw file
  access          TEXT NOT NULL DEFAULT 'public' CHECK (access IN ('public', 'restricted')),
  UNIQUE (source_id, circular_number, content_hash)
);

CREATE TABLE IF NOT EXISTS paragraph (
  id            INTEGER PRIMARY KEY,
  document_id   INTEGER NOT NULL REFERENCES document(id),
  para_id       TEXT NOT NULL,               -- 7(3), 27(3)(iv), 12.8, 12.9.1, A
  parent_id     INTEGER REFERENCES paragraph(id),
  level         INTEGER NOT NULL,
  position      INTEGER NOT NULL,            -- order in the document
  heading       TEXT,                        -- chapter, part or section it sits under
  marker_source TEXT NOT NULL CHECK (marker_source IN ('printed', 'position', 'implied')),
  UNIQUE (document_id, para_id)
);

CREATE TABLE IF NOT EXISTS paragraph_version (
  id            INTEGER PRIMARY KEY,
  paragraph_id  INTEGER NOT NULL REFERENCES paragraph(id),
  text          TEXT NOT NULL,               -- main text and unnumbered continuations, one per line
  tables        TEXT NOT NULL DEFAULT '[]',  -- JSON: list of tables, each a list of rows of cells
  footnotes     TEXT NOT NULL DEFAULT '[]',  -- JSON: list of {mark, text}; the regulator's own footnotes
  content_hash  TEXT NOT NULL,               -- over text, tables and footnotes, letters and digits only
  valid_from    TEXT NOT NULL,               -- ISO date
  valid_to      TEXT,                        -- NULL while in force
  introduced_by INTEGER NOT NULL REFERENCES document(id),
  origin        TEXT NOT NULL CHECK (origin IN ('regulator', 'extracted')),
  verify_state  TEXT NOT NULL CHECK (verify_state IN ('provisional', 'awaiting', 'verified', 'mismatch'))
);

CREATE INDEX IF NOT EXISTS paragraph_version_current ON paragraph_version (paragraph_id, valid_to);
