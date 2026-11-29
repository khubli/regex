"""Schema files must run on Cloudflare D1, which is stricter than plain SQLite in places."""
import pathlib
import re
import unittest

SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "schema"


class D1Limits(unittest.TestCase):
    def test_no_compound_selects(self):
        # D1 refused 0008's seed rows joined with UNION ALL ("too many terms in compound SELECT"),
        # which local SQLite accepted; seed one row per statement instead.
        for path in sorted(SCHEMA.glob("*.sql")):
            code = "\n".join(line.split("--", 1)[0] for line in path.read_text().splitlines())
            with self.subTest(path.name):
                self.assertNotRegex(code, re.compile(r"\b(UNION|INTERSECT|EXCEPT)\b", re.I))


if __name__ == "__main__":
    unittest.main()
