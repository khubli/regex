"""Write the SQL that makes Cloudflare D1's data match the build.

    python -m regex_job.export --db regex.sqlite --out d1.sql                       # everything
    python -m regex_job.export --db regex.sqlite --current d1-now.sql --out d1.sql  # only what changed
    npx wrangler d1 execute regex --remote --file d1.sql

The schema files are applied to D1 first, as migrations; this file carries data
only. Without --current it deletes every row, children first, then inserts every
row, parents first, so D1's foreign key checks pass. D1 runs the file as one batch.

A deploy passes --current: what D1 holds now, as `wrangler d1 export --no-schema`
wrote it for the tables below. The build is first given D1's ids, matching rows by
natural key (NATURAL), so a row that only moved in the build's numbering is not
written. Then new rows are inserted, changed rows updated in the columns that changed,
and gone rows deleted; a deploy that changes no data writes nothing. D1's free plan
counts every row written, and every index entry with it, against a daily write limit
for the whole account: reloading everything cost about 20k rows a deploy (28 Nov 2026),
and renumbered rows still cost 13k to 37k a deploy (17 Dec 2026).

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
TABLES = ("source", "source_status", "document", "paragraph", "paragraph_version", "document_version", "product", "sector", "suite",
          "product_place", "topic", "change", "change_paragraph", "timeline", "applicability", "change_product",
          "document_link", "topic_map", "topic_map_also", "change_awaiting", "rule_summary", "rule_summary_cite")
# Written by the Worker in D1 and never rebuilt: the export must not delete them.
D1_ONLY = ("access_request",)
# How a row of each table with a numeric id is known again from one build to the next, so that it keeps
# the id D1 gave it: candidate keys, tried in turn (`match`). A new table with an id needs one here.
NATURAL = {
    "source": [("name",)],
    "document": [("source_id", "circular_number", "content_hash"), ("source_id", "circular_number", "type")],
    "paragraph": [("document_id", "para_id")],
    "paragraph_version": [("paragraph_id", "introduced_by", "valid_from"), ("paragraph_id", "content_hash")],
    "document_version": [("document_id", "content_hash"), ("document_id", "label")],
    "product": [("name",)],
    "sector": [("name",)],
    "suite": [("name",)],
    "topic": [("name",)],
    "change": [("slug",)],
    "change_paragraph": [("change_id", "paragraph_id")],
    "rule_summary": [("product_id", "topic_id", "document_id", "position")],
}
SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "schema"
CHUNK = 200                      # ids per DELETE ... IN (...)
# D1 refuses a statement over 100 KB (SQLITE_TOOBIG). A row longer than MAX_STATEMENT is inserted with
# its long text columns empty, and their text appended by UPDATEs of at most PIECE bytes
# each (2 Dec 2026: one annexure of a SEBI master circular, a long table, is about 400 KB).
MAX_STATEMENT = 90_000
PIECE = 60_000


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


def _size(statement):
    return len(statement.encode("utf-8"))


def pieces(text, limit=PIECE):
    """`text` cut into consecutive pieces whose SQL literals are at most about `limit` bytes each."""
    out, start, size = [], 0, 0
    for i, ch in enumerate(text):
        n = len(ch.encode("utf-8")) * (2 if ch == "'" else 1)
        if size + n > limit and i > start:
            out.append(text[start:i])
            start, size = i, 0
        size += n
    out.append(text[start:])
    return out


def insert(t, cols, row, key=()):
    """The statements that insert one row: one INSERT, or for a row too long for D1 an INSERT with its
    long text columns empty followed by UPDATEs that append them piece by piece, found by the table's key."""
    whole = "INSERT INTO %s (%s) VALUES (%s);" % (t, ", ".join(cols), ", ".join(literal(v) for v in row))
    if _size(whole) <= MAX_STATEMENT:
        return [whole]
    if not key:
        raise ValueError("a row of %s is too long for one D1 statement and the table has no key" % t)
    head, rest = list(row), []
    for i, v in enumerate(row):
        if isinstance(v, str) and _size(literal(v)) > PIECE:
            head[i] = ""
            rest += [(cols[i], p) for p in pieces(v)]
    where = " AND ".join("%s = %s" % (c, literal(row[cols.index(c)])) for c in key)
    out = ["INSERT INTO %s (%s) VALUES (%s);" % (t, ", ".join(cols), ", ".join(literal(v) for v in head))]
    out += ["UPDATE %s SET %s = %s || %s WHERE %s;" % (t, c, c, literal(p), where) for c, p in rest]
    if max(_size(s) for s in out) > MAX_STATEMENT:
        raise ValueError("a row of %s is too long for D1 even in pieces" % t)
    return out


