"""Parse a SEBI master circular PDF into numbered paragraphs.

Layout of a SEBI master circular (spike 6, 20 Nov 2026):
- a covering letter (number and date, "Subject: Master Circular for ...", roman
  paragraphs I. to VI., signature), then a table of contents;
- the body in parts with a roman numeral and an upper-case title (I. REGISTRATION
  OF ...), sections numbered through the whole document (1 to 98), and dotted
  paragraphs up to four levels below them (15.3.2.1), printed with a trailing dot;
- footnotes in small print under their paragraph, most of them "Reference:
  Circular ..." naming the circular the paragraph came from, with a raised marker
  of one to three digits;
- annexures (Annexure-1 to Annexure-N) and an appendix listing the circulars the
  master circular rescinds.

Ids: parts "PART I", sections "15", paragraphs "15.3", "15.3.2", "15.3.2.1",
annexures "Annexure-1", the appendix "Appendix". Lettered and roman items below the
last numbered level stay inside their paragraph, one per line.

A second layout (the mutual funds and depositories master circulars, 2 Dec 2026) has
no parts: the top level is "CHAPTER 3: TITLE" or "Section - 1: Title", id "3", with
paragraphs to five levels below it (1.1.1.2.1); a "Part I - TITLE" line inside a chapter
is a heading only. Its annexures are numbered 1, 1A, 1C(ii) or "29 & 30" (ids
"Annexure-1A", "Annexure-29-30"), may follow the appendix (or "Schedule A") and an index
of annexures with dot leaders, which is left out. Its footnotes can be only a point
smaller than the body, and its running footers differ between chapters and annexures.

Three more shapes (22 Dec 2026), from the investment advisers, portfolio managers and AIF circulars:
- parts whose section 1 has no paragraph 1.1 (advisers): a section with no dotted paragraphs of
  its own is split at its roman items, ids "1(iii)"; annexures carry a letter ("ANNEXURE A" on a
  line of its own, id "Annexure-A"), and the appendix heading follows a part number;
- chapters printed as "1. TITLE" (portfolio managers), with paragraphs added between two numbers
  ("2.4A", "6.1.3A.1"), annexures numbered 1A, 2A, 2B with gaps, and after the appendix the
  letters SEBI wrote on the circulars, each "N. Title" above a "Reference:" line, ids "Letter-N";
- lettered groups of chapters ("B. FUND RAISING BY ...", AIFs), a heading and not a unit. SEBI
  updates this circular in place: "Last updated on:" in the covering letter is the version label.

As with the NPCI parser, a numbered line starts a paragraph only when its number is
the next one expected, and a paragraph whose parent has no line of its own gets an
empty parent marked "implied". A number written without its trailing dot and
followed by a lower-case word ("15.5.2 below.") is a wrapped cross-reference, not a
paragraph.
"""
import collections
import re
import statistics

import pdfplumber

from .model import Footnote, ParsedDocument, Unit
from .normalise import squash
from .npci_pdf import _date, _in, _is_raised, _strip_furniture, _table_rows

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV",
         "XVI", "XVII", "XVIII", "XIX", "XX"]
