"""Draft a change entry for a newly published circular, through the LLM provider interface.

    out = draft.draft(provider, item_info, context)
    out["decision"]   # "drafted", "not relevant", "listed only"
    out["entry"]      # the entry as a dict in entry.py's TOML shape, review_state ai_drafted
    out["flags"]      # problems code found in the draft; a flagged entry is still written,
                      # but the flags go into the file and the run's report

AI reads and writes; code checks. The model's answer is checked against SCHEMA by the
provider interface, then here: every baseline paragraph it names must exist (or, for an
insert, its parent must), dates must be ISO, products must be in the taxonomy, and
what_changed must cite every paragraph the entry names. Paragraphs an RBI amendment
names are entered as `awaiting`: they are applied, and checked, only when RBI publishes
its own updated version of the baseline (regex_job.amend).
"""
import datetime
import json
import pathlib
import re

PROMPT_VERSION = "draft-entry-v3"
PROMPTS = pathlib.Path(__file__).resolve().parent / "prompts"
PRODUCTS = ("casa", "term deposits", "upi", "stock broking")    # the covered products; peers since 28 Nov 2026
DEFAULT_ROLES = ("commercial banks", "remitter banks", "beneficiary banks", "psp banks", "payee psps",
                 "acquirer banks", "issuer banks", "upi apps", "payment aggregators", "member banks",
                 "stock brokers", "trading members", "clearing members", "stock exchanges", "clearing corporations",
                 "depositories", "depository participants")
NUMBER_FORM = {"rbi": "RBI/2026-27/214", "npci": "NPCI/UPI/OC-242/2026-27", "sebi": "SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2026/123"}
REGULATOR = {"rbi": "the Reserve Bank of India (RBI)", "npci": "the National Payments Corporation of India (NPCI)",
             "sebi": "the Securities and Exchange Board of India (SEBI)"}

_date = {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}$"}
_text = {"type": "string", "minLength": 1}
SCHEMA = {
    "type": "object",
    "required": ["relevance", "relevance_reason", "circular", "entry"],
    "properties": {
        "relevance": {"enum": ["amends_baseline", "relevant", "not_relevant"]},
        "relevance_reason": _text,
        "circular": {
            "type": "object", "required": ["number", "title", "issued", "type", "restricted"],
            "properties": {"number": {"type": ["string", "null"]}, "title": _text, "issued": _date,
                           "type": {"enum": ["amendment", "standalone", "draft"]}, "restricted": {"type": "boolean"}}},
        "entry": {
            "type": ["object", "null"],
            "required": ["title", "what_changed", "system_impact", "who_must_act", "products", "timeline", "paragraphs", "links"],
            "properties": {
                "title": _text,
                "what_changed": _text,
                "system_impact": {"type": ["string", "null"]},
                "who_must_act": {"type": "array", "items": _text},
                "products": {"type": "array", "minItems": 1, "items": {
                    "type": "object", "required": ["product", "topic"],
                    "properties": {"product": {"enum": list(PRODUCTS)}, "topic": {"type": ["string", "null"]}}}},
                "timeline": {"type": "object", "required": ["draft", "comments_until", "effective", "comply_by", "expires"],
                             "properties": {k: _date for k in ("draft", "comments_until", "effective", "comply_by", "expires")},
                             "additionalProperties": False},
                "paragraphs": {"type": "array", "items": {
                    "type": "object", "required": ["id", "operation", "scope", "clause", "effective"],
                    "properties": {"id": _text, "operation": {"enum": ["substitute", "insert", "delete"]},
                                   "scope": {"enum": ["paragraph", "footnote", "phrase"]},
                                   "clause": {"type": ["string", "null"]}, "effective": _date}}},
                "links": {"type": "array", "items": {
                    "type": "object", "required": ["kind", "number"],
                    "properties": {"kind": {"enum": ["addendum to", "refers to"]}, "number": _text}}},
            }},
    },
}


class DraftError(ValueError):
    pass


def parent_id(pid: str) -> str | None:
    """7(3) -> 7, 27(3)(iv) -> 27(3), S1.ii -> S1, 12.9.1 -> 12.9; None at the top."""
    m = re.match(r"^(.*)\([^()]+\)$", pid)
    if m:
        return m.group(1)
    if "." in pid:
        return pid.rsplit(".", 1)[0]
    return None


def slug_for(source: str, number: str | None, key: str) -> str:
    if number:
        m = re.search(r"OC-(\w+)/(\d{4})", number)
        if source == "npci" and m:
            return "npci-oc-%s-%s" % (m.group(1).lower(), m.group(2))
        return re.sub(r"[^a-z0-9]+", "-", number.lower()).strip("-")
    return re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")