def statements(con):
    """Every row again: delete all, insert all."""
    ts = tables(con)
    for t in reversed(ts):
        yield "DELETE FROM %s;" % t
    for t in ts:
        cols, key = columns(con, t)
        for row in rows(con, t, cols):
            yield from insert(t, cols, row, key)


def schema_sql():
    return "".join(p.read_text(encoding="utf-8") for p in sorted(SCHEMA.glob("0*.sql")))


def read_dump(text):
    """D1's rows, as `wrangler d1 export --no-schema` wrote them, in an in-memory database with the engine's schema."""
    con = sqlite3.connect(":memory:")
    con.executescript(schema_sql())
    con.executescript("".join("DELETE FROM %s;" % t for t in TABLES))    # the schema seeds some rows; the dump has D1's own
    con.executescript(text)
    return con


def references(con, t):
    """(parent table, child column, parent column) for each foreign key of table t."""
    return [(r[2], r[3], r[4]) for r in con.execute("PRAGMA foreign_key_list(%s)" % t)]


def depths(rs, cols, col):
    """How deep each row sits under the rows of its own table it points at through `col` (paragraph.parent_id)."""
    at, ia = cols.index(col), cols.index("id")
    up = {r[ia]: r[at] for r in rs}
    memo = {}

    def depth(i):
        chain = []
        while i in up and i not in memo and i not in chain:
            chain.append(i)
            i = up[i]
        d = memo.get(i, -1 if i not in up else 0)
        for j in reversed(chain):
            d += 1
            memo[j] = d
        return memo[chain[0]] if chain else memo.get(i, 0)

    return {i: depth(i) for i in up}


def changes(con, now):
    """The statements that turn D1's rows (`now`) into the build's (`con`), touching only rows that differ.

    The build is first given D1's ids (`stick`), so a row that is the same in both keeps its id and is not
    written at all, wherever the build numbered it. Then a new row is inserted, a row that is gone is
    deleted, and a row whose columns changed is updated in place, only in the columns that changed: D1
    counts an UPDATE as one row written, plus the indexes over the columns it changes, where a delete and
    insert would count the row and every index twice, and would take with it every row pointing at it.
    Inserts go parents first, then updates, then deletes children first, so D1, which checks foreign keys
    after each statement, never sees a row pointing at nothing. If an insert or update would take a unique
    value still held by another row, the whole diff falls back to deleting and inserting again (`rewrite`).
    Returns the statements and, per table, how many rows were inserted, updated and deleted."""
    built = stick(con, now)
    try:
        out = update(built, now)
        return out if out is not None else rewrite(built, now)
    finally:
        built.close()


def match(t, cols, build, now):
    """{build id: D1 id} for table t: a build row takes the id of the D1 row with the same natural key
    (NATURAL, tried in turn, only where the key picks one row on each side); a row D1 lacks gets a new
    id above any D1 holds."""
    if t not in NATURAL:
        raise ValueError("no natural key for %s: add it to export.NATURAL" % t)
    ia = cols.index("id")
    ids, left_b, left_n = {}, list(build), list(now)
    for cand in NATURAL[t]:
        at = [cols.index(c) for c in cand]
        nk = lambda r: tuple(r[i] for i in at)
        cb, cn = Counter(nk(r) for r in left_b), Counter(nk(r) for r in left_n)
        by = {nk(r): r[ia] for r in left_n}
        for r in left_b:
            k = nk(r)
            if cb[k] == 1 and cn[k] == 1:
                ids[r[ia]] = by[k]
        taken = set(ids.values())
        left_b = [r for r in left_b if r[ia] not in ids]
        left_n = [r for r in left_n if r[ia] not in taken]
    nxt = max((r[ia] for r in now), default=0) + 1
    for r in left_b:
        ids[r[ia]] = nxt
        nxt += 1
    return ids


