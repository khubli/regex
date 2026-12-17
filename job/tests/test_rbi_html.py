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
from tests.util import RBI_SAMPLE, SAMPLES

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


TRANSFER_IDS = [
    "1", "1(a)", "1(b)", "2", "2(a)", "2(b)",
    "3", "3(a)", "3(b)", "3(c)", "3(c)(i)", "3(c)(ii)", "3(d)", "3(e)", "3(f)", "3(g)", "3(h)", "3(i)",
    "4", "4(a)", "4(a)(i)", "4(a)(ii)", "4(a)(iii)", "4(b)", "4(b)(i)", "4(b)(ii)",
    "5", "5(i)", "5(ii)", "5(ii)(a)", "5(ii)(b)", "5(iii)",
    "6", "6(a)", "6(b)", "6(c)", "7", "7(I)", "7(I)(a)", "7(I)(b)", "7(II)", "8", "8(a)", "9", "A1",
]


class HeadedDirectionsTest(unittest.TestCase):
    """A Direction whose sections are numbered in heading lines, behind a covering letter.

    Cases in the sample: a covering letter with numbered paragraphs, a rule, a reference line and
    an "Annex" line before the title again; sections as numbered heading lines; lettered items as
    "a." and "(a)", in paragraphs and in heading lines; "i." as a letter after "h." and as a roman
    numeral elsewhere; roman and lettered lists under items; upper roman items; a note under a
    lettered heading; a repeal table; an annexure with a table; a numbered footnote at the foot.
    """
    @classmethod
    def setUpClass(cls):
        cls.html = (SAMPLES / "meridia-lantern-transfer-directions.html").read_bytes()
        cls.doc = rbi_html.parse(cls.html)

    def test_ids_in_order_and_checks_pass(self):
        self.assertEqual([u.id for u in self.doc.units], TRANSFER_IDS)
        checks.run(self.doc)

    def test_the_covering_letter_is_left_out(self):
        self.assertEqual(self.doc.number, "CBM/DPS/2031-32/88")
        self.assertEqual(self.doc.issued, "2031-05-12")
        self.assertEqual(self.doc.title, "Central Bank of Meridia (Lantern Transfers) Directions, 2031")
        self.assertEqual([e[0] for e in self.doc.excluded], ["covering letter"])
        everything = " ".join(u.text for u in self.doc.units)
        self.assertNotIn("Lamp Office has started", everything)
        self.assertNotIn("Brandt", everything)
        self.assertEqual(self.doc.preamble[-1][:20], "In exercise of the p")

    def test_section_heading_is_the_first_line(self):
        self.assertEqual(self.doc.unit("2").text.split("\n"), ["Applicability", "These Directions apply to:"])
        self.assertEqual(self.doc.unit("2").marker, "2. ")
        self.assertEqual(self.doc.unit("4(a)").text, "Lamp Office")
        self.assertEqual(self.doc.unit("8(a)").text.split("\n")[-1][:6], "Note -")

    def test_letters_and_romans(self):
        self.assertEqual((self.doc.unit("3(i)").parent, self.doc.unit("3(i)").marker), ("3", "i. "))
        self.assertEqual(self.doc.unit("5(i)").parent, "5")
        self.assertEqual(self.doc.unit("5(ii)(b)").parent, "5(ii)")
        self.assertEqual(self.doc.unit("6(b)").marker, "(b) ")
        self.assertEqual((self.doc.unit("7(I)(a)").parent, self.doc.unit("7(I)(a)").level), ("7(I)", 3))
        # a paragraph after a list goes to the section, as in every Direction
        self.assertEqual(self.doc.unit("3(d)").parent, "3")

    def test_annexure_and_tables(self):
        self.assertEqual(len(self.doc.unit("9").tables), 1)
        annex = self.doc.unit("A1")
        self.assertEqual(annex.text.split("\n")[0], "Annexure-1")
        self.assertEqual(annex.tables[0][1], ["Savings jar", "5,000 florins"])

    def test_footnote_at_the_foot_stays_with_its_item(self):
        self.assertEqual([f.mark for f in self.doc.unit("6(b)").footnotes], ["1"])
        self.assertEqual(self.doc.endnotes, [])

    def test_nothing_is_dropped(self):
        self.assertEqual(self.doc.stats["source_key_chars"], self.doc.stats["captured_key_chars"])
        self.assertEqual(self.doc.notes, [])

    def test_a_gap_in_the_letters_fails_the_checks(self):
        broken = self.html.replace(b"<p>e. Sending bank", b"<p>f. Sending bank")
        self.assertNotEqual(broken, self.html)
        with self.assertRaises(checks.CheckError):
            checks.run(rbi_html.parse(broken))


