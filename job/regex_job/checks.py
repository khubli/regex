"""Checks every parse must pass before anything is written."""
import re

from .normalise import key

def _roman(n: int) -> str:
    out = ""
    for value, numeral in ((50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= value:
            out, n = out + numeral, n - value
    return out


ROMAN = [_roman(n) for n in range(1, 61)]


class CheckError(Exception):
    def __init__(self, failures):
        self.failures = failures
        super().__init__("parse checks failed:\n  " + "\n  ".join(failures))


def _last_marker(uid: str) -> str:
    m = re.search(r"\(([^()]+)\)$", uid)
    if m:
        return m.group(1)
    return uid.rsplit(".", 1)[-1]


def _expected(first: str, n: int):
    if first.isdigit():
        return [str(i + 1) for i in range(n)]
    if first == "i":
        return ROMAN[:n]
    if first == "a":
        return [chr(97 + i) for i in range(n)]
    if first == "A":
        return [chr(65 + i) for i in range(n)]
    if first == "I":
        return [r.upper() for r in ROMAN[:n]]
    return None


def _inserted_folded(marks):
    """Items an amendment inserted after (iv) are printed (iva), (ivb): they follow (iv) and are not counted.
    Items inserted before the first are printed (ia), (ib), and stand for (i) when no (i) is left."""
    out = []
    for m in marks:
        if m not in ROMAN and m[:-1] in ROMAN:
            if out and out[-1] == m[:-1]:
                continue
            if not out and m[:-1] == "i":
                m = "i"
        out.append(m)
    return out


def _series(marks):
    """A paragraph can hold a roman list and a lettered one: (i), (ii), then (a), (b). Each is checked on its own."""
    at = marks.index("a") if marks[0] == "i" and "a" in marks else marks.index("i") if marks[0] == "a" and "i" in marks[:8] else 0
    return [marks[:at], marks[at:]] if at else [marks]


def _inserted_letters(marks):
    """Clauses an amendment inserted after (a) are printed (aa), (ab), (aag), and one after (d) (da): they follow it and are not counted."""
    out = []
    for m in marks:
        if len(m) > 1 and out and m[0] == out[-1]:
            continue
        out.append(m)
    return out


def structure_failures(doc) -> list:
    out = []
    ids = [u.id for u in doc.units]
    seen = set()
    for i in ids:
        if i in seen:
            out.append("duplicate id %s" % i)
        seen.add(i)
    children = {}
    for u in doc.units:
        if u.parent is not None and u.parent not in seen:
            out.append("%s has unknown parent %s" % (u.id, u.parent))
        children.setdefault(u.parent, []).append(u)
    for parent, kids in children.items():
        # top level mixes kinds (parts, numbered sections, annexures); check each kind on its own
        groups = {}
        for k in kids:
            m = _last_marker(k.id)
            kind = ("digit" if m.isdigit() else "upper" if re.fullmatch(r"[A-Z]|[IVX]+", m)
                    else "lower" if re.fullmatch(r"[a-z]+", m) else "other")
            groups.setdefault(kind, []).append(m)
        for kind, marks in groups.items():
            if kind == "other":
                continue
            for marks in _series(marks) if kind == "lower" else [marks]:
                if kind == "lower":
                    marks = _inserted_letters(marks) if marks[0] == "a" else _inserted_folded(marks)
                want = _expected(marks[0], len(marks))
                if want is not None and marks == want:
                    continue
                out.append("children of %s not consecutive: %s" % (parent or "top level", ", ".join(marks[:12])))
    for u in doc.units:
        # a paragraph number printed on a line of its own ("4.") is empty, and its sub-paragraphs are its text
        # and one the regulator has emptied keeps its number and the footnote that says so
        if not u.text and not u.tables and not u.footnotes and u.marker_source != "implied" and u.id not in children:
            out.append("%s is empty" % u.id)
    return out


def conservation_failures(doc) -> list:
    """Nothing dropped: the letters and digits of the source all end up somewhere."""
    src, got = doc.stats.get("source_key_chars"), doc.stats.get("captured_key_chars")
    if src is None:
        return []
    return [] if src == got else ["text not conserved: source has %d letters and digits, captured %d" % (src, got)]


def contents_failures(doc) -> list:
    """Every heading in the document's own contents pages is found, with the same title and page."""
    out = []
    for uid, (title, page) in doc.contents.items():
        u = doc.unit(uid)
        if u is None:
            out.append("contents lists %s but it was not found" % uid)
            continue
        first = u.text.split("\n")[0]
        if key(title) != key(first):
            out.append("heading of %s differs from the contents page" % uid)
        if page is not None and u.page != page:
            out.append("%s is on page %s, contents says %s" % (uid, u.page, page))
    return out


def sections_failures(doc) -> list:
    """Where the contents pages give only section numbers (SEBI), every one of them is found."""
    want = doc.stats.get("expected_sections")
    if not want:
        return []
    missing = [str(n) for n in range(1, want + 1) if doc.unit(str(n)) is None]
    extra = [u.id for u in doc.units if u.level == 1 and u.id.isdigit() and int(u.id) > want]
    out = ["contents lists section %s but it was not found" % n for n in missing[:10]]
    out += ["section %s is not in the contents" % n for n in extra[:10]]
    return out


def run(doc) -> None:
    failures = structure_failures(doc) + conservation_failures(doc) + contents_failures(doc) + sections_failures(doc)
    if not doc.units:
        failures.append("no units parsed")
    if failures:
        raise CheckError(failures)
