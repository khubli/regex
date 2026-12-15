"""Regex's rule summary of a product: per topic, the few rules that matter, in Regex's words.

    python -m regex_job.summary --db regex.sqlite --file summaries/casa.toml    # load and check one file

An instance keeps one file per product in summaries/, named after the product (casa.toml,
term-deposits.toml). The build loads them all; the nightly reader drafts and redrafts them.

    product = "casa"

    [[topic]]
    name = "interest rates"           # a topic the product's topic map names
    baseline = "CBM/DOR/2031-32/41"   # the baseline's number, or its source ("rbi") when that source has one baseline
    review_state = "ai_drafted"       # hand_written (default) | ai_drafted | corrected
    provider = "claude_cli"           # ai_drafted: provider, model and prompt_version are required
    model = "sonnet"
    prompt_version = "rule-summary-v1"
    written = 2026-11-29
    against = { "7(3)" = "1a2b3c4d5e6f" }    # the version of each cited paragraph it was written against

    [[topic.line]]
    text = "Banks set their own savings rates under a board-approved policy."
    cites = ["7(3)"]

A topic that two baselines map to the same product (RBI's deposits Directions and its Responsible
Business Conduct Directions both give term deposits "deceased depositors") has a [[topic]] for
each baseline, and the page shows each under its own baseline.

`against` holds the start of each cited paragraph's content hash when the topic was written;
the drafter fills it in. Whoever corrects a line by hand leaves it alone, or deletes an entry to
say "checked against the version in force now" (`python -m regex_job.summary --stamp` writes it
again). A line is out of date while a cited paragraph's version in force has another hash: the
page marks it, and the nightly reader redrafts an AI-drafted topic. A hand-written or corrected
topic is never redrafted; the reader reports it instead.

AI reads and writes; code checks. A line is loaded only if it cites at least one paragraph and
every paragraph it cites exists in the baseline, is in force on the build's date and is mapped to
the product. Any other line is dropped and the build reports it, so the page never shows a line
that cannot be traced to the regulator's text. Output holds ids and counts only.
"""
import argparse
import datetime
import json
import pathlib
import re
import sqlite3
import sys
import tomllib

from . import topics as topic_map

PROMPT_VERSION = "rule-summary-v2"      # v2 (11 Dec 2026): shorter lines, no legal scaffolding
PROMPTS = pathlib.Path(__file__).resolve().parent / "prompts"
REVIEW_STATES = ("hand_written", "ai_drafted", "corrected")
HASH = 12                       # characters of a version's content hash kept in `against`
MAX_LINES = 5
PROMPT_CHARS = 160              # what the prompt asks for
MAX_CHARS = 220                 # a drafted line longer than this is dropped

SCHEMA = {
    "type": "object", "required": ["lines"], "additionalProperties": False,
    "properties": {"lines": {"type": "array", "minItems": 1, "maxItems": MAX_LINES, "items": {
        "type": "object", "required": ["text", "cites"], "additionalProperties": False,
        "properties": {"text": {"type": "string", "minLength": 1},        # length: checked per line in check()
                       "cites": {"type": "array", "minItems": 1, "items": {"type": "string", "minLength": 1}}}}}},
}


class SummaryError(ValueError):
    pass


def slug(product: str) -> str:
    """The file a product's summary lives in: term deposits -> term-deposits.toml."""
    return product.replace(" ", "-")


# ---- reading the file

