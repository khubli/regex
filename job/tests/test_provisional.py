"""Old and new text at issue: a model places lines, code copies, checks and applies them, and the
regulator's own version takes their place. The circulars are invented and written here.

Cases: whole paragraphs, footnotes and phrases; inserted paragraphs with their items, section heading
and place; quotation marks and numbers around the text; a table; a line that belongs to no paragraph;
answers that are refused, asked for once more, or left awaiting; a delete; the file read back; a file
that no longer fits; the regulator's version agreeing and differing; and the nightly run end to end.
"""
import contextlib
import copy
import json
import pathlib
import sqlite3
import tempfile
import tomllib
import unittest
from unittest import mock

from regex_job import amend, entry, instance, llm, load, provisional, rbi_html, reader, sources
from tests import test_instance
from tests.util import ENTRIES, SCHEMAS, rbi_versions

BULK = "A bank may pay a different rate on a bulk jar that carries a higher run-off weight."
RATES = "The rates on offer shall be the same at every branch and shall be shown on the bank’s website before a jar is opened."
SECOND = """CBM/2031-32/77
Lantern Banks (Interest on Savings Jars) Second Amendment Directions, 2031
2. These Directions shall come into effect from September 1, 2031.
3. The Directions shall be modified as under:
(1) Paragraph 4(2) shall be substituted by the following, namely:
“(2) %s”
(2) The following sub-paragraph shall be inserted after sub-paragraph 5(2)(ii), namely:
“5(2)(iii) %s”
(Harbour Master) Chief General Manager""" % (RATES, BULK)


def op(pid, how, lines=None, **kw):
    return dict({"id": pid, "how": how, "lines": lines, "starts_with": None, "ends_with": None, "footnotes": None,
                 "replaces_mark": None, "phrases": None, "after": None, "clause": None, "why": None}, **kw)


def answers(*replies):
    return llm.Fake([{"operations": ops} for ops in replies])


SECOND_OPS = [op("4(2)", "whole", [[6, 6]], clause="3(1)"), op("5(2)(iii)", "whole", [[8, 8]], after="5(2)(ii)", clause="3(2)")]


def awaiting(slug, *paras, effective=None):
    """A sample entry with its paragraphs still to come: (id, operation) pairs, or its own."""
    e = copy.deepcopy(entry.read(ENTRIES / (slug + ".toml")))
    own = e["awaiting"] or e["paragraphs"]
    blank = dict(own[0], scope=None)
    e["awaiting"] = [dict(blank, id=i, operation=o, effective=effective or blank["effective"]) for i, o in paras] or own
    e["paragraphs"] = []
    return e


