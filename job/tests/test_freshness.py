import sqlite3
import unittest

from regex_job import freshness
from tests import util


class Freshness(unittest.TestCase):
    def db(self):
        con = sqlite3.connect(":memory:")
        con.executescript(util.SCHEMAS)
        for name in ("rbi", "npci", "sebi"):
            con.execute("INSERT INTO source (name) VALUES (?)", (name,))
        return con

    def test_how_each_source_is_read(self):
        con = self.db()
        cfg = {"rbi": {"title_words": ["deposit"]}, "npci": {"inbox": "inbox/npci/"}, "limits": {"drafts_per_night": 6}}
        seen = {"sources": {"rbi": {"down_since": "2026-12-08"}, "npci": {"down_since": "2026-12-01"}}}
        out = freshness.write(con, cfg, seen, "2026-12-11")
        self.assertEqual(out, {"rbi": "nightly, down since 2026-12-08", "npci": "by hand", "sebi": "by hand"})
        rows = con.execute("SELECT s.name, st.how, st.down_since, st.built FROM source_status st JOIN source s ON s.id = st.source_id "
                           "ORDER BY s.id").fetchall()
        self.assertEqual(rows, [("rbi", "nightly", "2026-12-08", "2026-12-11"), ("npci", "by hand", None, "2026-12-11"),
                                ("sebi", "by hand", None, "2026-12-11")])

    def test_rewritten_each_build(self):
        con = self.db()
        freshness.write(con, {}, {}, "2026-12-10")
        freshness.write(con, {"sebi": {}}, {}, "2026-12-11")
        self.assertEqual(con.execute("SELECT count(*), max(built) FROM source_status").fetchone(), (3, "2026-12-11"))
        self.assertEqual(con.execute("SELECT how FROM source_status WHERE source_id = 3").fetchone(), ("nightly",))


if __name__ == "__main__":
    unittest.main()