def read(path) -> dict:
    path = pathlib.Path(path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as err:
        raise SummaryError("%s: %s" % (path.name, err))
    return parse(raw, path.name)


def parse(raw: dict, name="summary") -> dict:
    product = raw.get("product")
    if not isinstance(product, str) or not product:
        raise SummaryError("%s needs product" % name)
    out, seen = [], set()
    for t in raw.get("topic", []):
        tname = (t.get("name") or "").strip()          # as the map writes it: "NRE and NRO deposits"
        if not tname or not t.get("baseline"):
            raise SummaryError("%s: each [[topic]] needs name and baseline" % name)
        if (tname, str(t["baseline"])) in seen:              # one topic name may come from two baselines
            raise SummaryError("%s: topic %r is named twice for baseline %s" % (name, tname, t["baseline"]))
        seen.add((tname, str(t["baseline"])))
        state = t.get("review_state", "hand_written")
        if state not in REVIEW_STATES:
            raise SummaryError("%s: review_state must be one of %s" % (name, ", ".join(REVIEW_STATES)))
        if state == "ai_drafted" and not (t.get("provider") and t.get("model") and t.get("prompt_version")):
            raise SummaryError("%s: %s is ai_drafted, so it needs provider, model and prompt_version" % (name, tname))
        lines = []
        for line in t.get("line", []):
            text = line.get("text")
            cites = line.get("cites", [])
            if not isinstance(text, str) or not text.strip():
                raise SummaryError("%s: %s has a line with no text" % (name, tname))
            if not isinstance(cites, list) or not all(isinstance(c, str) for c in cites):
                raise SummaryError("%s: %s: cites must be a list of paragraph ids" % (name, tname))
            lines.append({"text": " ".join(text.split()), "cites": list(dict.fromkeys(" ".join(c.split()) for c in cites))})
        if not lines:
            raise SummaryError("%s: %s has no [[topic.line]]" % (name, tname))
        written = t.get("written")
        against = t.get("against") or {}
        if not isinstance(against, dict) or not all(isinstance(v, str) for v in against.values()):
            raise SummaryError("%s: %s: against must map paragraph ids to hashes" % (name, tname))
        out.append({"name": tname, "baseline": str(t["baseline"]), "review_state": state,
                    "provider": t.get("provider"), "model": t.get("model"), "prompt_version": t.get("prompt_version"),
                    "written": written.isoformat() if isinstance(written, datetime.date) else written,
                    "against": {" ".join(k.split()): v for k, v in against.items()}, "lines": lines})
    return {"product": product, "topics": out}


# ---- what the database holds

def baseline(con, ref: str):
    """(document id, number) of the loaded baseline a summary names, by number, or by source when that
    source has one loaded baseline. A source with several is refused: the file must give the number."""
    rows = con.execute("SELECT d.id, d.circular_number FROM document d JOIN source s ON s.id = d.source_id "
                       "WHERE d.type = 'baseline' AND (s.name = ? OR d.circular_number = ?) "
                       "AND EXISTS (SELECT 1 FROM paragraph p WHERE p.document_id = d.id)", (ref, ref)).fetchall()
    if len(rows) > 1:
        raise SummaryError("baseline = %r names %d loaded baselines; give the baseline's number instead" % (ref, len(rows)))
    return rows[0] if rows else None


def in_force(con, doc_id, on: str) -> dict:
    """{para_id: (paragraph id, content hash, position)} for every paragraph with a version in force on the date."""
    return {para: (pid, h, pos) for para, pid, h, pos in con.execute(
        "SELECT p.para_id, p.id, v.content_hash, p.position FROM paragraph p JOIN paragraph_version v ON v.paragraph_id = p.id "
        "WHERE p.document_id = ? AND v.valid_from <= ? AND (v.valid_to IS NULL OR v.valid_to > ?)", (doc_id, on, on))}


def problems(line, product, force, mapped) -> str | None:
    """Why a line cannot be shown, or None."""
    if not line["cites"]:
        return "cites no paragraph"
    for c in line["cites"]:
        if c not in mapped:
            return "cites %s, which is not a paragraph of the baseline" % c
        if c not in force:
            return "cites %s, which is not in force" % c
        if product not in mapped[c][0]:
            return "cites %s, which the topic map does not give to %s" % (c, product)
    return None


def out_of_date(t, force) -> list:
    """The cited paragraphs of a topic whose version in force is not the one it was written against."""
    cited = {c for line in t["lines"] for c in line["cites"]}
    return sorted(c for c in cited if c in force and t["against"].get(c) and not force[c][1].startswith(t["against"][c]))


def write(db, s, *, on: str) -> dict:
    """Replace the product's summary rows with the file's checked lines. Returns counts and what was dropped."""
    con = sqlite3.connect(db) if isinstance(db, (str, pathlib.Path)) else db
    try:
        con.execute("BEGIN")
        product = con.execute("SELECT p.id FROM product p JOIN product_place pp ON pp.product_id = p.id WHERE p.name = ?",
                              (s["product"],)).fetchone()
        if not product:
            raise SummaryError("unknown product %r (not in the taxonomy)" % s["product"])
        product = product[0]
        con.execute("DELETE FROM rule_summary_cite WHERE summary_id IN (SELECT id FROM rule_summary WHERE product_id = ?)", (product,))
        con.execute("DELETE FROM rule_summary WHERE product_id = ?", (product,))
        report = {"product": s["product"], "topics": 0, "lines": 0, "dropped": [], "out_of_date": []}
        docs = {}
        for t in s["topics"]:
            topic = con.execute("SELECT id FROM topic WHERE name = ?", (t["name"],)).fetchone()
            if not topic:
                report["dropped"].append({"topic": t["name"], "reason": "no topic map names this topic"})
                continue
            doc = baseline(con, t["baseline"])
            if not doc:
                report["dropped"].append({"topic": t["name"], "reason": "baseline %s is not loaded" % t["baseline"]})
                continue
            if doc[0] not in docs:
                docs[doc[0]] = (in_force(con, doc[0], on), topic_map.resolve(con, doc[0]))
            force, mapped = docs[doc[0]]
            kept = 0
            for n, line in enumerate(t["lines"], 1):
                why = problems(line, s["product"], force, mapped)
                if why:
                    report["dropped"].append({"topic": t["name"], "line": n, "reason": why})
                    continue
                cur = con.execute(
                    "INSERT INTO rule_summary (product_id, topic_id, document_id, position, text, review_state, provider, model, "
                    "prompt_version, written) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (product, topic[0], doc[0], n, line["text"], t["review_state"], t["provider"], t["model"],
                     t["prompt_version"], t["written"]))
                con.executemany("INSERT INTO rule_summary_cite (summary_id, paragraph_id, position, against) VALUES (?, ?, ?, ?)",
                                [(cur.lastrowid, force[c][0], i, t["against"].get(c)) for i, c in enumerate(line["cites"], 1)])
                kept += 1
            if kept:
                report["topics"] += 1
                report["lines"] += kept
            stale = out_of_date(t, force)
            if stale:
                report["out_of_date"].append({"topic": t["name"], "paragraphs": stale})
        con.execute("COMMIT")
        return report
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        if isinstance(db, (str, pathlib.Path)):
            con.close()


