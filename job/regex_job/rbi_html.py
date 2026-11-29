"""Parse an RBI Master Direction page into numbered paragraphs.

The page body is one table cell holding a flat run of <p> elements. Hierarchy is
rebuilt from each paragraph's leading marker:

    7.        paragraph          id 7
    (3)       sub-paragraph      id 7(3)
    (iv)      item               id 27(3)(iv)
    <ol><li>  item with no printed marker; numbered by position, id 7(1)(i)
    i.        bare roman item (one late paragraph and the schedules)

Unnumbered paragraphs (provisos, notes, explanations, the body under a title
line) belong to the numbered paragraph above. A continuation that follows a list
belongs to the list's parent, not its last item.

Two kinds of footnote: numbered ones are the regulator's text, printed directly
under their paragraph, and are kept with it. Roman endnotes after the rule at the
foot record amendment history; they are kept apart and their numbers are never
used as ids, because they are renumbered in every version.
"""
import datetime
import re

import bs4

from .checks import ROMAN
from .model import Footnote, ParsedDocument, Unit
from .normalise import key, squash

RE_PARA = re.compile(r"^(\d{1,3})\.\s+")
RE_SUB = re.compile(r"^\((\d{1,2})\)\s*")
RE_ITEM = re.compile(r"^\(([ivx]+)\)\s*")
RE_BARE_ITEM = re.compile(r"^([ivx]+)\.\s+")
RE_FOOTNOTE = re.compile(r"^(\d{1,2})\s+")
# "Explanation: (i) ..." with its first item on the explanation's own line. The items of such an
# explanation are kept as lines of the paragraph it explains, not as sub-paragraphs: RBI cites them as
# the explanation to that paragraph, and taking (ii) as an item with no (i) before it would leave a gap.
RE_EXPLAIN_INLINE = re.compile(r"^Explanations?\s*[:.\-\u2013\u2014]?\s*\(i\)\s")
RE_SIGNATURE = re.compile(r"^\([^()\d]{3,}\)\s*\S")
RE_NUMBER = re.compile(r"\b[A-Z]{2,5}/[A-Za-z()./-]*\d{4}-\d{2}/\d+")
RE_UPDATED = re.compile(r"\(\s*Updated as on ([^)]+)\)", re.I)


def _body(soup):
    cells = soup.find_all("td")
    if not cells:
        raise ValueError("no table cell found: not a Master Direction page")
    best = max(cells, key=lambda t: len(t.find_all("p", recursive=False)))
    if len(best.find_all("p", recursive=False)) < 5:
        raise ValueError("no body cell with paragraphs found")
    return best


def _text_and_marks(el):
    """Text with superscript markers removed, and the markers."""
    copy = bs4.BeautifulSoup(str(el), "lxml")
    marks = []
    for s in copy.find_all("sup"):
        marks.append(squash(s.get_text()))
        s.decompose()
    copy.smooth()       # rejoin the text either side of a removed marker, so no stray space is left
    return squash(copy.get_text(" ")), marks


