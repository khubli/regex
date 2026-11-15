import unittest

from regex_job import checks
from regex_job.model import ParsedDocument, Unit


def doc(*ids, **kw):
    d = ParsedDocument(source="rbi", **kw)
    for uid, parent in ids:
        d.units.append(Unit(id=uid, parent=parent, level=1 if parent is None else 2, text="text"))
    return d


class ChecksTest(unittest.TestCase):
    def test_clean_document_passes(self):
        checks.run(doc(("1", None), ("1(1)", "1"), ("1(2)", "1"), ("2", None), ("2(i)", "2"), ("2(ii)", "2")))

    def test_gap_at_top_level(self):
        with self.assertRaises(checks.CheckError) as e:
            checks.run(doc(("1", None), ("3", None)))
        self.assertIn("top level", str(e.exception))

    def test_children_out_of_sequence(self):
        self.assertTrue(checks.structure_failures(doc(("1", None), ("1(1)", "1"), ("1(3)", "1"))))
        self.assertTrue(checks.structure_failures(doc(("1", None), ("1.1", "1"), ("1.3", "1"))))
        self.assertTrue(checks.structure_failures(doc(("1", None), ("1(ii)", "1"))))

    def test_duplicate_id(self):
        self.assertTrue(any("duplicate" in f for f in checks.structure_failures(doc(("1", None), ("1", None)))))

    def test_unknown_parent(self):
        self.assertTrue(any("unknown parent" in f for f in checks.structure_failures(doc(("1", None), ("2(1)", "2")))))

    def test_empty_unit_fails_unless_implied(self):
        d = doc(("1", None))
        d.units[0].text = ""
        self.assertTrue(checks.structure_failures(d))
        d.units[0].marker_source = "implied"
        self.assertEqual(checks.structure_failures(d), [])

    def test_text_not_conserved(self):
        d = doc(("1", None), stats={"source_key_chars": 100, "captured_key_chars": 97})
        self.assertTrue(checks.conservation_failures(d))

    def test_contents_mismatch(self):
        d = doc(("1", None), contents={"1": ("Scope", 4), "2": ("Missing", 5)})
        d.units[0].text, d.units[0].page = "Scope\nintro", 4
        self.assertEqual(checks.contents_failures(d), ["contents lists 2 but it was not found"])
        d.contents = {"1": ("Scope", 9)}
        self.assertIn("page", checks.contents_failures(d)[0])

    def test_no_units(self):
        with self.assertRaises(checks.CheckError):
            checks.run(ParsedDocument(source="npci"))


if __name__ == "__main__":
    unittest.main()
