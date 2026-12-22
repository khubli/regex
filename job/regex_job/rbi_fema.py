"""Parse RBI's foreign exchange rulebooks: its FEMA Master Directions and Regulations, as web pages.

The Foreign Exchange Department's Master Directions (Liberalised Remittance Scheme, Other Remittance
Facilities, Deposits and Accounts), the Financial Markets one on Risk Management and Inter-Bank Dealings,
and the FEMA Regulations date from before RBI's 2025 layout, and number their paragraphs their own way.
rbi_html.parse hands a page here when its first lines carry a "Master Direction No." of either department
or a "Notification No. FEMA" (is_fema).

A Master Direction opens with a covering letter, a rule and an index, which are left out; a Regulation
starts straight away. Units, with the ids they get:

    PART - A,  Part I - Opening ...      part            A, I
    SECTION I                            section         A.I
    A. REPORTS TO THE RESERVE BANK       lettered part   E.A, or A where there are no parts (a heading line)
    1.  3A.                              paragraph       A.I.1, or 1 where there are no parts
    2.1  4.8.2                           sub-paragraph   A.I.2.1, I.4.8.2
    (1)  1)  (a)  a)  a.  (i)  i)  i.    items           A.I.1(i)(1), 3.1.3(ii), the bracket style dropped
    <ol><li>                             items, numbered by position from the list's type
    Annex I,  Schedule II,  APPENDIX     one unit each, everything in it kept whole: Annex-I, Schedule-II

Numbering restarts and nests freely in these pages, so a marker starts a unit only when it is the next one
expected: the next number of an open unit's own series (the innermost first), or the first of a new series
under the current unit. An inserted "(da)" follows "(d)", "3A" follows "3". A marker that fits neither is
kept as text, and noted. A paragraph and its first item on one line ("2. Definitions.- (1) In these ...",
"(vii) (a) Authorised Dealers ...") are split.

Unnumbered lines (provisos, notes, explanations) belong to the unit above them. An unnumbered heading
line goes to the paragraph it stands in, not to that paragraph's last item, as do lines after a list.

What follows the first footnote is the regulator's notes. Those that record amendments ("Inserted vide
...") are kept apart as endnotes; the rest are its text and go with the unit that carries their marker, as
does the note of a paragraph RBI has emptied ("7.3" with a marker and nothing else), which says what
became of it.
"""
import re

import bs4

from .checks import ROMAN
from .model import Footnote, ParsedDocument, Unit
from .normalise import key, squash

RE_MASTER = re.compile(r"\b(?:FED|FMRD)\s+Master Direction No", re.I)
RE_REGULATION = re.compile(r"\bNotification No\.?\s*(FEMA\s?[\w().]*/\s?\d{4}-[A-Z]{2})")
RE_NUMBER = re.compile(r"\b[A-Z]{2,5}/(?:FED|FMRD)/\d{4}-\d{2}/\d+")
RE_UPDATED = re.compile(r"\(\s*(?:Updated as on|Amended up to)\s+([A-Z][a-z]+ \d{1,2}, ?\d{4})\s*\)", re.I)
RE_LONG_DATE = re.compile(r"^\W*([A-Z][a-z]+ \d{1,2}, \d{4})")

RE_PART = re.compile(r"^(PART|SECTION)\s*[-\u2013\u2014]?\s*([A-Z]|[IVX]+)\b\s*[-\u2013\u2014:]?\s*", re.I)
RE_ANNEX = re.compile(r"^(Annex(?:ure)?|Schedule|Appendix)\b\s*[-\u2013\u2014]?\s*(\d{1,2}|[IVX]+)?\b", re.I)
RE_DOTTED = re.compile(r"^(\d{1,2}(?:\.\d{1,2})+)\.?(?:\s+|$)")
RE_PARA = re.compile(r"^(\d{1,3}[A-Z]?)\.(?:\s+|$)")
RE_LETTERED = re.compile(r"^([A-Z])\.\s+")
RE_ITEM = re.compile(r"^(?:\((\d{1,2}|[a-z]{1,5})\)|(\d{1,2}|[a-z]{1,5})\)|([a-z]|[ivx]{2,5})\.)(?:\s+|$)")
RE_OPEN = re.compile(r"^\[\s*(?=[\d(a-z])")
# "1. Short title and commencement.- (1) These ...": a title, then its first item on the same line
RE_TITLE_ITEM = re.compile(r"^(.{3,120}?\.\s?[-\u2013\u2014]+)\s*(?=\((?:1|a|i)\)\s)")
RE_FIRST_ITEM = re.compile(r"^\((?:1|a|i)\)\s")
RE_SIGNATURE = re.compile(r"^\(\s*[A-Z][^()\d]{3,}\)\s*[A-Z]")
# a note that records an amendment, not one that explains the text
RE_HISTORY = re.compile(r"\b(inserted|substituted|modified|deleted|omitted|replaced|renumbered|superseded|repealed|removed|"
                        r"shifted|updated up to|consolidated|issued in (?:the )?gazette)\b|^\W*(?:RBI/\S+\s+)?A\.? ?P\.? ?\(DIR", re.I)
