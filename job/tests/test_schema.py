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

    def test_every_foreign_key_column_is_indexed(self):
        # D1 checks foreign keys. Deleting a parent row scans the child table unless the child column
        # leads an index, and the deploy deletes every row, so a missing index costs rows times rows.
        missing = []
        for (table,) in self.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
            pk = [r[1] for r in self.db.execute(f"PRAGMA table_info('{table}')") if r[5] == 1]
            leads = {self.db.execute(f"PRAGMA index_info('{i[1]}')").fetchone()[2]
                     for i in self.db.execute(f"PRAGMA index_list('{table}')")}
            for fk in self.db.execute(f"PRAGMA foreign_key_list('{table}')"):
                if fk[3] not in leads and pk != [fk[3]]:
                    missing.append(f"{table}.{fk[3]}")
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
