"""Write a baseline's topic map: which products and topic each paragraph belongs to.

    python -m regex_job.topics --db regex.sqlite --schema ../schema/0003_topic_map.sql --map deposits.toml

The map is a hand-written TOML file:

    source = "rbi"
    baseline = "CBM/DOR/2031-32/41"
    products = ["casa", "term deposits"]   # the whole document's products (or product = "casa")
    topic = "general"                 # optional: the whole document's topic

    [[rules]]
    paragraphs = ["5", "4(3)"]        # each paragraph and everything under it
    product = "term deposits"         # optional, or products = [...]: defaults to the document's
    topic = "interest rates"

A paragraph takes the deepest rule above it, so a rule on 4 and another on 4(3)
give 4(3)(i) the second. A product must have a place in the taxonomy
(schema/0008_taxonomy.sql); products are peers, so a paragraph that applies to
two products names both. The document's mapping is replaced as a whole, in one
transaction. Every paragraph a rule names must exist (or be one an entry says
will be inserted) and be named once. Output
holds ids and counts only.
"""
import argparse
import json
import pathlib
import sqlite3
import sys
import tomllib


class MapError(ValueError):
    pass


def read(path) -> dict:
    try:
        raw = tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as err:
        raise MapError("%s: %s" % (pathlib.Path(path).name, err))
    for k in ("source", "baseline"):
        if not raw.get(k):
            raise MapError("map needs %s" % k)
    default = _products(raw)
    if not default:
        raise MapError("map needs product or products")
    rules = [{"paragraph": "*", "products": default, "topic": raw.get("topic")}]
    for r in raw.get("rules", []):
        mine = _products(r)
        if not r.get("paragraphs") or not (r.get("topic") or mine):
            raise MapError("each rule needs paragraphs and a topic or product")
        rules += [{"paragraph": p, "products": mine or default, "topic": r.get("topic")} for p in r["paragraphs"]]
    named = [r["paragraph"] for r in rules]
    twice = sorted({p for p in named if named.count(p) > 1})
    if twice:
        raise MapError("named twice: %s" % ", ".join(twice))
    return {"source": raw["source"], "baseline": raw["baseline"], "rules": rules}


def _products(t: dict) -> list:
    """A table's product or products, as a list without repeats; [] when it names neither."""
    if "product" in t and "products" in t:
        raise MapError("give product or products, not both")
    ps = t.get("products") or ([t["product"]] if t.get("product") else [])
    if not isinstance(ps, list) or not all(isinstance(p, str) and p for p in ps):
        raise MapError("products must be a list of names")
    return list(dict.fromkeys(ps))


def write(db, m, *, schema_sql=None) -> dict:
    con = sqlite3.connect(db) if isinstance(db, (str, pathlib.Path)) else db
    try:
        if schema_sql:
            con.executescript(schema_sql)
        con.execute("BEGIN")
        row = con.execute("SELECT d.id FROM document d JOIN source s ON s.id = d.source_id "
                          "WHERE s.name = ? AND d.circular_number = ? AND d.type = 'baseline' "
                          "AND EXISTS (SELECT 1 FROM paragraph p WHERE p.document_id = d.id)",
                          (m["source"], m["baseline"])).fetchone()
        if not row:
            raise MapError("baseline %s is not loaded" % m["baseline"])
        doc_id = row[0]
        known = {r[0] for r in con.execute("SELECT para_id FROM paragraph WHERE document_id = ?", (doc_id,))}
        # one an amendment inserts may be mapped before the regulator publishes it
        known |= {r[0] for r in con.execute("SELECT para_id FROM change_awaiting WHERE document_id = ? AND operation = 'insert'", (doc_id,))}
        unknown = [r["paragraph"] for r in m["rules"] if r["paragraph"] != "*" and r["paragraph"] not in known]
        if unknown:
            raise MapError("no such paragraph in %s: %s" % (m["baseline"], ", ".join(unknown)))
        con.execute("DELETE FROM topic_map WHERE document_id = ?", (doc_id,))
        con.execute("DELETE FROM topic_map_also WHERE document_id = ?", (doc_id,))
        for r in m["rules"]:
            ids = []
            for name in r["products"]:
                product = con.execute("SELECT p.id FROM product p JOIN product_place pp ON pp.product_id = p.id "
                                      "WHERE p.name = ?", (name,)).fetchone()
                if not product:
                    raise MapError("unknown product %r (not in the taxonomy)" % name)
                ids.append(product[0])
            topic = None
            if r["topic"]:
                con.execute("INSERT OR IGNORE INTO topic (name) VALUES (?)", (r["topic"],))
                topic = con.execute("SELECT id FROM topic WHERE name = ?", (r["topic"],)).fetchone()[0]
            con.execute("INSERT INTO topic_map VALUES (?, ?, ?, ?)", (doc_id, r["paragraph"], ids[0], topic))
            con.executemany("INSERT INTO topic_map_also VALUES (?, ?, ?)", [(doc_id, r["paragraph"], i) for i in ids[1:]])
        con.execute("COMMIT")
        return {"baseline": m["baseline"], "document": doc_id, "rules": len(m["rules"]),
                "topics": len({r["topic"] for r in m["rules"] if r["topic"]})}
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        if isinstance(db, (str, pathlib.Path)):
            con.close()


def resolve(con, doc_id) -> dict:
    """Each paragraph's products and topic from the map written for the document: {para_id: (products, topic)}.

    The deepest rule above a paragraph gives its products; the deepest rule with a topic gives its
    topic; '*' covers the rest. The same rule as the app's resolveTopics (app/src/model.ts)."""
    rules = {}
    for para, product, topic in con.execute(
            "SELECT m.para_id, p.name, t.name FROM topic_map m JOIN product p ON p.id = m.product_id "
            "LEFT JOIN topic t ON t.id = m.topic_id WHERE m.document_id = ?", (doc_id,)):
        rules[para] = ([product], topic)
    for para, product in con.execute("SELECT a.para_id, p.name FROM topic_map_also a JOIN product p ON p.id = a.product_id "
                                     "WHERE a.document_id = ? ORDER BY p.id", (doc_id,)):
        if para in rules:
            rules[para][0].append(product)
    nodes = {i: (para, parent) for i, para, parent in
             con.execute("SELECT id, para_id, parent_id FROM paragraph WHERE document_id = ?", (doc_id,))}
    every = rules.get("*", ([], None))
    out = {}
    for i, (para, _) in nodes.items():
        products = topic = None
        q = i
        while q is not None and (products is None or topic is None):
            pid, parent = nodes[q]
            r = rules.get(pid)
            if r:
                products = r[0] if products is None else products
                topic = r[1] if topic is None else topic
            q = parent
        out[para] = (products if products is not None else every[0], topic if topic is not None else every[1])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--schema", help="schema SQL to apply first (safe to re-apply)")
    ap.add_argument("--map", action="append", required=True, help="map TOML file; repeat for several")
    args = ap.parse_args(argv)
    schema_sql = pathlib.Path(args.schema).read_text() if args.schema else None
    try:
        out = [write(args.db, read(p), schema_sql=schema_sql) for p in args.map]
    except (MapError, ValueError) as e:
        print("FAILED: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
