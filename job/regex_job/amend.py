"""Enter hand-written change entries, and apply a regulator's newly published version.

    python -m regex_job.amend --db regex.sqlite --schema ../schema/0002_changes.sql \\
        --entry second-amendment.toml --source rbi --file version.html --version-url https://...

With --file, the published version is parsed and checked, then compared by paragraph
id with what is in force in the database. The difference must be exactly the
paragraphs the entries name, with the same operations; otherwise nothing is
written. Changed paragraphs get a new version from the regulator's text, dated
from the entry's effective date, and the entry is linked to the version before
and the version after.

Without --file, entries that name no paragraphs (standalone or restricted
circulars) are entered on their own. Everything happens in one transaction and
is safe to run again: an entry's text is refreshed, a version already applied is
left alone. Output holds ids and counts only, never document text.
"""
import argparse
import datetime
import json
import pathlib
import re
import sqlite3
import sys

from . import checks, diff, entry, load, normalise
from .model import Footnote, Unit

RE_EFFECT = re.compile(r"with effect from ([A-Z][a-z]+ \d{1,2}, \d{4})")
EMPTY_HASH = normalise.document_hash([])      # a document we hold no paragraphs for


class AmendError(ValueError):
    pass


def _one(con, sql, *args):
    row = con.execute(sql, args).fetchone()
    return row[0] if row else None


def _source_id(con, name):
    con.execute("INSERT OR IGNORE INTO source (name) VALUES (?)", (name,))
    return _one(con, "SELECT id FROM source WHERE name = ?", name)


