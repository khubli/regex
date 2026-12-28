"""The old and new text of an amendment's paragraphs from the day it is issued, before the regulator publishes it.

An RBI amendment is entered with its paragraphs awaiting RBI's updated version of the baseline, which
comes only when the change takes effect. This module fills the gap: a model reads the amendment and says,
for each awaiting paragraph, which lines of the circular hold its new text (or which words change, or which
footnote is added). It never writes regulator text. Code copies the lines from the circular, checks the
answer, and applies it as a paragraph version with origin "extracted" and verify state "provisional". When
the regulator's own version arrives, regex_job.amend takes these out and applies the regulator's text.

    p = provisional.extract(provider, con, e, circular_text)   # e: an entry with awaiting paragraphs
    path.write_text(provisional.to_toml(p))                    # provisional/rbi/<entry's file name>
    provisional.apply(con, e, provisional.read(path))          # the build, after every published version

What code checks before a paragraph is kept:
- it is one the entry names, and the way it changes fits the operation the entry gives it;
- the lines exist, no two paragraphs use the same line, and an inserted paragraph's text starts with its own number;
- words to replace are in the current text once (or everywhere, when the amendment says so), and the words
  put in their place are in the circular;
- an inserted paragraph's place exists, under the same parent;
- the result differs from the current text.
A paragraph that fails is asked for once more, then left awaiting, with the reason. Lines between two
paragraphs that belong to neither are flagged: a sign that text was dropped.

The file (TOML, edited freely: set review_state = "corrected" and the reader never rewrites it):

    slug = "meridia-jars-fourth-amendment-2031"      # the entry it belongs to
    url = "https://..."                              # the circular it was read from
    review_state = "ai_extracted"                    # or corrected
    provider, model, prompt_version, read            # who placed the lines, and when
    flags = ["..."]

    [[operation]]
    id = "4(2)"
    how = "whole"                                    # whole | footnote | phrases | delete
    clause = "2"
    lines = "7"                                      # where in the circular; for the record
    text = \"\"\"...\"\"\"                                 # whole: the complete new text
    tables = [[["Jar", "Rate"], ["Small", "3%"]]]    # whole: its tables
    footnotes = [{ mark = "1", text = "..." }]       # whole, footnote
    replaces_mark = "2"                              # footnote: the one it replaces
    after = "4(1)"                                   # an insert: the paragraph it follows
    heading = "D.1 Policy"                           # an insert: the section heading printed above it
    phrases = [{ find = "...", replace = "...", everywhere = false }]

    [[left]]                                         # still awaiting: the new text could not be placed
    id = "4(3)"
    why = "..."
"""
import copy
import json
import pathlib
import re
import tomllib

from . import amend, draft, normalise
from .model import Footnote, Unit

PROMPT_VERSION = "extract-operations-v1"
SOURCES = ("rbi",)                      # the regulators whose amendments are read this way
HOW = ("whole", "footnote", "phrases", "delete")
REVIEW_STATES = ("ai_extracted", "corrected")

_null_text = {"type": ["string", "null"]}
SCHEMA = {
    "type": "object", "required": ["operations"], "additionalProperties": False,
    "properties": {"operations": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["id", "how", "lines", "starts_with", "ends_with", "footnotes", "replaces_mark", "phrases", "after",
                     "clause", "why"],
        "properties": {
            "id": {"type": "string", "minLength": 1},
            "how": {"enum": ["whole", "footnote", "phrases", "unclear"]},
            "lines": {"type": ["array", "null"], "items": {
                "type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "integer", "minimum": 1}}},
            "starts_with": _null_text, "ends_with": _null_text,
            "footnotes": {"type": ["array", "null"], "items": {"type": "integer", "minimum": 1}},
            "replaces_mark": _null_text,
            "phrases": {"type": ["array", "null"], "items": {
                "type": "object", "required": ["find", "replace", "everywhere"], "additionalProperties": False,
                "properties": {"find": {"type": "string", "minLength": 1}, "replace": {"type": "string"},
                               "everywhere": {"type": "boolean"}}}},
            "after": _null_text, "clause": _null_text, "why": _null_text}}}}}

