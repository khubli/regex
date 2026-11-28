"""The topic map and the D1 export, over the demo database built from the samples."""
import importlib.util
import pathlib
import sqlite3
import tempfile
import unittest

from regex_job import export, topics
from tests.util import SAMPLES

spec = importlib.util.spec_from_file_location("make_demo_db", SAMPLES / "make_demo_db.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)
MERIDIA_MAP = SAMPLES / "topics" / "meridia-lantern-directions.toml"


class DemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.db = demo.make(pathlib.Path(cls.dir.name) / "regex.sqlite")

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def rows(self, sql, *args):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def test_map_is_written_with_a_document_default(self):
        rows = dict(self.rows("SELECT m.para_id, t.name FROM topic_map m JOIN topic t ON t.id = m.topic_id "
                              "JOIN document d ON d.id = m.document_id WHERE d.circular_number = 'CBM/DOR/2031-32/41'"))
        self.assertEqual(rows["*"], "general")
        self.assertEqual(rows["4(1)(ii)"], "penalties")

    def test_rerunning_a_map_replaces_it(self):
        before = self.rows("SELECT * FROM topic_map ORDER BY 1, 2")
        topics.write(self.db, topics.read(MERIDIA_MAP))
        self.assertEqual(self.rows("SELECT * FROM topic_map ORDER BY 1, 2"), before)

    def test_bad_maps_are_refused_and_write_nothing(self):
        before = self.rows("SELECT * FROM topic_map ORDER BY 1, 2")
        text = MERIDIA_MAP.read_text()
        cases = {"no such paragraph": text.replace('"7", "8"', '"7", "99"'),
                 "unknown product": text.replace('product = "casa"', 'product = "loans"'),
                 "named twice": text.replace('"7", "8"', '"7", "6"')}
        for message, body in cases.items():
            path = pathlib.Path(self.dir.name) / "bad.toml"
            path.write_text(body)
            with self.subTest(message), self.assertRaisesRegex(topics.MapError, message):
                topics.write(self.db, topics.read(path))
        self.assertEqual(self.rows("SELECT * FROM topic_map ORDER BY 1, 2"), before)

    def test_export_rebuilds_the_same_data(self):
        out = pathlib.Path(self.dir.name) / "d1.sql"
        self.assertEqual(export.main(["--db", str(self.db), "--out", str(out)]), 0)
        copy = sqlite3.connect(":memory:")
        con = sqlite3.connect(self.db)
        try:
            copy.executescript("".join(r[0] + ";\n" for r in con.execute("SELECT sql FROM sqlite_master WHERE type = 'table'")))
            copy.execute("PRAGMA foreign_keys = ON")          # D1 checks foreign keys
            copy.executescript(out.read_text())
            copy.executescript(out.read_text())               # and again over existing rows
            for t in export.TABLES:
                self.assertEqual(copy.execute("SELECT * FROM %s ORDER BY 1" % t).fetchall(),
                                 con.execute("SELECT * FROM %s ORDER BY 1" % t).fetchall(), t)
        finally:
            con.close()
            copy.close()

    def test_export_leaves_access_requests_alone(self):
        con = sqlite3.connect(self.db)
        try:
            con.executescript((pathlib.Path(__file__).resolve().parents[2] / "schema" / "0007_access_requests.sql").read_text())
            sql = list(export.statements(con))
        finally:
            con.close()
        self.assertFalse([s for s in sql if "access_request" in s], "never deleted or filled by a deploy")

    def test_export_refuses_an_unknown_table(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE surprise (x)")
        with self.assertRaisesRegex(ValueError, "surprise"):
            list(export.statements(con))