BLOCKS = ["p", "ol", "ul", "table", "blockquote", "div", "hr"]


def is_fema(body) -> bool:
    """Whether the page's first few lines are those of a FEMA Master Direction or Regulation."""
    lines = [squash(p.get_text(" ")) for p in body.find_all("p", limit=4)]
    return any(RE_MASTER.search(t) or RE_REGULATION.search(t) for t in lines)


def _blocks(el):
    """The page as a flat run of paragraphs, lists, tables and rules: coloured <span>s and <blockquote>s wrap several."""
    for c in el.children:
        name = getattr(c, "name", None)
        if name is None:
            if not isinstance(c, bs4.element.PreformattedString) and squash(str(c)):
                yield "text", c
        elif name in ("p", "ol", "ul", "table", "hr"):
            yield name, c
        elif c.find(BLOCKS):
            yield from _blocks(c)
        elif squash(c.get_text(" ")):
            yield "text", c


def _ordinals(label):
    """What a marker can be: [(kind, base ordinal, inserted suffix)], "i" being a roman one or the ninth letter."""
    if label[0].isdigit():
        n = re.match(r"\d+", label).group(0)
        return [("digit", int(n), label[len(n):])]
    out = []
    for text, suffix in ((label, ""), (label[:-1], label[-1])):        # "iva" is "iv" with an inserted "a"
        if text in ROMAN:
            out.append(("roman", ROMAN.index(text) + 1, suffix))
        if len(text) == 1:
            out.append(("letter", ord(text) - 96, suffix))
    return out


def _follows(last, new):
    """Whether a marker comes next after another of the same series: (iv) (v), (iv) (iva), (iva) (ivb), (iva) (v)."""
    if last[0] != new[0]:
        return False
    if new[2]:
        want = "" if new[2].lower() == "a" else chr(ord(new[2]) - 1)
        return new[1] == last[1] and last[2] == want
    return new[1] == last[1] + 1