RE_MARK = re.compile(r"\s*\[\^([^\]]+)\]")
RE_FOOTNOTE = re.compile(r"^\[footnote\]\s*(?:\[\^([^\]]+)\]\s*)?")
# A section heading printed between paragraphs: "DA.1 Policy", "L.2.3 Code of Conduct", “F. Advertising
RE_HEADING = re.compile(r"^[“\"]?\s*([A-Z]{1,2}\.(?:\d+(?:\.\d+)*\.?)?\s+[A-Z][^.]*)$")
# The amendment's own words: what it does, when it starts, who signed it.
RE_INSTRUCTION = re.compile(
    r"\b(?:shall|stands?|is|are)\b[^.“\"]*\b(?:inserted|substituted|deleted|modified|replaced|amended|omitted|added)\b"
    r"|\bcome into (?:force|effect)\b|\bnamely\s*[:,–-]|\bshall modify\b|\bbeing issued\b", re.I)
RE_SIGNATURE = re.compile(r"^\(.*\).*\b(?:Manager|Director|Governor|Secretary)\b", re.I)


class ProvisionalError(ValueError):
    pass


# ---- the text of a paragraph, from the circular's lines

def _cells(line: str) -> list:
    return [normalise.squash(c) for c in line[2:-2].split(" | ")]


def _unquote(s: str) -> str:
    """Without the quotation marks an amendment puts around the text it inserts, which may open on one
    paragraph and close on another; quotation marks that belong to the text come in pairs and stay."""
    s = s.strip()
    if s.startswith("“") and s.count("“") > s.count("”") or re.fullmatch(r"“[^“”]*”\s*[.;,]?", s, re.S):
        s = s[1:].lstrip()
    m = re.search(r"”\s*[.;,]?$", s)
    if m and s.count("”") > s.count("“"):
        s = s[:m.start()].rstrip()
    if '"' in s:
        whole = re.fullmatch(r'"([^"]*)"\s*[.;,]?', s, re.S)
        if whole:
            s = whole.group(1).strip()
        elif s.count('"') % 2:
            m = re.search(r'"\s*[.;,]?$', s)
            s = s[1:].lstrip() if s.startswith('"') else s[:m.start()].rstrip() if m else s
    return s


def _unnumber(s: str, pid: str):
    """(the text without the paragraph's own number in front, whether it was there)."""
    last = re.search(r"\([^()]+\)$", pid)
    for form in [pid] + ([last.group(0)] if last else []):
        loose = r"\s*".join(re.escape(ch) for ch in form)
        m = re.match(r"[“\"]?\s*" + loose + r"(?![\w(])\s*[.:]?\s*", s) or (last and re.match(r"[“\"]?\s*" + loose + r"\s*[.:]?\s*", s))
        if m:
            return s[m.end():], True
    return s, False


def _whole(op: dict, lines: list) -> dict:
    """text, tables and footnotes from the lines a "whole" operation points at."""
    nums = _numbers(op, lines)
    if any(lines[n - 1].startswith("[footnote]") for n in nums):
        raise ProvisionalError("a footnote line is given as the paragraph's own text")
    picked = [lines[n - 1] for n in nums]
    for field, last in (("starts_with", False), ("ends_with", True)):
        words = (op.get(field) or "").strip()
        if not words:
            continue
        i = -1 if last else 0
        at = picked[i].rfind(words) if last else picked[i].find(words)
        if at < 0:
            raise ProvisionalError("%s is not in line %d" % (field, nums[i]))
        picked[i] = picked[i][:at + len(words)] if last else picked[i][at:]
    marks = list(dict.fromkeys(m for ln in picked for m in RE_MARK.findall(ln)))
    body, tables, table = [], [], None
    for ln in picked:
        ln = RE_MARK.sub("", ln)
        if ln.startswith("| ") and ln.endswith(" |"):
            if table is None:
                table = []
                tables.append(table)
            table.append(_cells(ln))
        else:
            table = None
            body.append(ln.strip())
    return {"text": "\n".join(body).strip(), "tables": tables, "footnotes": _called(marks, lines)}


