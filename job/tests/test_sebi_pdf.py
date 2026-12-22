"""SEBI-style master circular parser, against the invented Harbourline sample.

Cases in the sample: a covering letter with roman paragraphs and the number, date and
subject; a table of contents that repeats the first part heading and wraps titles;
parts with roman numerals; sections numbered through the document; dotted paragraphs
to four levels with a trailing dot; lettered and roman items; a wrapped
cross-reference that looks like a paragraph number; raised footnote markers of one
and two digits with "Reference:" footnotes; a table inside a paragraph; a section
with no heading line; a ruled box round running text; annexures with numbered lines; an appendix table; page numbers.
"""
import unittest

from regex_job import checks, load, sebi_pdf
from tests.util import sebi_funds_sample, sebi_other_sample, sebi_sample

EXPECTED_IDS = ["PART I", "1", "1.1", "1.2", "2", "2.1", "2.1.1", "2.1.2", "2.1.3", "2.1.3.1", "2.1.3.2",
                "PART II", "3", "3.1", "3.2", "3.3", "4", "4.1", "4.2", "Annexure-1", "Annexure-2", "Appendix"]


class SebiPdfTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = sebi_pdf.parse(sebi_sample())

    def u(self, uid):
        unit = self.doc.unit(uid)
        self.assertIsNotNone(unit, uid)
        return unit

    def test_ids_in_order(self):
        self.assertEqual([u.id for u in self.doc.units], EXPECTED_IDS)

    def test_checks_pass(self):
        checks.run(self.doc)

    def test_metadata_from_the_covering_letter(self):
        self.assertEqual(self.doc.number, "HSB/HO/WBD/WBD-PoD/P/CIR/2031/44")
        self.assertEqual(self.doc.title, "Master Circular for Wharf Brokers")
        self.assertEqual(self.doc.issued, "2031-03-03")
        self.assertIn("I. The Harbourline Securities Board has issued circulars to wharf brokers from time", self.doc.preamble)

    def test_contents_pages_are_not_units(self):
        self.assertEqual(self.doc.stats["expected_sections"], 4)
        self.assertIn("table of contents", [e[0] for e in self.doc.excluded])
        self.assertEqual(self.u("PART I").page, 4)

    def test_parents_and_levels(self):
        self.assertEqual((self.u("2.1.3.1").parent, self.u("2.1.3.1").level), ("2.1.3", 4))
        self.assertEqual((self.u("2.1").parent, self.u("2").parent), ("2", None))
        self.assertEqual(self.u("3.1").heading, "II. DEALINGS WITH CLIENTS")

    def test_box_round_running_text_is_not_a_table(self):
        self.assertEqual(self.u("1.1").tables, [])
        self.assertEqual(self.u("1.1").text, "A wharf exchange shall verify the antecedents of every applicant before it "
                                             "forwards the application to the Board.")

    def test_wrapped_cross_reference_is_not_a_paragraph(self):
        self.assertEqual(self.u("2.1.2").text, "Details of its shareholders, as set out in paragraph 2.1.3 below.")
        self.assertEqual(self.u("2.1.3").text, "A shareholder holding more than 5 per cent shall be named.")

    def test_items_stay_in_their_paragraph(self):
        self.assertEqual(self.u("1.2").text.split("\n")[1:], ["a. that the applicant is a fit and proper person; and",
                                                              "b. that no charge sheet is pending against the applicant."])
        self.assertEqual(len(self.u("3.3").text.split("\n")), 3)

    def test_footnotes_follow_their_markers(self):
        self.assertEqual([(f.mark, f.text) for f in self.u("2").footnotes],
                         [("12", "Reference: Circular HSB/WBD/CIR/27/2026 dated July 1, 2026")])
        self.assertEqual([f.mark for f in self.u("1").footnotes], ["1"])
        self.assertEqual([f.mark for f in self.u("3.1").footnotes], ["13"])
        self.assertEqual(self.u("2").text, "Additional information to be submitted at the time of registration")
        self.assertEqual(self.doc.notes, [])

    def test_table_in_a_paragraph(self):
        self.assertEqual(self.u("3.2").tables, [[["Client kind", "Settle by"], ["Active", "First Friday of the quarter"],
                                                 ["Dormant", "Within 30 days"]]])
        self.assertNotIn("Dormant", self.u("3.2").text)

    def test_section_with_no_heading_line(self):
        self.assertEqual((self.u("4").marker_source, self.u("4").text), ("implied", ""))
        self.assertEqual(self.u("4.1").parent, "4")

    def test_annexures_and_appendix(self):
        self.assertEqual(self.u("Annexure-1").text.split("\n"), ["Form of undertaking",
                         "1. We undertake to follow the rules of the exchange.",
                         "2. We undertake to tell the exchange of any change in our directors."])
        self.assertEqual(self.u("Appendix").text, "List of circulars rescinded")
        self.assertEqual(len(self.u("Appendix").tables[0]), 3)

    def test_page_numbers_are_removed(self):
        self.assertTrue(all(not line.strip().isdigit() for u in self.doc.units for line in u.text.split("\n")))

    def test_missing_section_fails_the_checks(self):
        doc = sebi_pdf.parse(sebi_sample())
        doc.units = [u for u in doc.units if u.id != "3" and u.parent != "3"]
        with self.assertRaises(checks.CheckError):
            checks.run(doc)

    def test_loads_by_paragraph(self):
        import sqlite3
        from tests.util import SCHEMAS
        con = sqlite3.connect(":memory:")
        self.assertEqual(load.write(con, self.doc, schema_sql=SCHEMAS), "loaded")
        self.assertEqual(con.execute("SELECT count(*) FROM paragraph").fetchone()[0], len(EXPECTED_IDS))
        self.assertEqual(load.write(con, self.doc), "unchanged")
        con.close()


