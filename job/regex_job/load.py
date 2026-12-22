"""Load one baseline document by paragraph.

    python -m regex_job.load --source rbi --file page.html --db regex.sqlite --schema ../schema/0001_baselines.sql

The file is parsed, the parser's checks are run, and only then is anything
written, in a single transaction. Loading the same content twice changes nothing.
The printed summary holds counts and ids only, never document text.
"""
import argparse
import json
import pathlib
import sqlite3
import sys

from . import checks, normalise


def parse_file(source: str, path: str):
    if source == "rbi" and str(path).lower().endswith(".pdf"):
        from . import rbi_pdf                      # a rulebook RBI publishes only as a PDF
        return rbi_pdf.parse(path)
    if source == "rbi":
        from . import rbi_html
        return rbi_html.parse(pathlib.Path(path).read_bytes())
    if source == "npci":
        from . import npci_pdf
        return npci_pdf.parse(path)
    if source == "sebi":
        from . import sebi_pdf
        return sebi_pdf.parse(path)
    if source == "fiu-ind":
        from . import fiu_pdf
        return fiu_pdf.parse(path)
    raise ValueError("unknown source %r" % source)


def summary(doc) -> dict:
    by_level = {}
    for u in doc.units:
        by_level[u.level] = by_level.get(u.level, 0) + 1
    return {
        "source": doc.source, "number": doc.number, "issued": doc.issued, "version": doc.version_label,
        "units": len(doc.units), "by_level": by_level,
        "with_tables": sum(bool(u.tables) for u in doc.units),
        "with_footnotes": sum(bool(u.footnotes) for u in doc.units),
        "from_list_position": sum(u.marker_source == "position" for u in doc.units),
        "implied": [u.id for u in doc.units if u.marker_source == "implied"],
        "excluded": [e[0] for e in doc.excluded], "parser_notes": doc.notes,
        "content_hash": normalise.document_hash(doc.units),
    }


def write(db, doc, *, schema_sql=None, source_url=None, valid_from=None, r2_key=None) -> str:
    """Write the baseline. Returns "loaded" or "unchanged"."""
    valid_from = valid_from or doc.issued
    if not valid_from:
        raise ValueError("no issue date found in the document; pass valid_from")
    if not doc.number or not doc.title:
        raise ValueError("no document number or title found")
    content_hash = normalise.document_hash(doc.units)
    con = sqlite3.connect(db) if isinstance(db, (str, pathlib.Path)) else db
    try:
        if schema_sql:
            con.executescript(schema_sql)
        con.execute("BEGIN")
        con.execute("INSERT OR IGNORE INTO source (name) VALUES (?)", (doc.source,))
        source_id = con.execute("SELECT id FROM source WHERE name = ?", (doc.source,)).fetchone()[0]
        rows = con.execute("SELECT content_hash FROM document WHERE source_id = ? AND circular_number = ? AND type = 'baseline'",
                           (source_id, doc.number)).fetchall()
        if (content_hash,) in rows:
            con.execute("ROLLBACK")
            return "unchanged"
        if rows:
            raise ValueError("baseline %s is already loaded with different content; amendments and new versions "
                             "are not loaded by this command" % doc.number)
        cur = con.execute(
            "INSERT INTO document (source_id, circular_number, title, issued_date, type, version_label, source_url, r2_key, content_hash) "
            "VALUES (?, ?, ?, ?, 'baseline', ?, ?, ?, ?)",
            (source_id, doc.number, doc.title, doc.issued, doc.version_label, source_url, r2_key, content_hash))
        document_id = cur.lastrowid
        row_ids = {}
        for position, u in enumerate(doc.units):
            cur = con.execute(
                "INSERT INTO paragraph (document_id, para_id, parent_id, level, position, heading, marker_source) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (document_id, u.id, row_ids.get(u.parent), u.level, position, u.heading, u.marker_source))
            row_ids[u.id] = cur.lastrowid
            con.execute(
                "INSERT INTO paragraph_version (paragraph_id, text, tables, footnotes, content_hash, valid_from, introduced_by, origin, verify_state) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'regulator', 'verified')",
                (cur.lastrowid, u.text, json.dumps(u.tables, ensure_ascii=False),
                 json.dumps([{"mark": f.mark, "text": f.text} for f in u.footnotes], ensure_ascii=False),
                 normalise.unit_hash(u), valid_from, document_id))
        con.execute("COMMIT")
        return "loaded"
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        if isinstance(db, (str, pathlib.Path)):
            con.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--source", required=True, choices=["rbi", "npci", "sebi", "fiu-ind"])
    ap.add_argument("--file", required=True, help="HTML page (rbi) or PDF (npci, sebi, fiu-ind)")
    ap.add_argument("--db", help="SQLite file to write; omit with --dry-run")
    ap.add_argument("--schema", help="schema SQL to apply first (safe to re-apply)")
    ap.add_argument("--source-url")
    ap.add_argument("--valid-from", help="ISO date; defaults to the issue date in the document")
    ap.add_argument("--dry-run", action="store_true", help="parse and check only")
    args = ap.parse_args(argv)
    try:
        doc = parse_file(args.source, args.file)
        checks.run(doc)
        out = summary(doc)
        if args.dry_run:
            out["result"] = "checked, not written"
        else:
            if not args.db:
                ap.error("--db is required unless --dry-run")
            schema_sql = pathlib.Path(args.schema).read_text() if args.schema else None
            out["result"] = write(args.db, doc, schema_sql=schema_sql, source_url=args.source_url, valid_from=args.valid_from)
    except (checks.CheckError, ValueError) as e:
        print("FAILED: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