# ---- drafting

def paragraphs_for(con, doc_id, product, topic, on) -> list:
    """The paragraphs in force that the map gives to the product and topic, in document order, with their text."""
    force = in_force(con, doc_id, on)
    mapped = topic_map.resolve(con, doc_id)
    want = sorted((force[p][2], p) for p, (products, t) in mapped.items() if p in force and product in products and t == topic)
    out = []
    for _, para in want:
        heading, text, tables, notes, h = con.execute(
            "SELECT p.heading, v.text, v.tables, v.footnotes, v.content_hash FROM paragraph p JOIN paragraph_version v "
            "ON v.paragraph_id = p.id WHERE p.id = ? AND v.valid_from <= ? AND (v.valid_to IS NULL OR v.valid_to > ?)",
            (force[para][0], on, on)).fetchone()
        tables, notes = json.loads(tables or "[]"), json.loads(notes or "[]")
        if not (text or "").strip() and not tables:
            continue                                         # an empty heading unit
        out.append({"id": para, "heading": heading, "text": text or "", "tables": tables, "footnotes": notes, "hash": h})
    return out


def topics_for(con, doc_id, product, on) -> list:
    """The topics the map gives the product's paragraphs in force, in the order they first appear."""
    force = in_force(con, doc_id, on)
    mapped = topic_map.resolve(con, doc_id)
    seen = {}
    for p, (products, t) in mapped.items():
        if t and p in force and product in products:
            seen[t] = min(seen.get(t, force[p][2]), force[p][2])
    return [t for t, _ in sorted(seen.items(), key=lambda kv: kv[1])]


def _render(p) -> str:
    out = ["[%s]%s" % (p["id"], " (under: %s)" % p["heading"] if p["heading"] else ""), p["text"].strip()]
    for t in p["tables"]:
        out += [" | ".join(cell for cell in row) for row in t]
    out += ["Footnote %s %s" % (f.get("mark", ""), f.get("text", "")) for f in p["footnotes"]]
    return "\n".join(x for x in out if x)


def build_prompt(product: str, topic: str, doc: dict, paras: list) -> str:
    template = (PROMPTS / (PROMPT_VERSION + ".txt")).read_text(encoding="utf-8")
    return template.format(product=product, topic=topic, baseline_title=doc["title"], baseline_number=doc["number"],
                           max_lines=MAX_LINES, max_chars=PROMPT_CHARS, ids=", ".join(p["id"] for p in paras),
                           paragraphs="\n\n".join(_render(p) for p in paras))


