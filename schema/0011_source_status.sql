-- How each regulator's circulars reach this instance, for the freshness line and the About page (11 Dec 2026).
-- Runs on Cloudflare D1 and on plain SQLite, after 0010. Safe to re-apply.
-- Written by the build (regex_job.freshness) from regex.toml's [reader] and seen.json: "nightly" when the
-- nightly reader lists the regulator's site, "by hand" when a person adds its circulars (an inbox, or no reader).
-- down_since is the day the regulator's site stopped answering the reader, while it still does not.
CREATE TABLE IF NOT EXISTS source_status (
  source_id  INTEGER PRIMARY KEY REFERENCES source(id),
  how        TEXT NOT NULL CHECK (how IN ('nightly', 'by hand')),
  down_since TEXT,
  built      TEXT NOT NULL              -- the day the database was built
);