class _Builder:
    def __init__(self, doc):
        self.doc = doc
        self.stack = []             # open units, outermost first: [unit, series, ordinal]
        self.cur = None             # the unit an unnumbered line goes to
        self.annex = None
        self.captured = []
        self.marks = []             # (footnote mark, unit)
        self.ids = set()

    def add(self, uid, parent, text, marker, series, ordinal, source="printed"):
        while self.stack and self.stack[-1][0] is not parent:
            self.stack.pop()
        parts = [" ".join((s[0].marker + " " + s[0].text.split("\n")[0]).split()) for s in self.stack if s[1] == "part"]
        u = Unit(id=uid, parent=parent.id if parent else None, level=parent.level + 1 if parent else 1, text=text,
                 heading=" / ".join(parts) or None, marker=marker, marker_source=source)
        self.doc.units.append(u)
        self.ids.add(uid)
        self.stack.append([u, series, ordinal])
        self.cur = u
        self.captured += [marker, text]
        return u

    def line(self, text, capture=True):
        if self.cur is None:
            self.doc.preamble.append(text)
        else:
            self.cur.add_line(text)
        if capture:
            self.captured.append(text)

    def under(self, series):
        """(parent, last ordinal) for the innermost open series of that kind, or None."""
        for n in range(len(self.stack) - 1, -1, -1):
            if self.stack[n][1] == series:
                return (self.stack[n - 1][0] if n else None), self.stack[n][2]
        return None

    def part_above(self):
        """The innermost open part or section, which paragraph numbers count under."""
        for u, series, _ in reversed(self.stack):
            if series == "part":
                return u
        return None

    def paragraph_above(self):
        for u, series, _ in reversed(self.stack):
            if series in ("part", "para", "dotted"):
                return u
        return None

    def part(self, text):
        """A "PART - A", "SECTION I" or "A. Title" line, when it is the next one expected."""
        m = RE_PART.match(text) or RE_LETTERED.match(text)
        if not m:
            return False
        word = m.group(1).upper() if m.re is RE_PART else "LETTER"
        label = (m.group(2) if m.re is RE_PART else m.group(1)).upper()
        opts = [("letter", ord(label) - 64, "")] if len(label) == 1 else []
        if label.lower() in ROMAN:
            opts.append(("roman", ROMAN.index(label.lower()) + 1, ""))
        parent, last = None, None
        for n, (u, series, ordinal) in enumerate(self.stack):
            if series != "part":
                break
            if ordinal[0] == word:
                last = ordinal[1]
                break
            parent = u
        fits = [o for o in opts if (o[1] == 1 if last is None else _follows(last, o))]
        if not fits:
            return False
        # "I" on its own opens a roman series, "A" a letter one
        self.add("%s.%s" % (parent.id, label) if parent else label, parent, text[m.end():], text[:m.end()], "part", (word, fits[-1]))
        return True

    def paragraph(self, text, off):
        """A "3." or "3.1.2" line, when it is the next one expected under the open part."""
        t = text[off:]
        m = RE_DOTTED.match(t)
        base = self.part_above()
        prefix = base.id + "." if base else ""
        if m:
            above, _, n = m.group(1).rpartition(".")
            parent = next((s[0] for s in self.stack if s[0].id == prefix + above), None)
            uid = prefix + m.group(1)
            if parent is None:
                return False
            if uid in self.ids:             # "2.3 (a)" after "2.3": the item belongs to the paragraph already open
                open_ = next((s[0] for s in self.stack if s[0].id == uid), None)
                if open_ is None or not RE_FIRST_ITEM.match(t[m.end():]):
                    return False
                self.captured.append(text[:off + m.end()])
                self.cur = open_
                return self.item(t[m.end():], 0)
            before = sum(u.parent == parent.id and u.marker_source == "printed" and u.id.startswith(prefix + above + ".")
                         for u in self.doc.units)
            if int(n) != before + 1:
                return False
            series, ordinal = "dotted", ("digit", int(n), "")
        else:
            m = RE_PARA.match(t)
            if not m:
                return False
            found = self.under("para")
            ordinal = _ordinals(m.group(1))[0]
            if found and found[0] is base:
                if not _follows(found[1], ordinal):
                    return False
            elif ordinal[1:] != (1, ""):
                return False
            uid, parent, series = prefix + m.group(1), base, "para"
        self.split(uid, parent, t[m.end():], text[:off + m.end()], series, ordinal)
        return True

    def split(self, uid, parent, rest, marker, series, ordinal):
        """Add a unit, and the first item its line goes on with, if it does."""
        title = RE_TITLE_ITEM.match(rest)
        if title or RE_FIRST_ITEM.match(rest):
            lead = title.group(1) if title else ""
            self.add(uid, parent, lead, marker, series, ordinal)
            tail = rest[len(lead):].lstrip()
            if not self.item(tail, 0):
                self.line(tail)
        else:
            self.add(uid, parent, rest, marker, series, ordinal)

    def item(self, text, off):
        t = text[off:]
        m = RE_ITEM.match(t)
        if not m or self.cur is None:
            return False
        label = next(g for g in m.groups() if g)
        style = "(%)" if m.group(1) else "%)" if m.group(2) else "%."
        options = _ordinals(label)
        rest, marker = t[m.end():], text[:off + m.end()]
        # the next of an open series, the innermost first; its own bracket style before any other
        for same in (True, False):
            for n in range(len(self.stack) - 1, -1, -1):
                u, series, last = self.stack[n]
                if not series.startswith("item"):
                    if series in ("para", "dotted", "part"):
                        break               # items never continue a series across a paragraph
                    continue
                if same and series != "item" + style:
                    continue
                fit = next((o for o in options if _follows(last, o)), None)
                if fit:
                    parent = self.stack[n - 1][0] if n else None
                    self.split("%s(%s)" % (parent.id, label), parent, rest, marker, "item" + style, fit)
                    return True
        # "(vii) (a) ..." printed again after "(vii)": the item goes under the one already open
        for u, series, _ in reversed(self.stack):
            if series.startswith("item") and u.id.endswith("(%s)" % label) and RE_FIRST_ITEM.match(rest):
                self.captured.append(marker)
                self.cur = u
                return self.item(rest, 0)
        first = next((o for o in options if o[1:] == (1, "")), None)
        uid = "%s(%s)" % (self.cur.id, label)
        if first and uid not in self.ids:
            own = next(s for s in self.stack if s[0] is self.cur)
            if own[1] == "item" + style and own[2][0] == first[0]:
                self.doc.notes.append("series restarted under %s" % self.cur.id)
            self.split(uid, self.cur, rest, marker, "item" + style, first)
            return True
        self.doc.notes.append("marker %s after %s kept as text" % (label, self.cur.id))
        return False

    def items(self, el, texts):
        """A list, numbered by position; kept as lines when its numbers are taken or it sits in an annexure."""
        kind = el.get("type", "1") if el.name == "ol" else None
        start = int(el.get("start") or 1)
        labels = [None if kind is None else ROMAN[n] if kind in "iI" else chr(97 + n) if kind in "aA" and n < 26 else str(n + 1)
                  for n in range(start - 1, start - 1 + len(texts))]
        parent = self.cur
        as_lines = (kind is None or parent is None or self.annex is not None
                    or any("%s(%s)" % (parent.id, x) in self.ids for x in labels))
        for label, (text, marks) in zip(labels, texts):
            if as_lines:
                self.line("(%s) %s" % (label, text) if label else text, capture=False)
                self.captured.append(text)
                u = self.cur
            else:
                u = self.add("%s(%s)" % (parent.id, label), parent, text, "", "list", None, "position")
            self.marks += [(m, u) for m in marks]
        if not as_lines:
            while self.stack[-1][0] is not parent:
                self.stack.pop()
            self.cur = parent


