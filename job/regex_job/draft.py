"""Draft a change entry for a newly published circular, through the LLM provider interface.

    out = draft.draft(provider, item_info, context)
    out["decision"]   # "drafted", "not relevant", "listed only"
    out["entry"]      # the entry as a dict in entry.py's TOML shape, review_state ai_drafted
    out["flags"]      # problems code found in the draft; a flagged entry is still written,
                      # but the flags go into the file and the run's report

AI reads and writes; code checks. The model's answer is checked against SCHEMA by the
provider interface, then here: the baseline it says it amends must be one loaded for the
regulator, every paragraph it names must exist in that baseline (or, for an insert, its
parent must), dates must be ISO, products must be ones a topic map covers, and
what_changed must cite every paragraph the entry names. Paragraphs an RBI amendment
names are entered as `awaiting`: they are applied, and checked, only when RBI publishes
its own updated version of the baseline (regex_job.amend).

Since draft-entry-v5 the model answers What changed in parts (a lead, themed points, a table of
key numbers before and now) and System impact as a list of steps; code joins them into the
plain-text shape regex_job.structure describes, so the page can show them structured.

A regulator can have several baselines (RBI's deposits and KYC Directions, say). The context
lists them all, each with the products its topic map gives it and an optional scope line from
regex.toml, and the prompt is built from that, so a new baseline needs no change here.
"""
import datetime
import json
import pathlib
import re

from . import sources, structure

PROMPT_VERSION = "draft-entry-v5"
PROMPTS = pathlib.Path(__file__).resolve().parent / "prompts"
PRODUCTS = ("casa", "term deposits", "upi", "stock broking")    # the MVP's products: used only when no topic map names any
DEFAULT_ROLES = ("commercial banks", "remitter banks", "beneficiary banks", "psp banks", "payee psps",
                 "acquirer banks", "issuer banks", "upi apps", "payment aggregators", "member banks",
                 "stock brokers", "trading members", "clearing members", "stock exchanges", "clearing corporations",
                 "depositories", "depository participants")
NUMBER_FORM = {"rbi": "RBI/2026-27/214", "npci": "NPCI/UPI/OC-242/2026-27 (NACH: NPCI/2026-27/NACH/001)", "sebi": "SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2026/123",
               "fiu-ind": "as printed, such as a file number (F. No. ...) or a gazette number (G.S.R. 419(E))"}
REGULATOR = {"rbi": "the Reserve Bank of India (RBI)", "npci": "the National Payments Corporation of India (NPCI)",
             "sebi": "the Securities and Exchange Board of India (SEBI)",
             "fiu-ind": "the Financial Intelligence Unit - India (FIU-IND)"}

_date = {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}$"}
_text = {"type": "string", "minLength": 1}
_what_changed = {
    "type": "object", "required": ["lead", "themes", "key_numbers"], "additionalProperties": False,
    "properties": {
        "lead": _text,
        "themes": {"type": "array", "maxItems": 5, "items": {
            "type": "object", "required": ["heading", "points"], "additionalProperties": False,
            "properties": {"heading": {"type": ["string", "null"]},
                           "points": {"type": "array", "minItems": 1, "maxItems": 6, "items": _text}}}},
        "key_numbers": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "required": ["what", "before", "now"], "additionalProperties": False,
            "properties": {"what": _text, "before": {"type": ["string", "null"]}, "now": _text}}}}}
