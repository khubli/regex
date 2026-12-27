"""Parse RBI's consolidated payments Directions (November and December 2026), as web pages.

RBI's payments department brought its old circulars together in Directions that number their paragraphs in
ways its other Directions do not. rbi_html.parse hands a page here when is_payments says so. Two layouts:

    decimal     5. Framework for ...      section, a heading line     5
                5.8. Outsourcing ...      paragraph ("5.8" too)       5.8
                a)                        lettered item               5.8(a), or 5(a) with no 5.8 above it
                (i)   i.                  roman item                  5.8(a)(i)
                A.                        upper letter under a roman  8.1(a)(i)(A)

    lettered    F. Relaxation in ...      section, a heading line     F
                (a)                       lettered item               F(a)
                i.                        roman item                  F(d)(i)

"(i)" is a roman numeral in the first layout and the letter after (h) in the second, so each layout reads
its own bracket styles only. A covering letter and the table of contents are left out. A marker that is out
of turn still makes a unit, so that a gap fails the checks rather than passing unseen.

Unnumbered lines and tables belong to the unit above them, except a table with a caption row ("Table 1:
..."), which belongs to the whole section: its first paragraph is the one that refers to it.
"""
import re

import bs4

from .model import Footnote, ParsedDocument, Unit
from .normalise import key, squash

RE_SECTION = {"decimal": re.compile(r"^(\d{1,3}[A-Z]{0,2})\.(?:\s+|$)"), "lettered": re.compile(r"^([A-Z])\.\s+")}
RE_DOTTED = re.compile(r"^(\d{1,3}[A-Z]{0,2})\.(\d{1,2}[A-Z]{0,2})\.?\s+")
RE_LETTER = {"decimal": re.compile(r"^([a-z]{1,2})\)\s*"), "lettered": re.compile(r"^\(([a-z]{1,2})\)\s*")}
RE_ROMAN = {"decimal": re.compile(r"^(?:\(([ivx]+[a-z]?)\)\s*|([ivx]+)\.\s+)"), "lettered": re.compile(r"^(?:()([ivx]+)\.\s+)")}
RE_UPPER = re.compile(r"^([A-Z])\.\s+")
RE_SUB = re.compile(r"^\(\d{1,2}\)\s")
RE_CAPTION = re.compile(r"^Table\s+\d+\s*[:.\u2013\u2014-]", re.I)
RE_OPEN = re.compile(r"^\[\s*")


def _layout(paras):
    """"decimal", "lettered" or None, from [(text, whether a heading line)] after any covering letter."""
    if any(RE_SUB.match(t) for t, _ in paras):
        return None                     # "(1)" sub-paragraphs: the layout of RBI's other Directions
    section, dotted, items = None, set(), 0
    for t, _ in paras:
        m = RE_SECTION["decimal"].match(t)
        if m:
            section = m.group(1)
            continue
        m = RE_DOTTED.match(t)
        if m and m.group(1) == section:
            dotted.add((section, m.group(2)))
        items += bool(RE_LETTER["decimal"].match(t))
    if items and any((s, "1") in dotted and (s, "2") in dotted for s, _ in dotted):
        return "decimal"
    if section is None:
        heads = [m.group(1) for t, head in paras if head for m in [RE_SECTION["lettered"].match(t)] if m]
        if len(heads) >= 3 and heads == [chr(65 + i) for i in range(len(heads))]:
            return "lettered"
    return None


def layout(children, is_head, plain):
    """The payments layout of a page's body elements, or None when it is not one of these Directions."""
    return _layout([(squash(plain(el)), is_head(el)) for el in children if getattr(el, "name", None) == "p"])


