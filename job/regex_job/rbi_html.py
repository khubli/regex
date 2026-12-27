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

Some Directions (the payments ones) number their sections in heading lines instead:

    <p class=head>4. Definitions      section            id 4
    a.  or  (a)                       lettered item      id 4(a)   (a p or a p.head)
    i.  or  (i)                       roman item         id 7(i), or 6(a)(i) under a lettered item
    I.                                upper roman item   id 5(I)
    <p class=head>Annexure-1          annexure           id A1, its lines and tables kept whole

In such a document "i." is a letter when it follows "h.", and a roman numeral otherwise. A page
that opens with a covering letter, a rule and the Directions' own title again keeps only the
Directions: the letter's number and date are read, and its numbered paragraphs are left out.
An "I." paragraph straight under a chapter heading (a repeal printed that way) is a paragraph
of its own, id I.

An updated version prints its amendments in place, and the parser reads them:

    5A.  219ZA.                       inserted paragraph   id 5A (a number alone, "4.", is a paragraph too)
    (iva)  (ib)]                      inserted or renumbered item, id 4(1)(iva)
    <sup>7</sup> [(xiva) ...]         the amendment's numbered marker, then "[" ... "]" round the new text;
                                      the "[" is kept in the marker, and a line of only "[" or "]" is dropped,
                                      its marker going to the next unit

A paragraph's first sub-paragraph may share the number's line ("45. (1) In a group ..."), and a
sub-paragraph may open with a short lead-in and its first item ("(1) Example - 1: (i) Some ...");
both are split, the paragraph left empty and the lead-in kept as the sub-paragraph's text.

In such a version a numbered heading line ("10. Loan disbursal") is a paragraph, a "(1)" heading line
is a sub-paragraph unless numbered paragraphs follow it (then it is a section heading), a heading run
into the paragraph under it with a line break is split from it, numbered lines under an "Explanation"
line of their own stay its text where their id is already taken, and bare romans under lettered "(a)"
lines stay text, as does "(i)" straight after "(h)". A title may be a <span class=head> filling its line.

Two kinds of footnote: numbered ones are the regulator's text, printed directly
under their paragraph (or, in a headed document, at the foot), and are kept with it.
Roman endnotes after the rule at the foot record amendment history (numbered ones too, where the
amendments are numbered); they are kept apart and their numbers are never used as ids, because they
are renumbered in every version.

RBI's guidance papers (its Model Risk Management and Responsible Adoption of AI guidance, December 2026)
are laid out like an as-issued Direction, with a few more shapes:

    <p class=head>Glossary ...        before paragraph 1: unit Glossary, its "(1)" terms Glossary(1)
    <p class=head>Guidance II – ...   a "Guidance" heading over its summary box (a table): unit Guidance II
    <p class=head>Part B: ...         a part heading starts a chapter, as a "Chapter" heading does
    ( 1)                              a space inside the brackets
    50. (i)  /  (1) (i)               a first item on the number's own line: the number is left empty
    Name (Designation)                a signature printed that way round
    <hr> <p class=head>Annex ...      an annex after the body is a unit, A1, its lines kept whole
    DoR.ORG.REC.271/26-01-001/2026-27 a department reference is the number when there is no RBI/ one

RBI's consolidated payments Directions (November and December 2026) number their paragraphs "5.8.", "a)" and
"(i)", or "F.", "(a)" and "i.": they are handed to rbi_payments.