LIMITS = {"lead": 45, "point": 40, "what_changed": 300, "step": 35}     # words; over them a draft is flagged, not refused
SCHEMA = {
    "type": "object",
    "required": ["relevance", "relevance_reason", "baseline", "circular", "entry"],
    "properties": {
        "relevance": {"enum": ["amends_baseline", "relevant", "not_relevant"]},
        "baseline": {"type": ["string", "null"]},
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
                "what_changed": _what_changed,
                "system_impact": {"type": ["array", "null"], "maxItems": 8, "items": _text},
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


def baselines_of(ctx: dict, source: str) -> list:
    """The loaded baselines of one regulator, in load order."""
    return [b for b in ctx.get("baselines") or [] if b["source"] == source]


def products_of(ctx: dict) -> list:
    """The covered products: every product a loaded baseline's topic map names."""
    out = sorted({p for b in ctx.get("baselines") or [] for p in b.get("products") or []})
    out = out or list(PRODUCTS)
    return out + sorted(set(ctx.get("products_without_rules") or []) - set(out))


def schema_for(ctx: dict) -> dict:
    """SCHEMA with the products limited to the covered ones."""
    s = json.loads(json.dumps(SCHEMA))
    s["properties"]["entry"]["properties"]["products"]["items"]["properties"]["product"]["enum"] = products_of(ctx)
    return s


def coverage(ctx: dict) -> str:
    """One line per loaded baseline: its products, its title and number, and its scope line."""
    lines = []
    for b in ctx.get("baselines") or []:
        products = " and ".join(b.get("products") or []) or "no product yet"
        line = '- %s: the rules in "%s" (%s, from %s)' % (products, b["title"], b["number"], REGULATOR.get(b["source"], b["source"]))
        lines.append(line + (", and %s" % b["scope"].rstrip(".") if b.get("scope") else ""))
    covered = {p for b in ctx.get("baselines") or [] for p in b.get("products") or []}
    for p in sorted(set(ctx.get("products_without_rules") or []) - covered):
        lines.append("- %s: no rulebook is loaded for it, so a circular that changes what participants must do for %s "
                     "is entered as relevant, with no baseline and no paragraphs" % (p, p))
    return "\n".join(lines) or "- nothing yet"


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
        system = re.match(r"NPCI/([A-Z]+)/OC-", number)
        if source == "npci" and m:            # UPI's keep their first form; another system's carry its name
            other = system.group(1).lower() + "-" if system and system.group(1) != "UPI" else ""
            return "npci-%soc-%s-%s" % (other, m.group(1).lower(), m.group(2))
        m = re.match(r"NPCI/(\d{4})-\d{2}/([A-Z]+)/(\w+)$", number)
        if source == "npci" and m:            # NACH's, which have no OC: npci-nach-001-2026
            return "npci-%s-%s-%s" % (m.group(2).lower(), m.group(3).lower(), m.group(1))
        return re.sub(r"[^a-z0-9]+", "-", number.lower()).strip("-")
    return re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")


def build_prompt(item: dict, document_text: str, ctx: dict, *, file_names=()) -> str:
    """item: source, title, url, number; ctx: baseline numbers, titles and ids, vocab, examples."""
    src = item["source"]
    mine = baselines_of(ctx, src)
    parts = ["Paragraph ids of %s (%s), in order (an id with a heading after it starts a part or chapter):\n%s"
             % (b["number"], b["title"], ", ".join(b["ids"])) for b in mine if b.get("ids")]
    baseline_ids = "\n\n".join(parts) or "No baseline paragraphs are loaded for this regulator."
    example = (PROMPTS.parent.parent.parent / "samples" / "entries" / "meridia-jars-amendment-2031.toml")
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
        hint += (" Its file name suggests the number %s, but the year is a guess: give the number the circular prints." if
                 item.get("number_guessed") else " Its number from the list: %s.") % item["number"]
    fields = {
        "regulator": REGULATOR.get(src, src), "circular_hint": hint, "coverage": coverage(ctx),
        "baselines": "; ".join('"%s" (%s)' % (b["title"], b["number"]) for b in mine) or "none",
        "roles": ", ".join(ctx.get("roles") or DEFAULT_ROLES), "products": ", ".join(products_of(ctx)),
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
    printed = circ.get("number")
    if src == "npci":
        printed = sources.npci_printed_number(printed) or printed
    if item.get("number") and item.get("number_guessed"):      # from the name of a file in the inbox
        if src == "npci" and sources.npci_printed_number(printed):
            number = printed
            if number.rsplit("/", 1)[0] != item["number"].rsplit("/", 1)[0]:
                flags.append("the file name gives %s, the document %s" % (item["number"], number))
        else:
            number = item["number"]
            flags.append("the circular's number was not read from the document; %s is from the file name and "
                         "the year it was uploaded" % number)
    else:
        number = item.get("number") or printed
        if item.get("number") and printed and _squash(printed) != _squash(item["number"]):
            flags.append("the list gives %s, the document %s" % (item["number"], printed))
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

    e = dict(answer["entry"])
    e["what_changed"], e["system_impact"] = _shape(e, flags)
    timeline = {k: _iso(v) for k, v in e["timeline"].items() if v}
    mine = baselines_of(ctx, src)
    base = {}
    if answer["relevance"] == "amends_baseline":
        named = answer.get("baseline")
        if named:
            base = next((b for b in mine if _squash(b["number"]) == _squash(named)), None)
            if base is None:
                raise DraftError("the model says it amends %s, which is not a loaded %s baseline" % (named, src))
        elif len(mine) == 1:
            base = mine[0]
        elif mine:
            raise DraftError("the model says it amends a baseline but does not say which of the %d loaded for %s" % (len(mine), src))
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
    covered = set(products_of(ctx))
    for p in e["products"]:
        if p["product"] not in covered:
            raise DraftError("product %r is not covered by any topic map" % p["product"])
        t = (p["topic"] or "").strip().lower()
        if known_topics and t and t not in known_topics:
            flags.append("new topic %r for %s: add it to the topic map or change it" % (t, p["product"]))

    links = []
    for link in e["links"]:
        n = link["number"].strip()
        if src == "npci":
            n = sources.npci_printed_number(n) or n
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


def _shape(e: dict, flags: list) -> tuple:
    """What changed and System impact as page text, from v5's parts (or as given, from an older answer)."""
    wc, si = e["what_changed"], e.get("system_impact")
    if isinstance(wc, dict):
        if structure.words(wc["lead"]) > LIMITS["lead"]:
            flags.append("the lead runs to %d words" % structure.words(wc["lead"]))
        long = [p for t in wc["themes"] for p in t["points"] if structure.words(p) > LIMITS["point"]]
        if long:
            flags.append("%d point(s) run past %d words" % (len(long), LIMITS["point"]))
        wc = structure.compose(wc["lead"], wc["themes"], wc["key_numbers"])
    if isinstance(si, list):
        if any(structure.words(x) > LIMITS["step"] for x in si):
            flags.append("a System impact item runs past %d words" % LIMITS["step"])
        si = structure.checklist(si) or None
    if structure.words(wc) > LIMITS["what_changed"]:
        flags.append("what_changed runs to %d words" % structure.words(wc))
    for k, v in (("what_changed", wc), ("system_impact", si)):
        bad = structure.problems(v or "")
        if bad:
            raise DraftError("%s: %s" % (k, "; ".join(bad)))
    return wc, si


def _squash(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def again(prompt: str, err) -> str:
    """The prompt once more, with why the last answer was refused: ids and rules only, never document text."""
    return (prompt + "\n\nYour last answer failed Regex's check: %s. Answer again, keeping to the rules. Substitute or "
            "delete only paragraphs the baseline has; a paragraph it does not have yet is an insert." % err)


def draft(provider, item: dict, document_text: str, ctx: dict, *, files=()) -> dict:
    prompt = build_prompt(item, document_text, ctx, file_names=[pathlib.Path(f).name for f in files])
    answer = provider.complete(prompt, schema_for(ctx), files=files)
    try:
        out = check(answer, item, ctx)
    except DraftError as err:          # asked once more, told why
        answer = provider.complete(again(prompt, err), schema_for(ctx), files=files)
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
