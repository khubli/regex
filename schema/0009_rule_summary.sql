-- Regex's rule summary for a product page (decided 28 Nov 2026; PRD, "Rule summary").
-- Runs on Cloudflare D1 and on plain SQLite, after 0008. Safe to re-apply.
--
-- One row per line of the summary of one product's topic: Regex's words, never the regulator's,
-- labelled with its review state. Written by regex_job.summary from the instance's summaries/*.toml,
-- which code checks first: a line that cannot cite a paragraph in force, mapped to that product,
-- is not loaded.
CREATE TABLE IF NOT EXISTS rule_summary (
  id             INTEGER PRIMARY KEY,
  product_id     INTEGER NOT NULL REFERENCES product(id),
  topic_id       INTEGER NOT NULL REFERENCES topic(id),
  document_id    INTEGER NOT NULL REFERENCES document(id),   -- the baseline its paragraphs belong to
  position       INTEGER NOT NULL,                           -- order within the topic
  text           TEXT NOT NULL,
  review_state   TEXT NOT NULL CHECK (review_state IN ('hand_written', 'ai_drafted', 'corrected')),
  provider       TEXT,
  model          TEXT,
  prompt_version TEXT,
  written        TEXT                                        -- ISO date the topic's summary was written
);
CREATE INDEX IF NOT EXISTS rule_summary_product ON rule_summary (product_id, topic_id, position);
CREATE INDEX IF NOT EXISTS rule_summary_topic ON rule_summary (topic_id);
CREATE INDEX IF NOT EXISTS rule_summary_document ON rule_summary (document_id);

-- The paragraphs a line cites, and the version of each it was written against: the start of that
-- version's content_hash. A line is out of date while a cited paragraph's version in force has
-- another hash. That is worked out when the page is read, from the dates, never stored.
CREATE TABLE IF NOT EXISTS rule_summary_cite (
  summary_id   INTEGER NOT NULL REFERENCES rule_summary(id),
  paragraph_id INTEGER NOT NULL REFERENCES paragraph(id),
  position     INTEGER NOT NULL,
  against      TEXT,                                         -- NULL when the file records no version
  PRIMARY KEY (summary_id, paragraph_id)
);
CREATE INDEX IF NOT EXISTS rule_summary_cite_paragraph ON rule_summary_cite (paragraph_id);
