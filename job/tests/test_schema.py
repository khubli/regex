"""The schema as D1 runs it: every migration in order, with foreign keys on."""
import pathlib
import sqlite3
import unittest

SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "schema"


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys = ON")
        for f in sorted(SCHEMA.glob("0*.sql")):
            self.db.executescript(f.read_text())

    # Foreign key columns left without an index on purpose (schema/0013_trim_indexes.sql): no query reads
    # by them, each index entry counts as a row written on D1, and their child tables are small or their
    # parents almost never deleted.
    UNINDEXED = {"paragraph_version.introduced_by", "change_paragraph.version_before", "timeline.expires_moved_by",
                 "timeline.depends_on", "product.parent_id", "change_product.change_id", "change_product.topic_id",
                 "document_link.to_document", "topic_map.topic_id", "suite.sector_id", "product_place.suite_id",
                 "rule_summary.topic_id", "rule_summary.document_id"}

    def test_every_foreign_key_column_is_indexed(self):
        # D1 checks foreign keys. Deleting a parent row scans the child table unless the child column
        # leads an index, so a missing index costs rows times rows when many parents go at once.
        missing = []
        for (table,) in self.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
            pk = [r[1] for r in self.db.execute(f"PRAGMA table_info('{table}')") if r[5] == 1]
            leads = {self.db.execute(f"PRAGMA index_info('{i[1]}')").fetchone()[2]
                     for i in self.db.execute(f"PRAGMA index_list('{table}')")}
            for fk in self.db.execute(f"PRAGMA foreign_key_list('{table}')"):
                if fk[3] not in leads and pk != [fk[3]]:
                    missing.append(f"{table}.{fk[3]}")
        self.assertEqual(sorted(missing), sorted(self.UNINDEXED))


if __name__ == "__main__":
    unittest.main()
