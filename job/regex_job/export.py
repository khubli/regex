"""Write the whole database as SQL that replaces the data in Cloudflare D1.

    python -m regex_job.export --db regex.sqlite --out d1.sql
    npx wrangler d1 execute regex --remote --file d1.sql

The schema files are applied to D1 first, as migrations; this file carries data
only. It deletes every row, children first, then inserts every row, parents
first, so D1's foreign key checks pass. D1 runs the file as one batch. A table
in the database that this module does not know about stops the export, so a new
migration cannot be left out silently. Tables in D1_ONLY are written by the Worker,
not the build, so the export leaves them alone: neither deleted nor filled.
"""
import argparse
import pathlib
import sqlite3
import sys

# Parents before children.
TABLES = ("source", "document", "paragraph", "paragraph_version", "document_version", "product", "topic",
          "change", "change_paragraph", "timeline", "applicability", "change_product", "document_link", "topic_map",
          "change_awaiting")
# Written by the Worker in D1 and never rebuilt: the export must not delete them.
D1_ONLY = ("access_request",)


def literal(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def statements(con):
    present = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
    unknown = sorted(present - set(TABLES) - set(D1_ONLY))
    if unknown:
        raise ValueError("tables the export does not know: %s" % ", ".join(unknown))
    tables = [t for t in TABLES if t in present]
    for t in reversed(tables):
        yield "DELETE FROM %s;" % t
    for t in tables:
        cols = [r[1] for r in con.execute("PRAGMA table_info(%s)" % t)]
        order = "id" if "id" in cols else ", ".join(cols)
        for row in con.execute("SELECT %s FROM %s ORDER BY %s" % (", ".join(cols), t, order)):
            yield "INSERT INTO %s (%s) VALUES (%s);" % (t, ", ".join(cols), ", ".join(literal(v) for v in row))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    con = sqlite3.connect(args.db)
    try:
        lines = list(statements(con))
    except ValueError as e:
        print("FAILED: %s" % e, file=sys.stderr)
        return 1
    finally:
        con.close()
    pathlib.Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print('{"statements": %d}' % len(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
