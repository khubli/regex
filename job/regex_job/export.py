"""Write the SQL that makes Cloudflare D1's data match the build.

    python -m regex_job.export --db regex.sqlite --out d1.sql                       # everything
    python -m regex_job.export --db regex.sqlite --current d1-now.sql --out d1.sql  # only what changed
    npx wrangler d1 execute regex --remote --file d1.sql

The schema files are applied to D1 first, as migrations; this file carries data
only. Without --current it deletes every row, children first, then inserts every
row, parents first, so D1's foreign key checks pass. D1 runs the file as one batch.

A deploy passes --current: what D1 holds now, as `wrangler d1 export --no-schema`
wrote it for the tables below. Then only rows that differ are deleted and inserted
again, so a deploy that changes no data writes nothing. D1's free plan counts every
row deleted or inserted, and every index entry with it, against a daily write limit
for the whole account; reloading everything cost about 20k rows a deploy (28 Nov 2026).

A table in the database that this module does not know about stops the export, so a
new migration cannot be left out silently. Tables in D1_ONLY are written by the Worker,
not the build, so the export leaves them alone: neither read, deleted nor filled.
"""
import argparse
import json
import pathlib
import sqlite3
import sys
from collections import Counter

# Parents before children.
TABLES = ("source", "document", "paragraph", "paragraph_version", "document_version", "product", "sector", "suite",
          "product_place", "topic", "change", "change_paragraph", "timeline", "applicability", "change_product",
          "document_link", "topic_map", "topic_map_also", "change_awaiting", "rule_summary", "rule_summary_cite")
# Written by the Worker in D1 and never rebuilt: the export must not delete them.
D1_ONLY = ("access_request",)
SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "schema"
CHUNK = 200                      # ids per DELETE ... IN (...)


def literal(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def tables(con):
    present = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
    unknown = sorted(present - set(TABLES) - set(D1_ONLY))
    if unknown:
        raise ValueError("tables the export does not know: %s" % ", ".join(unknown))
    return [t for t in TABLES if t in present]


def columns(con, t):
    """The table's columns, and its primary key columns in key order (none for a table without one)."""
    info = con.execute("PRAGMA table_info(%s)" % t).fetchall()
    return [r[1] for r in info], [r[1] for r in sorted((r for r in info if r[5]), key=lambda r: r[5])]


def rows(con, t, cols):
    order = "id" if "id" in cols else ", ".join(cols)
    return con.execute("SELECT %s FROM %s ORDER BY %s" % (", ".join(cols), t, order)).fetchall()


def insert(t, cols, row):
    return "INSERT INTO %s (%s) VALUES (%s);" % (t, ", ".join(cols), ", ".join(literal(v) for v in row))


def statements(con):
    """Every row again: delete all, insert all."""
    ts = tables(con)
    for t in reversed(ts):
        yield "DELETE FROM %s;" % t
    for t in ts:
        cols, _ = columns(con, t)
        for row in rows(con, t, cols):
            yield insert(t, cols, row)


def schema_sql():
    return "".join(p.read_text(encoding="utf-8") for p in sorted(SCHEMA.glob("0*.sql")))


def read_dump(text):
    """D1's rows, as `wrangler d1 export --no-schema` wrote them, in an in-memory database with the engine's schema."""
    con = sqlite3.connect(":memory:")
    con.executescript(schema_sql())
    con.executescript("".join("DELETE FROM %s;" % t for t in TABLES))    # the schema seeds some rows; the dump has D1's own
    con.executescript(text)
    return con


def changes(con, now):
    """The statements that turn D1's rows (`now`) into the build's (`con`), touching only rows that differ.

    A row that changed is deleted and inserted again rather than updated, so a unique column moving
    from one row to another never collides. Deletes go children first and inserts parents first;
    foreign keys are checked at the end of the batch, since a changed parent is briefly absent.
    Returns the statements and, per table, how many rows each side touched."""
    ts = tables(con)
    deletes, inserts, counts = {}, {}, {}
    for t in ts:
        cols, key = columns(con, t)
        new, old = rows(con, t, cols), rows(now, t, cols)
        dels, ins = [], []
        if key:
            at = [cols.index(k) for k in key]
            k = lambda r: tuple(r[i] for i in at)
            new_by, old_by = {k(r): r for r in new}, {k(r): r for r in old}
            gone = [kk for kk, r in old_by.items() if new_by.get(kk) != r]
            ins = [r for kk, r in new_by.items() if old_by.get(kk) != r]
            if key == ["id"]:
                ids = [kk[0] for kk in gone]
                dels = ["DELETE FROM %s WHERE id IN (%s);" % (t, ", ".join(literal(i) for i in ids[n:n + CHUNK]))
                        for n in range(0, len(ids), CHUNK)]
            else:
                dels = ["DELETE FROM %s WHERE %s;" % (t, " AND ".join("%s = %s" % (c, literal(v)) for c, v in zip(key, kk)))
                        for kk in gone]
            gone_n = len(gone)
        else:                       # no key: compare whole rows, as many copies as each side holds
            nc, oc = Counter(new), Counter(old)
            differ = [r for r in dict.fromkeys(list(oc) + list(nc)) if oc[r] != nc[r]]
            dels = ["DELETE FROM %s WHERE %s;" % (t, " AND ".join("%s IS %s" % (c, literal(v)) for c, v in zip(cols, r)))
                    for r in differ if oc[r]]
            redo = set(differ)
            ins = [r for r in new if r in redo]
            gone_n = sum(oc[r] for r in differ)
        deletes[t] = dels
        inserts[t] = [insert(t, cols, r) for r in ins]
        if gone_n or ins:
            counts[t] = {"deleted": gone_n, "inserted": len(ins)}
    body = [s for t in reversed(ts) for s in deletes[t]] + [s for t in ts for s in inserts[t]]
    return (["PRAGMA defer_foreign_keys = on;"] + body if body else []), counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--current", help="D1's rows now (wrangler d1 export --no-schema): write only what differs")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    con = sqlite3.connect(args.db)
    try:
        if args.current:
            now = read_dump(pathlib.Path(args.current).read_text(encoding="utf-8"))
            try:
                lines, counts = changes(con, now)
            finally:
                now.close()
        else:
            lines, counts = list(statements(con)), None
    except ValueError as e:
        print("FAILED: %s" % e, file=sys.stderr)
        return 1
    finally:
        con.close()
    pathlib.Path(args.out).write_text("".join(l + "\n" for l in lines), encoding="utf-8")
    out = {"statements": len(lines)}
    if counts is not None:
        out["tables"] = counts
    print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
