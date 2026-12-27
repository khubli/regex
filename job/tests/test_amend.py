"""Entries and published versions, against the invented Meridia versions and sample entries.

Cases: a footnote-only change; a later amendment that edits that footnote and moves the
first one's expiry; an amendment issued before another but in effect after it, with a
substitute and an insert; a standalone circular; a restricted circular; running again;
a version that disagrees with its entry; a dry run.
"""
import contextlib
import copy
import io
import json
import pathlib
import sqlite3
import tempfile
import unittest

from regex_job import amend, diff, entry, load, rbi_html
from tests.util import ENTRIES, SCHEMAS, npci_sample, rbi_versions

FIRST, THIRD, SECOND = ("meridia-jars-amendment-2031", "meridia-jars-third-amendment-2031", "meridia-jars-second-amendment-2031")
CHAIN = [(FIRST, "June 01, 2031"), (THIRD, "July 20, 2031"), (SECOND, "September 01, 2031")]


def read(slug):
    return entry.read(ENTRIES / (slug + ".toml"))


class DiffTest(unittest.TestCase):
    def test_versions_differ_only_where_the_amendments_say(self):
        docs = [rbi_html.parse(b) for b in rbi_versions().values()]
        got = [[(c.id, c.operation, c.scope) for c in diff.diff(a.units, b.units)] for a, b in zip(docs, docs[1:])]
        footnotes = [("5(3)", "substitute", "footnote"), ("5(4)", "substitute", "footnote")]
        self.assertEqual(got, [footnotes, footnotes, [("4(2)", "substitute", "paragraph"), ("5(2)(iii)", "insert", "paragraph")]])

    def test_delete_and_same(self):
        a, b = (rbi_html.parse(v) for v in list(rbi_versions().values())[2:])
        self.assertEqual(diff.diff(a.units, a.units), [])
        self.assertEqual([(c.id, c.operation) for c in diff.diff(b.units, a.units)], [("4(2)", "substitute"), ("5(2)(iii)", "delete")])


class AmendTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = pathlib.Path(self.dir.name) / "regex.sqlite"
        self.versions = rbi_versions()
        load.write(self.db, rbi_html.parse(self.versions["as issued"]), schema_sql=SCHEMAS, source_url="https://example.invalid/md")

    def tearDown(self):
        self.dir.cleanup()

    def rows(self, sql, *args):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def apply(self, slug, label, **kw):
        return amend.run(self.db, [read(slug)], rbi_html.parse(self.versions[label]), **kw)

    def chain(self):
        return [self.apply(slug, label) for slug, label in CHAIN]

    def history(self, para):
        return self.rows("SELECT v.valid_from, v.valid_to, d.circular_number, v.origin, v.verify_state FROM paragraph_version v "
                         "JOIN paragraph p ON p.id = v.paragraph_id JOIN document d ON d.id = v.introduced_by "
                         "WHERE p.para_id = ? ORDER BY v.id", para)

    def test_chain_gives_each_paragraph_its_history(self):
        out = self.chain()
        self.assertEqual([o["version"] for o in out], ["applied"] * 3)
        self.assertEqual(out[0]["footnote_only"], ["5(3)", "5(4)"])
        self.assertEqual(out[2]["operations"], {"substitute": 1, "insert": 1})
        self.assertEqual(self.history("5(3)"), [
            ("2031-03-03", "2031-06-01", "CBM/DOR/2031-32/41", "regulator", "verified"),
            ("2031-06-01", "2031-07-20", "CBM/DOR/2031-32/58", "regulator", "verified"),
            ("2031-07-20", None, "CBM/DOR/2031-32/83", "regulator", "verified")])
        self.assertEqual([h[:3] for h in self.history("4(2)")], [("2031-03-03", "2031-09-01", "CBM/DOR/2031-32/41"),
                                                                 ("2031-09-01", None, "CBM/DOR/2031-32/77")])
        self.assertEqual([h[:3] for h in self.history("5(2)(iii)")], [("2031-09-01", None, "CBM/DOR/2031-32/77")])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM paragraph_version WHERE valid_to IS NULL")[0][0], 40)

    def test_result_equals_loading_the_latest_version_directly(self):
        self.chain()
        latest = rbi_html.parse(self.versions["September 01, 2031"])
        got = self.rows("SELECT p.para_id, v.content_hash, q.para_id FROM paragraph p JOIN paragraph_version v ON v.paragraph_id = p.id "
                        "AND v.valid_to IS NULL LEFT JOIN paragraph q ON q.id = p.parent_id ORDER BY p.position")
        from regex_job import normalise
        self.assertEqual(got, [(u.id, normalise.unit_hash(u), u.parent) for u in latest.units])

    def test_rules_in_force_on_a_date(self):
        self.chain()
        sql = ("SELECT v.footnotes FROM paragraph_version v JOIN paragraph p ON p.id = v.paragraph_id "
               "WHERE p.para_id = '5(3)' AND v.valid_from <= ? AND (v.valid_to IS NULL OR v.valid_to > ?)")
        notes = lambda day: json.loads(self.rows(sql, day, day)[0][0])
        self.assertEqual(notes("2031-05-31"), [])
        self.assertIn("September 30", notes("2031-06-01")[0]["text"])
        self.assertIn("August 15", notes("2031-07-20")[0]["text"])

    def test_entry_links_version_before_and_after(self):
        self.chain()
        got = self.rows("SELECT c.slug, p.para_id, cp.operation, cp.scope, cp.source_clause, cp.version_before IS NULL, b.valid_to = a.valid_from "
                        "FROM change_paragraph cp JOIN change c ON c.id = cp.change_id JOIN paragraph p ON p.id = cp.paragraph_id "
                        "LEFT JOIN paragraph_version b ON b.id = cp.version_before JOIN paragraph_version a ON a.id = cp.version_after "
                        "ORDER BY cp.id")
        self.assertEqual(got, [
            (FIRST, "5(3)", "substitute", "footnote", "2(i)", 0, 1), (FIRST, "5(4)", "substitute", "footnote", "2(ii)", 0, 1),
            (THIRD, "5(3)", "substitute", "phrase", "2", 0, 1), (THIRD, "5(4)", "substitute", "phrase", "2", 0, 1),
            (SECOND, "4(2)", "substitute", "paragraph", "2(i)", 0, 1), (SECOND, "5(2)(iii)", "insert", "paragraph", "2(ii)", 1, None)])

    def test_entry_fields_are_stored(self):
        self.chain()
        self.assertEqual(self.rows("SELECT c.review_state, c.provider, d.circular_number, d.type, d.issued_date FROM change c "
                                   "JOIN document d ON d.id = c.document_id WHERE c.slug = ?", SECOND),
                         [("hand_written", None, "CBM/DOR/2031-32/77", "amendment", "2031-07-10")])
        self.assertEqual(self.rows("SELECT t.draft, t.comments_until, t.issued, t.effective, t.comply_by, t.expires, d.circular_number "
                                   "FROM timeline t JOIN change c ON c.id = t.change_id JOIN document d ON d.id = t.depends_on WHERE c.slug = ?", SECOND),
                         [("2031-05-02", "2031-05-20", "2031-07-10", "2031-09-01", "2031-09-01", None, "CBM/DOR/2031-32/12")])
        self.assertEqual(self.rows("SELECT a.role FROM applicability a JOIN change c ON c.id = a.change_id WHERE c.slug = ?", SECOND), [("lantern banks",)])
        self.assertEqual(self.rows("SELECT p.name, s.name, t.name FROM change_product cp JOIN change c ON c.id = cp.change_id "
                                   "JOIN product p ON p.id = cp.product_id JOIN product_place pp ON pp.product_id = p.id "
                                   "JOIN suite s ON s.id = pp.suite_id JOIN topic t ON t.id = cp.topic_id "
                                   "WHERE c.slug = ? ORDER BY t.name", SECOND),
                         [("term deposits", "deposits", "disclosures"), ("term deposits", "deposits", "interest rates")])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM document_link WHERE kind = 'amends'")[0][0], 3)
        self.assertEqual(self.rows("SELECT label, published_date, source_url FROM document_version ORDER BY id"),
                         [("as issued", "2031-03-03", "https://example.invalid/md"), ("June 01, 2031", "2031-06-01", None),
                          ("July 20, 2031", "2031-07-20", None), ("September 01, 2031", "2031-09-01", None)])

    def test_later_amendment_moves_the_expiry_and_it_stays_moved(self):
        self.apply(FIRST, "June 01, 2031")
        expiry = lambda: self.rows("SELECT t.expires, m.slug FROM timeline t JOIN change c ON c.id = t.change_id "
                                   "LEFT JOIN change m ON m.id = t.expires_moved_by WHERE c.slug = ?", FIRST)
        self.assertEqual(expiry(), [("2031-09-30", None)])
        self.apply(THIRD, "July 20, 2031")
        self.assertEqual(expiry(), [("2031-08-15", THIRD)])
        amend.run(self.db, [read(FIRST)])                    # the first entry's text is refreshed later
        self.assertEqual(expiry(), [("2031-08-15", THIRD)])

    def test_running_again_changes_nothing_but_refreshes_entry_text(self):
        self.chain()
        before = self.rows("SELECT COUNT(*) FROM paragraph_version")[0][0]
        self.assertEqual([o["version"] for o in self.chain()], ["already applied"] * 3)
        edited = read(SECOND)
        edited["title"] = "A better title"
        amend.run(self.db, [edited])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM paragraph_version")[0][0], before)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM change")[0][0], 3)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM change_paragraph")[0][0], 6)
        self.assertEqual(self.rows("SELECT title FROM change WHERE slug = ?", SECOND), [("A better title",)])

    def assert_refused(self, entries, label, *words):
        with self.assertRaises(amend.AmendError) as cm:
            amend.run(self.db, entries, rbi_html.parse(self.versions[label]) if label else None)
        for w in words:
            self.assertIn(w, str(cm.exception))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM paragraph_version")[0][0], 39)
        self.assertEqual(self.rows("SELECT name FROM sqlite_master WHERE name = 'change'") and
                         self.rows("SELECT COUNT(*) FROM change")[0][0], 0)

    def test_version_that_disagrees_with_the_entry_writes_nothing(self):
        e = read(FIRST)
        short = copy.deepcopy(e)
        short["paragraphs"].pop()
        self.assert_refused([short], "June 01, 2031", "5(4) changed in the published version but no entry names it")
        extra = copy.deepcopy(e)
        extra["paragraphs"].append(dict(extra["paragraphs"][0], id="4(4)"))
        self.assert_refused([extra], "June 01, 2031", "4(4) is named by an entry but did not change")
        wrong = copy.deepcopy(e)
        wrong["paragraphs"][0]["operation"] = "insert"
        self.assert_refused([wrong], "June 01, 2031", "5(3): entry says insert")
        # the second amendment's entry says nothing about scope, the wrong version is caught by its paragraphs
        self.assert_refused([read(SECOND)], "June 01, 2031", "4(2) is named", "5(3) changed")
        footnote = read(SECOND)
        footnote["paragraphs"][0]["scope"] = "footnote"
        self.apply(FIRST, "June 01, 2031"), self.apply(THIRD, "July 20, 2031")
        with self.assertRaises(amend.AmendError):
            amend.run(self.db, [footnote], rbi_html.parse(self.versions["September 01, 2031"]))

    def test_entry_with_paragraphs_needs_its_version(self):
        self.assert_refused([read(FIRST)], None, "give the published version")

    def test_unknown_baseline_and_product_are_refused(self):
        e = read(FIRST)
        e["baseline"] = "CBM/DOR/1999-00/1"
        self.assert_refused([e], "June 01, 2031", "not loaded")
        e = read(FIRST)
        e["products"] = [{"product": "kites", "topic": None}]
        self.assert_refused([e], "June 01, 2031", "unknown product")

    def test_two_entries_can_share_one_published_version(self):
        latest = rbi_html.parse(self.versions["September 01, 2031"])
        first, third, second = read(FIRST), read(THIRD), read(SECOND)
        # as if no version had been published between issue and September: one version carries all three
        third["paragraphs"] = []
        out = amend.run(self.db, [first, second, third], latest)
        self.assertEqual(out["paragraphs"], ["4(2)", "5(2)(iii)", "5(3)", "5(4)"])
        self.assertEqual(self.rows("SELECT c.slug, COUNT(*) FROM change_paragraph cp JOIN change c ON c.id = cp.change_id GROUP BY c.slug ORDER BY c.slug"),
                         [(FIRST, 2), (SECOND, 2)])

    def test_endnotes_are_a_second_check(self):
        out = self.chain()
        self.assertEqual(out[0]["warnings"], ["5(3): no amendment endnote on the published version",
                                              "5(4): no amendment endnote on the published version"])
        self.assertEqual(out[1]["warnings"], ["5(4): no amendment endnote on the published version"])
        self.assertEqual(out[2]["warnings"], [])
        late = read(SECOND)
        for p in late["paragraphs"]:
            p["effective"] = "2031-09-05"
        db2 = pathlib.Path(self.dir.name) / "two.sqlite"
        load.write(db2, rbi_html.parse(self.versions["July 20, 2031"]), schema_sql=SCHEMAS)
        out = amend.run(db2, [late], rbi_html.parse(self.versions["September 01, 2031"]))
        self.assertEqual(out["warnings"], ["4(2): endnote dates differ from the entry's effective date",
                                           "5(2)(iii): endnote dates differ from the entry's effective date"])

    def test_dry_run_writes_nothing(self):
        out = self.apply(FIRST, "June 01, 2031", dry_run=True)
        self.assertEqual((out["version"], out["result"]), ("applied", "checked, not written"))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM change")[0][0], 0)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM paragraph_version")[0][0], 39)

    def test_standalone_and_restricted_circulars(self):
        load.write(self.db, load.parse_file("npci", str(npci_sample())))
        out = amend.run(self.db, [read("tidepay-oc-12"), entry.read(ENTRIES / "tidepay-oc-13-restricted.toml")])
        self.assertEqual(out["listed_only"], ["tidepay-oc-13"])
        self.assertEqual(self.rows("SELECT d.circular_number, d.type, d.access, (SELECT COUNT(*) FROM change c WHERE c.document_id = d.id) "
                                   "FROM document d WHERE d.circular_number LIKE '%OC-%' ORDER BY d.id"),
                         [("HPC/TIDE/OC-12/2026-27", "standalone", "public", 1), ("HPC/TIDE/OC-13/2026-27", "standalone", "restricted", 0)])
        self.assertEqual(self.rows("SELECT t.issued, t.comply_by, t.effective FROM timeline t"), [("2026-05-06", "2026-08-04", None)])
        self.assertEqual(self.rows("SELECT b.type, l.kind FROM document_link l JOIN document b ON b.id = l.to_document"), [("baseline", "refers to")])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM change_paragraph")[0][0], 0)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM document")[0][0], 4)      # no stub added for the loaded baseline

    def own_issue(self, **circular):
        raw = {"slug": "meridia-directions-2031", "title": "Jar rules brought together", "what_changed": "One set of Directions.",
               "circular": {"source": "rbi", "number": "CBM/DOR/2031-32/41", "title": "Another title", "issued": "2031-04-28",
                            "url": "https://example.invalid/other", "type": "baseline", **circular}}
        return entry.check(raw)

    def test_an_entry_on_a_loaded_rulebooks_own_issue(self):
        before = self.rows("SELECT * FROM document")
        amend.run(self.db, [self.own_issue()])
        self.assertEqual(self.rows("SELECT * FROM document"), before)       # the rulebook's row is left as loaded
        self.assertEqual(self.rows("SELECT d.type FROM change c JOIN document d ON d.id = c.document_id"), [("baseline",)])
        with self.assertRaisesRegex(amend.AmendError, "is a loaded baseline"):
            amend.run(self.db, [self.own_issue(type="standalone")])
        with self.assertRaisesRegex(amend.AmendError, "is not a loaded baseline"):
            amend.run(self.db, [self.own_issue(number="CBM/DOR/2031-32/999")])
        with self.assertRaisesRegex(entry.EntryError, "amends nothing"):
            entry.check({"slug": "x", "title": "x", "what_changed": "x", "amends": {"baseline": "rbi"},
                         "circular": {"source": "rbi", "number": "1", "title": "x", "type": "baseline"}})

    def test_command_line_output_has_no_document_text(self):
        page = pathlib.Path(self.dir.name) / "june.html"
        page.write_bytes(self.versions["June 01, 2031"])
        out, err = io.StringIO(), io.StringIO()
        args = ["--db", str(self.db), "--entry", str(ENTRIES / (FIRST + ".toml")), "--source", "rbi", "--file", str(page)]
        with contextlib.redirect_stdout(out):
            self.assertEqual(amend.main(args + ["--version-url", "https://example.invalid/v1"]), 0)
        got = json.loads(out.getvalue())
        self.assertEqual((got["result"], got["paragraphs"]), ("written", ["5(3)", "5(4)"]))
        self.assertNotIn("jar", out.getvalue().lower().replace("meridia-jars", ""))
        with contextlib.redirect_stderr(err):
            self.assertEqual(amend.main(["--db", str(self.db), "--entry", str(ENTRIES / (SECOND + ".toml")), "--source", "rbi", "--file", str(page)]), 1)
        self.assertIn("FAILED", err.getvalue())


