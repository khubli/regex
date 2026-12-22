"""NPCI-style consolidated circular parser, against the invented Tidepay sample.

Cases in the sample: a cover page laid out as a table; a version history table
and a contents page before the body; running header and footer on every page;
parts, sections, clauses and sub-clauses; an unnumbered introduction under a part
and under a section; a section with no clauses; clauses with no section heading;
clauses that are a title line and a body; lettered items; wrapped lines that begin
with something like a clause number; a footnote and its raised marker; a table
with a shaded header; a table that runs over a page break with a row split across
it; a note under a table; annexures holding tables.
"""
import unittest

from regex_job import checks, npci_pdf
from tests.util import npci_sample, npci_second_sample

EXPECTED_IDS = ["PART I", "1", "1.1", "1.2", "1.3", "1.4",
                "PART II", "2", "2.1", "2.2", "3", "3.1", "3.2", "3.2.1", "3.2.2", "3.3", "4",
                "PART III", "5", "5.1", "5.2", "A", "B"]


class NpciPdfTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = npci_pdf.parse(npci_sample())

    def u(self, uid):
        unit = self.doc.unit(uid)
        self.assertIsNotNone(unit, uid)
        return unit

    def test_ids_in_order(self):
        self.assertEqual([u.id for u in self.doc.units], EXPECTED_IDS)

    def test_checks_pass(self):
        checks.run(self.doc)

    def test_metadata_from_cover_and_header(self):
        self.assertEqual(self.doc.number, "HPC/TIDE/CC/01")
        self.assertEqual(self.doc.title, "Tidepay Consolidated Circular")
        self.assertEqual(self.doc.version_label, "1.0")
        self.assertEqual(self.doc.issued, "2026-03-04")

    def test_parents_levels_and_pages(self):
        self.assertEqual((self.u("3.2.1").parent, self.u("3.2.1").level, self.u("3.2.1").page), ("3.2", 3, 5))
        self.assertEqual((self.u("3.3").parent, self.u("3.3").page), ("3", 6))
        self.assertIsNone(self.u("A").parent)
        self.assertEqual(self.u("2.1").heading, "PART II: TAKING PART IN TIDEPAY")

    def test_headers_and_footers_are_removed(self):
        everything = " ".join(u.text for u in self.doc.units)
        self.assertNotIn("Copyright", everything)
        self.assertNotIn("HPC / TIDE", everything)
        self.assertEqual(self.doc.stats["furniture_lines_removed"], 20)

    def test_front_matter_is_not_a_unit(self):
        self.assertNotIn("VERSION HISTORY", " ".join(u.text for u in self.doc.units))
        self.assertIn("table before the body", [e[0] for e in self.doc.excluded])

    def test_headings_match_the_contents_page(self):
        self.assertEqual(len(self.doc.contents), 9)
        self.assertEqual(self.doc.contents["4"], ("Settlement", 7))
        self.assertEqual(checks.contents_failures(self.doc), [])

    def test_wrapped_lines_are_joined(self):
        self.assertEqual(self.u("1.1").text, "The Harbour Payments Council runs Tidepay and issues this Consolidated Circular to every member.")

    def test_number_like_line_starts_do_not_split_a_clause(self):
        text = self.u("1.3").text
        self.assertIn("more than 2.5 lakh shells", text)
        self.assertIn("and 1.9 times the usual ceiling", text)
        self.assertEqual(len([n for n in self.doc.notes if "out of sequence" in n]), 2)

    def test_lettered_items_stay_in_the_clause_on_their_own_lines(self):
        self.assertEqual(self.u("1.4").text.split("\n")[1:],
                         ["(a) eight or nine digits chosen by the user; or", "(b) the user's registered harbour number."])

    def test_footnote_is_attached_by_its_marker(self):
        unit = self.u("1.2")
        self.assertEqual([f.mark for f in unit.footnotes], ["1"])
        self.assertTrue(unit.footnotes[0].text.startswith("This Circular does not change any fee"))
        self.assertTrue(unit.footnotes[0].text.endswith("issued up to 31 January 2026."))
        self.assertIn("31 January 2026. Each notice stays in force", unit.text)      # marker gone, not glued to the date
        self.assertFalse(self.u("1.4").footnotes)
        self.assertNotIn("does not change any fee", self.u("1.4").text)

    def test_introductions_attach_to_part_and_section(self):
        self.assertTrue(self.u("PART II").text.split("\n")[1].startswith("Tidepay is a shared system"))
        self.assertEqual(self.u("2").text.split("\n"), ["Kinds of Tide Transfer", "Tide transfers fall into the following kinds:"])

    def test_table_with_shaded_header(self):
        self.assertEqual(self.u("2").tables, [[["Sr. No.", "Kind", "Meaning"], ["1", "P2P", "Person to person"],
                                               ["2", "P2M", "Person to merchant"], ["3", "M2M", "Merchant to merchant"]]])

    def test_table_over_a_page_break_is_joined(self):
        tables = self.u("3.3").tables
        self.assertEqual(len(tables), 1)
        table = tables[0]
        self.assertEqual(table[0], ["Sr. No.", "Call", "Limit", "Guidance"])           # header once, its two lines joined
        self.assertEqual([r[0] for r in table[1:]], ["1", "2", "3", "4"])
        self.assertEqual(table[3][3], "a) First call after 90 seconds. b) No call once the transfer has failed.")
        self.assertEqual(self.doc.stats["table_pieces_joined"], 1)

    def test_table_text_is_not_in_the_clause_text(self):
        self.assertNotIn("Balance check", self.u("3.3").text)
        self.assertEqual(self.u("3.3").text.split("\n"), ["To keep Tidepay quick, members shall keep to the following:",
                                                         "* The Council may slow this call."])

    def test_section_with_no_clauses_is_one_unit(self):
        lines = self.u("4").text.split("\n")
        self.assertEqual(lines[0], "Settlement")
        self.assertEqual(len(lines), 3)

    def test_clauses_without_a_section_heading(self):
        self.assertEqual((self.u("5").marker_source, self.u("5").text), ("implied", ""))
        self.assertEqual(self.u("5.1").parent, "5")
        self.assertEqual(self.u("5.2").text.split("\n"), ["Records", "Every member shall keep full records of what it does under this Circular."])

    def test_annexures(self):
        self.assertEqual(self.u("A").text, "Glossary")
        self.assertEqual(self.u("A").tables[0][3], ["Tide Number", "A number a user sets in place of a full Tidepay address."])
        self.assertEqual(self.u("B").text.split("\n"), ["Withdrawn Harbour Notices", "The notices below are withdrawn."])
        self.assertEqual(len(self.u("B").tables[0]), 4)

    def test_wrong_contents_page_fails_the_checks(self):
        doc = npci_pdf.parse(npci_sample())
        doc.contents["3"] = ("Limits on Calls", 6)
        with self.assertRaises(checks.CheckError):
            checks.run(doc)

    def test_missing_clause_fails_the_checks(self):
        doc = npci_pdf.parse(npci_sample())
        doc.units = [u for u in doc.units if u.id != "2.1"]
        with self.assertRaises(checks.CheckError):
            checks.run(doc)