RE_PART = re.compile(r"^(?:PART\s+)?([IVX]{1,5})\s*[.:\-–]\s*([A-Z][A-Z0-9 &/,()'’\-–]{3,})$")
RE_SECTION = re.compile(r"^(\d{1,3})\.\s*([A-Za-z“\"'(].*)$")
RE_PARA = re.compile(r"^(\d{1,3}(?:\.\d{1,3}[A-Z]?){1,4})(\s?\.)?(?:(?:\s+|(?<=\.)(?=\D))(\S.*))?$")
# "Annexure-3", and in the chapter layout "ANNEXURE 1C(ii) – Title" and "Annexure 29 & 30"
RE_ANNEX = re.compile(r"^Annexure\s*[-–]?\s*(\d{1,3})([A-Z]?(?:\([ivx]+\))?)(?:\s*&\s*(\d{1,3}))?\s*(?:[-–:.]\s*(\S.*))?$", re.I)
RE_LETTER_ANNEX = re.compile(r"^(?:ANNEXURE|Annexure)\s*[-–]?\s*([A-Z])\s*(?:[-–:.]\s*(\S.*))?$")
RE_APPENDIX = re.compile(r"^(?:[IVX]{1,5}\.\s+)?(APPENDIX|Appendix|SCHEDULE\s*[-–]?\s*A|Schedule\s*[-–]?\s*A)\b\s*[-–:]?\s*(.*)$")
# the chapter layout's top level: "CHAPTER 3: TITLE" (mutual funds) or "Section - 1: Title" (depositories)
RE_CHAPTER = re.compile(r"^(?:CHAPTER|Chapter|SECTION|Section)\s*[-–]?\s*(\d{1,2})\s*[:.\-–]\s*(\S.*)$")
RE_NUMBERED_CHAPTER = re.compile(r"^(\d{1,2})\.\s+([A-Z][A-Z][A-Z0-9 &/,()'’\-–]{2,})$")
RE_CHAPTER_GROUP = re.compile(r"^[A-Z]\.\s+[A-Z]{2}")
RE_LETTERS = re.compile(r"^POLICY RELATED LETTERS\b")
RE_CHAPTER_PART = re.compile(r"^Part\s+([IVX]{1,5})\s*[-–:.]\s*([A-Z][A-Z0-9 &/,()'’\-–]{3,})$")
RE_LEADERS = re.compile(r"\.{5,}|…{2,}")
RE_TOC = re.compile(r"^(TABLE OF CONTENTS|CONTENTS|INDEX)$", re.I)
RE_TOC_SECTION = re.compile(r"^(\d{1,3})\.\s+\S")
RE_TOC_CHAPTER = re.compile(r"^(\d{1,2})\.\s+[A-Z][A-Z]")
RE_TOC_TAIL = re.compile(r"\bA ?(NNEXURE|PPENDIX)\b")      # a table's cell edge can split the first letter off
RE_ROMAN_ITEM = re.compile(r"^\(([ivxl]+)\)\s*(\S.*)$")
RE_ITEM = re.compile(r"^(\([a-z]{1,3}\)|[a-z]{1,2}[.)]|\([ivx]+\)|[ivx]+[.)]|[•▪●➢-])\s")
RE_TAIL_ITEM = re.compile(r"^\d{1,3}[.)]\s")
RE_NUMBER = re.compile(r"\b([A-Z]{2,6}(?:/ ?[A-Za-z0-9\-]+){3,})\b")
# SEBI's numbering from 2026: "HO/24/13/11(1)2026-IMD-POD-1/I/7602/2026"
RE_NUMBER_2026 = re.compile(r"(?<![\w/])(HO/(?:\d+/\d+/)?[A-Za-z0-9()\-]*\(\d+\)20\d\d-[A-Za-z0-9()\-]+(?:/[A-Za-z0-9()\-]+)*)")
RE_SUBJECT = re.compile(r"^Sub(?:ject)?\s*:\s*(.+)$", re.I)
RE_UPDATED = re.compile(r"\bLast updated on\s*:?\s*([A-Z][a-z]+ \d{1,2}, \d{4})")
RE_DATE = re.compile(r"([A-Z][a-z]+ \d{1,2}, \d{4}|\d{1,2}(?:st|nd|rd|th)? [A-Z][a-z]+,? \d{4})")
RE_NOTE_LEAD = re.compile(r"^(\d{1,3})\s+(\S.*)$")


def _follows(last, this) -> bool:
    """Whether paragraph number this comes next after last: 5 after 4 or 4A, 4A after 4, 4B after 4A."""
    (n, letter), (m, new) = last, this
    if not new:
        return m == n + 1
    return m == n and new == (chr(ord(letter) + 1) if letter else "A")