class EntryTest(unittest.TestCase):
    RAW = {"slug": "x", "title": "T", "what_changed": "W",
           "circular": {"source": "rbi", "number": "N/1", "title": "C", "issued": "2031-01-02", "type": "amendment"}}

    def bad(self, word, **changes):
        raw = copy.deepcopy(self.RAW)
        raw.update(changes)
        with self.assertRaises(entry.EntryError) as cm:
            entry.check(raw)
        self.assertIn(word, str(cm.exception))

    def test_sample_entries_read(self):
        for path in sorted(ENTRIES.glob("*.toml")):
            self.assertTrue(entry.read(path)["slug"], path.name)
        e = read(SECOND)
        self.assertEqual(e["timeline"]["issued"], "2031-07-10")                 # taken from the circular
        self.assertEqual([p["effective"] for p in e["paragraphs"]], ["2031-09-01"] * 2)

    def test_shape_errors(self):
        self.bad("slug", slug="")
        self.bad("what_changed", what_changed="")
        self.bad("ISO date", timeline={"effective": "1 Sep 2031"})
        self.bad("unknown timeline field", timeline={"complyby": "2031-09-01"})
        self.bad("operation", paragraphs=[{"id": "4(2)", "operation": "replace"}], amends={"baseline": "B"}, timeline={"effective": "2031-09-01"})
        self.bad("no effective date", paragraphs=[{"id": "4(2)", "operation": "insert"}], amends={"baseline": "B"})
        self.bad("no baseline", paragraphs=[{"id": "4(2)", "operation": "insert"}], timeline={"effective": "2031-09-01"})
        self.bad("named twice", paragraphs=[{"id": "4(2)", "operation": "insert"}] * 2, amends={"baseline": "B"}, timeline={"effective": "2031-09-01"})
        self.bad("link kind", links=[{"kind": "see", "source": "rbi", "number": "N/2"}])
        self.bad("without content", circular=dict(self.RAW["circular"], access="restricted"))

    def test_status_follows_the_dates(self):
        t = {"issued": "2031-07-10", "effective": "2031-09-01", "expires": "2031-09-30"}
        self.assertEqual([entry.status(t, d) for d in ("2031-08-31", "2031-09-01", "2031-09-30", "2031-10-01")],
                         ["upcoming", "in force", "in force", "expired"])
        self.assertEqual(entry.status({"draft": "2031-05-02"}, "2031-06-01"), "draft")
        self.assertEqual(entry.status({"issued": "2031-07-10"}, "2031-07-10"), "in force")


if __name__ == "__main__":
    unittest.main()