class Base(unittest.TestCase):
    """The deposit-like sample as it stands after its first and third amendments, the second still to come."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = pathlib.Path(tmp.name) / "regex.sqlite"
        self.versions = rbi_versions()
        labels = list(self.versions)
        load.write(self.db, rbi_html.parse(self.versions[labels[0]]), schema_sql=SCHEMAS)
        for name, label in (("amendment", labels[1]), ("third-amendment", labels[2])):
            amend.run(self.db, [entry.read(ENTRIES / ("meridia-jars-%s-2031.toml" % name))], rbi_html.parse(self.versions[label]))
        self.published = self.versions[labels[3]]

    @contextlib.contextmanager
    def con(self):
        con = sqlite3.connect(self.db)
        try:
            yield con
        finally:
            con.close()

    def q(self, sql, *args):
        with self.con() as con:
            return con.execute(sql, args).fetchall()

    def extract(self, e, text, *replies):
        amend.run(self.db, [e])
        provider = answers(*replies)
        with self.con() as con:
            return provisional.extract(provider, con, e, text), provider

    def apply(self, e, p):
        amend.run(self.db, [e])
        with self.con() as con:
            return provisional.apply(con, e, provisional.check(tomllib.loads(provisional.to_toml(p))))

    def text(self, pid):
        return self.q("SELECT v.text, v.valid_from, v.origin, v.verify_state FROM paragraph_version v JOIN paragraph p "
                      "ON p.id = v.paragraph_id WHERE p.para_id = ? AND v.valid_to IS NULL", pid)


class ReadAtIssueTest(Base):
    def test_read_applied_then_replaced_by_the_regulators_version(self):
        e = awaiting("meridia-jars-second-amendment-2031")
        p, provider = self.extract(e, SECOND, SECOND_OPS)
        self.assertEqual(len(provider.calls), 1)
        self.assertIn("L6: “(2) " + RATES, provider.calls[0][0])
        self.assertIn("- 5(2)(iii): inserted", provider.calls[0][0])
        self.assertEqual((p["left"], p["flags"]), ([], []))
        self.assertEqual(self.apply(e, p), {"applied": ["4(2)", "5(2)(iii)"], "skipped": {}})
        self.assertEqual(self.text("4(2)"), [(RATES, "2031-09-01", "extracted", "provisional")])
        self.assertEqual(self.text("5(2)(iii)"), [(BULK, "2031-09-01", "extracted", "provisional")])
        # the old text runs up to that day, the new paragraph sits after 5(2)(ii), under 5(2)
        self.assertEqual(self.q("SELECT count(*) FROM paragraph_version v JOIN paragraph p ON p.id = v.paragraph_id "
                                "WHERE p.para_id = '4(2)' AND v.valid_to = '2031-09-01'"), [(1,)])
        order = [r[0] for r in self.q("SELECT para_id FROM paragraph ORDER BY position")]
        self.assertEqual(order[order.index("5(2)(iii)") - 1], "5(2)(ii)")
        self.assertEqual(self.q("SELECT count(DISTINCT position), count(*) FROM paragraph"), [(len(order), len(order))])
        self.assertEqual(self.q("SELECT u.para_id FROM paragraph p JOIN paragraph u ON u.id = p.parent_id WHERE p.para_id = '5(2)(iii)'"),
                         [("5(2)",)])
        self.assertEqual(self.q("SELECT count(*) FROM change_awaiting"), [(2,)])      # it still awaits the regulator

        out = amend.run(self.db, [entry.read(ENTRIES / "meridia-jars-second-amendment-2031.toml")], rbi_html.parse(self.published))
        self.assertEqual(out["provisional"], {"same": ["4(2)", "5(2)(iii)"], "differs": []})
        self.assertEqual(self.q("SELECT count(*) FROM paragraph_version WHERE verify_state = 'provisional'"), [(0,)])
        self.assertEqual(self.q("SELECT count(*) FROM change_awaiting"), [(0,)])
        self.assertEqual(self.text("4(2)")[0][2:], self.q("SELECT origin, verify_state FROM paragraph_version LIMIT 1")[0])

    def test_the_result_is_the_same_as_if_it_had_never_been_read(self):
        hand = entry.read(ENTRIES / "meridia-jars-second-amendment-2031.toml")
        rows = ("SELECT p.para_id, p.position, v.text, v.valid_from, v.valid_to, v.origin, v.verify_state FROM paragraph p "
                "LEFT JOIN paragraph_version v ON v.paragraph_id = p.id ORDER BY p.position, v.valid_from")
        plain = self.db.read_bytes()
        amend.run(self.db, [hand], rbi_html.parse(self.published))
        want = self.q(rows)
        self.db.write_bytes(plain)
        e = awaiting("meridia-jars-second-amendment-2031")
        self.apply(e, self.extract(e, SECOND, SECOND_OPS)[0])
        amend.run(self.db, [hand], rbi_html.parse(self.published))
        self.assertEqual(self.q(rows), want)

    def test_text_the_regulator_words_differently_is_named(self):
        e = awaiting("meridia-jars-second-amendment-2031")
        p, _ = self.extract(e, SECOND.replace("before a jar is opened", "before a jar is closed"), SECOND_OPS)
        self.apply(e, p)
        out = amend.run(self.db, [entry.read(ENTRIES / "meridia-jars-second-amendment-2031.toml")], rbi_html.parse(self.published))
        self.assertEqual(out["provisional"], {"same": ["5(2)(iii)"], "differs": ["4(2)"]})
        self.assertEqual(self.text("4(2)")[0][0], RATES)

    def test_phrases_and_footnotes(self):
        e = awaiting("meridia-jars-fourth-amendment-2031", ("5(3)", "substitute"), ("5(4)", "substitute"))
        text = ("In paragraph 5(3) the words “August 15, 2031” shall be substituted with “August 31, 2031”.\n"
                "The footnote to paragraph 5(4) shall be substituted.\n[footnote] [^7] The ceiling is back from October 1, 2031.")
        p, _ = self.extract(e, text, [
            op("5(3)", "phrases", phrases=[{"find": "August 15, 2031", "replace": "August 31, 2031", "everywhere": False}]),
            op("5(4)", "footnote", footnotes=[3], replaces_mark="2")])
        self.assertEqual(self.apply(e, p)["skipped"], {})
        notes = {r[0]: json.loads(r[1]) for r in self.q(
            "SELECT p.para_id, v.footnotes FROM paragraph_version v JOIN paragraph p ON p.id = v.paragraph_id WHERE v.verify_state = 'provisional'")}
        self.assertTrue(notes["5(3)"][0]["text"].endswith("until August 31, 2031."))
        self.assertEqual(notes["5(4)"], [{"mark": "7", "text": "The ceiling is back from October 1, 2031."}])
        self.assertEqual(self.q("SELECT p.para_id, cp.scope FROM change_paragraph cp JOIN paragraph p ON p.id = cp.paragraph_id "
                                "JOIN paragraph_version v ON v.id = cp.version_after WHERE v.verify_state = 'provisional' ORDER BY 1"),
                         [("5(3)", "footnote"), ("5(4)", "footnote")])

    def test_inserted_paragraphs_keep_their_items_heading_and_order(self):
        e = awaiting("meridia-jars-fourth-amendment-2031", ("6A", "insert"), ("6B", "insert"))
        text = ("The following shall be inserted after paragraph 6(2), namely:\n“C. Lost Jars\nC.1 Policy\n6A . A bank shall:\n"
                "(1) search for a lost jar; and\n(2) tell its owner.\n| Jar | Days |\n| Small | 3 |\n6B. A found jar keeps its “first” rate.”")
        p, _ = self.extract(e, text, [op("6A", "whole", [[4, 8]], after="6"), op("6B", "whole", [[9, 9]], after="6A")])
        self.assertEqual((p["left"], p["flags"]), ([], []))
        self.apply(e, p)
        self.assertEqual(self.text("6A")[0][0], "A bank shall:\n(1) search for a lost jar; and\n(2) tell its owner.")
        self.assertEqual(self.text("6B")[0][0], "A found jar keeps its “first” rate.")
        self.assertEqual(self.q("SELECT v.tables FROM paragraph_version v JOIN paragraph p ON p.id = v.paragraph_id WHERE p.para_id = '6A'"),
                         [(json.dumps([[["Jar", "Days"], ["Small", "3"]]]),)])
        order = [r[0] for r in self.q("SELECT para_id FROM paragraph ORDER BY position")]
        at = order.index("6A")
        self.assertEqual(order[at - 1:at + 3], ["6(2)", "6A", "6B", "S1(i)"])     # after 6 means after all of it
        self.assertIn("C.1 Policy", self.q("SELECT heading FROM paragraph WHERE para_id = '6A'")[0][0])

    def test_items_under_an_inserted_paragraph_belong_to_the_entry_that_names_it(self):
        base = rbi_html.parse(self.published)
        found = {u.id: None for u in base.units if u.id in ("4(1)", "4(1)(i)", "4(1)(ii)", "4(2)")}
        diff = {i: type("C", (), {"id": i, "operation": "insert"})() for i in found}
        named = {"4(1)": {"id": "4(1)", "operation": "insert", "clause": "3", "scope": None, "effective": "2031-09-01"}}
        got = amend._with_items(diff, named, base)
        self.assertEqual(sorted(got), ["4(1)", "4(1)(i)", "4(1)(ii)"])            # 4(2) stays unnamed: still refused

    def test_a_deleted_paragraph_needs_no_model(self):
        e = awaiting("meridia-jars-fourth-amendment-2031", ("4(4)", "delete"))
        p, provider = self.extract(e, "Paragraph 4(4) shall be deleted.")
        self.assertEqual(provider.calls, [])
        self.apply(e, p)
        self.assertEqual(self.text("4(4)"), [])
        self.assertEqual(self.q("SELECT cp.operation, cp.version_after, v.valid_to FROM change_paragraph cp JOIN paragraph_version v "
                                "ON v.id = cp.version_before JOIN paragraph p ON p.id = cp.paragraph_id WHERE p.para_id = '4(4)'"),
                         [("delete", None, "2031-10-01")])


class RefusedTest(Base):
    def refused(self, *ops, text=SECOND, paras=()):
        """What code says of an answer given twice, by paragraph."""
        e = awaiting("meridia-jars-second-amendment-2031", *paras)
        good = SECOND_OPS[0] if "5(2)(iii)" in {o["id"] for o in ops} else SECOND_OPS[1]
        p, provider = self.extract(e, text, [good, *ops], [good, *ops])
        self.assertEqual(len(provider.calls), 2)
        return {x["id"]: x["why"] for x in p["left"]}

    def test_reasons(self):
        for bad, why in (
            (op("4(2)", "whole", [[5, 60]]), "are not in the circular"),
            (op("4(2)", "whole", None), "no lines are given"),
            (op("4(2)", "whole", [[8, 8]]), "is given to 5(2)(iii) too"),
            (op("4(2)", "whole", [[6, 6]], starts_with="nowhere"), "starts_with is not in line 6"),
            (op("4(2)", "unclear", why="two readings"), "not clear from the circular: two readings"),
            (op("4(2)", "footnote", footnotes=[6]), "line 6 is not a footnote"),
            (op("4(2)", "phrases", phrases=[{"find": "every branch", "replace": "a moonlit branch", "everywhere": False}]),
             "the words put in are not in the circular"),
            (op("4(2)", "phrases", phrases=[{"find": "every harbour", "replace": "every branch", "everywhere": False}]),
             "the words to replace are not in the current text"),
        ):
            with self.subTest(why=why):
                self.assertIn(why, self.refused(bad)["4(2)"])

    def test_an_insert_needs_its_number_and_a_place(self):
        for bad, why in ((op("5(2)(iii)", "whole", [[7, 7]], after="5(2)(ii)"), "does not start with its number"),
                         (op("5(2)(iii)", "whole", [[8, 8]], after="5(9)"), "not in the baseline"),
                         (op("5(2)(iii)", "whole", [[8, 8]], after="4(1)"), "not at its level")):
            with self.subTest(why=why):
                self.assertIn(why, self.refused(bad)["5(2)(iii)"])

    def test_an_insert_after_a_refused_one_is_refused_with_it(self):
        e = awaiting("meridia-jars-fourth-amendment-2031", ("6A", "insert"), ("6B", "insert"), ("4(4)", "substitute"))
        text = "After paragraph 6 the following shall be inserted:\n6A. Lost jars.\n6B. Found jars.\n4(4) Rates may be bargained over."
        ops = [op("6A", "whole", [[2, 2]], after="60"), op("6B", "whole", [[3, 3]], after="6A"), op("4(4)", "whole", [[4, 4]])]
        p, _ = self.extract(e, text, ops, ops)
        self.assertEqual([o["id"] for o in p["operations"]], ["4(4)"])
        self.assertEqual({x["id"]: x["why"] for x in p["left"]}, {
            "6A": "the paragraph it comes after is not in the baseline", "6B": "it comes after 6A, which was refused"})

    def test_a_refused_answer_is_asked_for_once_more(self):
        e = awaiting("meridia-jars-second-amendment-2031")
        p, provider = self.extract(e, SECOND, [op("4(2)", "whole", [[6, 60]]), SECOND_OPS[1]], SECOND_OPS)
        self.assertIn("4(2): lines 6 to 60 are not in the circular", provider.calls[1][0])
        self.assertEqual((p["left"], len(p["operations"])), ([], 2))

    def test_a_paragraph_left_out_stays_awaiting_and_the_rest_apply(self):
        e = awaiting("meridia-jars-second-amendment-2031")
        p, _ = self.extract(e, SECOND, [SECOND_OPS[0]], [SECOND_OPS[0]])
        self.assertEqual(p["left"], [{"id": "5(2)(iii)", "why": "no operation was given for it"}])
        self.assertEqual(self.apply(e, p)["applied"], ["4(2)"])
        with self.assertRaisesRegex(provisional.ProvisionalError, "no operation was given"):
            self.extract(e, SECOND, [], [])

    def test_a_line_that_belongs_to_no_paragraph_is_flagged(self):
        e = awaiting("meridia-jars-second-amendment-2031")
        text = SECOND.replace("”\n(2) The", "\nProvided that a village jar may differ.”\n(2) The")
        ops = [SECOND_OPS[0], op("5(2)(iii)", "whole", [[9, 9]], after="5(2)(ii)")]
        p, _ = self.extract(e, text, ops, ops)
        self.assertEqual(p["flags"], ["line 7 of the circular belongs to no paragraph"])

    def test_a_table_alone_does_not_replace_a_paragraph_with_words(self):
        text = "Paragraph 4(2) shall be amended as under:\n| Jar | Rate |\n| Small | 3% |\n“5(2)(iii) " + BULK + "”"
        e = awaiting("meridia-jars-second-amendment-2031")
        ops = [op("4(2)", "whole", [[2, 3]]), op("5(2)(iii)", "whole", [[4, 4]], after="5(2)(ii)")]
        p, _ = self.extract(e, text, ops, ops)
        self.assertIn("only its table", p["left"][0]["why"])

    def test_a_file_that_no_longer_fits_is_skipped_not_forced(self):
        e = awaiting("meridia-jars-fourth-amendment-2031", ("4(2)", "substitute"))
        p = {"slug": e["slug"], "operations": [{"id": "4(2)", "how": "phrases", "phrases": [{"find": "gone", "replace": "here"}]},
                                               {"id": "9", "how": "delete"}]}
        before = self.text("4(2)")
        out = self.apply(e, p)
        self.assertEqual(out["applied"], [])
        self.assertEqual(sorted(out["skipped"]), ["4(2)", "9"])
        self.assertEqual(self.text("4(2)"), before)

    def test_the_files_shape_is_checked(self):
        for text, why in (("", "slug"), ('slug = "x"\nreview_state = "fine"', "review_state"),
                          ('slug = "x"\n[[operation]]\nid = "1"\nhow = "maybe"', "how"),
                          ('slug = "x"\n[[operation]]\nid = "1"\nhow = "whole"', "needs text or tables"),
                          ('slug = "x"\n' + '[[operation]]\nid = "1"\nhow = "delete"\n' * 2, "two operations")):
            with self.subTest(why=why), self.assertRaisesRegex(provisional.ProvisionalError, why):
                provisional.check(tomllib.loads(text))

    def test_quotes_and_numbers(self):
        for raw, pid, want in (("“(2) Jars.”", "4(2)", "Jars."), ("4(2) Jars.”;", "4(2)", "Jars."), ("85A . Jars", "85A", "Jars"),
                               ("4 (10.1A) “Dark jar” means one", "4(10.1A)", "“Dark jar” means one"),
                               ("He said “no jars”", "4(2)", "He said “no jars”")):
            self.assertEqual(provisional._unquote(provisional._unnumber(raw, pid)[0]), want)


class Placing(llm.Fake):
    """Places lines and can do nothing else, so the run's other drafting fails as if the model were down."""

    def raw(self, prompt, files):
        if "\nL1: " not in prompt:
            raise llm.LLMError("only places lines")
        return super().raw(prompt, files)