def _numbers(op: dict, lines: list) -> list:
    if not op.get("lines"):
        raise ProvisionalError("no lines are given")
    out = []
    for a, b in op["lines"]:
        if a > b or b > len(lines):
            raise ProvisionalError("lines %d to %d are not in the circular" % (a, b))
        out += range(a, b + 1)
    if len(set(out)) != len(out):
        raise ProvisionalError("a line is given twice")
    return out


def _footnote(line: str):
    m = RE_FOOTNOTE.match(line)
    return {"mark": (m.group(1) or "").strip(), "text": RE_MARK.sub("", line[m.end():]).strip()} if m else None


def _called(marks: list, lines: list) -> list:
    """The footnotes the text calls, by mark."""
    have = [f for f in map(_footnote, lines) if f]
    out = []
    for mark in marks:
        found = [f for f in have if f["mark"] == mark]
        if len(found) != 1:
            raise ProvisionalError("footnote %s is called but the circular prints %d of it" % (mark, len(found)))
        out.append(found[0])
    return out


def _heading(first: int, lines: list, used: set) -> str | None:
    """The nearest section heading printed directly above a paragraph's first line."""
    n = first - 1
    if n >= 1 and n not in used:
        m = RE_HEADING.match(lines[n - 1])
        if m and not RE_INSTRUCTION.search(lines[n - 1]):
            return normalise.squash(m.group(1))
    return None


# ---- the words an amendment replaces

def _spans(text: str, words: str) -> list:
    """Where words occur in text: exactly, else by letters and digits, since an amendment page and the
    Direction's page differ in spacing and punctuation."""
    out, at = [], text.find(words)
    while at >= 0:
        out.append((at, at + len(words)))
        at = text.find(words, at + len(words))
    if out:
        return out
    want = normalise.key(words)
    kept = [i for i, ch in enumerate(text) if normalise.key(ch)]
    flat = "".join(normalise.key(text[i]) for i in kept)
    if not want or len(flat) != len(kept):          # a letter whose lower case is longer: no exact places
        return []
    at = flat.find(want)
    while at >= 0:
        end = kept[at + len(want) - 1] + 1
        out.append((kept[at], end))
        at = flat.find(want, at + len(want))
    return out


def _swap(text: str, find: str, replace: str):
    """(text with every place of find replaced, how many there were)."""
    spans = _spans(text, find)
    exact = bool(spans) and text[spans[0][0]:spans[0][1]] == find
    if spans and not exact:                          # the place found carries no punctuation at its ends
        find, replace = _trim(find, replace)
    for a, b in reversed(spans):
        text = text[:a] + replace + text[b:]
    return text, len(spans)


def _trim(find: str, replace: str):
    """Punctuation both phrases share at an end belongs to neither."""
    while find and replace and find[-1] == replace[-1] and not normalise.key(find[-1]):
        find, replace = find[:-1], replace[:-1]
    while find and replace and find[0] == replace[0] and not normalise.key(find[0]):
        find, replace = find[1:], replace[1:]
    return find, replace


def _new_words(find: str, replace: str) -> str:
    """What replace adds to find: replace without the words both start and end with."""
    a, b = find.split(), replace.split()
    while a and b and a[0] == b[0]:
        a, b = a[1:], b[1:]
    while a and b and a[-1] == b[-1]:
        a, b = a[:-1], b[:-1]
    return " ".join(b)


# ---- one operation on one paragraph