def stick(con, now):
    """The build (`con`) in a new in-memory database, renumbered with D1's ids (`now`).

    The build numbers rows in load order, so a baseline or topic added early shifts the ids of every
    row after it, though nothing in those rows changed (17 Dec 2026: two new RBI baselines rewrote 16k
    rows). Matched by natural key instead, a row keeps the id D1 gave it, and ids on the site stay put
    from deploy to deploy; rows that point at it are renumbered with it."""
    out = sqlite3.connect(":memory:")
    out.executescript(schema_sql())
    out.executescript("".join("DELETE FROM %s;" % t for t in TABLES))
    maps = {}
    for t in tables(con):
        cols, key = columns(con, t)
        fks = references(con, t)
        refs = [(parent, cols.index(col)) for parent, col, pcol in fks if parent != t and parent in maps]
        own = [cols.index(col) for parent, col, pcol in fks if parent == t]
        build = [list(r) for r in rows(con, t, cols)]
        for r in build:
            for parent, at in refs:
                if r[at] is not None:
                    if r[at] not in maps[parent]:
                        raise ValueError("a row of %s points at a missing %s" % (t, parent))
                    r[at] = maps[parent][r[at]]
        if key == ["id"]:
            ids = maps[t] = match(t, cols, build, rows(now, t, cols))
            ia = cols.index("id")
            for r in build:
                r[ia] = ids[r[ia]]
                for at in own:
                    if r[at] is not None:
                        r[at] = ids[r[at]]
        out.executemany("INSERT INTO %s (%s) VALUES (%s)" % (t, ", ".join(cols), ", ".join("?" * len(cols))), build)
    out.commit()
    return out


def update_statements(t, cols, old, row, key):
    """The statements that change one row in place, setting only the columns that differ; a long text
    column is emptied and appended piece by piece, as `insert` does."""
    where = " AND ".join("%s = %s" % (c, literal(row[cols.index(c)])) for c in key)
    sets = [(c, v) for c, o, v in zip(cols, old, row) if o != v]
    whole = "UPDATE %s SET %s WHERE %s;" % (t, ", ".join("%s = %s" % (c, literal(v)) for c, v in sets), where)
    if _size(whole) <= MAX_STATEMENT:
        return [whole]
    head, rest = [], []
    for c, v in sets:
        if isinstance(v, str) and _size(literal(v)) > PIECE:
            head.append((c, ""))
            rest += [(c, p) for p in pieces(v)]
        else:
            head.append((c, v))
    out = ["UPDATE %s SET %s WHERE %s;" % (t, ", ".join("%s = %s" % (c, literal(v)) for c, v in head), where)]
    out += ["UPDATE %s SET %s = %s || %s WHERE %s;" % (t, c, c, literal(p), where) for c, p in rest]
    if max(_size(s) for s in out) > MAX_STATEMENT:
        raise ValueError("a row of %s is too long for D1 even in pieces" % t)
    return out


def unique_columns(con, t, key):
    """The column lists of t's unique indexes, other than its key."""
    out = []
    for r in con.execute("PRAGMA index_list(%s)" % t).fetchall():
        if r[2]:
            cs = [i[2] for i in con.execute("PRAGMA index_info(%s)" % literal(r[1])).fetchall()]
            if sorted(cs) != sorted(key):
                out.append(cs)
    return out


