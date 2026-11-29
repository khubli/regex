"""RBI-style Master Direction parser, against the invented Meridia sample.

Cases in the sample: number, date and title lines; a contents table; a preamble;
chapter and section headings; numbered paragraphs, sub-paragraphs and items; items
in HTML lists with no printed marker (roman and lettered); bare roman items; a
schedule; provisos, notes and explanations; a title line with its body below; a
continuation after a list; a table inside a paragraph; the regulator's numbered
footnotes; amendment endnotes with superscript markers, one before a paragraph
marker and one inside a footnote; a signature block; other tables on the page.
"""
import unittest

from regex_job import checks, rbi_html
from tests.util import RBI_SAMPLE

EXPECTED_IDS = [
    "1", "2", "3", "3(1)", "3(2)", "3(3)",
    "4", "4(1)", "4(1)(i)", "4(1)(ii)", "4(1)(iii)", "4(2)", "4(3)", "4(3)(i)", "4(3)(ii)", "4(4)",
    "5", "5(1)", "5(2)", "5(2)(i)", "5(2)(i)(a)", "5(2)(i)(b)", "5(2)(i)(c)", "5(2)(ii)", "5(2)(iii)", "5(3)", "5(4)",
    "6", "6(1)", "6(1)(i)", "6(1)(ii)", "6(2)",
    "S1(i)", "S1(ii)", "S1(iii)",
    "7", "8", "8(i)", "8(ii)", "8(iii)",
]


class RbiHtmlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = RBI_SAMPLE.read_bytes()
        cls.doc = rbi_html.parse(cls.html)

    def u(self, uid):
        unit = self.doc.unit(uid)
        self.assertIsNotNone(unit, uid)
        return unit

    def test_ids_in_order(self):
        self.assertEqual([u.id for u in self.doc.units], EXPECTED_IDS)

    def test_checks_pass(self):
        checks.run(self.doc)

    def test_metadata(self):
        self.assertEqual(self.doc.number, "CBM/DOR/2031-32/41")
        self.assertEqual(self.doc.issued, "2031-03-03")
        self.assertEqual(self.doc.title, "Central Bank of Meridia (Lantern Banks – Interest on Savings Jars) Directions, 2031")
        self.assertEqual(self.doc.version_label, "September 01, 2031")

    def test_parents_and_levels(self):
        self.assertEqual((self.u("5(2)(i)(a)").parent, self.u("5(2)(i)(a)").level), ("5(2)(i)", 4))
        self.assertEqual((self.u("4(2)").parent, self.u("4(2)").level), ("4", 2))
        self.assertIsNone(self.u("S1(ii)").parent)
        self.assertEqual(self.u("8(ii)").parent, "8")

    def test_list_items_are_numbered_by_position(self):
        self.assertEqual(self.u("4(1)(ii)").marker_source, "position")
        self.assertEqual(self.u("4(1)(ii)").text, "the charge for closing a term jar early;")
        self.assertEqual(self.u("5(2)(ii)").marker_source, "printed")

    def test_heading_context(self):
        self.assertEqual(self.u("3(1)").heading, "Chapter I - Preliminary / B. Definitions")
        self.assertEqual(self.u("S1(i)").heading, "Chapter II - Savings Jars / SCHEDULE-I")

    def test_continuations_belong_to_the_paragraph_above(self):
        self.assertEqual(self.u("2").text.split("\n")[1], "These Directions apply to every lantern bank licensed in Meridia.")
        self.assertEqual(len(self.u("5(1)").text.split("\n")), 3)                      # title, body, proviso
        self.assertTrue(self.u("6(2)").text.split("\n")[1].startswith("Explanation"))
        self.assertTrue(self.u("5(2)(ii)").text.split("\n")[1].startswith("Note:"))

    def test_continuation_after_a_list_goes_to_the_lists_parent(self):
        self.assertTrue(self.u("4(3)").text.endswith("includes a day on which the clearing house is shut."))
        self.assertEqual(self.u("4(3)(ii)").text.count("\n"), 0)
        self.assertTrue(self.u("5(2)(i)").text.split("\n")[-1].startswith("Provided that no bank"))

    def test_table_is_rows_and_cells_without_markers(self):
        table = self.u("5(4)").tables[0]
        self.assertEqual(table[0], ["Length of jar", "Ceiling"])
        self.assertEqual(table[2], ["Two years up to three years", "Overnight harbour rate plus 300 points"])

    def test_numbered_footnotes_stay_with_their_paragraph(self):
        note = self.u("5(3)").footnotes[0]
        self.assertEqual(note.mark, "1")
        self.assertTrue(note.text.startswith("The limit in this sub-paragraph is lifted"))
        self.assertTrue(note.text.endswith("until August 15, 2031."))
        self.assertEqual(self.u("5(4)").footnotes[0].mark, "2")
        self.assertTrue(self.u("5(3)").text.endswith("held at home."))

    def test_superscript_markers_are_stripped(self):
        self.assertTrue(self.u("4(2)").text.startswith("The rates on offer"))
        self.assertTrue(self.u("5(2)(iii)").text.startswith("A bank may pay"))

    def test_endnotes_are_kept_apart_and_tied_to_paragraphs(self):
        self.assertEqual([n[0] for n in self.doc.endnotes], ["4(2)", "5(2)(iii)", "5(3)"])
        everything = " ".join(u.text for u in self.doc.units)
        self.assertNotIn("Second Amendment", everything)

    def test_exclusions_are_by_rule(self):
        self.assertEqual([e[0] for e in self.doc.excluded], ["table of contents", "signature"])
        self.assertNotIn("Varga", self.u("8(iii)").text)
        self.assertNotIn("Varga", " ".join(u.text for u in self.doc.units))

    def test_nothing_is_dropped(self):
        self.assertEqual(self.doc.stats["source_key_chars"], self.doc.stats["captured_key_chars"])
        self.assertEqual(self.doc.notes, [])

    def test_missing_paragraph_fails_the_checks(self):
        broken = self.html.replace("<p>2. These Directions come into effect".encode(), "<p>These Directions come into effect".encode())
        with self.assertRaises(checks.CheckError):
            checks.run(rbi_html.parse(broken))

    def test_misnumbered_sub_paragraph_fails_the_checks(self):
        broken = self.html.replace("<p>(2) ‘Bulk Jar’".encode(), "<p>(5) ‘Bulk Jar’".encode())
        self.assertNotEqual(broken, self.html)
        with self.assertRaises(checks.CheckError):
            checks.run(rbi_html.parse(broken))

    def test_items_of_an_inline_explanation_stay_with_its_paragraph(self):
        # "Explanation: (i) ..." puts the first item on the explanation's line; (ii) and (iii) follow on
        # their own lines. They are lines of 3(2), not items of it, and the next sub-paragraph ends them.
        html = self.html.replace("<p>(3) All other words".encode(),
                                 ("<p>Explanation: (i) a jar held jointly counts once;</p>"
                                  "<p>(ii) a jar held in trust counts for the trust; and</p>"
                                  "<p>(iii) a closed jar does not count.</p>"
                                  "<p>(3) All other words").encode())
        self.assertNotEqual(html, self.html)
        doc = rbi_html.parse(html)
        checks.run(doc)
        self.assertEqual([u.id for u in doc.units], EXPECTED_IDS)
        lines = doc.unit("3(2)").text.split("\n")
        self.assertEqual([ln[:16] for ln in lines[1:]], ["Explanation: (i)", "(ii) a jar held ", "(iii) a closed j"])
        self.assertEqual(doc.stats["source_key_chars"], doc.stats["captured_key_chars"])
        # items under a paragraph's own lead-in are still items
        self.assertEqual(doc.unit("4(1)(ii)").parent, "4(1)")

    def test_not_a_master_direction_page(self):
        with self.assertRaises(ValueError):
            rbi_html.parse(b"<html><body><p>Access denied</p></body></html>")


if __name__ == "__main__":
    unittest.main()