def result(op: dict, before: Unit | None) -> Unit | None:
    """The paragraph after the operation, from the paragraph before it. None when it is deleted."""
    how = op["how"]
    if how == "delete":
        return None
    if how == "whole":
        return Unit(id=op["id"], parent=None, level=0, text=op.get("text") or "", tables=op.get("tables") or [],
                    footnotes=[Footnote(**f) for f in op.get("footnotes") or []])
    if before is None:
        raise ProvisionalError("there is no current text to change")
    u = copy.deepcopy(before)
    if how == "footnote":
        new = [Footnote(**f) for f in op["footnotes"]]
        mark = op.get("replaces_mark")
        if mark is None:
            u.footnotes = u.footnotes + new
        else:
            at = [i for i, f in enumerate(u.footnotes) if f.mark == mark]
            if len(at) != 1:
                raise ProvisionalError("the current text has no footnote %s to replace" % mark)
            u.footnotes[at[0]:at[0] + 1] = new
        return u
    for p in op["phrases"]:
        places = 0
        u.text, n = _swap(u.text, p["find"], p["replace"])
        places += n
        for t in u.tables:
            for row in t:
                for i, cell in enumerate(row):
                    row[i], n = _swap(cell, p["find"], p["replace"])
                    places += n
        for f in u.footnotes:
            f.text, n = _swap(f.text, p["find"], p["replace"])
            places += n
        if not places:
            raise ProvisionalError("the words to replace are not in the current text")
        if places > 1 and not p.get("everywhere"):
            raise ProvisionalError("the words to replace occur %d times in the current text" % places)
    return u


def scope(op: dict, before: Unit | None, after: Unit | None) -> str:
    """paragraph, footnote or phrase, from what the operation did."""
    if before is None or after is None:
        return "paragraph"
    cells = lambda u: normalise.key(" ".join(c for t in u.tables for row in t for c in row))
    if normalise.key(before.text) == normalise.key(after.text) and cells(before) == cells(after):
        return "footnote"
    return "phrase" if op["how"] == "phrases" else "paragraph"


# ---- the model's answer, checked

def resolve(answer: dict, e: dict, lines: list, current: dict, known) -> tuple:
    """(operations, {id: why it was refused}, flags). current: para_id -> Unit; known: every id the baseline has."""
    wanted = {a["id"]: a for a in e["awaiting"] if a["operation"] != "delete"}
    inserts = {i for i, a in wanted.items() if a["operation"] == "insert"}
    circular = normalise.key("\n".join(lines))
    ops, bad, seen, used = {}, {}, set(), {}
    for raw in answer["operations"]:
        pid = raw["id"].replace(" ", "")
        if pid not in wanted or pid in seen:
            continue                                     # not asked for, or answered already
        seen.add(pid)
        try:
            op = _one(raw, pid, pid in inserts, lines, current.get(pid), circular)
            if pid in inserts:
                _place(op, inserts, known)
            nums = _numbers(raw, lines) if op["how"] == "whole" else []
            cut = bool(raw.get("starts_with") or raw.get("ends_with"))
            for n in nums:
                if n in used and not (cut and used[n][1]):
                    raise ProvisionalError("line %d is given to %s too" % (n, used[n][0]))
            used.update({n: (pid, cut) for n in nums})
            after = result(op, current.get(pid))
            if pid not in inserts:
                if current.get(pid) is None:
                    raise ProvisionalError("it is not in force")
                if op["how"] == "whole" and not after.text and current[pid].text:
                    raise ProvisionalError("the lines hold only its table; the current text has words around it")
                if normalise.unit_key(after) == normalise.unit_key(current[pid]):
                    raise ProvisionalError("the new text is the same as the current text")
            ops[pid] = op
        except ProvisionalError as err:
            bad[pid] = str(err)
    for pid in wanted:
        if pid not in seen:
            bad[pid] = "no operation was given for it"
    lost = True
    while lost:                                          # an insert that follows a refused one has no place either
        lost = [i for i, op in ops.items() if i in inserts and op["after"] not in known and op["after"] not in ops]
        for i in lost:
            bad[i] = "it comes after %s, which was refused" % ops.pop(i)["after"]
    used = {n: v for n, v in used.items() if v[0] in ops}
    for pid, op in ops.items():
        if pid in inserts:
            first = min(n for n, (who, _) in used.items() if who == pid)
            op["heading"] = _heading(first, lines, set(used))
    return [ops[i] for i in wanted if i in ops], bad, _dropped(lines, used)


