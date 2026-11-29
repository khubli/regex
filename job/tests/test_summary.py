"""Rule summaries: reading the file, the code checks, staleness and drafting, over the demo database."""
import importlib.util
import pathlib
import sqlite3
import tempfile
import tomllib
import unittest

from regex_job import llm, summary, topics
from tests.util import SAMPLES

spec = importlib.util.spec_from_file_location("make_demo_db", SAMPLES / "make_demo_db.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)
TODAY = demo.TODAY
TERM = SAMPLES / "summaries" / "term-deposits.toml"


def one(topic: str, lines: list, product="casa", **kw) -> dict:
    t = {"name": topic, "baseline": "rbi", "review_state": "hand_written", "line": [{"text": x, "cites": c} for x, c in lines]}
    t.update(kw)
    return summary.parse({"product": product, "topic": [t]})


class SummaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.db = demo.make(pathlib.Path(cls.dir.name) / "regex.sqlite")

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def setUp(self):
        self.con = sqlite3.connect(self.db)

    def tearDown(self):
        self.con.close()

    def test_samples_load_every_line(self):
        n = self.con.execute("SELECT count(*) FROM rule_summary").fetchone()[0]
        lines = sum(len(t["lines"]) for f in (SAMPLES / "summaries").glob("*.toml") for t in summary.read(f)["topics"])
        self.assertEqual(n, lines)
        cites = self.con.execute("SELECT p.para_id, c.against FROM rule_summary_cite c JOIN paragraph p ON p.id = c.paragraph_id "
                                 "JOIN rule_summary s ON s.id = c.summary_id JOIN topic t ON t.id = s.topic_id "
                                 "WHERE t.name = 'who may open an account' ORDER BY c.position").fetchall()
        self.assertEqual([c[0] for c in cites], ["6(2)", "S1(i)", "S1(ii)", "S1(iii)"])
        self.assertTrue(all(c[1] for c in cites))

    def test_resolve_matches_the_map(self):
        doc = summary.baseline(self.con, "rbi")[0]
        got = topics.resolve(self.con, doc)
        self.assertEqual(got["4(1)(ii)"], (["term deposits"], "penalties"))
        self.assertEqual(sorted(got["4(4)"][0]), ["casa", "term deposits"])      # inherits the document's two
        self.assertEqual(got["4(3)(i)"], (["term deposits"], "interest rates"))  # under the rule on 4(3)
        self.assertEqual(got["S1(ii)"], (["casa"], "who may open an account"))

    def test_lines_that_cannot_be_traced_are_dropped(self):
        s = one("interest rates", [
            ("Fine.", ["4(4)"]),
            ("No cite.", []),
            ("Not a paragraph.", ["99"]),
            ("Not in force yet.", ["5(2)(iii)"]),                    # from 1 September 2031
            ("Term deposits only.", ["4(3)(i)"]),                     # mapped to term deposits, not casa
        ])
        out = summary.write(self.con, s, on=TODAY)
        self.assertEqual(out["lines"], 1)
        reasons = [d["reason"] for d in out["dropped"]]
        self.assertEqual(len(reasons), 4)
        self.assertIn("cites no paragraph", reasons)
        self.assertTrue(any("not a paragraph" in r for r in reasons))
        self.assertTrue(any("not in force" in r for r in reasons))
        self.assertTrue(any("does not give to casa" in r for r in reasons))
        self.addCleanup(lambda: summary.write(self.db, summary.read(SAMPLES / "summaries" / "casa.toml"), on=TODAY))

    def test_unknown_topic_or_baseline_is_dropped_and_product_refused(self):
        out = summary.write(self.con, one("pensions", [("x", ["4(4)"])]), on=TODAY)
        self.assertEqual(out["lines"], 0)
        self.assertIn("no topic map names", out["dropped"][0]["reason"])
        with self.assertRaisesRegex(summary.SummaryError, "not in the taxonomy"):
            summary.write(self.con, one("interest rates", [("x", ["4(4)"])], product="deposits"), on=TODAY)
        self.addCleanup(lambda: summary.write(self.db, summary.read(SAMPLES / "summaries" / "casa.toml"), on=TODAY))

    def test_topic_names_keep_their_case(self):
        # Maps name topics as written ("NRE and NRO deposits"); the summary must find the same topic.
        s = summary.parse({"product": "casa", "topic": [{"name": "NRE and NRO deposits", "baseline": "rbi",
                                                         "line": [{"text": "x", "cites": ["4"]}]}]})
        self.assertEqual(s["topics"][0]["name"], "NRE and NRO deposits")

    def test_bad_files_are_refused(self):
        with self.assertRaisesRegex(summary.SummaryError, "needs provider"):
            one("interest rates", [("x", ["4(4)"])], review_state="ai_drafted")
        with self.assertRaisesRegex(summary.SummaryError, "named twice"):
            summary.parse({"product": "casa", "topic": [{"name": "a", "baseline": "rbi", "line": [{"text": "x", "cites": []}]}] * 2})
        with self.assertRaisesRegex(summary.SummaryError, "no \\[\\[topic.line\\]\\]"):
            summary.parse({"product": "casa", "topic": [{"name": "a", "baseline": "rbi"}]})

    def test_a_line_written_against_an_older_version_is_out_of_date(self):
        s = summary.read(TERM)
        doc = summary.baseline(self.con, "rbi")[0]
        force = summary.in_force(self.con, doc, TODAY)
        self.assertEqual(summary.out_of_date(s["topics"][0], force), ["5(3)"])     # changed on 20 July 2031
        self.assertEqual(summary.out_of_date(s["topics"][1], force), [])
        self.assertEqual(summary.write(self.con, s, on=TODAY)["out_of_date"], [{"topic": "interest rates", "paragraphs": ["5(3)"]}])

    def test_draft_is_checked_by_code_and_round_trips(self):
        doc = {"id": summary.baseline(self.con, "rbi")[0], "source": "rbi", "number": "CBM/DOR/2031-32/41", "title": "Meridia"}
        paras = summary.paragraphs_for(self.con, doc["id"], "term deposits", "penalties", TODAY)
        self.assertEqual([p["id"] for p in paras], ["4(1)(ii)"])
        fake = llm.Fake([{"lines": [{"text": "Early closing  charge is in the policy.", "cites": ["[4(1)(ii)]"]},
                                    {"text": "Made up.", "cites": ["5(1)"]}]}])
        t, flags = summary.draft(fake, self.con, doc, "term deposits", "penalties", TODAY)
        self.assertEqual(t["lines"], [{"text": "Early closing charge is in the policy.", "cites": ["4(1)(ii)"]}])
        self.assertEqual(len(flags), 1)
        self.assertIn("not given", flags[0])
        self.assertEqual(t["against"], {"4(1)(ii)": paras[0]["hash"][:summary.HASH]})
        prompt = fake.calls[0][0]
        self.assertIn("[4(1)(ii)]", prompt)
        self.assertIn("term deposits", prompt)
        text = summary.to_toml({"product": "term deposits", "topics": [t]}, header=["AI-drafted"])
        back = summary.parse(tomllib.loads(text))
        self.assertEqual(back["topics"][0]["lines"], t["lines"])
        self.assertEqual(back["topics"][0]["against"], t["against"])
        self.assertEqual(back["topics"][0]["written"], TODAY)

    def test_a_line_too_long_costs_only_that_line(self):
        doc = {"id": summary.baseline(self.con, "rbi")[0], "source": "rbi", "number": "n", "title": "t"}
        fake = llm.Fake([{"lines": [{"text": "Kept.", "cites": ["4(1)(ii)"]},
                                    {"text": "x" * (summary.MAX_CHARS + 1), "cites": ["4(1)(ii)"]}]}])
        t, flags = summary.draft(fake, self.con, doc, "term deposits", "penalties", TODAY)
        self.assertEqual([l["text"] for l in t["lines"]], ["Kept."])
        self.assertIn("longer than", flags[0])

    def test_a_draft_with_no_good_line_fails(self):
        doc = {"id": summary.baseline(self.con, "rbi")[0], "source": "rbi", "number": "n", "title": "t"}
        bad = {"lines": [{"text": "Made up.", "cites": ["5(1)"]}]}
        fake = llm.Fake([bad, bad])
        with self.assertRaisesRegex(summary.SummaryError, "no line survived"):
            summary.draft(fake, self.con, doc, "term deposits", "penalties", TODAY)
        self.assertIn("no usable line", fake.calls[1][0])
        fake = llm.Fake([bad, {"lines": [{"text": "Second time.", "cites": ["4(1)(ii)"]}]}])
        t, _ = summary.draft(fake, self.con, doc, "term deposits", "penalties", TODAY)
        self.assertEqual(t["lines"][0]["text"], "Second time.")

    def test_topics_for_a_product_in_document_order(self):
        doc = summary.baseline(self.con, "rbi")[0]
        self.assertEqual(summary.topics_for(self.con, doc, "casa", TODAY)[:2], ["general", "interest rates"])
        self.assertNotIn("penalties", summary.topics_for(self.con, doc, "casa", TODAY))

    def test_stamp_fills_only_missing_versions(self):
        s = one("interest rates", [("x", ["4(4)", "4(1)(i)"])], against={"4(4)": "keep"})
        self.assertEqual(summary.stamp(self.con, s, TODAY), 1)
        self.assertEqual(s["topics"][0]["against"]["4(4)"], "keep")
        self.assertEqual(len(s["topics"][0]["against"]["4(1)(i)"]), summary.HASH)


if __name__ == "__main__":
    unittest.main()
