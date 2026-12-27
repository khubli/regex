"""RBI's consolidated payments Directions, against two invented Meridia samples, one for each layout.

Cases: dotted paragraphs with and without a trailing dot, as heading lines and not; "a)", "(i)" and "A."
items; a section with items and no dotted paragraph; "(i)" as a letter and "i." as a roman numeral; a
covering letter; a captioned table that belongs to the section; footnotes; a gap that fails the checks;
the other samples, which are left to the usual parser.
"""
import re
import unittest

import bs4

from regex_job import checks, rbi_fema, rbi_html, rbi_payments
from tests.util import SAMPLES

OPERATOR = SAMPLES / "meridia-lantern-operator-directions.html"
TOKEN = SAMPLES / "meridia-lantern-token-directions.html"


def layout(path):
    body = rbi_html._body(bs4.BeautifulSoup(path.read_bytes(), "lxml"))
    if rbi_fema.is_fema(body):          # asked first, as rbi_html.parse does
        return None
    children = list(body.children)
    return rbi_payments.layout(children[rbi_html._cover_end(children):], rbi_html._is_head, rbi_html._plain_text)


class LayoutTest(unittest.TestCase):
    def test_only_the_payments_directions_are_taken(self):
        got = {p.name: layout(p) for p in SAMPLES.glob("meridia-*.html")}
        self.assertEqual({k: v for k, v in got.items() if v}, {OPERATOR.name: "decimal", TOKEN.name: "lettered"})


class DecimalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_html.parse(OPERATOR.read_bytes())

    def test_ids_in_order_and_checks_pass(self):
        checks.run(self.doc)
        self.assertEqual([u.id for u in self.doc.units], [
            "1", "1.1", "2", "2.1", "2.2", "3", "3.1", "3.1(a)", "3.1(b)", "3.1(b)(i)", "3.1(b)(ii)", "3.1(b)(ii)(A)",
            "3.1(b)(ii)(B)", "3.1(c)", "3.2", "3.3", "4", "4.1", "4.2", "4.2(a)", "4.2(b)", "4.2(b)(i)", "4.2(b)(ii)",
            "5", "5(a)", "5(b)", "6", "6.1"])

    def test_metadata(self):
        self.assertEqual((self.doc.number, self.doc.issued, self.doc.version_label), ("CBM/DPS/2032-33/91", "2032-04-09", "as issued"))
        self.assertEqual(self.doc.title, "Central Bank of Meridia (Lamp Payments - Operators) Directions, 2032")

    def test_parents_headings_and_text(self):
        u = self.doc.unit("3.1(b)(ii)(A)")
        self.assertEqual((u.parent, u.level, u.heading), ("3.1(b)(ii)", 5, "Chapter II - Running a network / A. On land"))
        self.assertEqual(self.doc.unit("4.1").heading, "Chapter II - Running a network / B. At sea")
        self.assertEqual(self.doc.unit("6").heading, "Chapter III - Repeal")
        self.assertEqual(self.doc.unit("3").text.split("\n"), ["Outsourcing by lamp operators", "So that lamps stay lit, the following is laid down -"])
        self.assertEqual(self.doc.unit("4.1").text, "Small boats\nOne lamp at the bow.")

    def test_a_captioned_table_belongs_to_the_section(self):
        self.assertEqual(self.doc.unit("3").tables[0][2], ["Harbour", "1 hour"])
        self.assertEqual((self.doc.unit("3.3").tables, len(self.doc.unit("6").tables)), ([], 1))

    def test_footnote_and_exclusions(self):
        self.assertEqual([f.text for f in self.doc.unit("3.1(c)").footnotes], ["A lamp is lit when it can be seen from the harbour wall."])
        self.assertEqual([e[0] for e in self.doc.excluded], ["table of contents", "signature"])
        self.assertEqual((self.doc.endnotes, self.doc.notes), ([], []))

    def test_a_missing_paragraph_fails_the_checks(self):
        page = re.sub(r"<p>3\.2\..*?</p>\n", "", OPERATOR.read_text(encoding="utf-8"))
        with self.assertRaisesRegex(checks.CheckError, "children of 3 not consecutive: 1, 3"):
            checks.run(rbi_html.parse(page))

    def test_an_updated_version_keeps_its_history_apart(self):
        page = OPERATOR.read_text(encoding="utf-8").replace("Directions, 2032</p>\n<table", "Directions, 2032 (Updated as on May 02, 2032)</p>\n<table")
        page = page.replace("<p>6. With", '<p><sup>1</sup> [5A. An operator shall keep a log.]</p>\n<p>6. With').replace("every lamp.<sup>1</sup>", "every lamp.")
        doc = rbi_html.parse(page)
        checks.run(doc)
        self.assertEqual((doc.version_label, doc.unit("5A").marker), ("May 02, 2032", "[5A. "))
        self.assertEqual([n[0] for n in doc.endnotes], ["5A"])


class LetteredTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_html.parse(TOKEN.read_bytes())

    def test_ids_in_order_and_checks_pass(self):
        checks.run(self.doc)
        self.assertEqual([u.id for u in self.doc.units],
                         ["A", "A(a)", "B"] + ["B(%s)" % c for c in "abcdefghij"] + ["C", "C(a)", "C(a)(i)", "C(a)(ii)", "C(b)", "D", "D(a)"])

    def test_the_covering_letter_is_left_out(self):
        self.assertEqual((self.doc.number, self.doc.issued), ("CBM/DPS/2031-32/99", "2032-03-12"))
        self.assertEqual([e[0] for e in self.doc.excluded], ["covering letter", "table of contents"])
        self.assertFalse(any("brought together" in u.text for u in self.doc.units))

    def test_text_table_and_footnote_of_a_section(self):
        c = self.doc.unit("C")
        self.assertEqual(c.text, "Striking tokens\nTokens are struck by the guild alone.")
        self.assertEqual((c.tables, [f.mark for f in c.footnotes]), ([[["Metal", "Worth"], ["Tin", "1"]]], ["1"]))
        self.assertEqual(c.heading, "Chapter II - Tokens")


if __name__ == "__main__":
    unittest.main()
