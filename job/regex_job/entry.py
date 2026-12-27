"""Read a hand-written change entry from a TOML file and check its shape.

    slug = "meridia-jars-second-amendment-2031"
    title = "..."
    what_changed = "..."              # our summary of the regulator's text: a lead line, then themes,
                                      # points and a Key numbers table as regex_job.structure describes
    system_impact = "..."             # interpretation; stored and shown apart; points show as a checklist
    who_must_act = ["lantern banks"]
    products = [{ product = "term deposits", topic = "interest rates" }]

    [circular]
    source = "rbi"
    number = "CBM/2031-32/77"
    title = "..."
    issued = 2031-07-10
    url = "https://..."
    type = "amendment"                # or standalone, draft, or baseline: the issue of a rulebook that is loaded
    access = "public"                 # or restricted: listed, no entry text needed

    [amends]
    baseline = "CBM/DOR/2031-32/41"

    [timeline]                        # ISO dates; all optional except effective when paragraphs are named
    draft = 2031-05-02
    comments_until = 2031-05-20
    effective = 2031-09-01
    comply_by = 2031-09-01
    expires = 2031-09-30

    [depends_on]                      # a document that fixes a relative deadline
    source = "rbi"
    number = "..."
    title = "..."

    [[paragraphs]]
    id = "4(2)"
    operation = "substitute"          # substitute | insert | delete
    scope = "paragraph"               # optional: paragraph | footnote | phrase
    clause = "2(i)"                   # the clause of the amendment
    effective = 2031-09-01            # optional: overrides the timeline's date for this paragraph

    [[awaiting]]                      # paragraphs named before the regulator's updated version exists:
    id = "4(3)"                       # same fields as [[paragraphs]]; applied when that version is
    operation = "insert"              # given, by turning [[awaiting]] into [[paragraphs]]

    review_state = "ai_drafted"       # top level, optional: hand_written (default) | ai_drafted | corrected
    provider = "claude_cli"           # top level, for AI-drafted entries: who drafted it
    model = "sonnet"
    prompt_version = "draft-entry-v1"

    [[links]]
    kind = "refers to"                # amends | addendum to | refers to | parallel of
    source = "rbi"
    number = "..."
    title = "..."

    [[moves_expiry]]                  # this change moves the end date of an earlier one
    change = "meridia-jars-amendment-2031"
    expires = 2031-08-15
"""
import datetime
import pathlib
import tomllib

from . import structure

OPERATIONS = ("substitute", "insert", "delete")
SCOPES = ("paragraph", "footnote", "phrase")
DOC_TYPES = ("baseline", "amendment", "standalone", "draft")
LINK_KINDS = ("amends", "addendum to", "refers to", "parallel of")
REVIEW_STATES = ("hand_written", "ai_drafted", "corrected")
DATES = ("draft", "comments_until", "issued", "effective", "comply_by", "expires")


class EntryError(ValueError):
    pass


def _iso(value, where):
    if value is None:
        return None
    if isinstance(value, datetime.date):
        return value.isoformat()
    try:
        return datetime.date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise EntryError("%s is not an ISO date" % where)


def _doc(d, where, need_title=True):
    for k in ("source", "number") + (("title",) if need_title else ()):
        if not d.get(k):
            raise EntryError("%s needs %s" % (where, k))
    out = {"source": d["source"], "number": d["number"], "title": d.get("title"), "url": d.get("url"),
           "issued": _iso(d.get("issued"), where + ".issued"), "type": d.get("type", "standalone"),
           "access": d.get("access", "public")}
    if out["type"] not in DOC_TYPES:
        raise EntryError("%s.type must be one of %s" % (where, ", ".join(DOC_TYPES)))
    if out["access"] not in ("public", "restricted"):
        raise EntryError("%s.access must be public or restricted" % where)
    return out