Footnotes at the foot of an as-issued paper ("<p class=footnote><sup>4</sup> ...") are the regulator's
text, as in a headed document, and go with the unit that carries their marker.
"""
import datetime
import re
import sys

import bs4

from . import rbi_fema, rbi_payments
from .checks import ROMAN
from .model import Footnote, ParsedDocument, Unit
from .normalise import key, squash

# "5A." and "219ZA." are paragraphs inserted by amendment; "4." may stand alone on its line
RE_PARA = re.compile(r"^(\d{1,3}(?:[A-Z]{1,2})?)\.(?:\s+|$)")
RE_PARA_TIGHT = re.compile(r"^(\d{1,3})\.(?=[A-Z])")    # "13.The bank shall": no space after the number
RE_SUB = re.compile(r"^\(\s?(\d{1,2})\)\]?\s*")      # "( 1)" in one paper
RE_ITEM = re.compile(r"^\(([ivx]+[a-z]?)\)\]?\s*")      # "(iva)" is an item inserted after (iv)
RE_BARE_ITEM = re.compile(r"^([ivx]+)\.\s+")
RE_UPPER_ITEM = re.compile(r"^([IVX]+)\.\s+")
RE_LETTER = re.compile(r"^(?:\(([a-z])\)\s*|([a-z])\.\s+)")
RE_FOOTNOTE = re.compile(r"^(\d{1,2})\s+")
# "[" opens the text an amendment inserted or substituted, after the amendment's numbered marker; "]" closes it
RE_OPEN = re.compile(r"^\[\s*")
RE_BRACKETS = re.compile(r"^[\[\]\s]+$")
# a line that is only "Explanation" (or "Explanation:"): the numbered lines under it explain the unit above
RE_EXPLAIN_ALONE = re.compile(r"^Explanations?\s*[:.\-\u2013\u2014]?$")
RE_LETTER_LINE = re.compile(r"^\([a-z]\)\s")
# "Explanation: (i) ..." with its first item on the explanation's own line. The items of such an
# explanation are kept as lines of the paragraph it explains, not as sub-paragraphs: RBI cites them as
# the explanation to that paragraph, and taking (ii) as an item with no (i) before it would leave a gap.
RE_EXPLAIN_INLINE = re.compile(r"^Explanations?\s*[:.\-\u2013\u2014]?\s*\(i\)\s")
# "(1) Example - 1: (i) Some ...": a sub-paragraph's short lead-in, then its first item on the same line
RE_LEAD_ITEM = re.compile(r"^([^()\n]{1,40}?:)\s*\((i)\)\s+")
RE_SIGNATURE = re.compile(r"^\([^()\d]{3,}\)\s*\S|^[A-Z][A-Za-z.]*(?: [A-Z][A-Za-z.]*){1,4} \([A-Z][^()\d]{2,}\)$")
RE_NUMBER = re.compile(r"\b[A-Z]{2,5}/[A-Za-z()./-]*\d{4}-\d{2}/\d+")
# a department reference, the number of a paper that has no RBI/ one: "DoR.ORG.REC.271/26-01-001/2026-27"
RE_REFERENCE = re.compile(r"\b[A-Z][A-Za-z]{1,4}(?:\.[A-Za-z]+)+\.(?:No\.\s?)?[A-Z]?\d+/[\d.-]+/\d{4}-\d{2,4}\b")
RE_GUIDANCE = re.compile(r"^Guidance ([IVX]+)\s*[\u2013\u2014-]")
RE_PART = re.compile(r"^Part [A-Z]\b", re.I)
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


def _is_head(el):
    """A heading line: <p class=head>, or a <p> all of whose text is in <span class=head> (one Direction's title)."""
    if getattr(el, "name", None) != "p":
        return False
    if "head" in (el.get("class") or []):
        return True
    spans = el.find_all("span", class_="head")
    return bool(spans) and not el.get("class") and key(el.get_text(" ")) == key(" ".join(x.get_text(" ") for x in spans))


def _starts_with_sup(el):
    """Whether the first text of el is inside a superscript ("<sup>6</sup> text", not "68. <sup>6</sup>")."""
    for node in el.descendants:
        if getattr(node, "name", None) == "sup":
            return True
        if isinstance(node, bs4.element.NavigableString) and node.strip() and node.find_parent("sup") is None:
            return False
    return False


def _cover_end(children):
    """Where the Directions start on a page that opens with a covering letter, else 0.

    The letter carries the Directions' title, then a rule, then the title again over the
    Directions themselves (with an "Annex" line or a reference between them on some pages).
    """
    heads = [(i, key(RE_UPDATED.sub("", el.get_text(" ")))) for i, el in enumerate(children) if _is_head(el)]
    heads = [(i, k) for i, k in heads if k]
    if not heads or len(heads[0][1]) < 20:
        return 0
    first_at, first = heads[0]
    for i, k in heads[1:]:
        ruled = any(getattr(el, "name", None) == "hr" for el in children[first_at + 1:i])
        if ruled and len(k) >= 20 and (k == first or k in first or first in k):
            return i
    return 0


def _plain_text(el):
    copy = bs4.BeautifulSoup(str(el), "lxml")
    for s in copy.find_all("sup"):
        s.decompose()
    return copy.get_text(" ")


def _split_heading(el):
    """A section heading run into the paragraph under it, "F.3 Title<br/>303. Text", as two lines."""
    if getattr(el, "name", None) != "p" or el.get("class"):
        return [el]
    br = el.find("br", recursive=False)
    if br is None:
        return [el]
    at = el.contents.index(br)
    head = squash(" ".join(_plain_text(c) if getattr(c, "name", None) else str(c) for c in el.contents[:at]))
    rest = squash(" ".join(_plain_text(c) if getattr(c, "name", None) else str(c) for c in el.contents[at + 1:]))
    if not head or len(head) > 150 or RE_PARA.match(head) or head.startswith("(") or not RE_PARA.match(rest):
        return [el]
    soup = bs4.BeautifulSoup("", "lxml")
    first, second = soup.new_tag("p", attrs={"class": "head"}), soup.new_tag("p")
    for c in list(el.contents[:at]):
        first.append(c.extract())
    br.extract()
    for c in list(el.contents):
        second.append(c.extract())
    return [first, second]


def _date(s):
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y"):
        try:
            return datetime.datetime.strptime(squash(s), fmt).date().isoformat()
        except ValueError:
            pass
    return None



def _tight(t, para):
    """A paragraph number run into its text ("13.The bank"), taken only when it is the next one after the
    current paragraph, so a decimal or a cross-reference at the start of a line is never read as one."""
    m = RE_PARA_TIGHT.match(t)
    if not m or para is None:
        return None
    last = re.match(r"\d+", para.id)
    return m if last and int(m.group(1)) == int(last.group(0)) + 1 else None

def parse(html: bytes | str) -> ParsedDocument:
    soup = bs4.BeautifulSoup(html, "lxml")
    body = _body(soup)
    if rbi_fema.is_fema(body):              # a foreign exchange rulebook, numbered its own way
        return rbi_fema.parse(body)
    children = list(body.children)
    cover = _cover_end(children)
    payments = rbi_payments.layout(children[cover:], _is_head, _plain_text)
    if payments:                            # a consolidated payments Direction, numbered 5.8 a) (i) or F (a) i.
        return rbi_payments.parse(children, payments, cover, sys.modules[__name__])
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
    left_out = 0                  # letters and digits of the source left out by rule (contents, covering letter)
    source_chars = len(key(_plain_text(body)))
    annex = None                  # the annexure unit whose lines are running
    annexes = 0
    after_chapter = False         # a chapter heading, and no unit since
    letters = {}                  # unit id -> its last lettered child's letter (headed documents)
    pending = []                  # markers on a line of only brackets or on a heading, for the next unit
    lettered = None               # the unit whose last lines are lettered "(a)" lines: a bare "i." under them is text
    last_letter = None            # and the letter of the last of those lines: "(i)" after "(h)" is a letter too
    explain_alone = None          # the unit under an "Explanation" line of its own
    ruled = False                 # a rule after the body began: an "Annex" heading below it is an annex
    reference = None              # a department reference, the number when there is no RBI/ one
    ids = set()

    if cover:
        lines = 0
        for el in children[:cover]:
            if isinstance(el, bs4.element.Comment):
                continue
            text = squash(str(el) if getattr(el, "name", None) is None else _plain_text(el))
            left_out += len(key(text))
            if not text or getattr(el, "name", None) != "p":
                continue
            lines += 1
            if doc.number is None and RE_NUMBER.search(text):
                doc.number = RE_NUMBER.search(text).group(0)
            elif doc.issued is None and _date(text):
                doc.issued = _date(text)
            if reference is None and RE_REFERENCE.search(text):
                reference = RE_REFERENCE.search(text).group(0)
        doc.excluded.append(["covering letter", "%d paragraphs" % lines])
        children = children[cover:]
    # a headed document: its first numbered paragraph is a heading line ("1. Short Title")
    numbered = [el for el in children if getattr(el, "name", None) == "p" and RE_PARA.match(squash(_plain_text(el)))]
    headed = bool(numbered) and _is_head(numbered[0])
    if not headed:
        children = [part for el in children for part in _split_heading(el)]

    def add(uid, parent, level, text, marker, source="printed"):
        u = Unit(id=uid, parent=parent.id if parent else None, level=level, text=text,
                 heading=" / ".join(h for h in (chapter, section) if h) or None,
                 marker=marker, marker_source=source)
        doc.units.append(u)
        nonlocal after_chapter, pending, lettered, explain_alone
        after_chapter = False
        u._pending, pending = pending, []
        lettered = explain_alone = None
        ids.add(uid)
        captured.append(marker)
        captured.append(text)
        return u

    def headed_child(text, marks):
        """A lettered, roman or upper roman item inside a numbered section of a headed document."""
        nonlocal cur, sub
        lm, rm, um = RE_LETTER.match(text), RE_ITEM.match(text) or RE_BARE_ITEM.match(text), RE_UPPER_ITEM.match(text)
        if lm:
            letter = lm.group(1) or lm.group(2)
            last = letters.get(para.id)
            expected = "a" if last is None else chr(ord(last) + 1)
            if letter == expected or not rm:
                letters[para.id] = letter
                sub = cur = add("%s(%s)" % (para.id, letter), para, 2, text[lm.end():], text[:lm.end()])
                cur._marks = marks
                return True
        if rm and explaining is not cur:
            parent = sub or para
            cur = add("%s(%s)" % (parent.id, rm.group(1)), parent, parent.level + 1, text[rm.end():], text[:rm.end()])
            cur._marks = marks
            return True
        if um:
            sub = cur = add("%s(%s)" % (para.id, um.group(1)), para, 2, text[um.end():], text[:um.end()])
            cur._marks = marks
            return True
        return False

    def next_text(at):
        """The sup-free text of the next element after children[at], or "" if it is not a paragraph."""
        for el in children[at + 1:]:
            name = getattr(el, "name", None)
            if name is None:
                if squash(str(el)):
                    return ""
                continue
            return squash(_plain_text(el)) if name == "p" else ""
        return ""

    for at, el in enumerate(children):
        name = getattr(el, "name", None)
        if name is None:
            if squash(str(el)):
                doc.notes.append("stray text outside any paragraph")
                captured.append(squash(str(el)))
            continue
        if name == "hr":
            ruled = ruled or para is not None
            continue
        cls = el.get("class") or []
        if _is_head(el):
            cls = cls + ["head"]

        if name == "p" and "footnote" in cls:
            text, marks = _text_and_marks(el)
            doc.endnotes.append([marks[0] if marks else None, text])
            captured.append(text)
            continue

        if name == "p" and "head" in cls:
            text, hmarks = _text_and_marks(el)
            if not text:
                continue
            if not headed and seen_title and schedule is None:
                # a guidance paper's glossary before paragraph 1, its "Guidance" headings over their summary
                # boxes, and an annex below a rule after the body
                if para is None and text.lower().startswith("glossary"):
                    para = cur = add("Glossary", None, 1, text, "")
                    cur._marks = hmarks
                    sub = explaining = None
                    continue
                m = RE_GUIDANCE.match(text)
                if m:
                    section = None
                    para = cur = add("Guidance %s" % m.group(1), None, 1, text, "")
                    cur._marks = hmarks
                    chapter = text
                    sub = explaining = None
                    last_plain = None
                    continue
                if ruled and para is not None and text.lower().startswith("annex"):
                    annexes += 1
                    chapter = section = None
                    annex = para = cur = add("A%d" % annexes, None, 1, text, "")
                    cur._marks = hmarks
                    sub = None
                    continue            # last_plain stays: the signature above the rule is still the body's last line
                # a numbered paragraph printed as a heading line ("10. Loan disbursal"), or a sub-paragraph
                # heading whose items follow ("(1) Exposures ...", then "(i)"); a "(1)" heading over numbered
                # paragraphs is a section heading
                m = RE_PARA.match(text)
                if m:
                    para = cur = add(m.group(1), None, 1, text[m.end():], text[:m.end()])
                    cur._marks = hmarks
                    sub = explaining = None
                    last_plain = None
                    continue
                m = RE_SUB.match(text)
                if m and para is not None and not RE_PARA.match(next_text(at)):
                    sub = cur = add("%s(%s)" % (para.id, m.group(1)), para, 2, text[m.end():], text[:m.end()])
                    cur._marks = hmarks
                    explaining = None
                    last_plain = None
                    continue
            pending += hmarks
            if headed and seen_title:
                plain, marks = _text_and_marks(el)
                m = RE_PARA.match(plain)
                if m:
                    para = cur = add(m.group(1), None, 1, plain[m.end():], plain[:m.end()])
                    cur._marks = marks
                    sub = explaining = annex = None
                    last_plain = None
                    continue
                if annex is None and para is not None and headed_child(plain, marks):
                    last_plain = None
                    continue
                if text.lower().startswith("annex"):
                    annexes += 1
                    annex = para = cur = add("A%d" % annexes, None, 1, plain, "")
                    cur._marks = marks
                    sub = None
                    last_plain = None
                    continue
            captured.append(text)
            doc.headings.append(text)
            last_plain = None
            if not seen_title:
                seen_title = True
                m = RE_UPDATED.search(text)
                doc.title = squash(RE_UPDATED.sub("", text))
                doc.version_label = squash(m.group(1)) if m else "as issued"
            elif text.lower().startswith("chapter") or (not headed and RE_PART.match(text)):
                chapter, section, schedule = text, None, None
                after_chapter = True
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
                else:
                    left_out += len(key(_plain_text(el)))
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

        text, marks = _text_and_marks(el)
        if not text:
            continue
        first_sup = el.find("sup")
        starts_with_mark = first_sup is not None and _starts_with_sup(el)

        if RE_BRACKETS.match(text):
            pending += marks        # "[" or "]" alone: an amendment's bracket, its marker kept for the next unit
            continue

        # the regulator's own numbered footnote, printed right under its paragraph (an amendment's
        # numbered marker is followed by "[" instead)
        if starts_with_mark and marks and marks[0].isdigit() and cur is not None and not RE_OPEN.match(text):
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
            if reference is None and RE_REFERENCE.search(text):
                reference = RE_REFERENCE.search(text).group(0)
            m = RE_PARA.match(text) if seen_title else None
            if not m:
                doc.preamble.append(text)
                continue
            captured.pop()

        if annex is not None:
            cur.add_line(text)
            cur._marks = getattr(cur, "_marks", []) + marks
            captured.append(text)
            continue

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

        lead = RE_OPEN.match(text)
        off = lead.end() if lead else 0         # an amendment's "[" before the marker is kept in the marker
        t = text[off:]
        m = RE_PARA.match(t) or _tight(t, para)
        if m:
            rest = t[m.end():]
            first = RE_SUB.match(rest)
            item = RE_ITEM.match(rest) if not headed else None
            if first and first.group(1) == "1" and not headed:
                # "45. (1) In a group ...": the paragraph's first sub-paragraph on the number's own line
                para = add(m.group(1), None, 1, "", text[:off + m.end()])
                para._marks = marks
                sub = cur = add("%s(1)" % para.id, para, 2, rest[first.end():], rest[:first.end()])
            elif item and item.group(1) == "i":
                # "50. (i) The model ...": the paragraph's first item on the number's own line
                para = add(m.group(1), None, 1, "", text[:off + m.end()])
                sub = None
                cur = add("%s(i)" % para.id, para, 2, rest[item.end():], rest[:item.end()])
                cur._marks = marks      # a marker on the line is in the item's text
            else:
                para = cur = add(m.group(1), None, 1, rest, text[:off + m.end()])
                cur._marks = marks
                sub = None
            explaining = None
            last_plain = None
            continue
        m = RE_SUB.match(t)
        if m and not (explain_alone is cur and "%s(%s)" % (para.id, m.group(1)) in ids):
            rest = t[m.end():]
            lead = RE_LEAD_ITEM.match(rest) if not headed else None
            item = RE_ITEM.match(rest) if not headed and not lead else None
            item = item if item and item.group(1) == "i" else None
            sub = cur = add("%s(%s)" % (para.id, m.group(1)), para, 2,
                            lead.group(1) if lead else "" if item else rest, text[:off + m.end()])
            cur._marks = marks
            if item:
                # "(1) (i) The explainability ...": the sub-paragraph's first item on its own line
                sub._marks = []
                cur = add("%s(i)" % sub.id, sub, 3, rest[item.end():], rest[:item.end()])
                cur._marks = marks
            if lead:
                # "(1) Example - 1: (i) Some ...": the lead-in is the sub-paragraph, (i) its first item
                cur = add("%s(i)" % sub.id, sub, 3, rest[lead.end():], rest[len(lead.group(1)):lead.end()].lstrip())
            explaining = None
            last_plain = None
            continue
        if headed:
            if headed_child(text, marks):
                last_plain = None
                continue
        else:
            m = RE_UPPER_ITEM.match(text) if after_chapter else None
            if m:
                # "I." straight under a chapter heading, as the repeal paragraph of some Directions is printed
                para = cur = add(m.group(1), None, 1, text[m.end():], text[:m.end()])
                sub = explaining = None
                cur._marks = marks
                last_plain = None
                continue
        m = bare = None
        if not headed:
            m = RE_ITEM.match(t)
            if not m:
                m = bare = RE_BARE_ITEM.match(t)
        parent = sub or para
        letter_i = (m and not bare and lettered is cur and len(m.group(1)) == 1
                    and last_letter == chr(ord(m.group(1)) - 1))
        if (m and explaining is not cur and not (bare and lettered is cur) and not letter_i
                and not (explain_alone is cur and "%s(%s)" % (parent.id, m.group(1)) in ids)):
            cur = add("%s(%s)" % (parent.id, m.group(1)), parent, parent.level + 1, t[m.end():], text[:off + m.end()])
            cur._marks = marks
            last_plain = None
            continue

        if RE_EXPLAIN_INLINE.match(text):
            explaining = cur
        if RE_EXPLAIN_ALONE.match(text):
            explain_alone = cur
        if RE_LETTER_LINE.match(text):
            lettered, last_letter = cur, text[1]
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
        for mk in u._pending + getattr(u, "_marks", []):
            by_mark.setdefault(mk, u.id)
        if hasattr(u, "_marks"):
            del u._marks
        del u._pending
    kept = []
    for note in doc.endnotes:
        mark = note[0]
        note[0] = by_mark.get(mark)
        if (headed or doc.version_label == "as issued") and mark and mark.isdigit() and note[0] is not None:
            # a headed document's numbered footnotes are the regulator's text, as are an as-issued
            # document's (it has no amendments to record yet): they go with their unit
            doc.unit(note[0]).footnotes.append(Footnote(mark=mark, text=note[1]))
            continue
        if note[0] is None:
            doc.notes.append("endnote not referenced from any paragraph")
        kept.append(note)
    doc.endnotes = kept

    if doc.number is None and reference:
        doc.number = reference

    doc.stats = {
        "source_key_chars": source_chars - left_out,
        "captured_key_chars": len(key(" ".join(captured))),
        "units": len(doc.units),
        "from_list_position": sum(u.marker_source == "position" for u in doc.units),
        "with_tables": sum(bool(u.tables) for u in doc.units),
        "with_footnotes": sum(bool(u.footnotes) for u in doc.units),
        "endnotes": len(doc.endnotes),
    }
    return doc
