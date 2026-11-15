-- Change entries, published versions and the product taxonomy.
-- Runs on Cloudflare D1 and on plain SQLite, after 0001_baselines.sql. Safe to re-apply.

-- One row per version of a baseline that the regulator has published and we have applied.
-- The baseline's own first version is recorded here the first time a later one is applied.
CREATE TABLE IF NOT EXISTS document_version (
  id             INTEGER PRIMARY KEY,
  document_id    INTEGER NOT NULL REFERENCES document(id),
  label          TEXT,                       -- the regulator's own: "as issued", "June 17, 2026", "1.1"
  published_date TEXT,                       -- ISO date, where the label carries one
  source_url     TEXT,
  r2_key         TEXT,
  content_hash   TEXT NOT NULL,              -- over the extracted paragraphs, as document.content_hash
  UNIQUE (document_id, content_hash)
);

-- Status (draft, upcoming, in force, expired) is not stored: it follows from the timeline and today's date.
CREATE TABLE IF NOT EXISTS change (
  id             INTEGER PRIMARY KEY,
  slug           TEXT NOT NULL UNIQUE,
  document_id    INTEGER NOT NULL REFERENCES document(id),   -- the circular that made the change
  title          TEXT NOT NULL,
  what_changed   TEXT NOT NULL,              -- our summary of the regulator's text
  system_impact  TEXT,                       -- Regex's interpretation; always shown apart
  review_state   TEXT NOT NULL CHECK (review_state IN ('hand_written', 'ai_drafted', 'corrected')),
  provider       TEXT,
  model          TEXT,
  prompt_version TEXT
);

CREATE TABLE IF NOT EXISTS change_paragraph (
  id             INTEGER PRIMARY KEY,
  change_id      INTEGER NOT NULL REFERENCES change(id),
  paragraph_id   INTEGER NOT NULL REFERENCES paragraph(id),
  version_before INTEGER REFERENCES paragraph_version(id),   -- NULL for an insert
  version_after  INTEGER REFERENCES paragraph_version(id),   -- NULL for a delete
  operation      TEXT NOT NULL CHECK (operation IN ('substitute', 'insert', 'delete')),
  scope          TEXT NOT NULL CHECK (scope IN ('paragraph', 'footnote', 'phrase')),
  source_clause  TEXT,                       -- the clause of the amendment that made it
  UNIQUE (change_id, paragraph_id)
);

CREATE TABLE IF NOT EXISTS timeline (
  change_id      INTEGER PRIMARY KEY REFERENCES change(id),
  draft          TEXT,                       -- ISO dates throughout
  comments_until TEXT,
  issued         TEXT,
  effective      TEXT,
  comply_by      TEXT,
  expires        TEXT,                       -- moved, not cleared, by a later change that alters it
  expires_moved_by INTEGER REFERENCES change(id),            -- the later change that moved it, if any
  depends_on     INTEGER REFERENCES document(id)
);

CREATE TABLE IF NOT EXISTS applicability (
  change_id INTEGER NOT NULL REFERENCES change(id),
  role      TEXT NOT NULL,
  PRIMARY KEY (change_id, role)
);

CREATE TABLE IF NOT EXISTS product (
  id        INTEGER PRIMARY KEY,
  name      TEXT NOT NULL UNIQUE,
  parent_id INTEGER REFERENCES product(id)
);

CREATE TABLE IF NOT EXISTS topic (
  id   INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS change_product (
  change_id  INTEGER NOT NULL REFERENCES change(id),
  product_id INTEGER NOT NULL REFERENCES product(id),
  topic_id   INTEGER REFERENCES topic(id)
);

CREATE TABLE IF NOT EXISTS document_link (
  from_document INTEGER NOT NULL REFERENCES document(id),
  to_document   INTEGER NOT NULL REFERENCES document(id),
  kind          TEXT NOT NULL CHECK (kind IN ('amends', 'addendum to', 'refers to', 'parallel of')),
  PRIMARY KEY (from_document, to_document, kind)
);

-- The MVP product taxonomy. Topics are added by entries as they name them.
INSERT OR IGNORE INTO product (name) VALUES ('deposits'), ('upi');
INSERT OR IGNORE INTO product (name, parent_id) SELECT 'casa', id FROM product WHERE name = 'deposits';
INSERT OR IGNORE INTO product (name, parent_id) SELECT 'term deposits', id FROM product WHERE name = 'deposits';