def _one(raw, pid, insert, lines, before, circular) -> dict:
    how = raw["how"]
    if how == "unclear":
        raise ProvisionalError("not clear from the circular: %s" % normalise.squash(raw.get("why") or "no reason given"))
    if insert and how != "whole":
        raise ProvisionalError("an inserted paragraph needs its whole text")
    op = {"id": pid, "how": how, "clause": raw.get("clause"), "after": raw.get("after") if insert else None}
    if how == "whole":
        op["lines"] = ", ".join(str(a) if a == b else "%d-%d" % (a, b) for a, b in raw["lines"] or [])
        op.update(_whole(raw, lines))
        text, numbered = _unnumber(op["text"], pid)
        if insert and not numbered:
            raise ProvisionalError("its text does not start with its number")
        op["text"] = _unquote(text)
        if not op["text"] and not op["tables"]:
            raise ProvisionalError("the lines hold no text")
    elif how == "footnote":
        notes = []
        for n in raw.get("footnotes") or []:
            f = _footnote(lines[n - 1]) if n <= len(lines) else None
            if f is None:
                raise ProvisionalError("line %d is not a footnote" % n)
            notes.append(f)
        if not notes:
            raise ProvisionalError("no footnote lines are given")
        op.update(lines=", ".join(map(str, raw["footnotes"])), footnotes=notes, replaces_mark=raw.get("replaces_mark"))
    else:
        if not raw.get("phrases"):
            raise ProvisionalError("no phrases are given")
        for p in raw["phrases"]:
            if normalise.key(_new_words(p["find"], p["replace"])) not in circular:
                raise ProvisionalError("the words put in are not in the circular")
        op["phrases"] = [dict(p) for p in raw["phrases"]]
    return op


def _place(op, inserts, known):
    pid, after = op["id"], (op.get("after") or "").replace(" ", "")
    parent = draft.parent_id(pid)
    if not after or after == pid or (after not in known and after not in inserts):
        raise ProvisionalError("the paragraph it comes after is not in the baseline")
    if after != parent and draft.parent_id(after) != parent:
        raise ProvisionalError("%s is not at its level" % after)
    op["after"] = after


def _dropped(lines, used) -> list:
    """Lines after a placed paragraph that belong to none, up to the amendment's next instruction."""
    out = []
    for n in sorted(used):
        k = n + 1
        while k <= len(lines) and k not in used:
            ln = lines[k - 1]
            if RE_INSTRUCTION.search(ln) or RE_SIGNATURE.match(ln) or ln.startswith("[footnote]"):
                break
            if not RE_HEADING.match(ln) and re.search(r"\w", ln):
                out.append(k)
            k += 1
    return ["line%s %s of the circular belong%s to no paragraph" % (
        "s" if len(out) > 1 else "", ", ".join(map(str, out)), "" if len(out) > 1 else "s")] if out else []


# ---- reading an amendment

def _render(pid, u) -> str:
    out = ["[%s] %s" % (pid, u.text)]
    out += ["| " + " | ".join(row) + " |" for t in u.tables for row in t]
    out += ["[footnote] [^%s] %s" % (f.mark, f.text) for f in u.footnotes]
    return "\n".join(out)