def _marks(sup):
    """Group raised characters into markers: adjacent digits on one line form one marker."""
    sup = sorted(sup, key=lambda c: (round(c["top"]), c["x0"]))
    out = []
    for c in sup:
        last = out[-1] if out else None
        if last and abs(last["top"] - c["top"]) < 1.5 and -1.5 <= c["x0"] - last["x1"] < 1.5:
            last["text"] += c["text"]
            last["x1"] = c["x1"]
        else:
            out.append({"text": c["text"], "x0": c["x0"], "x1": c["x1"], "top": c["top"], "bottom": c["bottom"]})
    return out


def _is_grid(table) -> bool:
    """A real table, not a box drawn around prose.

    The master circular draws shaded or bordered boxes around running paragraphs, which a
    table finder reads as tables of one cell per row (spike 6). A real table has rows with
    text in two or more cells.
    """
    rows = [[squash(c) for c in r if c and c.strip()] for r in table.extract()]
    rows = [r for r in rows if r]
    if not rows:
        return False
    # a box drawn twice round a section heading reads as two cells, the second repeating the first
    # without its number (investment advisers)
    if len(rows[0]) == 2 and re.match(r"^\d+\. " + re.escape(rows[0][1]), rows[0][0]):
        rows = [r[:1] if len(r) == 2 and len(r[1]) > 20 and r[1] in r[0] else r for r in rows]
    return sum(len(r) >= 2 for r in rows) / len(rows) >= 0.3


def _read_pages(pdf):
    sizes = collections.Counter()
    for page in pdf.pages:
        for c in page.chars:
            if c["text"].strip():
                sizes[round(c["size"], 1)] += 1
    if not sizes:
        raise ValueError("no text in the PDF: scanned or empty")
    body_size = sizes.most_common(1)[0][0]
    pages = []
    for number, page in enumerate(pdf.pages, 1):
        tables = [t for t in page.find_tables() if _is_grid(t)]
        boxes = [t.bbox for t in tables]
        sup = [c for c in page.chars if re.match(r"^[0-9*#†‡]$", c["text"]) and c["size"] < body_size * 0.75
               and not any(_in(c, b) for b in boxes) and _is_raised(c, page.chars)]
        sup_ids = {id(c) for c in sup}
        groups = _marks(sup)

        def keep(obj, boxes=boxes, sup_ids=sup_ids):
            if obj["object_type"] != "char":
                return True
            if any(_in(obj, b) for b in boxes):
                return False
            return id(obj) not in sup_ids

        items = []
        for ln in page.filter(keep).extract_text_lines(return_chars=True):
            text = squash(ln["text"])
            if not text:
                continue
            ch = [c for c in ln["chars"] if c["text"].strip()]
            size = statistics.median(c["size"] for c in ch) if ch else body_size
            near = [g for g in groups if ln["top"] - 4 <= (g["top"] + g["bottom"]) / 2 <= ln["bottom"] + 1
                    and ln["x0"] - 14 <= g["x0"] <= ln["x1"] + 14]
            lead = [g["text"] for g in near if g["x0"] < ln["x0"]]
            items.append({"kind": "line", "text": text, "top": ln["top"], "bottom": ln["bottom"], "size": size,
                          "x0": ln["x0"], "marks": [g["text"] for g in near if g["x0"] >= ln["x0"]], "lead": lead})
        for t in tables:
            rows = _table_rows(t)
            if rows:
                items.append({"kind": "table", "rows": rows, "top": t.bbox[1], "bottom": t.bbox[3]})
        items.sort(key=lambda i: i["top"])
        pages.append({"number": number, "items": items, "height": page.height})
    return pages, body_size


def _note_limit(pages, body_size):
    """The size below which a line is small print: under 1.5 points smaller than the body, or, where the
    footnotes are printed only a point smaller (depositories), just above the usual size of a line that
    opens with a raised footnote number."""
    sizes = collections.Counter(round(i["size"], 1) for p in pages for i in p["items"]
                                if i["kind"] == "line" and i.get("lead") and i["size"] < body_size)
    if sizes:
        note = sizes.most_common(1)[0][0]
        if note > body_size - 1.5:
            return note + 0.5
    return body_size - 1.5