class CoveringLetterTest(unittest.TestCase):
    """A Direction in the usual layout behind a covering letter, with its repeal printed as "I."."""

    def test_letter_left_out_and_repeal_kept(self):
        html = (SAMPLES / "meridia-lantern-customer-directions.html").read_text()
        title = '<p class="head">Central Bank of Meridia (Lantern Banks – Knowing the Jar Holder) Directions, 2031</p>'
        letter = ("<p>Dear Sir / Madam,</p>" + title +
                  "<p>The rules on knowing jar holders are brought together below.</p>"
                  "<p>2. These Directions are issued under the Lantern Banking Act.</p>"
                  "<p>Yours faithfully,</p><hr>")
        html = html.replace(title, letter + title, 1)
        html = html.replace("<p>(Ms. Ilse Varga)",
                            '<p class="head">Chapter IV - Repeal</p>'
                            "<p>I. The circulars listed below are repealed.</p>"
                            "<table><tr><td>No.</td><td>Circular</td></tr><tr><td>1</td><td>Jar holders</td></tr></table>"
                            "<p>(Ms. Ilse Varga)")
        doc = rbi_html.parse(html)
        checks.run(doc)
        self.assertEqual([u.id for u in doc.units],
                         ["1", "2", "2(1)", "2(2)", "3", "3(i)", "3(ii)", "3(iii)", "4", "4(1)", "4(2)", "5", "6", "I"])
        self.assertEqual(doc.number, "CBM/DOR/2031-32/64")
        self.assertEqual(doc.issued, "2031-03-03")
        self.assertEqual([e[0] for e in doc.excluded], ["covering letter", "table of contents", "signature"])
        self.assertNotIn("Lantern Banking Act", doc.unit("2").text)
        self.assertEqual(len(doc.unit("I").tables), 1)
        self.assertEqual(doc.stats["source_key_chars"], doc.stats["captured_key_chars"])

    def test_a_number_run_into_its_text(self):
        """"5.A jar holder": no space after the number. Taken only when it is the next paragraph."""
        html = (SAMPLES / "meridia-lantern-customer-directions.html").read_text()
        tight = html.replace("<p>5. A jar holder", "<p>5.A jar holder", 1)
        self.assertNotEqual(tight, html)
        doc = rbi_html.parse(tight)
        checks.run(doc)
        self.assertEqual([u.id for u in doc.units], [u.id for u in rbi_html.parse(html).units])
        self.assertEqual((doc.unit("5").marker, doc.unit("5").text[:12]), ("5.", "A jar holder"))
        skipped = html.replace("<p>5. A jar holder", "<p>7.A jar holder", 1)
        self.assertIsNone(rbi_html.parse(skipped).unit("7"))


GUIDANCE_IDS = [
    "Glossary", "Glossary(1)", "Glossary(2)", "1", "2", "Guidance I", "3", "3(1)", "3(2)", "3(3)", "4",
    "Guidance II", "5", "5(1)", "5(1)(i)", "5(1)(ii)", "5(2)", "6", "6(i)", "6(ii)", "A1",
]