def build_prompt(e, lines, current, known, title) -> str:
    wanted = [a for a in e["awaiting"] if a["operation"] != "delete"]
    template = (draft.PROMPTS / (PROMPT_VERSION + ".txt")).read_text(encoding="utf-8")
    return template.format(
        regulator=draft.REGULATOR.get(e["circular"]["source"], e["circular"]["source"]), baseline=title,
        wanted="\n".join("- %s: %s" % (a["id"], {"insert": "inserted", "substitute": "changed"}[a["operation"]]) for a in wanted),
        current="\n\n".join(_render(a["id"], current[a["id"]]) for a in wanted if a["id"] in current) or "(all of them are new)",
        ids=", ".join(known), document="\n".join("L%d: %s" % (n, ln) for n, ln in enumerate(lines, 1)))


def _baseline(con, e):
    doc_id = amend._baseline_id(con, e["circular"]["source"], e["baseline"])
    return doc_id, amend._one(con, "SELECT title FROM document WHERE id = ?", doc_id)


def _others(con, e) -> dict:
    """The baseline's paragraphs as they stand without this entry's own provisional versions."""
    doc_id, _ = _baseline(con, e)
    return {pid: u for pid, (_, _, u) in amend.in_force(con, doc_id).items()}


def extract(provider, con, e: dict, text: str) -> dict:
    """Read the circular's text into the provisional file's shape. con must not hold this entry's own provisional
    versions. Raises ProvisionalError when no paragraph's new text could be placed, LLMError when the model fails."""
    lines = text.split("\n")
    doc_id, title = _baseline(con, e)
    current = _others(con, e)
    known = [r[0] for r in con.execute("SELECT para_id FROM paragraph WHERE document_id = ? ORDER BY position", (doc_id,))]
    out = {"slug": e["slug"], "url": e["circular"].get("url"), "review_state": "ai_extracted", "flags": [], "left": [],
           "operations": [{"id": a["id"], "how": "delete", "clause": a["clause"]} for a in e["awaiting"]
                          if a["operation"] == "delete" and a["id"] in current]}
    left = {a["id"]: "it is not in force" for a in e["awaiting"] if a["operation"] == "delete" and a["id"] not in current}
    if any(a["operation"] != "delete" for a in e["awaiting"]):
        prompt = build_prompt(e, lines, current, known, title)
        ops, bad, flags = resolve(provider.complete(prompt, SCHEMA), e, lines, current, set(known))
        if bad or flags:                         # asked once more, told why: ids, line numbers and rules only
            told = ["%s: %s" % kv for kv in bad.items()] + flags
            again = provider.complete(prompt + "\n\nYour last answer failed Regex's checks:\n- %s\nAnswer again for every "
                                      "paragraph, keeping to the rules. If a line truly belongs to no paragraph, leave it out "
                                      "again." % "\n- ".join(told), SCHEMA)
            second = resolve(again, e, lines, current, set(known))
            if (len(second[1]), len(second[2])) <= (len(bad), len(flags)):
                ops, bad, flags = second
        if not ops and not out["operations"]:
            raise ProvisionalError("; ".join("%s: %s" % kv for kv in list(bad.items())[:5]))
        out["operations"] += ops
        out["flags"] = flags
        left.update(bad)
        out.update(provider=provider.name, model=provider.model, prompt_version=PROMPT_VERSION)
    order = {a["id"]: n for n, a in enumerate(e["awaiting"])}
    out["operations"].sort(key=lambda o: order[o["id"]])
    out["left"] = [{"id": i, "why": left[i]} for i in sorted(left, key=order.get)]
    return out


# ---- the file

def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, dict):
        return "{ %s }" % ", ".join("%s = %s" % (k, _toml_value(x)) for k, x in v.items())
    if isinstance(v, list):
        return "[%s]" % ", ".join(_toml_value(x) for x in v)
    return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")


def to_toml(p: dict, *, header=()) -> str:
    out = ["# %s" % h for h in header]
    for k in ("slug", "url", "review_state", "provider", "model", "prompt_version", "read", "flags"):
        if p.get(k):
            out.append("%s = %s" % (k, _toml_value(p[k])))
    for o in p["operations"]:
        out += ["", "[[operation]]"]
        for k in ("id", "how", "clause", "lines", "after", "heading", "text", "tables", "footnotes", "replaces_mark", "phrases"):
            if o.get(k):
                out.append("%s = %s" % (k, draft._ml(o[k]) if k == "text" else _toml_value(o[k])))
    for x in p.get("left") or []:
        out += ["", "[[left]]", "id = %s" % _toml_value(x["id"]), "why = %s" % _toml_value(x["why"])]
    return "\n".join(out) + "\n"