def _strip_margins(pages):
    """Running headers and footers that repeat on a good share of pages but not on most (the mutual funds
    master circular prints one footer on its chapters and another on its annexures): a line in the top
    or bottom margin whose text, digits aside, is on a fifth of the pages or more."""
    def margin(i, p):
        return i["kind"] == "line" and (i["top"] < p["height"] * 0.08 or i["bottom"] > p["height"] * 0.9)
    seen = collections.Counter()
    for p in pages:
        for k in {re.sub(r"\d+", "#", i["text"]) for i in p["items"] if margin(i, p)}:
            seen[k] += 1
    need = max(3, int(len(pages) * 0.2))
    furniture = {k for k, n in seen.items() if n >= need}
    removed = 0
    for p in pages:
        before = len(p["items"])
        p["items"] = [i for i in p["items"] if not (margin(i, p) and re.sub(r"\d+", "#", i["text"]) in furniture)]
        removed += before - len(p["items"])
    return removed


def _split_footnotes(pages, body_size):
    """Small-print lines below the last body-size line or table of a page are footnotes."""
    limit = _note_limit(pages, body_size)
    for p in pages:
        body_bottom = max([i["bottom"] for i in p["items"] if i["kind"] == "table" or i["size"] >= limit] or [0])
        notes, cur = [], None
        for i in p["items"]:
            if i["kind"] != "line" or i["size"] >= limit or i["top"] < body_bottom:
                continue
            text = i["text"]
            mark = i["lead"][0] if i["lead"] else None
            if mark is None:
                m = RE_NOTE_LEAD.match(text)
                if m:
                    mark, text = m.group(1), m.group(2)
            if mark is not None or cur is None:
                cur = {"mark": mark or "", "text": text}
                notes.append(cur)
            else:
                cur["text"] += " " + text
            i["footnote"] = True
        p["footnotes"] = notes
        p["items"] = [i for i in p["items"] if not i.get("footnote")]


def _find_body_start(pages):
    """Where the body starts, and its layout ("parts", "chapters", "numbered" or "items").

    The parts layout (stock brokers) starts at the part I heading followed by section 1 and then
    paragraph 1.1. The contents pages repeat the part headings (as text or inside a table), and the
    covering letter has roman paragraphs of its own, so the first match is not trusted. The chapters
    layout (mutual funds, depositories) starts at "CHAPTER 1:" or "Section 1:" followed by
    paragraph 1.1; its contents pages can repeat both lines, so the last such heading is the body's.
    The numbered layout (portfolio managers) is the same with "1. TITLE" in capitals. The items layout
    (investment advisers) has parts, but no paragraph 1.1: the last part I heading right above section 1.
    """
    lines = [i for p in pages for i in p["items"] if i["kind"] == "line"]
    for n, i in enumerate(lines):
        m = RE_PART.match(i["text"])
        if not (m and m.group(1) == "I"):
            continue
        nxt = [x["text"] for x in lines[n + 1:n + 12]]
        sec = next((k for k, t in enumerate(nxt[:6]) if RE_SECTION.match(t) and RE_SECTION.match(t).group(1) == "1"), None)
        if sec is not None and any(re.match(r"^1\.1\b", t) for t in nxt[sec + 1:sec + 5]):
            return id(i), "parts"
    found = None
    for n, i in enumerate(lines):
        m = RE_CHAPTER.match(i["text"])
        if m and m.group(1) == "1" and not RE_LEADERS.search(i["text"]) \
                and any(re.match(r"^1\.1\b", x["text"]) for x in lines[n + 1:n + 4]):
            found = id(i)
    if found:
        return found, "chapters"
    for n, i in enumerate(lines):
        m = RE_NUMBERED_CHAPTER.match(i["text"])
        if m and m.group(1) == "1" and any(re.match(r"^1\.1\b", x["text"]) for x in lines[n + 1:n + 4]):
            return id(i), "numbered"            # its contents lines end in leaders, so the first is the body's
    for n, i in enumerate(lines[:-1]):
        m, sec = RE_PART.match(i["text"]), RE_SECTION.match(lines[n + 1]["text"])
        if m and m.group(1) == "I" and sec and sec.group(1) == "1":
            found = id(i)
    return (found, "items") if found else (None, None)


