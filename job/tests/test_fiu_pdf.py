"""FIU-IND's consolidated rules parser, against the invented Saltmarsh sample (samples/make_saltmarsh_pdf.py)."""
import unittest

from regex_job import checks, diff, fiu_pdf, load
from tests.util import fiu_samples

EXPECTED_IDS = ["1", "1(1)", "1(2)", "2", "2(1)", "2(1)(a)", "2(1)(aa)", "2(1)(ab)", "2(1)(b)", "2(1)(c)", "2(1)(d)", "2(2)",
                "3", "3(1)", "3(1)(A)", "3(1)(B)", "3(1)(BA)", "3(1)(C)", "3(1A)", "3(2)", "3A", "3A(1)", "4",
                "4A", "4A(1)", "4A(1)(a)", "4A(1)(b)", "4A(2)", "4A(2)(i)", "4A(2)(ii)", "4A(2)(iii)", "4A(2)(iiia)", "5",
                "Annexure-1", "Annexure-1(A)", "Annexure-1(B)"]


class FiuPdfTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load.parse_file("fiu-ind", str(fiu_samples()["loaded"]))

    def text(self, uid):
        self.assertIsNotNone(self.doc.unit(uid), uid)
        return self.doc.unit(uid).text

    def test_ids_in_order(self):
        self.assertEqual([u.id for u in self.doc.units], EXPECTED_IDS)

    def test_checks_pass(self):
        checks.run(self.doc)

    def test_metadata_from_the_gazette_opening(self):
        self.assertEqual((self.doc.number, self.doc.issued), ("G.S.R. 71(E)", "2019-03-04"))
        self.assertEqual(self.doc.title, "Prevention of Smuggling (Keeping of Cargo Logs) Rules, 2019")
        self.assertEqual(self.doc.excluded, [["raised characters", "th"]])

    def test_titles(self):
        self.assertEqual(self.doc.unit("3").heading, "Rule 3: Keeping of cargo logs (form and manner)")
        self.assertEqual(self.doc.unit("3(1)(BA)").heading, "Rule 3: Keeping of cargo logs (form and manner)")
        self.assertEqual(self.text("4A"), "Reports to the Watch Office")
        self.assertEqual(self.text("5"), "Interpretation\nIf a question arises about these rules, the Harbour Council decides it.")

    def test_parents_levels_and_printed_markers(self):
        u = self.doc.unit("3(1A)")
        self.assertEqual((u.parent, u.level, u.marker), ("3", 2, "[(1-A)"))
        u = self.doc.unit("4A(2)(iiia)")
        self.assertEqual((u.parent, u.level, u.marker), ("4A(2)", 3, "[(iii-a)"))

    def test_wrapped_references_are_not_paragraphs(self):
        self.assertIn("in clause (b) of sub-section (1) of section 2", self.text("2(1)(aa)"))
        self.assertIn("in sub-section (1) of section 11 of the Act", self.text("3(1)"))
        self.assertIn("leaves the (OLD) berth.", self.text("Annexure-1(A)"))
        self.assertIn("one sub-log for each", self.text("3A(1)"))

    def test_lists_inside_a_clause_stay_in_it(self):
        self.assertEqual(self.text("3(1)(C)").split("\n"),
                         ["every odd landing, by way of:—", "(i) a boat with no name;", "(a) painted over, or",
                          "(b) never painted; or", "(ii) a boat with two names."])
        self.assertEqual(self.text("4A(2)(ii)").split("\n"), ["The Watch Office may ask for—", "(a) the log; and", "(b) the crate marks."])

    def test_a_proviso_belongs_where_it_is_set(self):
        self.assertTrue(self.text("2(1)(b)").endswith("[Provided that a night guard is not a keeper;]"))
        self.assertTrue(self.text("3(1)").endswith("Provided that a keeper may log landings in fog the next morning."))
        self.assertIn("Explanation", self.text("4A(2)(i)"))

    def test_a_clause_printed_after_the_next_sub_rule_goes_back_to_its_list(self):
        self.assertEqual(self.doc.unit("2(1)(d)").parent, "2(1)")
        self.assertEqual(self.doc.notes, ["clause 2(1)(d) is printed after sub-rule 2(2)"])

    def test_a_first_clause_on_its_sub_rules_line(self):
        self.assertEqual(self.text("4A(1)"), "A keeper shall report to the Watch Office,—")
        self.assertEqual(self.text("4A(1)(a)"), "each odd landing by the 7th day of the next month;")

    def test_an_omitted_rule_is_kept_as_printed(self):
        self.assertEqual(self.text("4"), "Old logs\n[* * *] (Omitted)")

    def test_what_an_amendment_changed(self):
        new = fiu_pdf.parse(fiu_samples()["amended"])
        checks.run(new)
        self.assertEqual([(c.id, c.operation) for c in diff.diff(self.doc.units, new.units)], [("3(2)", "substitute"), ("3(3)", "insert")])


class InsertedLettersTest(unittest.TestCase):
    def test_a_missing_clause_still_fails(self):
        doc = load.parse_file("fiu-ind", str(fiu_samples()["loaded"]))
        doc.units = [u for u in doc.units if u.id != "2(1)(b)"]
        self.assertIn("children of 2(1) not consecutive: a, c, d", checks.structure_failures(doc))


if __name__ == "__main__":
    unittest.main()