FUNDS_IDS = ["1", "1.1", "1.1.1", "1.1.1.1", "1.1.1.1.1", "1.1.1.1.2", "1.2", "1.2.1", "1.2A", "1.2A.1",
             "2", "2.1", "2.2", "2.3", "2.4", "Appendix", "Annexure-1", "Annexure-1A", "Annexure-2-3"]


class SebiChapterLayoutTest(unittest.TestCase):
    """The layout of the mutual funds and depositories master circulars (2 Dec 2026)."""

    @classmethod
    def setUpClass(cls):
        cls.doc = sebi_pdf.parse(sebi_funds_sample())

    def u(self, uid):
        unit = self.doc.unit(uid)
        self.assertIsNotNone(unit, uid)
        return unit

    def test_ids_in_order_and_checks_pass(self):
        self.assertEqual([u.id for u in self.doc.units], FUNDS_IDS)
        checks.run(self.doc)

    def test_metadata_and_the_newer_number(self):
        self.assertEqual(self.doc.number, "HO/31/12/9(1)2031-WFD-POD-1/I/412/2031")
        self.assertEqual(self.doc.title, "Master Circular for Harbour Funds")
        self.assertEqual(self.doc.issued, "2031-03-20")

    def test_chapters_are_the_top_level(self):
        self.assertEqual((self.u("1").text, self.u("1").level, self.u("1").parent), ("SCHEME DOCUMENTS", 1, None))
        self.assertEqual(self.u("1.1.1.1.1").parent, "1.1.1.1")
        self.assertEqual(self.doc.stats["expected_sections"], 2)

    def test_part_inside_a_chapter_is_a_heading(self):
        self.assertEqual(self.u("2.1").heading, "Part I - PORTFOLIO DISCLOSURES")
        self.assertEqual(self.u("2.4").heading, "Part II - REPORTS")

    def test_paragraph_starting_with_a_mixed_case_word(self):
        self.assertEqual(self.u("2.2").text, "e-KYC records of unit holders shall not be disclosed.")

    def test_footnotes_a_point_smaller_than_the_body(self):
        self.assertEqual([f.mark for f in self.u("1.1").footnotes], ["1"])
        self.assertEqual([f.mark for f in self.u("1.2.1").footnotes], ["2"])

    def test_running_footers_are_dropped(self):
        text = "\n".join(u.text for u in self.doc.units)
        self.assertNotIn("as on March 20, 2031", text)
        self.assertNotIn("Annexures to the Master Circular", text)

    def test_annexures_after_the_appendix_and_their_index(self):
        self.assertEqual(self.u("Annexure-1A").text.split(" A fund")[0], "Category limits")
        self.assertIn(["index of annexures", "ANNEXURE 1A - CATEGORY LIMITS ................................ 8"],
                      self.doc.excluded)
        # a wrapped index line, with no leaders on its first line, is still the index
        self.assertNotIn("INDEX", self.u("Appendix").text)
        self.assertNotIn("LETTERS THAT", self.u("Appendix").text)

    def test_groups_of_chapters_are_headings(self):
        self.assertEqual(self.u("1").heading, "A. SETTING UP A HARBOUR FUND AND OFFERING ITS SCHEMES")
        self.assertEqual(self.u("2").heading, "B. RUNNING A HARBOUR FUND")
        self.assertNotIn("RUNNING A HARBOUR", self.u("1.2A.1").text)

    def test_inserted_paragraph_and_last_updated(self):
        self.assertEqual((self.u("1.2A").parent, self.u("1.2A.1").parent), ("1", "1.2A"))
        self.assertEqual(self.doc.version_label, "April 02, 2031")