def _chapter_groups(pages):
    """Lettered headings over the chapters ("B. FUND RAISING BY ..."), one or two lines right above a
    chapter: {id of a line: the whole heading, or None for its second line}."""
    lines = [i for p in pages for i in p["items"] if i["kind"] == "line"]
    out = {}
    for n, i in enumerate(lines):
        if not RE_CHAPTER_GROUP.match(i["text"]) or RE_LEADERS.search(i["text"]):
            continue
        k = next((k for k in (1, 2) if n + k < len(lines) and RE_CHAPTER.match(lines[n + k]["text"])), None)
        if k:
            out[id(i)] = " ".join(x["text"] for x in lines[n:n + k])
            out.update({id(x): None for x in lines[n + 1:n + k]})
    return out


def parse(path) -> ParsedDocument:
    with pdfplumber.open(path) as pdf:
        pages, body_size = _read_pages(pdf)
    doc = ParsedDocument(source="sebi")
    _, removed = _strip_furniture(pages)
    removed += _strip_margins(pages)
    _split_footnotes(pages, body_size)

    body_start, layout = _find_body_start(pages)
    if body_start is None:
        raise ValueError("no start of the body found: no part I heading or chapter 1 followed by paragraph 1.1")
    numbered = layout == "numbered"
    chapters = numbered or layout == "chapters"
    items = layout == "items"
    re_chapter = RE_NUMBERED_CHAPTER if numbered else RE_CHAPTER
    re_toc = RE_TOC_CHAPTER if numbered else RE_CHAPTER if chapters else RE_TOC_SECTION
    groups = _chapter_groups(pages) if chapters else {}
    lines = [id(i) for pg in pages for i in pg["items"] if i["kind"] == "line"]
    at = lines.index(body_start) if body_start in lines else 0
    while at and lines[at - 1] in groups:       # the first chapter's group heading opens the body
        at -= 1
        body_start = lines[at]
    group = None                # the lettered heading the chapters are under
    letter_n = 0
    annex_index = False

    def _next_annex(text):
        """Whether text heads the next annexure (not an index line that wrapped before its leaders)."""
        m = RE_ANNEX.match(text)
        n = int(m.group(1))
        return n == annex_n + 1 or (bool(m.group(2)) and (n == annex_n or numbered and n > annex_n))
    in_toc = False
    toc_sections = set()
    started = False
    part_n = 0
    part = None
    section_n = 0
    annex_n = 0
    tail = None                 # None, "annexure" or "appendix": after the numbered body
    cur = None
    units = {}
    last_child = collections.defaultdict(lambda: (0, ""))      # parent id -> last child number and letter
    last_item = collections.Counter()               # section id -> roman items opened in it
    marks_by_unit = collections.defaultdict(list)
    open_table = None
    tables_joined = 0
    line_gap = body_size * 1.9

    def add(uid, parent, level, text, marker, page, source="printed"):
        nonlocal cur
        cur = Unit(id=uid, parent=parent, level=level, text=text, heading=part, marker=marker,
                   marker_source=source, page=page)
        doc.units.append(cur)
        units[uid] = cur
        return cur

    def try_para(nums, rest, page):
        """Open paragraph nums, a list of (number, letter), if it is the next one expected; True if it did."""
        nonlocal section_n
        ids = ["%d%s" % n for n in nums]
        if nums[0][0] == section_n + 1 and all(n == (1, "") for n in nums[1:]):
            implied_from = 0                       # a section whose paragraphs start with no heading line
        elif nums[0][0] == section_n:
            implied_from = None
            for i in range(1, len(nums)):
                pid = ".".join(ids[:i])
                uid = ".".join(ids[:i + 1])
                if uid in units:
                    if last_child[pid] != nums[i]:
                        return False               # an earlier paragraph: a cross-reference
                    continue
                if not _follows(last_child[pid], nums[i]) or any(n != (1, "") for n in nums[i + 1:]):
                    return False
                implied_from = i
                break
            if implied_from is None:
                return False                       # already open
        else:
            return False
        if implied_from == 0:
            section_n = nums[0][0]
            add(str(section_n), None, 1, "", "", page, "implied")
            implied_from = 1
        for i in range(implied_from, len(nums)):
            pid = ".".join(ids[:i])
            uid = ".".join(ids[:i + 1])
            last_child[pid] = nums[i]
            last = i == len(nums) - 1
            add(uid, pid, i + 1, rest if last else "", uid if last else "", page, "printed" if last else "implied")
        return True

    def letter_heading(p, item, text):
        """Whether this line heads the next of SEBI's letters: "3. Title", with a Reference: line just below."""
        m = RE_SECTION.match(text)
        if not m or int(m.group(1)) != letter_n + 1:
            return False
        below = [x["text"] for x in p["items"] if x["kind"] == "line" and x["top"] > item["top"]][:4]
        numbered_next = next((n for n, x in enumerate(below) if RE_SECTION.match(x)), len(below))
        return any(x.startswith("Reference:") for x in below[:numbered_next])

    for p in pages:
        first_item = True
        prev_bottom = None
        after_table = False
        last_table = None
        for item in p["items"]:
            if item["kind"] == "table":
                rows = item["rows"]
                if not started or cur is None:
                    if in_toc and not started:
                        for r in rows:
                            s = re.match(r"^(\d{1,3})\.?$", r[0] if r else "")
                            if s and not (items and RE_TOC_TAIL.search(" ".join(r))):
                                toc_sections.add(int(s.group(1)))
                    doc.excluded.append(["table before the body", "page %d, %d rows" % (p["number"], len(rows))])
                    first_item = False
                    continue
                m = RE_APPENDIX.match(" ".join(c for c in rows[0] if c)) if items else None
                if m and "Appendix" not in units:       # the appendix heading is a row of its own table
                    title = [m.group(2)]
                    rows = rows[1:]
                    while rows and sum(bool(c) for c in rows[0]) == 1:
                        title += [c for c in rows[0] if c]
                        rows = rows[1:]
                    part, tail = "Appendix", "appendix"
                    add("Appendix", None, 1, " ".join(title), m.group(1), p["number"])
                    doc.headings.append("Appendix: " + " ".join(title))
                    if not rows:
                        continue
                if first_item and open_table and open_table[0] is cur and len(rows[0]) == len(open_table[1][0]):
                    table = open_table[1]
                    if rows[0] == table[0]:
                        rows = rows[1:]
                    if rows and not rows[0][0] and table:
                        table[-1] = [squash(a + " " + b) for a, b in zip(table[-1], rows[0])]
                        rows = rows[1:]
                    table.extend(rows)
                    tables_joined += 1
                    last_table = table
                else:
                    cur.tables.append(rows)
                    last_table = rows
                first_item = False
                prev_bottom = None
                after_table = True
                continue

            text = item["text"]
            gap = after_table or (prev_bottom is not None and item["top"] - prev_bottom > line_gap - body_size)
            after_table = False
            prev_bottom = item["bottom"]
            last_table = None
            first_item = False

            if not started:
                if RE_TOC.match(text):
                    in_toc = True
                    continue
                if id(item) == body_start:
                    started = True
                if not started:
                    if in_toc:
                        s = re_toc.match(text)
                        if s and not (items and RE_TOC_TAIL.search(text)):
                            toc_sections.add(int(s.group(1)))
                        doc.excluded.append(["table of contents", text])
                    else:
                        doc.preamble.append(text)
                    continue

            if chapters:
                if id(item) in groups and tail is None:
                    group = groups[id(item)] or group
                    if groups[id(item)]:
                        doc.headings.append(group)
                    continue
                m = re_chapter.match(text)
                if m and tail is None and int(m.group(1)) == section_n + 1 and not RE_LEADERS.search(text):
                    section_n = int(m.group(1))
                    part = group
                    add(str(section_n), None, 1, m.group(2), text[:m.start(2)].strip(), p["number"])
                    doc.headings.append(text)
                    marks_by_unit[cur.id] += item["marks"]
                    continue
                m = RE_PART.match(text) or RE_CHAPTER_PART.match(text)
                if m and tail is None and len(text) < 120 and cur is not None:
                    part = text                 # a part inside a chapter: a heading, not a unit
                    doc.headings.append(text)
                    continue
                if numbered and tail is None and text == "ANNEXURES":
                    tail = "annexure"           # the list of annexures, printed again before the first
                if tail and re.fullmatch(r"(INDEX OF ANNEXURES|ANNEXURES|Index of Annexures)", text):
                    annex_index = True          # its lines run until the first annexure, wrapped or not
                if tail and (annex_index or RE_LEADERS.search(text)):
                    if not (RE_ANNEX.match(text) and not RE_LEADERS.search(text) and _next_annex(text)):
                        doc.excluded.append(["index of annexures", text])
                        continue
            m = RE_PART.match(text)
            if not chapters and m and tail is None and m.group(1) == ROMAN[part_n] and len(text) < 120:
                part_n += 1
                part = text
                add("PART " + m.group(1), None, 0, text, m.group(1) + ".", p["number"])
                doc.headings.append(text)
                continue
            m = RE_ANNEX.match(text)
            done = not toc_sections or section_n >= max(toc_sections)
            a = RE_LETTER_ANNEX.match(text) if items and done else None
            if a and tail != "appendix" and a.group(1) == chr(ord("A") + annex_n):
                annex_n += 1
                tail = "annexure"
                part = "Annexure-" + a.group(1)
                add(part, None, 1, a.group(2) or "", "ANNEXURE " + a.group(1), p["number"])
                doc.headings.append(text)
                marks_by_unit[cur.id] += item["marks"]
                continue
            if m and done and not chapters and not m.group(2) and not m.group(3) and int(m.group(1)) == annex_n + 1:
                annex_n += 1
                tail = "annexure"
                part = "Annexure-%d" % annex_n
                add(part, None, 1, m.group(4) or text, text.split(m.group(1))[0] + m.group(1), p["number"])
                doc.headings.append(text)
                continue
            if m and done and chapters and len(text) < 160:
                # numbered 1, 1A, 1C(ii), or two numbers on one heading ("29 & 30"); in order, each once
                n = int(m.group(1))
                suffix = (m.group(2)[:1].upper() + m.group(2)[1:].lower()) if m.group(2) else ""
                aid = "Annexure-%d%s" % (n, suffix) + ("-%s" % m.group(3) if m.group(3) else "")
                if aid not in units and _next_annex(text):
                    annex_n = int(m.group(3) or n)
                    annex_index = False
                    tail = "annexure"
                    part = aid
                    add(aid, None, 1, (m.group(4) or text).lstrip("-– "), text[:m.start(4)].strip() if m.group(4) else text, p["number"])
                    doc.headings.append(text)
                    marks_by_unit[cur.id] += item["marks"]
                    continue
            m = RE_APPENDIX.match(text)
            if m and "Appendix" not in units and (not toc_sections or section_n >= max(toc_sections)) and len(text) < 120 \
                    and not RE_LEADERS.search(text):
                tail = "appendix"
                part = "Appendix"
                add("Appendix", None, 1, m.group(2) or text, m.group(1), p["number"])
                doc.headings.append(text)
                continue
            if tail == "appendix" and numbered and RE_LETTERS.match(text):
                tail = "letters"
                doc.headings.append(text)
                continue
            if tail == "letters" and letter_heading(p, item, text):
                letter_n += 1
                part = "Letter-%d" % letter_n
                add(part, None, 1, RE_SECTION.match(text).group(2), "%d." % letter_n, p["number"])
                doc.headings.append(text)
                continue
            if tail:
                if gap or RE_ITEM.match(text) or RE_TAIL_ITEM.match(text) or not cur.text:
                    cur.add_line(text)
                else:
                    cur.text += " " + text
                marks_by_unit[cur.id] += item["marks"]
                continue

            m = RE_PARA.match(text)
            if m:
                dotted, rest = m.group(2) is not None, m.group(3) or ""
                first_word = rest.split(" ", 1)[0]
                if dotted or not rest[:1].islower() or first_word.lower() != first_word:     # "2.10 e-KYC ..."
                    nums = [(int(x.rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")), x.lstrip("0123456789")) for x in m.group(1).split(".")]
                    if try_para(nums, rest, p["number"]):
                        marks_by_unit[cur.id] += item["marks"]
                        continue
                    doc.notes.append("page %d: a paragraph number out of sequence (%s)" % (p["number"], m.group(1)))
            m = None if chapters else RE_SECTION.match(text)
            if m and int(m.group(1)) == section_n + 1 and len(text) < 160 and not text.endswith((",", ";")):
                section_n = int(m.group(1))
                add(str(section_n), None, 1, m.group(2), m.group(1) + ".", p["number"])
                doc.headings.append(text)
                marks_by_unit[cur.id] += item["marks"]
                continue

            m = RE_ROMAN_ITEM.match(text) if items else None
            if m and section_n and last_child[str(section_n)] == (0, ""):
                sec = str(section_n)
                if last_item[sec] < len(ROMAN) and m.group(1) == ROMAN[last_item[sec]].lower():
                    last_item[sec] += 1
                    add("%s(%s)" % (sec, m.group(1)), sec, 2, m.group(2), "(%s)" % m.group(1), p["number"])
                    marks_by_unit[cur.id] += item["marks"]
                    continue

            if cur is None:
                doc.preamble.append(text)
                continue
            if RE_ITEM.match(text) or gap or not cur.text or (cur.level <= 1 and "\n" not in cur.text):
                cur.add_line(text)
            else:
                cur.text += " " + text
            marks_by_unit[cur.id] += item["marks"]

        last = p["items"][-1] if p["items"] else None
        open_table = (cur, last_table) if last is not None and last["kind"] == "table" and last_table is not None else None

        for note in p.get("footnotes", []):
            if not started:
                continue
            owner = None
            if note["mark"]:
                owner = next((u for u in reversed(doc.units) if note["mark"] in marks_by_unit.get(u.id, [])
                              and not any(f.mark == note["mark"] for f in u.footnotes)), None)
            if owner is None:
                owner = cur
                doc.notes.append("page %d: footnote %s has no marker in the text; attached to %s"
                                 % (p["number"], note["mark"] or "(unmarked)", cur.id if cur else "nothing"))
            if owner is not None:
                owner.footnotes.append(Footnote(mark=note["mark"], text=note["text"]))

    for t in doc.preamble[:10]:
        m = RE_UPDATED.search(t)
        if m:
            doc.version_label = m.group(1)
    for t in doc.preamble[:40]:
        if doc.number is None:
            m = RE_NUMBER_2026.search(t) or RE_NUMBER.search(t)
            if m:
                doc.number = m.group(1).replace(" ", "")
                d = RE_DATE.search(t[m.end():])
                if d:
                    doc.issued = _date(d.group(1).replace(",", ", ").replace(",  ", ", "))
        m = RE_SUBJECT.match(t)
        if m and doc.title is None:
            doc.title = m.group(1).strip()
    if doc.issued is None:
        for t in doc.preamble[:10]:
            d = RE_DATE.search(t)
            if d and _date(d.group(1)):
                doc.issued = _date(d.group(1))
                break
    if toc_sections:
        doc.stats["expected_sections"] = max(toc_sections)
    doc.stats.update({
        "units": len(doc.units),
        "pages": len(pages),
        "body_size": body_size,
        "furniture_lines_removed": removed,
        "sections": section_n,
        "parts": part_n,
        "annexures": annex_n,
        "letters": letter_n,
        "tables": sum(len(u.tables) for u in doc.units),
        "table_pieces_joined": tables_joined,
        "with_tables": sum(bool(u.tables) for u in doc.units),
        "with_footnotes": sum(bool(u.footnotes) for u in doc.units),
        "implied": [u.id for u in doc.units if u.marker_source == "implied"],
    })
    return doc
