"""RBI rulebooks published only as PDFs, against the invented Beacon and Lamp samples.

Cases, chapters layout (Beacon settlement regulations): a cover and a version table and a contents
table before the body; "Chapter - 3" on its own line with its title on the next, and "Chapter 4"
with no dash; clauses and sub-clauses; a clause number printed with a trailing dot (3.3.); a
wrapped line that begins with another document's paragraph number (2.1); a clause number run into
the end of the previous sentence (3.5); bracketed items and definitions that stay inside their
clause or chapter; a footnote and its raised marker; a table in a clause; annexes with a table.

Cases, sections layout (Lamp transfer guidelines): "1. Introduction" sections; lettered items
directly under a section, among them (i) as a letter, and a roman list nested in one of them;
roman items with lettered items under them, giving 3(ii)(a); double letters (aa) inside their
item; "paragraph 3 (i)" in a wrapped line; dotted roman items (i.) as text; an annexure heading
with a form code before it (Form LFT-1A ... Annexure I) and one with a suffix (II-A).

Cases, scheme layout (Wick ombudsman scheme): no running header and no version table; chapter
headings "CHAPTER II" with a title in capitals that wraps; a clause title that wraps; a clause with
no sub-clauses; sub-clauses (1) with lettered items, roman items inside them; "*****"; a bare
"Annex" whose numbered lines stay inside it.
"""
import pathlib
import sqlite3
import tempfile
import unittest

from regex_job import checks, load, rbi_pdf
from tests.util import SCHEMA, rbi_pdf_samples


class ChaptersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_pdf.parse(rbi_pdf_samples()[0])

    def test_ids_in_order(self):
        self.assertEqual([u.id for u in self.doc.units],
                         ["1", "1.1", "1.2", "2", "3", "3.1", "3.2", "3.2.1", "3.2.2", "3.3", "3.4", "3.5",
                          "4", "4.1", "4.2", "Annex 1", "Annex 2"])

    def test_checks_pass_and_nothing_is_dropped(self):
        checks.run(self.doc)
        self.assertEqual(self.doc.stats["source_key_chars"], self.doc.stats["captured_key_chars"])
        self.assertEqual(self.doc.stats["expected_sections"], 4)

    def test_metadata_from_cover_header_and_version_table(self):
        d = self.doc
        self.assertEqual((d.number, d.title, d.version_label, d.issued),
                         ("Beacon Settlement System Regulations", "Beacon Settlement System Regulations", "1.1", "2031-06-09"))
        self.assertEqual(d.source, "rbi")

    def test_chapter_title_and_headings(self):
        self.assertEqual(self.doc.unit("3").text, "Settlement")
        self.assertEqual(self.doc.unit("3.2.1").heading, "Chapter - 3: Settlement")
        self.assertEqual((self.doc.unit("3.2.1").parent, self.doc.unit("3.2.1").level), ("3.2", 3))

    def test_run_in_and_wrapped_numbers(self):
        self.assertTrue(self.doc.unit("3.3").text.endswith("see 2.1 of the Beacon Operating Notes for the days."))
        self.assertTrue(self.doc.unit("3.4").text.endswith("returned to the sender concerned."))
        self.assertTrue(self.doc.unit("3.5").text.startswith("Any delay in returning a payment"))

    def test_items_footnotes_and_tables(self):
        self.assertIn("(1) These Regulations", self.doc.unit("1.2").text)
        self.assertEqual([f.mark for f in self.doc.unit("1.2").footnotes], ["1"])
        self.assertIn("(iii) 'Settlement account'", self.doc.unit("2").text)
        self.assertEqual(self.doc.unit("4.1").tables[0][0], ["Value of payment", "Charge up to", "Applies from"])
        self.assertEqual(self.doc.unit("Annex 1").tables[0][2], ["Cut-off", "23:50"])
        self.assertNotIn("v1.1", " ".join(u.text for u in self.doc.units))


class SectionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_pdf.parse(rbi_pdf_samples()[1])

    def test_ids_in_order(self):
        self.assertEqual([u.id for u in self.doc.units],
                         ["1", "2"] + ["2(%s)" % c for c in "abcdefghij"]
                         + ["3", "3(i)", "3(i)(a)", "3(i)(b)", "3(ii)", "3(ii)(a)", "3(ii)(b)", "3(iii)", "3(iii)(a)",
                            "4", "Annexure I", "Annexure II-A"])

    def test_checks_pass(self):
        checks.run(self.doc)
        self.assertEqual(self.doc.stats["layout"], "sections")

    def test_metadata(self):
        d = self.doc
        self.assertEqual((d.number, d.title, d.version_label, d.issued),
                         ("Lamp Transfer System - Procedural Guidelines", "Lamp Transfer System Procedural Guidelines",
                          "1.2", "2031-11-14"))

    def test_letters_romans_and_what_stays_inside(self):
        self.assertEqual(self.doc.unit("2(i)").text, "'Item' means one transfer in a batch.")
        self.assertIn("(ii) account closed.", self.doc.unit("2(c)").text)
        self.assertEqual((self.doc.unit("3(ii)(a)").parent, self.doc.unit("3(ii)(a)").level), ("3(ii)", 3))
        self.assertIn("(ab) the member's systems fail an audit.", self.doc.unit("3(ii)(a)").text)
        self.assertTrue(self.doc.unit("3(ii)(b)").text.endswith("as paragraph 3 (i) above allows."))
        self.assertIn("ii. Branch transfers", self.doc.unit("4").text)
        self.assertEqual([f.mark for f in self.doc.unit("3(i)(b)").footnotes], ["1"])

    def test_annexures(self):
        self.assertEqual(self.doc.unit("Annexure I").text.split("\n")[0], "Form LFT-1A")
        self.assertTrue(self.doc.unit("Annexure II-A").text.startswith("Beneficiary Name Look-up"))

    def test_load_reads_an_rbi_pdf_by_its_name(self):
        self.assertEqual(load.parse_file("rbi", str(rbi_pdf_samples()[1])).number, self.doc.number)


class SchemeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = rbi_pdf.parse(rbi_pdf_samples()[2])

    def test_ids_in_order(self):
        self.assertEqual([u.id for u in self.doc.units],
                         ["1", "1(1)", "1(2)", "1(3)", "1(3)(a)", "1(3)(b)",
                          "2", "2(1)", "2(1)(a)", "2(1)(b)", "2(1)(c)", "2(2)",
                          "3", "3(1)", "3(2)", "4", "5", "5(1)", "5(2)", "Annex"])

    def test_checks_pass_and_nothing_is_dropped(self):
        checks.run(self.doc)
        self.assertEqual(self.doc.stats["layout"], "scheme")
        self.assertEqual(self.doc.stats["source_key_chars"], self.doc.stats["captured_key_chars"])

    def test_metadata_from_the_cover_with_no_date(self):
        d = self.doc
        self.assertEqual((d.number, d.title, d.version_label, d.issued),
                         ("CENTRAL BANK – WICK OMBUDSMAN SCHEME, 2032", "CENTRAL BANK – WICK OMBUDSMAN SCHEME, 2032",
                          None, None))

    def test_chapter_headings_and_wrapped_titles(self):
        heads = [h for h in self.doc.headings if h.startswith("CHAPTER")]
        self.assertEqual(heads, ["CHAPTER I: PRELIMINARY", "CHAPTER II: OFFICES UNDER THE CENTRAL BANK – WICK OMBUDSMAN SCHEME, 2032"])
        self.assertNotIn("SCHEME, 2032", self.doc.unit("2(2)").text)
        self.assertEqual(self.doc.unit("3").text, "Offices of the Ombudsman and the Complaint Receipt and Processing Desk")
        self.assertEqual(self.doc.unit("4").text.split("\n")[0], "Grounds of Complaint")
        self.assertNotIn("*", "".join(u.text for u in self.doc.units))

    def test_sub_clauses_letters_and_what_stays_inside(self):
        self.assertEqual((self.doc.unit("1(3)(b)").parent, self.doc.unit("1(3)(b)").level), ("1(3)", 3))
        self.assertIn("(ii) has more than a thousand jar holders.", self.doc.unit("1(3)(b)").text)
        self.assertIn("2. Name of the lantern bank", self.doc.unit("Annex").text)

    def test_loads_from_the_date_it_is_in_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "t.db"
            load.write(str(db), self.doc, schema_sql=SCHEMA.read_text(), valid_from="2032-03-01")
            con = sqlite3.connect(db)
            self.assertEqual(con.execute("SELECT DISTINCT valid_from FROM paragraph_version").fetchall(), [("2032-03-01",)])
            con.close()


if __name__ == "__main__":
    unittest.main()
