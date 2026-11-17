-- Which product and topic each paragraph of a baseline belongs to, for the product page.
-- Runs on Cloudflare D1 and on plain SQLite, after 0002_changes.sql. Safe to re-apply.
-- Written from a hand-made map by regex_job.topics. A rule on a paragraph covers every
-- paragraph under it, including ones an amendment inserts later; the deepest rule wins.
-- para_id '*' is the default for the whole document. A paragraph no rule reaches with a
-- topic is shown under its own chapter heading.
CREATE TABLE IF NOT EXISTS topic_map (
  document_id INTEGER NOT NULL REFERENCES document(id),
  para_id     TEXT NOT NULL,                 -- a paragraph id of that document, or '*'
  product_id  INTEGER NOT NULL REFERENCES product(id),
  topic_id    INTEGER REFERENCES topic(id),
  PRIMARY KEY (document_id, para_id)
);
