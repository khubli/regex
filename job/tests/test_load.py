import contextlib
import io
import json
import pathlib
import sqlite3
import tempfile
import unittest

from regex_job import load
from tests.util import RBI_SAMPLE, SCHEMA, npci_sample


class LoadTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = pathlib.Path(self.dir.name) / "regex.sqlite"
        self.schema = SCHEMA.read_text()

    def tearDown(self):
        self.dir.cleanup()

    def rows(self, sql, *args):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def load(self, source, path, **kw):
        return load.write(self.db, load.parse_file(source, str(path)), schema_sql=self.schema, **kw)

    def test_loads_both_baselines(self):
        self.assertEqual(self.load("rbi", RBI_SAMPLE, source_url="https://example.invalid/md"), "loaded")
        self.assertEqual(self.load("npci", npci_sample()), "loaded")
        docs = self.rows("SELECT s.name, d.circular_number, d.type, d.issued_date, d.version_label, d.source_url "
                         "FROM document d JOIN source s ON s.id = d.source_id ORDER BY d.id")
        self.assertEqual(docs, [("rbi", "CBM/DOR/2031-32/41", "baseline", "2031-03-03", "September 01, 2031", "https://example.invalid/md"),
                                ("npci", "HPC/TIDE/CC/01", "baseline", "2026-03-04", "1.0", None)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM paragraph")[0][0], 40 + 23)
        self.assertEqual(self.rows("SELECT COUNT(*), SUM(valid_to IS NULL) FROM paragraph_version")[0], (63, 63))
        self.assertEqual(self.rows("SELECT DISTINCT origin, verify_state FROM paragraph_version"), [("regulator", "verified")])

    def test_paragraph_rows_keep_order_and_parents(self):
        self.load("rbi", RBI_SAMPLE)
        got = self.rows("SELECT p.para_id, q.para_id, p.level, p.marker_source FROM paragraph p "
                        "LEFT JOIN paragraph q ON q.id = p.parent_id WHERE p.para_id IN ('5', '5(2)(i)(a)') ORDER BY p.position")
        self.assertEqual(got, [("5", None, 1, "printed"), ("5(2)(i)(a)", "5(2)(i)", 4, "position")])

    def test_version_holds_text_tables_and_footnotes(self):
        self.load("rbi", RBI_SAMPLE)
        text, tables, notes, valid_from = self.rows(
            "SELECT v.text, v.tables, v.footnotes, v.valid_from FROM paragraph_version v JOIN paragraph p ON p.id = v.paragraph_id "
            "WHERE p.para_id = '5(4)'")[0]
        self.assertEqual(text, "The ceiling on rates for foreign-coin jars shall be as under:")
        self.assertEqual(json.loads(tables)[0][0], ["Length of jar", "Ceiling"])
        self.assertEqual(json.loads(notes)[0]["mark"], "2")
        self.assertEqual(valid_from, "2031-03-03")

    def test_loading_twice_changes_nothing(self):
        self.load("npci", npci_sample())
        self.assertEqual(self.load("npci", npci_sample()), "unchanged")
        self.assertEqual(self.rows("SELECT COUNT(*) FROM document")[0][0], 1)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM paragraph_version")[0][0], 23)

    def test_same_number_with_different_content_is_refused(self):
        self.load("rbi", RBI_SAMPLE)
        changed = pathlib.Path(self.dir.name) / "changed.html"
        changed.write_bytes(RBI_SAMPLE.read_bytes().replace(b"not below seven days", b"not below nine days"))
        with self.assertRaises(ValueError):
            self.load("rbi", changed)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM document")[0][0], 1)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM paragraph")[0][0], 40)

    def test_failed_checks_write_nothing(self):
        broken = pathlib.Path(self.dir.name) / "broken.html"
        broken.write_bytes(RBI_SAMPLE.read_bytes().replace(b"<p>2. These Directions come", b"<p>These Directions come"))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = load.main(["--source", "rbi", "--file", str(broken), "--db", str(self.db), "--schema", str(SCHEMA)])
        self.assertEqual(code, 1)
        self.assertIn("FAILED", err.getvalue())
        self.assertFalse(self.db.exists())

    def test_command_line_summary_has_no_document_text(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = load.main(["--source", "rbi", "--file", str(RBI_SAMPLE), "--dry-run"])
        self.assertEqual(code, 0)
        summary = json.loads(out.getvalue())
        self.assertEqual((summary["units"], summary["result"]), (40, "checked, not written"))
        self.assertNotIn("jar", out.getvalue().lower())
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