def update(con, now):
    """`changes` by insert, update and delete, on a build that already carries D1's ids; None when
    an insert or update would collide on a unique column."""
    ts = tables(con)
    early, inserts, updates, deletes, counts = [], {}, {}, {}, {}
    for t in ts:
        cols, key = columns(con, t)
        new, old = rows(con, t, cols), rows(now, t, cols)
        if not key:
            # No key, so nothing points at these rows: a row whose number of copies differs has all its
            # copies deleted first and inserted again with the others.
            nc, oc = Counter(new), Counter(old)
            redo = {r for r in set(nc) | set(oc) if nc[r] != oc[r]}
            early += ["DELETE FROM %s WHERE %s;" % (t, " AND ".join("%s IS %s" % (c, literal(v)) for c, v in zip(cols, r)))
                      for r in sorted(redo, key=repr) if oc[r]]
            ins = [r for r in new if r in redo]
            inserts[t], updates[t], deletes[t] = [s for r in ins for s in insert(t, cols, r)], [], []
            n = {"inserted": len(ins), "updated": 0, "deleted": sum(oc[r] for r in redo)}
            if n["inserted"] or n["deleted"]:
                counts[t] = n
            continue
        at = [cols.index(k) for k in key]
        ident = lambda r: tuple(r[i] for i in at)
        new_by, old_by = {ident(r): r for r in new}, {ident(r): r for r in old}
        added = [r for r in new if ident(r) not in old_by]
        changed = [(old_by[ident(r)], r) for r in new if ident(r) in old_by and old_by[ident(r)] != r]
        gone = [r for r in old if ident(r) not in new_by]
        for cs in unique_columns(con, t, key):
            ui = [cols.index(c) for c in cs]
            holder = {tuple(r[i] for i in ui): ident(r) for r in old}
            for r in added + [r for _, r in changed]:
                u = tuple(r[i] for i in ui)
                if None not in u and holder.get(u, ident(r)) != ident(r):
                    return None
        own = [col for parent, col, pcol in references(con, t) if parent == t and pcol == "id"] if key == ["id"] else []
        if own:
            ia = cols.index("id")
            new_depth, old_depth = depths(new, cols, own[0]), depths(old, cols, own[0])
            added.sort(key=lambda r: new_depth.get(r[ia], 0))
            gone.sort(key=lambda r: (-old_depth.get(r[ia], 0), r[ia]))
        inserts[t] = [s for r in added for s in insert(t, cols, r, key)]
        updates[t] = [s for o, r in changed for s in update_statements(t, cols, o, r, key)]
        if key == ["id"]:
            ids = [r[cols.index("id")] for r in gone]
            deletes[t] = ["DELETE FROM %s WHERE id IN (%s);" % (t, ", ".join(literal(v) for v in ids[n:n + CHUNK]))
                          for n in range(0, len(ids), CHUNK)]
        else:
            deletes[t] = ["DELETE FROM %s WHERE %s;" % (t, " AND ".join("%s = %s" % (c, literal(v)) for c, v in zip(key, ident(r))))
                          for r in gone]
        if added or changed or gone:
            counts[t] = {"inserted": len(added), "updated": len(changed), "deleted": len(gone)}
    body = early + [s for t in ts for s in inserts[t]] + [s for t in ts for s in updates[t]] + \
        [s for t in reversed(ts) for s in deletes[t]]
    return body, counts