class GuidancePaperTest(unittest.TestCase):
    """A guidance paper laid out like RBI's December 2026 ones on model risk and AI: a department reference
    and no CBM/ number, a glossary before paragraph 1, part headings, "Guidance" headings over a summary box,
    "( 1)" with a space, a first item on the number's line ("6. (i)", "(1) (i)"), a "Name (Designation)"
    signature, an annex below a rule and numbered footnotes at the foot."""

    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_html.parse((SAMPLES / "meridia-lantern-guidance.html").read_bytes())

    def u(self, uid):
        unit = self.doc.unit(uid)
        self.assertIsNotNone(unit, uid)
        return unit

    def test_ids_in_order_and_checks_pass(self):
        self.assertEqual([u.id for u in self.doc.units], GUIDANCE_IDS)
        checks.run(self.doc)

    def test_metadata(self):
        self.assertEqual((self.doc.number, self.doc.issued, self.doc.version_label),
                         ("DoL.AUT.REC.12/31-02-004/2031-32", "2031-12-04", "as issued"))

    def test_glossary_is_a_unit_with_its_terms(self):
        self.assertEqual(self.u("Glossary").text.split("\n")[0], "Glossary of Key Terms")
        self.assertEqual(self.u("Glossary(2)").parent, "Glossary")
        self.assertNotIn("In this Guidance, unless the context requires otherwise:", self.doc.preamble)

    def test_guidance_box_is_its_own_unit(self):
        box = self.u("Guidance II")
        self.assertEqual(box.text, "Guidance II – Testing and Oversight")
        self.assertEqual(len(box.tables), 1)
        self.assertEqual(self.u("4").tables, [])
        self.assertEqual(self.u("5").heading, "Guidance II – Testing and Oversight / A. Testing")
        self.assertEqual(self.u("4").heading, "PART B: AUTOMATA IN USE")

    def test_first_item_on_the_number_line(self):
        self.assertEqual((self.u("6").text, self.u("6(i)").parent, self.u("6(ii)").parent), ("", "6", "6"))
        self.assertEqual((self.u("5(1)").text, self.u("5(1)(ii)").parent), ("", "5(1)"))
        self.assertEqual(self.u("3(1)").marker, "( 1) ")

    def test_signature_annex_and_footnotes(self):
        self.assertEqual([e[0] for e in self.doc.excluded], ["table of contents", "signature"])
        self.assertNotIn("Varga", self.u("6(ii)").text)
        self.assertEqual(self.u("A1").text.count("\n"), 3)
        self.assertIsNone(self.u("A1").heading)
        self.assertEqual([f.mark for f in self.u("1").footnotes], ["1"])
        self.assertEqual([f.mark for f in self.u("6(i)").footnotes], ["2"])
        self.assertEqual(self.doc.endnotes, [])

    def test_nothing_is_dropped(self):
        self.assertEqual(self.doc.stats["source_key_chars"], self.doc.stats["captured_key_chars"])


if __name__ == "__main__":
    unittest.main()


LENDING_IDS = [
    "1", "2", "3", "3(1)", "3(1)(ia)", "3(1)(ib)", "3(1)(ii)", "3(1)(iii)", "3(1)(iiia)", "3(1)(iv)",
    "4", "4(1)", "4(2)", "4A", "4B", "5", "6", "7", "7(1)", "7(2)",
    "8", "8(1)", "8(1)(i)", "8(1)(ii)", "8(2)", "9", "9(1)", "9(1)(i)", "9(1)(ii)", "9(2)", "9(2)(i)",
    "10", "10(1)", "10(2)", "10(2)(i)", "10(2)(ii)", "10(2)(iii)", "11", "12",
    "13", "13(1)", "13(2)", "14", "14(1)", "14(1)(i)", "14(1)(ii)", "14(2)",
]


