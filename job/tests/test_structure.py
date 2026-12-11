import json
import unittest

from regex_job import structure
from tests.util import SAMPLES

CASES = json.loads((SAMPLES / "structure" / "cases.json").read_text(encoding="utf-8"))["cases"]


class StructureTest(unittest.TestCase):
    def test_shared_cases(self):
        for case in CASES:
            with self.subTest(case["name"]):
                self.assertEqual(structure.parse(case["text"]), case["blocks"])
                self.assertEqual(len(structure.problems(case["text"])), case["problems"])

    def test_compose_writes_what_parse_reads(self):
        text = structure.compose("Jar alerts change (4(2)).",
                                 [{"heading": "Alerts:", "points": ["Text above ₹800.", "  An email\n always. "]},
                                  {"heading": None, "points": ["A point with no theme."]},
                                  {"heading": "Empty", "points": [""]}],
                                 [{"what": "Days | to report", "before": None, "now": "5 calendar days"}])
        blocks = structure.parse(text)
        self.assertEqual([b["kind"] for b in blocks], ["p", "h", "ul", "ul", "h", "table"])
        self.assertEqual(blocks[2]["items"], ["Text above ₹800.", "An email always."])
        self.assertEqual(blocks[5]["rows"], [["Days / to report", "none", "5 calendar days"]])
        self.assertEqual(structure.problems(text), [])

    def test_checklist(self):
        self.assertEqual(structure.checklist(["Add a field.", " ", "Send it\nnightly."]), "- Add a field.\n- Send it nightly.")


if __name__ == "__main__":
    unittest.main()