def build_prompt(item: dict, document_text: str, ctx: dict, *, file_names=()) -> str:
    """item: source, title, url, number; ctx: baseline numbers, titles and ids, vocab, examples."""
    src = item["source"]
    base = ctx.get("baselines", {}).get(src, {})
    ids = base.get("ids") or []
    if ids:
        baseline_ids = ("Paragraph ids of %s, in order (an id with a heading after it starts a part or chapter):\n%s"
                        % (base.get("number"), ", ".join(ids)))
    else:
        baseline_ids = "No baseline paragraphs are loaded for this regulator."
    example = (PROMPTS.parent.parent.parent / "samples" / "entries" / "meridia-jars-second-amendment-2031.toml")
    example_text = example.read_text(encoding="utf-8") if example.exists() else ""
    real = ctx.get("examples") or []
    examples_real = ("\nReal entries written by hand for this regulator, for style and level of detail:\n"
                     + "\n---\n".join(real) + "\n") if real else ""
    if file_names:
        document = "The circular is in the attached file %s. Read every page." % ", ".join(file_names)
        if document_text:
            document += " Its text layer, for reference:\n" + document_text
    else:
        document = document_text
    hint = "The regulator's list gives it as: %r (%s)." % (item.get("title"), item.get("url"))
    if item.get("number"):
        hint += " Its number from the list: %s." % item["number"]
    rbi = ctx.get("baselines", {}).get("rbi", {})
    sebi = ctx.get("baselines", {}).get("sebi", {})
    fields = {
        "regulator": REGULATOR.get(src, src), "circular_hint": hint,
        "rbi_baseline_title": rbi.get("title", "the RBI deposits baseline"), "rbi_baseline_number": rbi.get("number", ""),
        "sebi_baseline_title": sebi.get("title", "the SEBI Master Circular for Stock Brokers"), "sebi_baseline_number": sebi.get("number", ""),
        "baseline_title": base.get("title", "none"), "baseline_number": base.get("number", "none"),
        "roles": ", ".join(ctx.get("roles") or DEFAULT_ROLES), "products": ", ".join(PRODUCTS),
        "topics": ", ".join(sorted(ctx.get("topics") or [])) or "any",
        "number_form": NUMBER_FORM.get(src, "as printed"), "baseline_ids": baseline_ids,
        "example": example_text, "examples_real": examples_real, "document": document,
    }
    template = (PROMPTS / (PROMPT_VERSION + ".txt")).read_text(encoding="utf-8")
    return template.format(**fields)


def _iso(v):
    if v is None:
        return None
    try:
        return datetime.date.fromisoformat(v).isoformat()
    except ValueError:
        raise DraftError("not a real date: %s" % v)


def check(answer: dict, item: dict, ctx: dict) -> dict:
    """Turn the model's answer into an entry dict plus flags. Raises DraftError on what cannot be published."""
    src = item["source"]
    circ = answer["circular"]
    flags = []
    if answer["relevance"] == "not_relevant":
        return {"decision": "not relevant", "reason": answer["relevance_reason"], "entry": None, "flags": []}
    number = item.get("number") or circ.get("number")
    if item.get("number") and circ.get("number") and _squash(circ["number"]) != _squash(item["number"]):
        flags.append("the list gives %s, the document %s" % (item["number"], circ["number"]))
    if not number:
        raise DraftError("no circular number in the list or the document")
    issued = _iso(circ.get("issued")) or item.get("listed")
    doc = {"source": src, "number": number, "title": circ["title"], "issued": issued, "url": item["url"],
           "type": "amendment" if answer["relevance"] == "amends_baseline" else circ["type"]}
    if doc["type"] == "amendment" and answer["relevance"] != "amends_baseline":
        doc["type"] = "standalone"
    slug = slug_for(src, number, item["key"])
    if circ["restricted"] or answer["entry"] is None:
        doc["access"] = "restricted"
        return {"decision": "listed only", "entry": {"slug": slug, "circular": doc}, "flags": flags}

    e = answer["entry"]
    timeline = {k: _iso(v) for k, v in e["timeline"].items() if v}
    base = ctx.get("baselines", {}).get(src, {})
    known = set(base.get("ids") or [])
    paragraphs = []
    if answer["relevance"] == "amends_baseline":
        if not base.get("number"):
            raise DraftError("the model says it amends a baseline, but none is loaded for %s" % src)
        if not e["paragraphs"]:
            flags.append("says it amends the baseline but names no paragraph")
        for p in e["paragraphs"]:
            pid = p["id"].replace(" ", "")
            if p["operation"] == "insert":
                if pid in known:
                    raise DraftError("insert of %s, which already exists" % pid)
                par = parent_id(pid)
                if par is not None and par not in known:
                    raise DraftError("insert of %s under %s, which does not exist" % (pid, par))
            elif pid not in known:
                raise DraftError("%s of %s, which is not a paragraph of %s" % (p["operation"], pid, base["number"]))
            q = {"id": pid, "operation": p["operation"], "scope": p["scope"]}
            if p.get("clause"):
                q["clause"] = p["clause"]
            if p.get("effective") and p["effective"] != timeline.get("effective"):
                q["effective"] = _iso(p["effective"])
            if not (q.get("effective") or timeline.get("effective")):
                raise DraftError("%s has no effective date" % pid)
            if pid not in e["what_changed"].replace(" ", ""):
                flags.append("what_changed does not cite %s" % pid)
            paragraphs.append(q)
        if len({p["id"] for p in paragraphs}) != len(paragraphs):
            raise DraftError("a paragraph is named twice")
    elif e["paragraphs"]:
        flags.append("paragraphs named for a circular that does not amend the baseline; dropped")
    if not e["who_must_act"]:
        flags.append("who must act is not stated")
    known_topics = set(ctx.get("topics") or [])
    for p in e["products"]:
        t = (p["topic"] or "").strip().lower()
        if known_topics and t and t not in known_topics:
            flags.append("new topic %r for %s: add it to the topic map or change it" % (t, p["product"]))

    links = []
    for link in e["links"]:
        n = link["number"].strip()
        if _squash(n) != _squash(number):
            links.append({"kind": link["kind"], "source": src, "number": n})
    entry = {
        "slug": slug, "title": e["title"].strip(), "what_changed": e["what_changed"].strip(),
        "system_impact": (e["system_impact"] or "").strip() or None, "who_must_act": [r.strip().lower() for r in e["who_must_act"]],
        "products": [{"product": p["product"], "topic": (p["topic"] or "").strip().lower() or None} for p in e["products"]],
        "review_state": "ai_drafted", "circular": doc, "timeline": timeline, "links": links,
        "baseline": base.get("number") if paragraphs else None, "awaiting": paragraphs,
    }
    return {"decision": "drafted", "entry": entry, "flags": flags}