def check(answer: dict, paras: list) -> tuple:
    """The model's lines that cite only paragraphs it was given, and flags for what was dropped."""
    given = {re.sub(r"\s+", "", p["id"]): p["id"] for p in paras}      # "PART II" may come back as "PARTII"
    lines, flags = [], []
    for n, line in enumerate(answer["lines"], 1):
        keys = [re.sub(r"\s+", "", c).strip("[]") for c in line["cites"]]
        cites = list(dict.fromkeys(given.get(k, k) for k in keys))
        text = " ".join(line["text"].split())
        bad = [c for c in cites if c not in given.values()]
        if bad:
            flags.append("line %d cites %s, which it was not given; dropped" % (n, ", ".join(bad)))
            continue
        if not text or not cites:
            flags.append("line %d is empty; dropped" % n)
            continue
        if len(text) > MAX_CHARS:            # one long line costs that line, not the whole topic
            flags.append("line %d is longer than %d characters; dropped" % (n, MAX_CHARS))
            continue
        lines.append({"text": text, "cites": cites})
    if not lines:
        raise SummaryError("no line survived the check: %s" % "; ".join(flags))
    return lines, flags


def draft(provider, con, doc: dict, product: str, topic: str, on: str) -> tuple:
    """One topic's summary drafted by the model and checked by code: (topic dict, flags)."""
    paras = paragraphs_for(con, doc["id"], product, topic, on)
    if not paras:
        raise SummaryError("no paragraph in force is mapped to %s / %s" % (product, topic))
    prompt = build_prompt(product, topic, doc, paras)
    try:
        lines, flags = check(provider.complete(prompt, SCHEMA), paras)
    except SummaryError as err:            # asked once more, told why (ids and rules only, never text)
        lines, flags = check(provider.complete(prompt + "\n\nYour last answer had no usable line (%s). "
                                               "Answer again, keeping to the rules." % err, SCHEMA), paras)
    hashes = {p["id"]: p["hash"][:HASH] for p in paras}
    cited = list(dict.fromkeys(c for line in lines for c in line["cites"]))
    return ({"name": topic, "baseline": doc["number"], "review_state": "ai_drafted", "provider": provider.name,
             "model": provider.model, "prompt_version": PROMPT_VERSION, "written": on,
             "against": {c: hashes[c] for c in cited}, "lines": lines}, flags)


# ---- writing the file

def _s(v) -> str:
    return json.dumps(v, ensure_ascii=False)          # a JSON string is a valid TOML basic string


def to_toml(s: dict, *, header=()) -> str:
    out = ["# %s" % h for h in header] + ["product = %s" % _s(s["product"])]
    for t in s["topics"]:
        out += ["", "[[topic]]", "name = %s" % _s(t["name"]), "baseline = %s" % _s(t["baseline"]),
                "review_state = %s" % _s(t["review_state"])]
        out += ["%s = %s" % (k, _s(t[k])) for k in ("provider", "model", "prompt_version") if t.get(k)]
        if t.get("written"):
            out.append("written = %s" % t["written"])
        if t.get("against"):
            out.append("against = { %s }" % ", ".join("%s = %s" % (_s(k), _s(v)) for k, v in t["against"].items()))
        for line in t["lines"]:
            out += ["", "[[topic.line]]", "text = %s" % _s(line["text"]),
                    "cites = [%s]" % ", ".join(_s(c) for c in line["cites"])]
    return "\n".join(out) + "\n"


def stamp(con, s, on: str) -> int:
    """Fill in `against` for cited paragraphs that have no entry, from the versions in force. Returns how many."""
    n = 0
    for t in s["topics"]:
        doc = baseline(con, t["baseline"])
        if not doc:
            raise SummaryError("baseline %s is not loaded" % t["baseline"])
        force = in_force(con, doc[0], on)
        for c in dict.fromkeys(c for line in t["lines"] for c in line["cites"]):
            if c in force and c not in t["against"]:
                t["against"][c] = force[c][1][:HASH]
                n += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--file", action="append", required=True, help="summary TOML file; repeat for several")
    ap.add_argument("--on", help="the date the paragraphs must be in force on (default today in India)")
    ap.add_argument("--stamp", action="store_true", help="record the version in force for cited paragraphs with none, and rewrite the file")
    args = ap.parse_args(argv)
    from . import reader
    on = args.on or reader.today_in_india()
    try:
        if args.stamp:
            con = sqlite3.connect(args.db)
            try:
                for f in args.file:
                    s = read(f)
                    n = stamp(con, s, on)
                    pathlib.Path(f).write_text(to_toml(s), encoding="utf-8")
                    print("%s: %d stamped" % (f, n))
            finally:
                con.close()
            return 0
        out = [write(args.db, read(f), on=on) for f in args.file]
    except (SummaryError, ValueError) as e:
        print("FAILED: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