def _date(s):
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y"):
        try:
            return datetime.datetime.strptime(squash(s), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse(html: bytes | str) -> ParsedDocument:
    soup = bs4.BeautifulSoup(html, "lxml")
    body = _body(soup)
    doc = ParsedDocument(source="rbi")
    captured = []                 # every piece of source text we account for
    chapter = section = None
    para = sub = cur = None
    schedule = None
    schedules = 0
    last_plain = None             # (unit, line) of the last unmarked body paragraph, for the signature rule
    explaining = None             # the unit whose inline explanation's items are still running
    seen_title = False
    toc_skipped = False

    def add(uid, parent, level, text, marker, source="printed"):
        u = Unit(id=uid, parent=parent.id if parent else None, level=level, text=text,
                 heading=" / ".join(h for h in (chapter, section) if h) or None,
                 marker=marker, marker_source=source)
        doc.units.append(u)
        captured.append(marker)
        captured.append(text)
        return u

    for el in body.children:
        name = getattr(el, "name", None)
        if name is None:
            if squash(str(el)):
                doc.notes.append("stray text outside any paragraph")
                captured.append(squash(str(el)))
            continue
        if name == "hr":
            continue
        cls = el.get("class") or []

        if name == "p" and "footnote" in cls:
            text, marks = _text_and_marks(el)
            doc.endnotes.append([marks[0] if marks else None, text])
            captured.append(text)
            continue

        if name == "p" and "head" in cls:
            text = squash(el.get_text(" "))
            if not text:
                continue
            captured.append(text)
            doc.headings.append(text)
            last_plain = None
            if not seen_title:
                seen_title = True
                m = RE_UPDATED.search(text)
                doc.title = squash(RE_UPDATED.sub("", text))
                doc.version_label = squash(m.group(1)) if m else "as issued"
            elif text.lower().startswith("chapter"):
                chapter, section, schedule = text, None, None
            elif text.lower().startswith("schedule"):
                schedules += 1
                schedule, section = "S%d" % schedules, text
                para = sub = cur = None
            else:
                section = text
            continue

        if name == "table":
            rows = []
            marks = [squash(s.get_text()) for s in el.find_all("sup")]
            clean = bs4.BeautifulSoup(str(el), "lxml")
            for s in clean.find_all("sup"):
                s.decompose()
            clean.smooth()
            for tr in clean.find_all("tr"):
                rows.append([squash(c.get_text(" ")) for c in tr.find_all(["td", "th"])])
            if cur is None:
                if toc_skipped:
                    doc.notes.append("table before the first paragraph, not the contents")
                toc_skipped = True
                doc.excluded.append(["table of contents", "%d rows" % len(rows)])
                continue            # contents table: excluded by rule, and left out of the conservation count
            cur.tables.append(rows)
            captured.extend(c for r in rows for c in r)
            cur._marks = getattr(cur, "_marks", []) + marks
            continue

        if name == "ol":
            if cur is None:
                doc.notes.append("list with no parent paragraph")
                captured.append(squash(el.get_text(" ")))
                continue
            kind = el.get("type", "1")
            for i, li in enumerate(el.find_all("li", recursive=False)):
                text, marks = _text_and_marks(li)
                mark = ROMAN[i] if kind == "i" else chr(97 + i) if kind == "a" else str(i + 1)
                if li.find(["ol", "ul"]):
                    doc.notes.append("nested list under %s kept as text" % cur.id)
                u = add("%s(%s)" % (cur.id, mark), cur, cur.level + 1, text, "", "position")
                u._marks = marks
            last_plain = None
            continue                # cur stays on the list's parent

        if name != "p":
            doc.notes.append("unexpected <%s> kept as text" % name)
            text = squash(el.get_text(" "))
            if cur is not None and text:
                cur.add_line(text)
            captured.append(text)
            continue

        raw = squash(el.get_text(" "))
        text, marks = _text_and_marks(el)
        if not text:
            continue
        first_sup = el.find("sup")
        starts_with_mark = first_sup is not None and raw.startswith(squash(first_sup.get_text()))

        # the regulator's own numbered footnote, printed right under its paragraph
        if starts_with_mark and marks and marks[0].isdigit() and cur is not None:
            cur.footnotes.append(Footnote(mark=marks[0], text=text))
            cur._marks = getattr(cur, "_marks", []) + marks[1:]
            captured.append(text)
            continue

        if not seen_title or (para is None and schedule is None):
            # lines above the first numbered paragraph: number, date, links, preamble
            captured.append(text)
            if doc.number is None and RE_NUMBER.search(text):
                doc.number = RE_NUMBER.search(text).group(0)
            elif doc.issued is None and _date(text):
                doc.issued = _date(text)
            m = RE_PARA.match(text) if seen_title else None
            if not m:
                doc.preamble.append(text)
                continue
            captured.pop()

        if schedule:
            m = RE_BARE_ITEM.match(text) or RE_ITEM.match(text)
            if m:
                cur = add("%s(%s)" % (schedule, m.group(1)), None, 1, text[m.end():], text[:m.end()])
                cur._marks = marks
            elif cur is not None:
                cur.add_line(text)
                captured.append(text)
            else:
                doc.preamble.append(text)
                captured.append(text)
            continue

        m = RE_PARA.match(text)
        if m:
            para = cur = add(m.group(1), None, 1, text[m.end():], text[:m.end()])
            sub = None
            explaining = None
            cur._marks = marks
            last_plain = None
            continue
        m = RE_SUB.match(text)
        if m:
            sub = cur = add("%s(%s)" % (para.id, m.group(1)), para, 2, text[m.end():], text[:m.end()])
            explaining = None
            cur._marks = marks
            last_plain = None
            continue
        m = RE_ITEM.match(text) or RE_BARE_ITEM.match(text)
        if m and explaining is not cur:
            parent = sub or para
            cur = add("%s(%s)" % (parent.id, m.group(1)), parent, parent.level + 1, text[m.end():], text[:m.end()])
            cur._marks = marks
            last_plain = None
            continue

        if RE_EXPLAIN_INLINE.match(text):
            explaining = cur
        cur.add_line(text)
        cur._marks = getattr(cur, "_marks", []) + marks
        captured.append(text)
        last_plain = (cur, text)

    # The signature block is the last unmarked paragraph of the body: "(Name) Designation".
    if last_plain and RE_SIGNATURE.match(last_plain[1]):
        unit, line = last_plain
        lines = unit.text.split("\n")
        if lines and lines[-1] == line:
            unit.text = "\n".join(lines[:-1])
            doc.excluded.append(["signature", line])

    # Tie each endnote to the unit that carries its marker; the marker itself is not kept.
    by_mark = {}
    for u in doc.units:
        for mk in getattr(u, "_marks", []):
            if not mk.isdigit():
                by_mark.setdefault(mk, u.id)
        if hasattr(u, "_marks"):
            del u._marks
    for note in doc.endnotes:
        mark = note[0]
        note[0] = by_mark.get(mark)
        if note[0] is None:
            doc.notes.append("endnote not referenced from any paragraph")

    source = bs4.BeautifulSoup(str(body), "lxml")
    for s in source.find_all("sup"):
        s.decompose()
    toc = source.find("table")
    if toc is not None and doc.excluded and doc.excluded[0][0] == "table of contents":
        toc.decompose()
    doc.stats = {
        "source_key_chars": len(key(source.get_text(" "))),
        "captured_key_chars": len(key(" ".join(captured))),
        "units": len(doc.units),
        "from_list_position": sum(u.marker_source == "position" for u in doc.units),
        "with_tables": sum(bool(u.tables) for u in doc.units),
        "with_footnotes": sum(bool(u.footnotes) for u in doc.units),
        "endnotes": len(doc.endnotes),
    }
    return doc
