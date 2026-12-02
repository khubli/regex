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

    def test_a_rule_can_give_several_products(self):
        rows = self.rows("SELECT m.para_id, p.name FROM topic_map m JOIN product p ON p.id = m.product_id "
                         "JOIN document d ON d.id = m.document_id WHERE d.circular_number = 'CBM/DOR/2031-32/41' "
                         "UNION ALL SELECT a.para_id, p.name FROM topic_map_also a JOIN product p ON p.id = a.product_id "
                         "JOIN document d ON d.id = a.document_id WHERE d.circular_number = 'CBM/DOR/2031-32/41' ORDER BY 1, 2")
        self.assertIn(("*", "casa"), rows)
        self.assertIn(("*", "term deposits"), rows)
        self.assertIn(("4(4)", "term deposits"), rows)              # inherits the document's two
        self.assertEqual([p for k, p in rows if k == "4(1)(ii)"], ["term deposits"])

    def test_rerunning_a_map_replaces_it(self):
        before = self.rows("SELECT * FROM topic_map ORDER BY 1, 2"), self.rows("SELECT * FROM topic_map_also ORDER BY 1, 2, 3")
        topics.write(self.db, topics.read(MERIDIA_MAP))
        self.assertEqual((self.rows("SELECT * FROM topic_map ORDER BY 1, 2"), self.rows("SELECT * FROM topic_map_also ORDER BY 1, 2, 3")), before)

    def test_bad_maps_are_refused_and_write_nothing(self):
        before = self.rows("SELECT * FROM topic_map ORDER BY 1, 2")
        text = MERIDIA_MAP.read_text()
        cases = {"no such paragraph": text.replace('"7", "8"', '"7", "99"'),
                 "unknown product": text.replace('product = "casa"', 'product = "pensions"'),
                 "not in the taxonomy": text.replace('product = "casa"', 'product = "deposits"'),   # retired 28 Nov 2026
                 "not both": text.replace('product = "casa"', 'product = "casa"\nproducts = ["casa"]'),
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


class ChangedRowsTest(unittest.TestCase):
    """A deploy writes only the rows that differ from what D1 holds (export --current)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = demo.make(pathlib.Path(self.dir.name) / "regex.sqlite")
        self.con = sqlite3.connect(self.db)

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def dump(self, con):
        """What `wrangler d1 export --no-schema` gives: INSERTs only."""
        return "PRAGMA defer_foreign_keys=TRUE;\n" + "\n".join(s for s in export.statements(con) if not s.startswith("DELETE"))

    def d1(self, text):
        """A D1 stand-in holding the rows in `text`, checking foreign keys as D1 does."""
        d1 = sqlite3.connect(":memory:")
        d1.executescript(export.schema_sql())
        d1.executescript("".join("DELETE FROM %s;" % t for t in export.TABLES))
        d1.executescript(text)
        d1.execute("PRAGMA foreign_keys = ON")
        return d1

    def same(self, a, b):
        for t in export.TABLES:
            self.assertEqual(a.execute("SELECT * FROM %s ORDER BY 1, 2" % t).fetchall(),
                             b.execute("SELECT * FROM %s ORDER BY 1, 2" % t).fetchall(), t)

    def test_nothing_changed_writes_nothing(self):
        lines, counts = export.changes(self.con, export.read_dump(self.dump(self.con)))
        self.assertEqual((lines, counts), ([], {}))

    def test_an_empty_d1_gets_every_row(self):
        d1 = self.d1("")
        lines, counts = export.changes(self.con, export.read_dump(""))
        d1.executescript("\n".join(lines))
        self.same(d1, self.con)
        self.assertEqual(counts["paragraph"]["deleted"], 0)

    def test_only_what_differs_is_rewritten_and_the_result_matches_the_build(self):
        before = self.dump(self.con)
        d1 = self.d1(before)
        d1.execute("INSERT INTO access_request (created_at, name, email, organisation, reason) VALUES ('t', 'n', 'e@x.test', 'o', 'r')")
        d1.commit()
        # The build moves on: one paragraph's text changes, two changes swap slugs (a unique column
        # moving between rows), a change is dropped with its rows, and a topic map row is added.
        c = self.con
        c.execute("PRAGMA foreign_keys = OFF")
        c.execute("UPDATE paragraph_version SET text = text || ' (amended)' WHERE id = (SELECT min(id) FROM paragraph_version)")
        a, b = [r[0] for r in c.execute("SELECT id FROM change ORDER BY id LIMIT 2")]
        sa, sb = (c.execute("SELECT slug FROM change WHERE id = ?", (i,)).fetchone()[0] for i in (a, b))
        c.execute("UPDATE change SET slug = 'swap-tmp' WHERE id = ?", (a,))
        c.execute("UPDATE change SET slug = ? WHERE id = ?", (sa, b))
        c.execute("UPDATE change SET slug = ? WHERE id = ?", (sb, a))
        last = c.execute("SELECT max(id) FROM change").fetchone()[0]
        for t in ("change_paragraph", "timeline", "applicability", "change_product", "change_awaiting"):
            c.execute("DELETE FROM %s WHERE change_id = ?" % t, (last,))
        c.execute("UPDATE timeline SET expires_moved_by = NULL WHERE expires_moved_by = ?", (last,))
        c.execute("DELETE FROM change WHERE id = ?", (last,))
        doc, para = c.execute("SELECT document_id, para_id FROM paragraph WHERE (document_id, para_id) NOT IN "
                              "(SELECT document_id, para_id FROM topic_map) LIMIT 1").fetchone()
        c.execute("INSERT INTO topic_map (document_id, para_id, product_id, topic_id) VALUES (?, ?, (SELECT min(id) FROM product), NULL)", (doc, para))
        c.commit()

        lines, counts = export.changes(c, export.read_dump(before))
        self.assertLess(len(lines), 40, "a handful of rows, not the whole database")
        self.assertEqual(counts["change"], {"deleted": 3, "inserted": 2})
        self.assertEqual(counts["topic_map"], {"deleted": 0, "inserted": 1})
        self.assertNotIn("paragraph", counts)
        d1.isolation_level = None                       # D1 checks foreign keys after each statement
        for line in lines:
            d1.execute(line)
        self.assertEqual(d1.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.same(d1, c)
        self.assertEqual(d1.execute("SELECT count(*) FROM access_request").fetchone()[0], 1, "requests are never touched")
        again, _ = export.changes(c, export.read_dump(self.dump(d1)))
        self.assertEqual(again, [], "a second deploy writes nothing")

    def test_renumbered_parents_never_leave_a_row_pointing_at_nothing(self):
        # A new topic early in the build shifts the ids of every topic after it. D1 checks foreign keys
        # after each statement, so rows pointing at a renumbered topic must be rewritten with it, even
        # when they are unchanged themselves (change_product, which has no key, among them).
        before = self.dump(self.con)
        d1 = self.d1(before)
        c = self.con
        c.execute("PRAGMA foreign_keys = OFF")
        names = [r[0] for r in c.execute("SELECT name FROM topic ORDER BY id")]
        shift = {old: new for (old,), new in zip(c.execute("SELECT id FROM topic ORDER BY id").fetchall(), range(2, len(names) + 2))}
        c.execute("DELETE FROM topic")
        c.executemany("INSERT INTO topic (id, name) VALUES (?, ?)", [(1, "a new first topic")] + [(shift[o], n) for o, n in zip(sorted(shift), names)])
        for t in ("topic_map", "change_product", "rule_summary"):
            for o in sorted(shift, reverse=True):
                c.execute("UPDATE %s SET topic_id = ? WHERE topic_id = ?" % t, (shift[o], o))
        c.commit()
        lines, counts = export.changes(c, export.read_dump(before))
        self.assertIn("change_product", counts)
        self.assertNotIn("PRAGMA defer_foreign_keys", "\n".join(lines))
        d1.isolation_level = None                       # every statement on its own, foreign keys on
        for line in lines:
            d1.execute(line)
        self.same(d1, c)
        self.assertEqual(export.changes(c, export.read_dump(self.dump(d1)))[0], [])

    def test_renumbered_paragraphs_are_deleted_children_first(self):
        # A new baseline loaded before an old one renumbers every paragraph after it. Deletes go in
        # chunks of ids, and each chunk is checked on its own, so a parent paragraph may not go in an
        # earlier chunk than a child that points at it (the deploy of 29 Nov 2026 stopped there).
        before = self.dump(self.con)
        d1 = self.d1(before)
        c = self.con
        self.assertTrue(c.execute("SELECT count(*) FROM paragraph WHERE parent_id IS NOT NULL").fetchone()[0])
        c.execute("PRAGMA foreign_keys = OFF")
        n = c.execute("SELECT max(id) FROM paragraph").fetchone()[0]
        c.execute("UPDATE paragraph SET id = id + ?, parent_id = parent_id + ?", (n, n))
        for t, col in (("paragraph_version", "paragraph_id"), ("change_paragraph", "paragraph_id"),
                       ("rule_summary_cite", "paragraph_id")):
            c.execute("UPDATE %s SET %s = %s + ?" % (t, col, col), (n,))
        c.commit()
        self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
        chunk, export.CHUNK = export.CHUNK, 2
        try:
            lines, counts = export.changes(c, export.read_dump(before))
        finally:
            export.CHUNK = chunk
        self.assertEqual(counts["paragraph"]["deleted"], n)
        d1.isolation_level = None                       # every statement on its own, foreign keys on
        for line in lines:
            d1.execute(line)
        self.same(d1, c)

    def test_a_row_too_long_for_one_d1_statement_goes_in_pieces(self):
        # D1 refuses a statement over 100 KB; a long annexure table can be four times that.
        before = self.dump(self.con)
        d1 = self.d1(before)
        long = ("Lamp register: it's 'brass' \u2013 \u20b9 2,000 \u0915\u0902\u0926\u0940\u0932. " * 6000).strip()
        self.assertGreater(len(long.encode("utf-8")), 3 * export.MAX_STATEMENT)
        c = self.con
        vid = c.execute("SELECT min(id) FROM paragraph_version").fetchone()[0]
        c.execute("UPDATE paragraph_version SET text = ?, tables = ? WHERE id = ?", (long, '[[["' + long + '"]]]', vid))
        c.commit()
        lines, counts = export.changes(c, export.read_dump(before))
        self.assertTrue(all(len(s.encode("utf-8")) <= export.MAX_STATEMENT for s in lines))
        self.assertTrue(any(s.startswith("UPDATE paragraph_version SET text = text || ") for s in lines))
        self.assertEqual(counts["paragraph_version"], {"deleted": 1, "inserted": 1})
        d1.isolation_level = None
        for line in lines:
            d1.execute(line)
        self.same(d1, c)
        again, _ = export.changes(c, export.read_dump(self.dump(d1)))
        self.assertEqual(again, [], "a second deploy writes nothing")
        whole = self.d1("")
        whole.executescript("\n".join(export.statements(c)))
        self.same(whole, c)

    def test_pieces_join_back_to_the_text(self):
        text = "a'\u20b9" * 50000
        parts = export.pieces(text, 1000)
        self.assertEqual("".join(parts), text)
        self.assertTrue(all(len(export.literal(p).encode("utf-8")) <= 1004 for p in parts))
        self.assertEqual(export.pieces(""), [""])

    def test_rows_without_a_key_keep_their_copies(self):
        before = self.dump(self.con)
        self.con.execute("INSERT INTO change_product SELECT * FROM change_product LIMIT 1")
        self.con.commit()
        d1 = self.d1(before)
        lines, counts = export.changes(self.con, export.read_dump(before))
        self.assertEqual(counts, {"change_product": {"deleted": 1, "inserted": 2}})
        d1.executescript("\n".join(lines))
        self.same(d1, self.con)

    def test_main_writes_an_empty_file_when_nothing_changed(self):
        now = pathlib.Path(self.dir.name) / "now.sql"
        now.write_text(self.dump(self.con))
        out = pathlib.Path(self.dir.name) / "d1.sql"
        self.assertEqual(export.main(["--db", str(self.db), "--current", str(now), "--out", str(out)]), 0)
        self.assertEqual(out.read_text(), "")
