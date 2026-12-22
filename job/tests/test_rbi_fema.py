"""Foreign exchange Master Directions and Regulations, against two invented Meridia samples.

Cases: a covering letter and an index left out; parts, sections and a lettered part; numbering that
restarts under each; dotted paragraphs; every bracket style; HTML lists; blocks wrapped in a coloured
<span> or a <blockquote>; a paragraph the regulator emptied; a number printed again with its first item;
numbers that are not the next expected; an inserted paragraph and item; annexures; amendment notes.
"""
import unittest

from regex_job import checks, load, rbi_html
from tests.util import SAMPLES

DIRECTION = SAMPLES / "meridia-lantern-exchange-directions.html"
REGULATION = SAMPLES / "meridia-lantern-exchange-regulations.html"


class MasterDirectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_html.parse(DIRECTION.read_bytes())

    def u(self, uid):
        unit = self.doc.unit(uid)
        self.assertIsNotNone(unit, uid)
        return unit

    def test_checks_pass(self):
        checks.run(self.doc)

    def test_number_title_and_latest_version(self):
        self.assertEqual((self.doc.number, self.doc.title), ("CBM/FED/2031-32/9", "Master Direction - Lantern Oil Exchange"))
        self.assertEqual((self.doc.issued, self.doc.version_label), ("2031-01-01", "May 02, 2032"))

    def test_letter_and_index_are_left_out(self):
        self.assertEqual([e[0] for e in self.doc.excluded], ["covering letter", "table of contents"])
        self.assertFalse(any("ready use" in u.text for u in self.doc.units))

    def test_ids(self):
        self.assertEqual([u.id for u in self.doc.units], [
            "A", "A.I", "A.I.1", "A.I.1(i)", "A.I.1(i)(1)", "A.I.1(i)(2)", "A.I.1(i)(2)(i)", "A.I.1(i)(2)(ii)", "A.I.1(i)(3)",
            "A.I.1(ii)", "A.I.2", "A.I.2.1", "A.I.2.2", "A.I.2.2(a)", "A.I.2.2(b)", "A.I.2.2(b)(i)", "A.I.2.2(b)(ii)",
            "A.I.2.3", "A.I.2.3(a)", "A.II", "B", "B.1", "B.1(i)", "B.1(ii)", "B.1(ii)(a)", "B.1(ii)(b)", "B.1A", "B.A", "B.A(i)",
            "B.A(ii)", "Annex-I", "Appendix"])

    def test_parents_and_headings(self):
        self.assertEqual((self.u("A.I.2.1").parent, self.u("A.I.2").parent, self.u("A.I").parent), ("A.I.2", "A.I", "A"))
        self.assertEqual(self.u("B.1").heading, "PART B DEALINGS")
        self.assertEqual(self.u("A.I.1(i)").heading, "PART \u2013 A OIL SENT ABROAD / SECTION I Facilities for keepers")

    def test_a_line_after_a_list_belongs_to_the_lists_parent(self):
        self.assertEqual(self.u("A.I.2.2(b)").text.split("\n")[-1], "Provided that a gift under two jars needs no reason.")

    def test_an_emptied_paragraph_keeps_the_note_that_says_so(self):
        unit = self.u("A.I.2.3")
        self.assertEqual((unit.text, unit.footnotes[0].mark), ("", "2"))
        self.assertIn("seal each jar twice", unit.footnotes[0].text)

    def test_numbers_out_of_turn_stay_text(self):
        self.assertIn("(vii) A stray number the dealer copied from an older list.", self.u("A.I.2.3(a)").text)
        self.assertIn("3. An out-of-place number stays text.", self.u("B.1(ii)(b)").text)
        self.assertEqual(self.doc.notes, ["marker vii after A.I.2.3(a) kept as text",
                                          "number 3 after B.1(ii)(b) kept as text"])

    def test_annexures_are_kept_whole(self):
        self.assertEqual(self.u("Annex-I").text.split("\n")[1], "1. The open position is the jars bought less the jars sold.")
        self.assertEqual(self.u("Annex-I").tables, [[["Bought", "Sold"], ["12", "7"]]])

    def test_explaining_notes_go_with_the_text_and_history_does_not(self):
        self.assertEqual(self.u("A.I.2.1").footnotes[0].text, "A year runs from the first of spring.")
        self.assertEqual([n[0] for n in self.doc.endnotes], ["A.II", "B.1A"])

    def test_an_empty_paragraph_with_no_note_fails(self):
        doc = rbi_html.parse(DIRECTION.read_bytes().replace(b"<p>2.3 <sup>2</sup></p>", b"<p>2.3 </p>")
                             .replace(b"<p>2.3 (a) Jars sent by river count twice.</p>", b"")
                             .replace(b"<p>(vii) A stray number the dealer copied from an older list.</p>", b""))
        self.assertIn("A.I.2.3 is empty", checks.structure_failures(doc))


class RegulationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_html.parse(REGULATION.read_bytes())

    def test_checks_pass(self):
        checks.run(self.doc)

    def test_number_title_and_date(self):
        self.assertEqual((self.doc.number, self.doc.issued, self.doc.version_label), ("FEMA 9(R)/2032-MB", "2032-01-13", "June 02, 2032"))
        self.assertEqual(self.doc.title, "Lantern Oil Exchange (Sending and Receiving) Regulations, 2032")

    def test_ids(self):
        self.assertEqual([u.id for u in self.doc.units], [
            "1", "1(1)", "1(2)", "2", "2(1)", "2(1)(a)", "2(1)(b)", "2(1)(ba)", "2(1)(c)", "2(1)(c)(i)", "2(1)(c)(ii)", "3"])
        self.assertEqual(self.doc.unit("1").text, "Short title and commencement.-")

    def test_signature_and_publication_note_are_not_text(self):
        self.assertEqual(self.doc.unit("3").text.split("\n")[-1], "Provided that a gift over ten jars is reported.")
        self.assertEqual(self.doc.excluded, [["signature", "(A. Wick) Chief Keeper"]])

    def test_loads(self):
        import pathlib
        import sqlite3
        import tempfile
        from regex_job.instance import schema_sql
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "t.sqlite"
            self.assertEqual(load.write(db, self.doc, schema_sql=schema_sql(), valid_from="2032-10-01"), "loaded")
            con = sqlite3.connect(db)
            self.assertEqual(con.execute("SELECT count(*), min(valid_from) FROM paragraph_version").fetchone(), (12, "2032-10-01"))
            con.close()


class ChecksTest(unittest.TestCase):
    def test_a_roman_and_a_lettered_list_in_one_paragraph(self):
        self.assertEqual(checks._series(["i", "ii", "a", "b"]), [["i", "ii"], ["a", "b"]])
        self.assertEqual(checks._series([chr(97 + n) for n in range(10)]), [[chr(97 + n) for n in range(10)]])
        self.assertEqual(checks._series(["i", "ii", "iv"]), [["i", "ii", "iv"]])


if __name__ == "__main__":
    unittest.main()