def parse(body) -> ParsedDocument:
    from .rbi_html import _date, _is_head, _plain_text, _text_and_marks
    doc = ParsedDocument(source="rbi")
    b = _Builder(doc)
    blocks = list(_blocks(body))
    source_chars = len(key(_plain_text(body)))
    regulation = not any(RE_MASTER.search(squash(el.get_text(" "))) for name, el in blocks[:4] if name == "p")

    # the opening: number, date, version and title; then, in a Master Direction, the letter's text and the index
    at = 0
    left_out = 0
    for n, (name, el) in enumerate(blocks):
        text = squash(_plain_text(el)) if getattr(el, "name", None) else squash(str(el))
        if not regulation and name == "hr":
            at = n + 1
            break
        if regulation and doc.title:
            at = n
            break
        for pattern in (RE_NUMBER, RE_REGULATION):
            if doc.number is None and pattern.search(text):
                m = pattern.search(text)
                doc.number = squash(m.group(m.lastindex or 0))
        if doc.issued is None and RE_LONG_DATE.match(text):
            doc.issued = _date(RE_LONG_DATE.match(text).group(1))
            m = RE_UPDATED.search(text)
            doc.version_label = squash(m.group(1)) if m else "as issued"
        elif doc.issued and doc.title is None and name == "p" and _is_head(el) and len(text) > 15:
            doc.title = text
        left_out += len(key(text))
    else:
        raise ValueError("no rule after the covering letter, or no title: not a layout this parser reads")
    if not doc.title:
        raise ValueError("no title found before the body")
    if not regulation:
        doc.excluded.append(["covering letter", "%d blocks" % (at - 1)])
        index = next((n for n in range(at, min(at + 4, len(blocks))) if blocks[n][0] == "table"), None)
        if index is not None:
            for name, el in blocks[at:index + 1]:
                left_out += len(key(_plain_text(el)))
            doc.excluded.append(["table of contents", "%d rows" % len(blocks[index][1].find_all("tr"))])
            at = index + 1

    notes = None                    # the footnotes at the foot, once they begin: [mark, text]
    for n in range(at, len(blocks)):
        name, el = blocks[n]
        if name == "hr":
            continue
        if name == "table" and notes is None:
            clean = bs4.BeautifulSoup(str(el), "lxml")
            marks = [squash(s.extract().get_text()) for s in clean.find_all("sup")]
            clean.smooth()
            rows = [[squash(c.get_text(" ")) for c in tr.find_all(["td", "th"])] for tr in clean.find_all("tr")]
            b.captured += [c for r in rows for c in r]
            if b.cur is None:
                raise ValueError("a table before the first paragraph")
            b.cur.tables.append(rows)
            b.marks += [(m, b.cur) for m in marks]
            continue
        if name in ("ol", "ul") and notes is None:
            texts = [_text_and_marks(li) for li in el.find_all("li", recursive=False)]
            b.items(el, texts)
            continue
        text, marks = _text_and_marks(el) if getattr(el, "name", None) else (squash(str(el)), [])
        if not text and not (marks and notes is None):
            continue

        first_sup = el.find("sup") if getattr(el, "name", None) else None
        if "footnote" in (el.get("class") or [] if getattr(el, "name", None) else []) or text == "Footnote:":
            notes = notes if notes is not None else []
        if notes is not None:
            b.captured.append(text)
            if marks and first_sup is not None and squash(el.get_text(" ")).startswith(marks[0]):
                notes.append([marks[0], text])
            elif notes:
                notes[-1][1] += "\n" + text
            else:
                doc.endnotes.append([None, text])
            continue

        after = next((x for x in blocks[n + 1:] if x[0] != "text"), None)
        if (RE_SIGNATURE.match(text) and regulation
                and (after is None or after[0] == "hr" or squash(after[1].get_text(" ")) == "Footnote:")):
            doc.excluded.append(["signature", text])
            b.captured.append(text)
            continue
        head = name == "p" and _is_head(el)
        if head and key(text).endswith(key(doc.title)) or not b.stack and key(text) in key(doc.title):
            doc.headings.append(text)           # the title again, over the body
            b.captured.append(text)
            continue
        m = RE_ANNEX.match(text) if head and b.stack else None
        if m:
            uid = m.group(1).capitalize() + ("-" + m.group(2).upper() if m.group(2) else "")
            if uid in b.ids:
                raise ValueError("%s is printed twice" % uid)
            b.stack = []
            b.annex = b.add(uid, None, text[m.end():].strip(), text[:m.end()], "annex", None)
            if not b.annex.text:
                b.annex.text = ""
        elif b.annex is not None:
            b.line(text)
        else:
            lead = RE_OPEN.match(text)
            off = lead.end() if lead else 0
            if (head or RE_PART.match(text)) and b.part(text):
                pass
            elif b.paragraph(text, off) or b.item(text, off):
                pass
            else:
                stray = RE_DOTTED.match(text[off:]) or RE_PARA.match(text[off:])
                if stray and b.cur is not None:
                    doc.notes.append("number %s after %s kept as text" % (stray.group(1), b.cur.id))
                if head and b.paragraph_above() is not None:
                    b.cur = b.paragraph_above()
                b.line(text)
        b.marks += [(mk, b.cur) for mk in marks]

    by_mark = {}
    for mark, unit in b.marks:
        by_mark.setdefault(mark, unit)
    for mark, text in notes or []:
        unit = by_mark.get(mark)
        if unit is not None and (not RE_HISTORY.search(text) or not (unit.text.strip(" .") or unit.tables)):
            unit.footnotes.append(Footnote(mark=mark, text=text))
        else:
            doc.endnotes.append([unit.id if unit else None, text])
    doc.stats = {
        "source_key_chars": source_chars - left_out,
        "captured_key_chars": len(key(" ".join(b.captured))),
        "units": len(doc.units),
        "from_list_position": sum(u.marker_source == "position" for u in doc.units),
        "with_tables": sum(bool(u.tables) for u in doc.units),
        "with_footnotes": sum(bool(u.footnotes) for u in doc.units),
        "endnotes": len(doc.endnotes),
    }
    return doc