def _squash(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def draft(provider, item: dict, document_text: str, ctx: dict, *, files=()) -> dict:
    prompt = build_prompt(item, document_text, ctx, file_names=[pathlib.Path(f).name for f in files])
    answer = provider.complete(prompt, SCHEMA, files=files)
    out = check(answer, item, ctx)
    if out["entry"] is not None:
        out["entry"].update(provider=provider.name, model=provider.model, prompt_version=PROMPT_VERSION)
    return out


# ---- writing the entry as TOML (entry.py reads it back)

def _s(v) -> str:
    return json.dumps(v, ensure_ascii=False)       # a JSON string is a valid TOML basic string


def _ml(v) -> str:
    v = v.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    return '"""\n%s\n"""' % v


def to_toml(entry: dict, *, header: list[str] = ()) -> str:
    out = ["# %s" % h for h in header]
    out.append("slug = %s" % _s(entry["slug"]))
    if entry.get("title"):
        out.append("title = %s" % _s(entry["title"]))
    if entry.get("what_changed"):
        out.append("what_changed = %s" % _ml(entry["what_changed"]))
    if entry.get("system_impact"):
        out.append("system_impact = %s" % _ml(entry["system_impact"]))
    for k in ("review_state", "provider", "model", "prompt_version"):
        if entry.get(k):
            out.append("%s = %s" % (k, _s(entry[k])))
    if entry.get("who_must_act"):
        out.append("who_must_act = [%s]" % ", ".join(_s(r) for r in entry["who_must_act"]))
    if entry.get("products"):
        out.append("products = [%s]" % ", ".join(
            "{ product = %s%s }" % (_s(p["product"]), ", topic = %s" % _s(p["topic"]) if p.get("topic") else "")
            for p in entry["products"]))
    c = entry["circular"]
    out += ["", "[circular]"] + ["%s = %s" % (k, _s(c[k]) if k != "issued" else c[k])
                                 for k in ("source", "number", "title", "issued", "url", "type", "access") if c.get(k)]
    if entry.get("baseline"):
        out += ["", "[amends]", "baseline = %s" % _s(entry["baseline"])]
    if entry.get("timeline"):
        out += ["", "[timeline]"] + ["%s = %s" % (k, v) for k, v in entry["timeline"].items() if v]
    for p in entry.get("awaiting", []):
        out += ["", "[[awaiting]]"] + ["%s = %s" % (k, _s(p[k]) if k != "effective" else p[k]) for k in p]
    for p in entry.get("paragraphs", []):
        out += ["", "[[paragraphs]]"] + ["%s = %s" % (k, _s(p[k]) if k != "effective" else p[k]) for k in p]
    for link in entry.get("links", []):
        out += ["", "[[links]]"] + ["%s = %s" % (k, _s(link[k])) for k in ("kind", "source", "number")]
    return "\n".join(out) + "\n"