class AmendedDirectionsTest(unittest.TestCase):
    """A version that prints its amendments in place: "[" ... "]" around inserted or substituted text,
    after the amendment's numbered marker, inserted paragraphs and items numbered 4A and (iiia), and an
    item renumbered (ib) with no (i) left; with the layout's other quirks: a paragraph number alone on
    its line, numbered and "(1)" heading lines, an explanation whose lines restart at (1), bare romans
    under lettered lines, and a heading run into the paragraph under it."""

    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_html.parse((SAMPLES / "meridia-lantern-lending-directions.html").read_bytes())

    def u(self, uid):
        unit = self.doc.unit(uid)
        self.assertIsNotNone(unit, uid)
        return unit

    def test_ids_in_order_and_checks_pass(self):
        self.assertEqual([u.id for u in self.doc.units], LENDING_IDS)
        checks.run(self.doc)

    def test_amendment_brackets(self):
        self.assertEqual(self.u("3(1)(ia)").marker, "[(ia) ")
        self.assertEqual(self.u("3(1)(ib)").marker, "[(ib)] ")
        self.assertEqual(self.u("4(2)").text, "Candle loans]")
        self.assertEqual(self.u("3(1)(iii)").footnotes, [])      # an amendment's marker is not a footnote
        self.assertEqual(self.u("4A").parent, None)

    def test_amendment_endnotes_are_tied_by_number(self):
        tied = [note[0] for note in self.doc.endnotes]
        # the marker on a "[" line of its own goes to the first paragraph after it
        self.assertEqual(tied, ["3(1)(ia)", "3(1)(ib)", "3(1)(iiia)", "4(2)", "4A", "6"])

    def test_paragraph_number_alone_and_numbered_heading(self):
        self.assertEqual((self.u("3").text, self.u("3(1)").parent), ("", "3"))
        self.assertEqual(self.u("7").text, "Disbursal of loans")
        self.assertEqual(self.u("7(1)").parent, "7")

    def test_sub_paragraph_heading_lines(self):
        self.assertEqual(self.u("9(1)").text, "Loans which are household loans")
        self.assertEqual(self.u("9(2)(i)").parent, "9(2)")
        # a "(1)" heading over numbered paragraphs is a section heading
        self.assertEqual(self.u("11").heading, "Chapter III - Household Loans / (1) Limits")

    def test_explanation_lines_that_restart_at_one(self):
        lines = self.u("10(2)(ii)").text.split("\n")
        self.assertEqual(lines[1:3], ["Explanation", "(1) Registered cooperatives include those registered before 2020."])
        self.assertEqual(self.u("10(2)(iii)").parent, "10(2)")

    def test_bare_romans_under_lettered_lines_stay_text(self):
        self.assertIn("i. Number of earners", self.u("8(1)(i)").text.split("\n"))

    def test_letter_i_after_h_is_a_letter(self):
        self.assertEqual(self.u("3(1)(iv)").text.split("\n")[-1], "(i) the oil kept for any of them.")

    def test_title_in_a_heading_span(self):
        self.assertEqual(self.doc.title, "Central Bank of Meridia (Lantern Banks – Lending) Directions, 2031")
        self.assertEqual(self.doc.version_label, "November 01, 2031")

    def test_marker_after_a_paragraph_number_is_not_a_footnote(self):
        # "6. <sup>6</sup>": the paragraph's number starts with the marker's digit
        self.assertEqual((self.u("6").text, self.u("6").footnotes), ("*****]", []))

    def test_heading_run_into_its_paragraph(self):
        self.assertEqual(self.u("12").heading, "Chapter III - Household Loans / Repayment of household loans")
        self.assertEqual(self.u("12").text, "A household loan shall be repaid within three years.")

    def test_first_sub_paragraph_on_the_number_line(self):
        # "13. (1) A bank may ...": the paragraph is empty and (1) is its first sub-paragraph
        self.assertEqual((self.u("13").text, self.u("13(1)").marker), ("", "(1) "))
        self.assertEqual(self.u("13(1)").text, "A bank may share a household loan with a sister bank of its group.")

    def test_lead_in_then_first_item_on_one_line(self):
        # "(1) Example - 1: (i) Common grades are:" then lettered lines and "(ii)"
        self.assertEqual(self.u("14(1)").text, "Example - 1:")
        self.assertEqual((self.u("14(1)(i)").marker, self.u("14(1)(i)").parent), ("(i) ", "14(1)"))
        self.assertEqual(self.u("14(1)(i)").text.split("\n"), ["Common grades are:", "(a) Tallow: for the hearth.",
                                                             "(b) Whale: for the street."])
        # a lead-in with no item after it stays the sub-paragraph's text
        self.assertEqual(self.u("14(2)").text, "Example - 2: Grades may be mixed for a household.")

    def test_nothing_is_dropped(self):
        self.assertEqual(checks.conservation_failures(self.doc), [])

    def test_a_gap_after_an_inserted_item_still_fails(self):
        doc = rbi_html.parse((SAMPLES / "meridia-lantern-lending-directions.html").read_bytes())
        doc.units = [u for u in doc.units if u.id != "3(1)(iii)"]
        self.assertTrue(any("children of 3(1)" in f for f in checks.structure_failures(doc)))