def check(raw: dict) -> dict:
    if not raw.get("slug"):
        raise ProvisionalError("the file needs the entry's slug")
    p = {k: raw.get(k) for k in ("slug", "url", "provider", "model", "prompt_version", "read")}
    p["review_state"] = raw.get("review_state", "corrected")
    if p["review_state"] not in REVIEW_STATES:
        raise ProvisionalError("review_state must be one of %s" % ", ".join(REVIEW_STATES))
    p["flags"], p["left"], p["operations"] = list(raw.get("flags") or []), list(raw.get("left") or []), []
    for o in raw.get("operation") or []:
        if not o.get("id") or o.get("how") not in HOW:
            raise ProvisionalError("each operation needs an id and how (%s)" % ", ".join(HOW))
        need = {"whole": ("text", "tables"), "footnote": ("footnotes",), "phrases": ("phrases",), "delete": ()}[o["how"]]
        if need and not any(o.get(k) for k in need):
            raise ProvisionalError("%s: %s needs %s" % (o["id"], o["how"], " or ".join(need)))
        if not all({"mark", "text"} == set(f) for f in o.get("footnotes") or []):
            raise ProvisionalError("%s: a footnote has mark and text" % o["id"])
        if not all(ph.get("find") and isinstance(ph.get("replace"), str) for ph in o.get("phrases") or []):
            raise ProvisionalError("%s: a phrase has find and replace" % o["id"])
        p["operations"].append(dict(o, text=(o.get("text") or "").strip("\n")))
    ids = [o["id"] for o in p["operations"]]
    if len(set(ids)) != len(ids):
        raise ProvisionalError("a paragraph has two operations")
    return p


def read(path) -> dict:
    path = pathlib.Path(path)
    try:
        return check(tomllib.loads(path.read_text(encoding="utf-8")))
    except (tomllib.TOMLDecodeError, ProvisionalError) as err:
        raise ProvisionalError("%s: %s" % (path.name, err))


# ---- applying it

def order(items) -> list:
    """(entry, provisional) pairs in the order they take effect, then the order they were issued."""
    return sorted(items, key=lambda x: (min((a["effective"] for a in x[0]["awaiting"]), default=""),
                                        x[0]["circular"]["issued"] or "", x[0]["slug"]))


def apply(con, e: dict, p: dict) -> dict:
    """Write the operations as provisional versions of an entry already in the database, in one transaction. One that
    no longer fits (the text it changes has moved on) is left awaiting: {"applied": [ids], "skipped": {id: why}}."""
    if p["slug"] != e["slug"]:
        raise ProvisionalError("the file is for %s, the entry is %s" % (p["slug"], e["slug"]))
    out = {"applied": [], "skipped": {}}
    awaiting = {a["id"]: a for a in e["awaiting"]}
    doc_id, _ = _baseline(con, e)
    change_id, circular = con.execute("SELECT id, document_id FROM change WHERE slug = ?", (e["slug"],)).fetchone()
    con.execute("BEGIN")
    try:
        tail = {}                      # the last paragraph this entry put after each one
        for op in sorted((o for o in p["operations"] if o["id"] in awaiting), key=lambda o: list(awaiting).index(o["id"])):
            a = awaiting[op["id"]]
            try:
                _write(con, doc_id, change_id, circular, a, op, tail)
                out["applied"].append(op["id"])
            except (ProvisionalError, amend.AmendError) as err:
                out["skipped"][op["id"]] = str(err)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    out["skipped"].update({o["id"]: "the entry does not name it" for o in p["operations"] if o["id"] not in awaiting})
    return out