class SebiItemsLayoutTest(unittest.TestCase):
    """The layout of the investment advisers master circular (22 Dec 2026)."""

    @classmethod
    def setUpClass(cls):
        cls.doc = sebi_pdf.parse(sebi_other_sample("pilots"))

    def test_ids_in_order_and_checks_pass(self):
        self.assertEqual([u.id for u in self.doc.units],
                         ["PART I", "1", "1(i)", "1(ii)", "2", "2.1", "PART II", "3", "3.1", "PART III",
                          "Annexure-A", "Annexure-B", "Appendix"])
        checks.run(self.doc)
        self.assertEqual(self.doc.title, "Master Circular for Harbour Pilots")
        self.assertEqual(self.doc.stats["expected_sections"], 3)      # the annexures' contents lines are not sections

    def test_roman_items_are_paragraphs_only_where_there_are_no_dotted_ones(self):
        self.assertEqual(self.doc.unit("1(i)").parent, "1")
        self.assertIn("b. in the ship's own language.", self.doc.unit("1(i)").text)
        self.assertIn("(ii) its port of registry.", self.doc.unit("2.1").text)

    def test_heading_in_a_box_drawn_twice(self):
        self.assertEqual(self.doc.unit("3").text, "Recognition of the Wharf Exchange as supervisory body")
        self.assertEqual(self.doc.unit("3").tables, [])

    def test_lettered_annexures_and_an_appendix_headed_in_its_table(self):
        self.assertIn("The pilot shall board at the agreed hour.", self.doc.unit("Annexure-A").text)
        self.assertTrue(self.doc.unit("Annexure-B").text.startswith("Complaints data"))
        self.assertEqual(self.doc.unit("Appendix").text, "List of circulars rescinded")
        self.assertEqual(self.doc.unit("Appendix").tables[0][0], ["S. No.", "Circular", "Subject"])


class SebiNumberedLayoutTest(unittest.TestCase):
    """The layout of the portfolio managers master circular (22 Dec 2026)."""

    @classmethod
    def setUpClass(cls):
        cls.doc = sebi_pdf.parse(sebi_other_sample("managers"))

    def test_ids_in_order_and_checks_pass(self):
        self.assertEqual([u.id for u in self.doc.units],
                         ["1", "1.1", "1.1.1", "2", "2.1", "2.1.1", "2.1A", "2.1A.1", "2.2", "2.2.1",
                          "Annexure-1A", "Annexure-2A", "Annexure-2B", "Appendix", "Letter-1", "Letter-2"])
        checks.run(self.doc)

    def test_number_broken_by_a_space(self):
        self.assertEqual(self.doc.number, "HSB/HO/WCD/WCD-POD-1/P/CIR/2031/104")

    def test_letters_keep_their_own_numbered_lines(self):
        self.assertIn("2. This applies from June 1, 2029.", self.doc.unit("Letter-1").text)
        self.assertTrue(self.doc.unit("Letter-2").text.startswith("Letter on agents"))


if __name__ == "__main__":
    unittest.main()