def rewrite(con, now):
    """The statements that turn D1's rows (`now`) into the build's (`con`), deleting and inserting again every row that differs.

    Used when updating in place would collide on a unique column (see `changes`).

    A row that changed is deleted and inserted again rather than updated, so a unique column moving
    from one row to another never collides. Deletes go children first and inserts parents first.
    A row that points at a parent being rewritten is rewritten with it, even when the row itself is
    unchanged: D1 checks foreign keys after each statement (it does not honour deferring them to the
    end of the batch), so a parent may never be absent while a row still points at it. That happens
    when the build numbers rows differently, as when a new topic shifts the ids of the ones after it.
    Returns the statements and, per table, how many rows each side touched."""
    ts = tables(con)
    plan = {}
    for t in ts:
        cols, key = columns(con, t)
        new, old = rows(con, t, cols), rows(now, t, cols)
        ident = (lambda r, at=[cols.index(k) for k in key]: tuple(r[i] for i in at)) if key else (lambda r: r)
        new_by, old_by = {}, {}
        for r in new:
            new_by.setdefault(ident(r), []).append(r)
        for r in old:
            old_by.setdefault(ident(r), []).append(r)
        # A row identity is redone when its rows differ between D1 and the build (for a table with no
        # key, the identity is the whole row and "differ" means a different number of copies).
        redo = {i for i in set(new_by) | set(old_by) if new_by.get(i, []) != old_by.get(i, [])}
        plan[t] = {"cols": cols, "key": key, "ident": ident, "new_by": new_by, "old_by": old_by, "redo": redo}
    # Cascade: a row in D1 that points at a parent row being deleted is redone too, parents first, and
    # again within a table that points at itself (paragraph, product) until nothing more is added.
    for t in ts:
        p = plan[t]
        refs = [(parent, col, pcol) for parent, col, pcol in references(con, t) if parent in plan]
        if not refs:
            continue
        while True:
            added = False
            for parent, col, pcol in refs:
                pp = plan[parent]
                gone = {r[pp["cols"].index(pcol)] for i in pp["redo"] for r in pp["old_by"].get(i, [])}
                if not gone:
                    continue
                at = p["cols"].index(col)
                for i, rs in p["old_by"].items():
                    if i not in p["redo"] and any(r[at] in gone for r in rs):
                        p["redo"].add(i)
                        added = True
            if not added or not any(parent == t for parent, _, _ in refs):
                break
    deletes, inserts, counts = {}, {}, {}
    for t in ts:
        p = plan[t]
        cols, key = p["cols"], p["key"]
        redo = sorted(p["redo"], key=lambda i: tuple("" if v is None else str(v) for v in i)) if not key else sorted(p["redo"], key=repr)
        gone = [i for i in redo if p["old_by"].get(i)]
        # A table that points at itself (paragraph, product) deletes its deepest rows first and inserts
        # its shallowest first: each DELETE of a chunk is checked on its own, and a chunk may not take a
        # parent while a child in a later chunk still points at it (29 Nov 2026, when a second RBI
        # baseline renumbered every paragraph and the deploy stopped on a foreign key).
        own = [col for parent, col, pcol in references(con, t) if parent == t and pcol == "id"] if key == ["id"] else []
        old_depth = depths([r for rs in p["old_by"].values() for r in rs], cols, own[0]) if own else {}
        new_depth = depths(rows(con, t, cols), cols, own[0]) if own else {}
        if key == ["id"]:
            ids = sorted((i[0] for i in gone), key=lambda v: (-old_depth.get(v, 0), v))
            dels = ["DELETE FROM %s WHERE id IN (%s);" % (t, ", ".join(literal(v) for v in ids[n:n + CHUNK]))
                    for n in range(0, len(ids), CHUNK)]
        elif key:
            dels = ["DELETE FROM %s WHERE %s;" % (t, " AND ".join("%s = %s" % (c, literal(v)) for c, v in zip(key, i)))
                    for i in gone]
        else:
            dels = ["DELETE FROM %s WHERE %s;" % (t, " AND ".join("%s IS %s" % (c, literal(v)) for c, v in zip(cols, i)))
                    for i in gone]
        want = set(p["redo"])
        ins = [r for r in rows(con, t, cols) if p["ident"](r) in want]          # in the build's own order
        if own:
            ins.sort(key=lambda r: new_depth.get(r[cols.index("id")], 0))         # stable: build order within a depth
        deletes[t] = dels
        inserts[t] = [s for r in ins for s in insert(t, cols, r, key)]
        gone_n = sum(len(p["old_by"][i]) for i in gone)
        if gone_n or ins:
            counts[t] = {"inserted": len(ins), "updated": 0, "deleted": gone_n}
    body = [s for t in reversed(ts) for s in deletes[t]] + [s for t in ts for s in inserts[t]]
    return body, counts


def rows_written(con, counts):
    """About how many rows D1 counts as written for `counts`: an insert is one row plus one per index
    on its table, a delete one row, an update one row plus the indexes over the columns it changed
    (taken as none). Fitted to D1's own counts of the deploys of 17 Dec 2026."""
    try:
        return sum(n["inserted"] * (1 + len(con.execute("PRAGMA index_list(%s)" % t).fetchall())) + n["updated"] + n["deleted"]
                   for t, n in counts.items())
    finally:
        con.close()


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
        out["rows_written_about"] = rows_written(sqlite3.connect(args.db), counts)
    print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