def check(raw: dict) -> dict:
    """Return the entry in a fixed shape, or raise EntryError naming what is wrong."""
    if "circular" not in raw:
        raise EntryError("entry needs a [circular] table")
    e = {"circular": _doc(raw["circular"], "circular")}
    restricted = e["circular"]["access"] == "restricted"
    e["slug"] = raw.get("slug")
    if not e["slug"]:
        raise EntryError("entry needs a slug")
    for k in ("title", "what_changed"):
        if not raw.get(k) and not restricted:
            raise EntryError("entry needs %s" % k)
    if restricted and (raw.get("what_changed") or raw.get("system_impact") or raw.get("paragraphs")):
        raise EntryError("a restricted circular is listed without content")
    e["listed_only"] = restricted
    e["title"] = raw.get("title") or e["circular"]["title"]
    e["what_changed"] = (raw.get("what_changed") or "").strip()
    e["system_impact"] = (raw.get("system_impact") or "").strip() or None
    for k in ("what_changed", "system_impact"):           # the plain-text shape (regex_job.structure)
        bad = structure.problems(e[k] or "")
        if bad:
            raise EntryError("%s: %s" % (k, "; ".join(bad)))
    e["review_state"] = raw.get("review_state", "hand_written")
    if e["review_state"] not in REVIEW_STATES:
        raise EntryError("review_state must be one of %s" % ", ".join(REVIEW_STATES))
    for k in ("provider", "model", "prompt_version"):
        e[k] = raw.get(k)
    if e["review_state"] == "ai_drafted" and not (e["provider"] and e["model"] and e["prompt_version"]):
        raise EntryError("an AI-drafted entry needs provider, model and prompt_version")
    e["who_must_act"] = list(raw.get("who_must_act", []))
    e["products"] = [{"product": p["product"], "topic": p.get("topic")} for p in raw.get("products", [])]
    e["baseline"] = (raw.get("amends") or {}).get("baseline")

    t = raw.get("timeline", {})
    unknown = set(t) - set(DATES)
    if unknown:
        raise EntryError("unknown timeline field: %s" % ", ".join(sorted(unknown)))
    e["timeline"] = {k: _iso(t.get(k), "timeline." + k) for k in DATES}
    e["timeline"]["issued"] = e["timeline"]["issued"] or e["circular"]["issued"]
    e["depends_on"] = _doc(raw["depends_on"], "depends_on") if raw.get("depends_on") else None

    e["paragraphs"] = _paragraphs(raw.get("paragraphs", []), e["timeline"])
    e["awaiting"] = _paragraphs(raw.get("awaiting", []), e["timeline"])
    ids = [p["id"] for p in e["paragraphs"] + e["awaiting"]]
    if len(set(ids)) != len(ids):
        raise EntryError("a paragraph is named twice")
    if ids and not e["baseline"]:
        raise EntryError("paragraphs are named but [amends] gives no baseline")
    if e["circular"]["type"] == "baseline" and (ids or e["baseline"] or restricted):
        raise EntryError("an entry on a baseline's own issue amends nothing and names no paragraphs")
    if restricted and e["awaiting"]:
        raise EntryError("a restricted circular is listed without content")

    e["links"] = []
    for link in raw.get("links", []):
        if link.get("kind") not in LINK_KINDS:
            raise EntryError("link kind must be one of %s" % ", ".join(LINK_KINDS))
        e["links"].append({"kind": link["kind"], "doc": _doc(link, "link", need_title=False)})
    e["moves_expiry"] = []
    for m in raw.get("moves_expiry", []):
        if not m.get("change") or not m.get("expires"):
            raise EntryError("moves_expiry needs change and expires")
        e["moves_expiry"].append({"change": m["change"], "expires": _iso(m["expires"], "moves_expiry.expires")})
    return e


def _paragraphs(items, timeline) -> list:
    out = []
    for p in items:
        where = "paragraph %s" % p.get("id")
        if not p.get("id") or p.get("operation") not in OPERATIONS:
            raise EntryError("%s needs an id and an operation (%s)" % (where, ", ".join(OPERATIONS)))
        if p.get("scope") is not None and p["scope"] not in SCOPES:
            raise EntryError("%s: scope must be one of %s" % (where, ", ".join(SCOPES)))
        effective = _iso(p.get("effective"), where + ".effective") or timeline["effective"]
        if not effective:
            raise EntryError("%s has no effective date, and the timeline gives none" % where)
        out.append({"id": p["id"], "operation": p["operation"], "scope": p.get("scope"),
                    "clause": p.get("clause"), "effective": effective})
    return out


def read(path) -> dict:
    try:
        raw = tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as err:
        raise EntryError("%s: %s" % (pathlib.Path(path).name, err))
    try:
        return check(raw)
    except EntryError as err:
        raise EntryError("%s: %s" % (pathlib.Path(path).name, err))


def status(timeline: dict, today: str) -> str:
    """draft, upcoming, in force or expired, from the dates. Never stored."""
    if not timeline.get("issued"):
        return "draft"
    if timeline.get("expires") and today > timeline["expires"]:
        return "expired"
    start = timeline.get("effective") or timeline["issued"]
    return "upcoming" if today < start else "in force"