def _write(con, doc_id, change_id, circular, a, op, tail):
    if (a["operation"] == "delete") != (op["how"] == "delete") or (a["operation"] == "insert" and op["how"] != "whole"):
        raise ProvisionalError("the entry says %s, the operation is %s" % (a["operation"], op["how"]))
    pid = op["id"]
    row = con.execute("SELECT id FROM paragraph WHERE document_id = ? AND para_id = ?", (doc_id, pid)).fetchone()
    old = con.execute("SELECT id, text, tables, footnotes FROM paragraph_version WHERE paragraph_id = ? AND valid_to IS NULL",
                      row).fetchone() if row else None
    before = Unit(id=pid, parent=None, level=0, text=old[1], tables=json.loads(old[2]),
                  footnotes=[Footnote(**f) for f in json.loads(old[3])]) if old else None
    if a["operation"] == "insert" and before is not None:
        raise ProvisionalError("the baseline has it already")
    if a["operation"] != "insert" and before is None:
        raise ProvisionalError("it is not in force")
    after = result(op, before)
    if before is not None and after is not None and normalise.unit_key(before) == normalise.unit_key(after):
        raise ProvisionalError("the new text is the same as the current text")
    if row is None:
        row = (_insert(con, doc_id, op, tail),)
    if old:
        amend._close(con, old[0], a["effective"], pid)
    new = con.execute(
        "INSERT INTO paragraph_version (paragraph_id, text, tables, footnotes, content_hash, valid_from, introduced_by, origin, "
        "verify_state) VALUES (?, ?, ?, ?, ?, ?, ?, 'extracted', 'provisional')",
        (row[0], after.text, json.dumps(after.tables, ensure_ascii=False),
         json.dumps([{"mark": f.mark, "text": f.text} for f in after.footnotes], ensure_ascii=False),
         normalise.unit_hash(after), a["effective"], circular)).lastrowid if after is not None else None
    amend._link(con, dict(a, change=change_id, clause=a["clause"] or op.get("clause"), scope=a["scope"] or scope(op, before, after)),
                row[0], old[0] if old else None, new, "paragraph")


def _insert(con, doc_id, op, tail) -> int:
    """A row for a new paragraph, directly after the one it follows and everything under that one."""
    pid, after = op["id"], op.get("after")
    find = lambda i: con.execute("SELECT id, level, heading, position FROM paragraph WHERE document_id = ? AND para_id = ?",
                                 (doc_id, i)).fetchone() if i else None
    parent_id = draft.parent_id(pid)
    parent = find(parent_id)
    if parent_id is not None and parent is None:
        raise ProvisionalError("its parent %s is not in the baseline" % parent_id)
    place = after
    while (parent_id, place) in tail:   # several inserted after the same one keep their order
        place = tail[parent_id, place]
    prev = find(place)
    if prev is None:
        raise ProvisionalError("the paragraph it comes after is not in the baseline")
    end = prev[3] if place == parent_id else con.execute(
        "WITH RECURSIVE under(id) AS (SELECT ? UNION ALL SELECT p.id FROM paragraph p JOIN under u ON p.parent_id = u.id) "
        "SELECT max(position) FROM paragraph WHERE id IN (SELECT id FROM under)", (prev[0],)).fetchone()[0]
    con.execute("UPDATE paragraph SET position = position + 1 WHERE document_id = ? AND position > ?", (doc_id, end))
    chapter = (prev[2] or "").split(" / ")[0]
    heading = "%s / %s" % (chapter, op["heading"]) if op.get("heading") and chapter else op.get("heading") or prev[2]
    tail[parent_id, after] = pid
    return con.execute("INSERT INTO paragraph (document_id, para_id, parent_id, level, position, heading, marker_source) "
                       "VALUES (?, ?, ?, ?, ?, ?, 'printed')",
                       (doc_id, pid, parent[0] if parent else None, parent[1] + 1 if parent else 1, end + 1, heading)).lastrowid
