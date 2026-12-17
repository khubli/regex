-- Drop the indexes nothing reads (17 Dec 2026).
-- D1's free plan counts every index entry a write touches as one more row written, against a daily
-- limit for the whole account. None of these is used by a query of the screens, the MCP server or
-- search (checked with EXPLAIN QUERY PLAN over every query the app's tests run). 0006 added them so
-- that deleting a parent row would not scan the child table, when every deploy deleted every row.
-- A deploy now deletes only rows that are gone from the build (regex_job.export), so those scans are
-- rare, and these child tables are small (timeline, change_product, document_link, product,
-- product_place, suite, change_paragraph and rule_summary hold hundreds or a few thousand rows) or
-- their parents are almost never deleted (documents, topics).
-- Kept: paragraph_parent and rule_summary_cite_paragraph. A parser change can still drop hundreds of
-- paragraphs at once, and without them each one would scan the paragraph and citation tables (about
-- 9,000 and 4,500 rows), the millions of reads that went past D1's limit on 27 Nov 2026.
DROP INDEX IF EXISTS paragraph_version_introduced_by;
DROP INDEX IF EXISTS change_paragraph_before;
DROP INDEX IF EXISTS timeline_expires_moved_by;
DROP INDEX IF EXISTS timeline_depends_on;
DROP INDEX IF EXISTS product_parent;
DROP INDEX IF EXISTS change_product_change;
DROP INDEX IF EXISTS change_product_topic;
DROP INDEX IF EXISTS document_link_to;
DROP INDEX IF EXISTS topic_map_topic;
DROP INDEX IF EXISTS suite_sector;
DROP INDEX IF EXISTS product_place_suite;
DROP INDEX IF EXISTS rule_summary_topic;
DROP INDEX IF EXISTS rule_summary_document;