def parse(children, kind, cover, h) -> ParsedDocument:
    """children: the body's elements; kind: from layout(); cover: where the covering letter ends; h: rbi_html,
    whose reading of dates, numbers, headings and superscripts is the same here."""
    doc = ParsedDocument(source="rbi")
    captured, source = [], []           # every piece of text accounted for, and of text the page has
    chapter = part = None
    section = dotted = letter = roman = cur = None
    pending, last_plain, seen_title = [], None, False

    def metadata(text):
        if doc.number is None and h.RE_NUMBER.search(text):
            doc.number = h.RE_NUMBER.search(text).group(0)
        elif doc.issued is None and h._date(text):
            doc.issued = h._date(text)

    def add(uid, parent, text, marker, marks):
        nonlocal cur, pending, last_plain
        cur = Unit(id=uid, parent=parent.id if parent else None, level=parent.level + 1 if parent else 1, text=text,
                   heading=" / ".join(x for x in (chapter, part) if x) or None, marker=marker)
        cur._marks, pending = pending + marks, []
        doc.units.append(cur)
        captured.extend([marker, text])
        last_plain = None
        return cur

    if cover:
        lines = 0
        for el in children[:cover]:
            if getattr(el, "name", None) == "p" and squash(h._plain_text(el)):
                lines += 1
                metadata(squash(h._plain_text(el)))
        doc.excluded.append(["covering letter", "%d paragraphs" % lines])

    for el in children[cover:]:
        name = getattr(el, "name", None)
        if name == "hr" or isinstance(el, bs4.element.PreformattedString):
            continue
        if name is None:
            text = squash(str(el))
            if text:
                doc.notes.append("stray text outside any paragraph")
                source.append(text)
                captured.append(text)
            continue
        whole = squash(h._plain_text(el))

        if name == "table":
            if cur is None:
                doc.excluded.append(["table of contents", "%d rows" % len(el.find_all("tr"))])
                continue
            source.append(whole)
            marks = [squash(s.get_text()) for s in el.find_all("sup")]
            clean = bs4.BeautifulSoup(str(el), "lxml")
            for s in clean.find_all("sup"):
                s.decompose()
            clean.smooth()
            rows = [[squash(c.get_text(" ")) for c in tr.find_all(["td", "th"])] for tr in clean.find_all("tr")]
            owner = section if rows and RE_CAPTION.match(" ".join(rows[0]).strip()) else cur
            owner.tables.append(rows)
            owner._marks += marks
            captured.extend(c for r in rows for c in r)
            last_plain = None
            continue

        text, marks = h._text_and_marks(el)
        if not text:
            pending += marks
            continue
        source.append(whole)
        if name != "p":
            doc.notes.append("unexpected <%s> kept as text" % name)
            captured.append(text)
            cur.add_line(text) if cur is not None else doc.preamble.append(text)
            continue
        if "footnote" in (el.get("class") or []):
            doc.endnotes.append([marks[0] if marks else None, text])
            captured.append(text)
            continue

        head = h._is_head(el)
        if head and not seen_title and len(text) > 20:
            seen_title = True
            m = h.RE_UPDATED.search(text)
            doc.title = squash(h.RE_UPDATED.sub("", text))
            doc.version_label = squash(m.group(1)) if m else "as issued"
            doc.headings.append(text)
            captured.append(text)
            pending += marks
            continue
        if not seen_title:
            metadata(text)
            doc.preamble.append(text)
            captured.append(text)
            continue

        lead = RE_OPEN.match(text)      # an amendment's "[" before the marker is kept in the marker
        off = lead.end() if lead else 0
        t = text[off:]
        m = RE_SECTION[kind].match(t)
        if m and (kind == "decimal" or ("head" in (el.get("class") or []))):
            section = add(m.group(1), None, t[m.end():], text[:off + m.end()], marks)
            dotted = letter = roman = None
            continue
        if section is not None:
            m = RE_DOTTED.match(t) if kind == "decimal" else None
            if m and m.group(1) == section.id:
                dotted = add("%s.%s" % m.groups(), section, t[m.end():], text[:off + m.end()], marks)
                letter = roman = None
                continue
            m = RE_LETTER[kind].match(t)
            if m:
                parent = dotted or section
                letter = add("%s(%s)" % (parent.id, m.group(1)), parent, t[m.end():], text[:off + m.end()], marks)
                roman = None
                continue
            m = RE_ROMAN[kind].match(t)
            if m:
                parent = letter or dotted or section
                roman = add("%s(%s)" % (parent.id, m.group(1) or m.group(2)), parent, t[m.end():], text[:off + m.end()], marks)
                continue
            m = RE_UPPER.match(t) if roman is not None and not head else None
            if m:
                add("%s(%s)" % (roman.id, m.group(1)), roman, t[m.end():], text[:off + m.end()], marks)
                continue
        captured.append(text)
        if head and (section is None or "head" in (el.get("class") or [])):
            doc.headings.append(text)
            pending += marks
            last_plain = None
            if text.lower().startswith("chapter"):
                chapter, part = text, None
            else:
                part = text
            continue
        if cur is None:
            doc.preamble.append(text)
            continue
        cur.add_line(text)
        cur._marks += marks
        last_plain = (cur, text)

    if last_plain and h.RE_SIGNATURE.match(last_plain[1]) and last_plain[0].text.split("\n")[-1] == last_plain[1]:
        unit, line = last_plain
        unit.text = "\n".join(unit.text.split("\n")[:-1])
        doc.excluded.append(["signature", line])

    by_mark = {}
    for u in doc.units:
        for mark in u._marks:
            by_mark.setdefault(mark, u.id)
        del u._marks
    kept = []
    for mark, text in doc.endnotes:
        uid = by_mark.get(mark)
        if uid is None:
            doc.notes.append("endnote not referenced from any paragraph")
        elif doc.version_label == "as issued":      # no amendments to record yet: the regulator's own text
            doc.unit(uid).footnotes.append(Footnote(mark=mark, text=text))
            continue
        kept.append([uid, text])
    doc.endnotes = kept

    doc.stats = {"source_key_chars": len(key(" ".join(source))), "captured_key_chars": len(key(" ".join(captured))),
                 "units": len(doc.units), "from_list_position": 0,
                 "with_tables": sum(bool(u.tables) for u in doc.units),
                 "with_footnotes": sum(bool(u.footnotes) for u in doc.units), "endnotes": len(doc.endnotes)}
    return doc