def _document(con, d, *, refresh):
    """Find or add a document we hold no paragraphs for. Returns its id. An entry on a rulebook's own issue
    (circular type "baseline") finds the loaded rulebook, and leaves its row as the load wrote it."""
    source_id = _source_id(con, d["source"])
    doc_id = _one(con, "SELECT id FROM document WHERE source_id = ? AND circular_number = ?", source_id, d["number"])
    own_issue = refresh and d["type"] == "baseline"
    if doc_id is None and own_issue:
        raise AmendError("%s is not a loaded baseline: give the circular another type" % d["number"])
    if doc_id is None:
        return con.execute(
            "INSERT INTO document (source_id, circular_number, title, issued_date, type, source_url, content_hash, access) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (source_id, d["number"], d["title"] or d["number"], d["issued"], d["type"], d["url"], EMPTY_HASH, d["access"])).lastrowid
    if refresh:
        if _one(con, "SELECT type FROM document WHERE id = ?", doc_id) == "baseline":
            if not own_issue:
                raise AmendError("%s is a loaded baseline: an entry on its own issue has type = \"baseline\"" % d["number"])
            return doc_id
        if own_issue:
            raise AmendError("%s is not a loaded baseline: give the circular another type" % d["number"])
        con.execute("UPDATE document SET title = ?, issued_date = ?, type = ?, source_url = ?, access = ? WHERE id = ?",
                    (d["title"], d["issued"], d["type"], d["url"], d["access"], doc_id))
    return doc_id


def _baseline_id(con, source, number):
    doc_id = _one(con, "SELECT d.id FROM document d JOIN source s ON s.id = d.source_id "
                       "WHERE s.name = ? AND d.circular_number = ? AND d.type = 'baseline' "
                       "AND EXISTS (SELECT 1 FROM paragraph p WHERE p.document_id = d.id)", source, number)
    if doc_id is None:
        raise AmendError("baseline %s is not loaded" % number)
    return doc_id


def write_entry(con, e) -> int | None:
    """Add or refresh one entry's own rows. Returns the change id, or None for a restricted circular."""
    doc_id = _document(con, e["circular"], refresh=True)
    if e["baseline"]:
        base = _baseline_id(con, e["circular"]["source"], e["baseline"])
        con.execute("INSERT OR IGNORE INTO document_link VALUES (?, ?, 'amends')", (doc_id, base))
    for link in e["links"]:
        to = _document(con, link["doc"], refresh=False)
        con.execute("INSERT OR IGNORE INTO document_link VALUES (?, ?, ?)", (doc_id, to, link["kind"]))
    if e["listed_only"]:
        return None

    fields = (doc_id, e["title"], e["what_changed"], e["system_impact"], e["review_state"],
              e.get("provider"), e.get("model"), e.get("prompt_version"))
    change_id = _one(con, "SELECT id FROM change WHERE slug = ?", e["slug"])
    if change_id is None:
        change_id = con.execute("INSERT INTO change (document_id, title, what_changed, system_impact, review_state, "
                                "provider, model, prompt_version, slug) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                fields + (e["slug"],)).lastrowid
    else:
        con.execute("UPDATE change SET document_id = ?, title = ?, what_changed = ?, system_impact = ?, review_state = ?, "
                    "provider = ?, model = ?, prompt_version = ? WHERE id = ?", fields + (change_id,))

    t = e["timeline"]
    depends = _document(con, e["depends_on"], refresh=False) if e["depends_on"] else None
    moved = con.execute("SELECT expires, expires_moved_by FROM timeline WHERE change_id = ?", (change_id,)).fetchone()
    expires, moved_by = (moved[0], moved[1]) if moved and moved[1] else (t["expires"], None)   # a moved date stays moved
    con.execute("INSERT OR REPLACE INTO timeline (change_id, draft, comments_until, issued, effective, comply_by, expires, "
                "expires_moved_by, depends_on) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (change_id, t["draft"], t["comments_until"], t["issued"], t["effective"], t["comply_by"], expires, moved_by, depends))

    con.execute("DELETE FROM applicability WHERE change_id = ?", (change_id,))
    con.executemany("INSERT INTO applicability VALUES (?, ?)", [(change_id, r) for r in e["who_must_act"]])
    con.execute("DELETE FROM change_product WHERE change_id = ?", (change_id,))
    for p in e["products"]:
        product_id = _one(con, "SELECT p.id FROM product p JOIN product_place pp ON pp.product_id = p.id WHERE p.name = ?",
                          p["product"])
        if product_id is None:
            raise AmendError("%s: unknown product %r (not in the taxonomy)" % (e["slug"], p["product"]))
        topic_id = None
        if p["topic"]:
            con.execute("INSERT OR IGNORE INTO topic (name) VALUES (?)", (p["topic"],))
            topic_id = _one(con, "SELECT id FROM topic WHERE name = ?", p["topic"])
        con.execute("INSERT INTO change_product VALUES (?, ?, ?)", (change_id, product_id, topic_id))

    awaiting = e.get("awaiting") or []
    if awaiting or _one(con, "SELECT 1 FROM sqlite_master WHERE name = 'change_awaiting'"):
        con.execute("DELETE FROM change_awaiting WHERE change_id = ?", (change_id,))
        if awaiting:
            base = _baseline_id(con, e["circular"]["source"], e["baseline"])
            con.executemany("INSERT INTO change_awaiting VALUES (?, ?, ?, ?, ?, ?, ?)",
                            [(change_id, base, p["id"], p["operation"], p["scope"] or "paragraph", p["clause"], p["effective"])
                             for p in awaiting])

    for m in e["moves_expiry"]:
        other = _one(con, "SELECT id FROM change WHERE slug = ?", m["change"])
        if other is None:
            raise AmendError("%s moves the expiry of %s, which is not entered yet" % (e["slug"], m["change"]))
        con.execute("UPDATE timeline SET expires = ?, expires_moved_by = ? WHERE change_id = ?", (m["expires"], change_id, other))
    return change_id


def in_force(con, document_id) -> dict:
    """para_id -> (paragraph row id, version row id, Unit) for every paragraph with an open version."""
    out = {}
    for pid, para_id, vid, text, tables, notes in con.execute(
            "SELECT p.id, p.para_id, v.id, v.text, v.tables, v.footnotes FROM paragraph p "
            "JOIN paragraph_version v ON v.paragraph_id = p.id AND v.valid_to IS NULL "
            "WHERE p.document_id = ? ORDER BY p.position", (document_id,)):
        unit = Unit(id=para_id, parent=None, level=0, text=text, tables=json.loads(tables),
                    footnotes=[Footnote(**f) for f in json.loads(notes)])
        out[para_id] = (pid, vid, unit)
    return out


def withdraw(con, document_id, change_id=None) -> dict:
    """Take out the provisional versions regex_job.provisional read from circulars at issue (of one change, or of
    every change to the document), so the regulator's own version is compared with the regulator's own text.
    A change's rows are provisional while it is still awaiting the paragraph. Rows of paragraphs an amendment
    was to insert stay, with no version. Returns {(change id, paragraph id): (operation, text key)} taken out."""
    if not _one(con, "SELECT 1 FROM sqlite_master WHERE name = 'change_awaiting'"):
        return {}
    out = {}
    for cp, change, para, op, before, after, text, tables, notes in con.execute(
            "SELECT cp.id, cp.change_id, p.para_id, cp.operation, cp.version_before, cp.version_after, v.text, v.tables, v.footnotes "
            "FROM change_paragraph cp JOIN paragraph p ON p.id = cp.paragraph_id "
            "JOIN change_awaiting a ON a.change_id = cp.change_id AND a.document_id = p.document_id AND a.para_id = p.para_id "
            "LEFT JOIN paragraph_version v ON v.id = cp.version_after "
            "WHERE p.document_id = ? AND cp.change_id = COALESCE(?, cp.change_id) ORDER BY cp.id DESC",
            (document_id, change_id)).fetchall():
        out[change, para] = (op, "" if after is None else normalise.unit_key(Unit(
            id=para, parent=None, level=0, text=text, tables=json.loads(tables), footnotes=[Footnote(**f) for f in json.loads(notes)])))
        con.execute("DELETE FROM change_paragraph WHERE id = ?", (cp,))
        con.execute("DELETE FROM paragraph_version WHERE id = ?", (after,))
        con.execute("UPDATE paragraph_version SET valid_to = NULL WHERE id = ?", (before,))
    return out


def _with_items(found, named, doc) -> dict:
    """named, with the items of a paragraph an entry says is inserted or deleted: an entry that inserts 76A
    inserts 76A(1) with it, and the published version shows each as a paragraph of its own."""
    parents = {u.id: u.parent for u in doc.units}
    out = dict(named)
    for i, c in found.items():
        up = i
        while i not in named and up is not None:
            up = parents[up] if up in parents else _above(up)
            if up in named:
                if named[up]["operation"] == c.operation and c.operation in ("insert", "delete"):
                    out[i] = dict(named[up], id=i)
                break
    return out


def _above(para_id):
    m = re.match(r"^(.*)\([^()]+\)$", para_id)
    return m.group(1) if m else para_id.rsplit(".", 1)[0] if "." in para_id else None


def _provisional_report(taken, named, doc, found) -> dict:
    """How the provisional text of the paragraphs now published compares with the regulator's: ids only."""
    units = {u.id: u for u in doc.units}
    out = {"same": [], "differs": []}
    for i, p in named.items():
        if (p["change"], i) not in taken:
            continue
        op, was = taken[p["change"], i]
        whole = ""
        if i in units:                      # an inserted paragraph was read in one piece, its items with it
            parts = [normalise.unit_key(units[i]).split("|")]
            under = [u for u in doc.units if u.id in found and u.id != i and u.id.startswith(i + "(")] if op == "insert" else []
            parts += [[normalise.key(u.id[len(i):].rsplit("(", 1)[1]) + k if n == 0 else k
                       for n, k in enumerate(normalise.unit_key(u).split("|"))] for u in under]
            whole = "|".join("".join(x) for x in zip(*parts))
        out["same" if was == whole else "differs"].append(i)
    return out


def _endnote_warnings(doc, named) -> list:
    """The regulator's amendment endnotes are a second check on what changed and from when."""
    notes = {}
    for uid, text in doc.endnotes:
        notes.setdefault(uid, []).append(text)
    out = []
    for p in named.values():
        if p["operation"] == "delete":
            continue
        dates = [load_date(m) for t in notes.get(p["id"], []) for m in RE_EFFECT.findall(t)]
        if p["id"] not in notes:
            out.append("%s: no amendment endnote on the published version" % p["id"])
        elif dates and p["effective"] not in dates:
            out.append("%s: endnote dates differ from the entry's effective date" % p["id"])
    return out


def load_date(s):
    """ISO date from a date as the regulator prints it, or None."""
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y"):
        try:
            return datetime.datetime.strptime(normalise.squash(s), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def apply_version(con, doc, entries, change_ids, *, version_url=None, r2_key=None, taken=None) -> dict:
    """Apply one published version. The diff must equal what the entries name."""
    numbers = {e["baseline"] for e in entries if e["paragraphs"]}
    if len(numbers) != 1:
        raise AmendError("a published version needs entries that name paragraphs of one baseline")
    if doc.number not in numbers:
        raise AmendError("the file is a version of %s, the entries amend %s" % (doc.number, numbers.pop()))
    base = _baseline_id(con, doc.source, doc.number)
    content_hash = normalise.document_hash(doc.units)
    if not _one(con, "SELECT 1 FROM document_version WHERE document_id = ?", base):
        # first later version: record the loaded baseline as the version it is
        con.execute("INSERT INTO document_version (document_id, label, published_date, source_url, r2_key, content_hash) "
                    "SELECT id, version_label, issued_date, source_url, r2_key, content_hash FROM document WHERE id = ?", (base,))
    if _one(con, "SELECT 1 FROM document_version WHERE document_id = ? AND content_hash = ?", base, content_hash):
        return {"version": "already applied", "label": doc.version_label}

    current = in_force(con, base)
    found = {c.id: c for c in diff.diff([u for _, _, u in current.values()], doc.units)}
    named = {}
    for e in entries:
        for p in e["paragraphs"]:
            if p["id"] in named:
                raise AmendError("%s is named by two entries" % p["id"])
            named[p["id"]] = dict(p, change=change_ids[e["slug"]], document=_one(
                con, "SELECT document_id FROM change WHERE id = ?", change_ids[e["slug"]]))
    asked, named = named, _with_items(found, named, doc)
    problems = ["%s changed in the published version but no entry names it" % i for i in found if i not in named]
    problems += ["%s is named by an entry but did not change in the published version" % i for i in named if i not in found]
    for i in found.keys() & named.keys():
        if found[i].operation != named[i]["operation"]:
            problems.append("%s: entry says %s, the published version shows %s" % (i, named[i]["operation"], found[i].operation))
        elif named[i]["scope"] == "footnote" and found[i].scope != "footnote":
            problems.append("%s: entry says footnote only, but the paragraph's own text changed" % i)
    if problems:
        raise AmendError("published version and entries disagree:\n  " + "\n  ".join(problems))

    rows = {i: pid for i, (pid, _, _) in current.items()}
    rows.update(dict(con.execute("SELECT para_id, id FROM paragraph WHERE document_id = ?", (base,))))
    for position, u in enumerate(doc.units):
        p = named.get(u.id)
        if p and p["operation"] == "insert" and u.id not in rows:
            if u.parent is not None and u.parent not in rows:
                raise AmendError("%s has unknown parent %s" % (u.id, u.parent))
            rows[u.id] = con.execute(
                "INSERT INTO paragraph (document_id, para_id, parent_id, level, position, heading, marker_source) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (base, u.id, rows.get(u.parent), u.level, position, u.heading, u.marker_source)).lastrowid
        else:
            con.execute("UPDATE paragraph SET position = ? WHERE id = ?", (position, rows[u.id]))
        if not p:
            continue
        before = current[u.id][1] if u.id in current else None
        if before:
            _close(con, before, p["effective"], u.id)
        after = con.execute(
            "INSERT INTO paragraph_version (paragraph_id, text, tables, footnotes, content_hash, valid_from, introduced_by, origin, verify_state) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'regulator', 'verified')",
            (rows[u.id], u.text, json.dumps(u.tables, ensure_ascii=False),
             json.dumps([{"mark": f.mark, "text": f.text} for f in u.footnotes], ensure_ascii=False),
             normalise.unit_hash(u), p["effective"], p["document"])).lastrowid
        _link(con, p, rows[u.id], before, after, found[u.id].scope)
    for i, p in named.items():
        if p["operation"] == "delete":
            _close(con, current[i][1], p["effective"], i)
            _link(con, p, current[i][0], current[i][1], None, "paragraph")

    con.execute("INSERT INTO document_version (document_id, label, published_date, source_url, r2_key, content_hash) VALUES (?, ?, ?, ?, ?, ?)",
                (base, doc.version_label, load_date(doc.version_label or ""), version_url, r2_key, content_hash))
    ops = {}
    for c in found.values():
        ops[c.operation] = ops.get(c.operation, 0) + 1
    return {"version": "applied", "label": doc.version_label, "paragraphs": sorted(found), "operations": ops,
            "footnote_only": sorted(i for i, c in found.items() if c.scope == "footnote"),
            "provisional": _provisional_report(taken or {}, asked, doc, found),
            "warnings": _endnote_warnings(doc, asked)}


def _close(con, version_id, effective, para_id):
    if _one(con, "SELECT valid_from FROM paragraph_version WHERE id = ?", version_id) > effective:
        raise AmendError("%s: effective date %s is before the version it replaces" % (para_id, effective))
    con.execute("UPDATE paragraph_version SET valid_to = ? WHERE id = ?", (effective, version_id))


def _link(con, p, paragraph_row, before, after, found_scope):
    con.execute("INSERT INTO change_paragraph (change_id, paragraph_id, version_before, version_after, operation, scope, source_clause) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (p["change"], paragraph_row, before, after, p["operation"], p["scope"] or found_scope, p["clause"]))


def run(db, entries, doc=None, *, schema_sql=None, version_url=None, r2_key=None, dry_run=False) -> dict:
    """Enter the entries and, if doc is given, apply it as the next published version. One transaction."""
    con = sqlite3.connect(db) if isinstance(db, (str, pathlib.Path)) else db
    try:
        if schema_sql:
            con.executescript(schema_sql)
        con.execute("BEGIN")
        base = _one(con, "SELECT d.id FROM document d JOIN source s ON s.id = d.source_id WHERE s.name = ? AND "
                         "d.circular_number = ? AND d.type = 'baseline'", doc.source, doc.number) if doc is not None else None
        taken = withdraw(con, base) if base else {}
        change_ids = {e["slug"]: write_entry(con, e) for e in entries}
        out = {"entries": [e["slug"] for e in entries],
               "listed_only": [e["slug"] for e in entries if e["listed_only"]]}
        if doc is not None:
            out.update(apply_version(con, doc, entries, change_ids, version_url=version_url, r2_key=r2_key, taken=taken))
        for e in entries:
            if e["paragraphs"] and not _one(con, "SELECT 1 FROM change_paragraph WHERE change_id = ?", change_ids[e["slug"]]):
                raise AmendError("%s names paragraphs that no applied version carries; give the published version that carries them"
                                 % e["slug"])
        out["result"] = "checked, not written" if dry_run else "written"
        con.execute("ROLLBACK" if dry_run else "COMMIT")
        return out
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        if isinstance(db, (str, pathlib.Path)):
            con.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True, help="SQLite file holding the loaded baselines")
    ap.add_argument("--schema", help="schema SQL to apply first (safe to re-apply)")
    ap.add_argument("--entry", action="append", required=True, help="entry TOML file; repeat for several")
    ap.add_argument("--source", choices=["rbi", "npci", "sebi", "fiu-ind"], help="with --file: which parser reads it")
    ap.add_argument("--file", help="the regulator's newly published version of the baseline")
    ap.add_argument("--version-url")
    ap.add_argument("--dry-run", action="store_true", help="check everything, write nothing")
    args = ap.parse_args(argv)
    if bool(args.file) != bool(args.source):
        ap.error("--file and --source go together")
    try:
        entries = [entry.read(p) for p in args.entry]
        doc = None
        if args.file:
            doc = load.parse_file(args.source, args.file)
            checks.run(doc)
        schema_sql = pathlib.Path(args.schema).read_text() if args.schema else None
        out = run(args.db, entries, doc, schema_sql=schema_sql, version_url=args.version_url, dry_run=args.dry_run)
    except (checks.CheckError, ValueError) as e:
        print("FAILED: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
