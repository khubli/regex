-- Indexes on the columns that point at another row.
-- D1 checks foreign keys. Without an index on the child column, deleting a parent row scans the
-- whole child table, so the deploy's "delete every row" made paragraph deletes quadratic (each
-- paragraph scanned every paragraph for children). With the SEBI baseline that alone was millions
-- of row reads a deploy, past D1's free daily limit. The joins the screens and MCP server make on
-- these columns use them too.
CREATE INDEX IF NOT EXISTS document_source ON document (source_id);
CREATE INDEX IF NOT EXISTS paragraph_parent ON paragraph (parent_id);
CREATE INDEX IF NOT EXISTS paragraph_version_introduced_by ON paragraph_version (introduced_by);
CREATE INDEX IF NOT EXISTS change_document ON change (document_id);
CREATE INDEX IF NOT EXISTS change_paragraph_paragraph ON change_paragraph (paragraph_id);
CREATE INDEX IF NOT EXISTS change_paragraph_before ON change_paragraph (version_before);
CREATE INDEX IF NOT EXISTS change_paragraph_after ON change_paragraph (version_after);
CREATE INDEX IF NOT EXISTS timeline_expires_moved_by ON timeline (expires_moved_by);
CREATE INDEX IF NOT EXISTS timeline_depends_on ON timeline (depends_on);
CREATE INDEX IF NOT EXISTS product_parent ON product (parent_id);
CREATE INDEX IF NOT EXISTS change_product_change ON change_product (change_id);
CREATE INDEX IF NOT EXISTS change_product_product ON change_product (product_id);
CREATE INDEX IF NOT EXISTS change_product_topic ON change_product (topic_id);
CREATE INDEX IF NOT EXISTS document_link_to ON document_link (to_document);
CREATE INDEX IF NOT EXISTS topic_map_product ON topic_map (product_id);
CREATE INDEX IF NOT EXISTS topic_map_topic ON topic_map (topic_id);
CREATE INDEX IF NOT EXISTS change_awaiting_document ON change_awaiting (document_id);