class NightlyProvisionalTest(unittest.TestCase):
    """The nightly run writes provisional/rbi/<entry>, the build applies it, and RBI's version takes its place."""
    ENTRY = "meridia-jars-fourth-amendment-2031.toml"
    NEW = "The rate on a savings jar shall be shown at the counter and on the bank's website before the jar is opened."
    ANSWER = [op("4(2)", "whole", [[7, 7]], starts_with='"(2) The rate', clause="2")]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.inst = test_instance.make_instance(tmp.name)
        self.inst.config_path.write_text(self.inst.config_path.read_text().replace(
            'url = "https://example.invalid/cbm/41"\n', 'url = "https://example.invalid/cbm/41"\npage = "https://example.invalid/page/41"\n'))
        self.inst = instance.Instance(self.inst.root)
        self.entry = self.inst.entries / "rbi" / self.ENTRY              # one paragraph, from a notification page
        self.entry.write_text(self.entry.read_text().replace(
            '"https://example.invalid/cbm/91"', '"https://example.invalid/Scripts/NotificationUser.aspx?Id=9102&Mode=0"')
            .split('\n[[awaiting]]\nid = "5(4)"')[0] + "\n")
        self.file = self.inst.provisional / "rbi" / self.ENTRY
        self.page = rbi_versions()["September 01, 2031"]
        real = sources.Fetcher

        def sites(req, timeout):
            if req.full_url == "https://example.invalid/page/41":
                return test_instance.FakeResponse(self.page)
            return test_instance.fake_sites(req, timeout)
        for patch in (mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=sites, sleep=lambda s: None))),
                      mock.patch.object(reader, "today_in_india", lambda: "2031-08-15")):
            patch.start()
            self.addCleanup(patch.stop)

    run_reader = test_instance.NightlyTest.run_reader

    def night(self, *replies):
        instance.build(self.inst)
        provider = Placing([{"operations": ops} for ops in replies])
        with mock.patch.object(llm, "from_env", lambda env=None: provider):
            _, _, report = self.run_reader(no_draft=False)
        return report, provider

    def current(self):
        con = sqlite3.connect(self.inst.db)
        try:
            return con.execute("SELECT v.text, v.verify_state FROM paragraph_version v JOIN paragraph p ON p.id = v.paragraph_id JOIN "
                               "document d ON d.id = p.document_id WHERE p.para_id = '4(2)' AND d.circular_number = 'CBM/DOR/2031-32/41' "
                               "AND v.valid_to IS NULL").fetchone()
        finally:
            con.close()

    def test_read_once_then_replaced_when_the_regulator_publishes(self):
        report, provider = self.night(self.ANSWER)
        self.assertEqual(report["provisional"], [{"entry": "rbi/" + self.ENTRY, "paragraphs": ["4(2)"], "left": {}, "flags": []}])
        p = provisional.read(self.file)
        self.assertEqual((p["read"], p["model"], p["operations"][0]["text"]), ("2031-08-15", "fake-1", self.NEW))
        self.assertEqual(p["operations"][0]["footnotes"], [{"mark": "1", "text": "The website must show the rate in the first screen."}])
        report, provider = self.night()                                    # built with it; not read again
        self.assertEqual((provider.calls, report["provisional"]), ([], []))
        self.assertEqual(self.current(), (self.NEW, "provisional"))

        old = "The rates on offer shall be the same at every branch and shall be shown on the bank’s website before a jar is opened."
        self.assertIn(old, self.page.decode())
        self.page = self.page.decode().replace(old, "The rate on a jar shall be shown at the counter.").replace(
            "(Updated as on September 01, 2031)", "(Updated as on October 01, 2031)").encode()
        report, _ = self.night()
        version = report["versions"][0]
        self.assertEqual((version["result"], version["provisional"]), ("applied", {"same": [], "differs": ["4(2)"]}))
        self.assertFalse(self.file.exists())
        self.assertIn("words these differently from the circular: 4(2)", self.entry.read_text().splitlines()[0])
        instance.build(self.inst)
        self.assertEqual(self.current(), ("The rate on a jar shall be shown at the counter.", "verified"))

    def test_one_that_cannot_be_read_alerts_on_its_last_night(self):
        bad = [op("4(2)", "unclear", why="no text")]
        mine = lambda r: [a for a in r["alerts"] if a.startswith("provisional/")]
        for night in (1, 2, 3):
            report, _ = self.night(bad, bad)
            self.assertEqual(len(mine(report)), 1 if night == 3 else 0, night)
            self.assertFalse(self.file.exists())
        report, provider = self.night(bad)
        self.assertEqual((provider.calls, mine(report)), ([], []))

    def test_a_file_that_no_longer_fits_is_read_again_unless_a_person_corrected_it(self):
        self.file.parent.mkdir(parents=True)
        text = 'slug = "meridia-jars-fourth-amendment-2031"\nreview_state = "%s"\n[[operation]]\nid = "4(2)"\nhow = "phrases"\n' \
               'phrases = [{ find = "gone", replace = "here" }]\n'
        self.file.write_text(text % "corrected")
        report, provider = self.night(self.ANSWER)
        self.assertEqual(provider.calls, [])
        self.assertIn("no longer fits the text it changes (4(2))", " ".join(report["alerts"]))
        self.assertEqual(self.file.read_text(), text % "corrected")
        report, _ = self.night()                                           # said once
        self.assertNotIn("no longer fits", " ".join(report["alerts"]))
        self.file.write_text(text % "ai_extracted")
        report, _ = self.night(self.ANSWER)
        self.assertEqual(report["provisional"][0]["paragraphs"], ["4(2)"])
        self.assertEqual(provisional.read(self.file)["operations"][0]["text"], self.NEW)


if __name__ == "__main__":
    unittest.main()