class SecondCircularTest(unittest.TestCase):
    """Shapes met in later consolidated circulars, in the invented Tidelink sample."""

    @classmethod
    def setUpClass(cls):
        cls.doc = npci_pdf.parse(npci_second_sample())

    def test_ids_in_order_and_checks_pass(self):
        self.assertEqual([u.id for u in self.doc.units],
                         ["PART I", "1", "1.1", "1.2", "PART II", "2", "3.1", "3.2", "3", "PART III", "4", "PART III-2", "5", "A", "B"])
        checks.run(self.doc)

    def test_clauses_numbered_for_the_next_section_stay_where_they_are_printed(self):
        self.assertEqual((self.doc.unit("3.1").parent, self.doc.unit("3.1").marker), ("2", "3.1"))
        self.assertEqual(self.doc.unit("3").text.split("\n"), ["Convoy Payments", "One debit may pay many harbours at once."])
        self.assertEqual(len([n for n in self.doc.notes if "printed under section 2" in n]), 2)

    def test_a_part_numeral_used_twice(self):
        self.assertEqual(self.doc.unit("PART III").text, "PART III : SETTLEMENT")
        self.assertEqual((self.doc.unit("PART III-2").text, self.doc.unit("PART III-2").marker), ("PART III: GENERAL", "PART III"))

    def test_annexure_headings_in_capitals(self):
        self.assertEqual((self.doc.unit("A").text, self.doc.unit("A").marker), ("GLOSSARY", "Annexure A"))
        self.assertEqual(self.doc.unit("5").tables, [])

    def test_footnote_at_the_size_of_the_text(self):
        unit = self.doc.unit("1.2")
        self.assertEqual([(f.mark, f.text) for f in unit.footnotes],
                         [("1", "This Circular does not change any fee or date set by an earlier Harbour Notice.")])
        self.assertTrue(unit.text.endswith("until the Council withdraws it."))

    def test_a_frame_inside_a_cell_is_not_a_table(self):
        self.assertEqual(self.doc.unit("A").tables, [[["Term", "Meaning"], ["Convoy payment", "One debit that pays many harbours."],
                                                      ["Harbour name", "A short name for a harbour."]]])

    def test_a_row_with_no_line_above_it_stays_in_the_table(self):
        self.assertEqual(self.doc.unit("B").tables, [[["Notice", "Subject"], ["HN 7", "Opening hours"], ["HN 9", "Convoy payments"],
                                                      ["HN 11", "Harbour names"]]])
        self.assertEqual(self.doc.unit("B").text, "REFERENCE NOTICES")


if __name__ == "__main__":
    unittest.main()
