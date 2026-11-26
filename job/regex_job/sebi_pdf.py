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
RE_PARA = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){1,3})(\s?\.)?(?:\s+(\S.*))?$")
RE_ANNEX = re.compile(r"^Annexure\s*[-–]?\s*(\d{1,3})\s*(?:[-–:]\s*(\S.*))?$", re.I)
RE_APPENDIX = re.compile(r"^(APPENDIX|Appendix)\b\s*[-–:]?\s*(.*)$")
RE_TOC = re.compile(r"^(TABLE OF CONTENTS|CONTENTS|INDEX)$", re.I)
RE_TOC_SECTION = re.compile(r"^(\d{1,3})\.\s+\S")
RE_ITEM = re.compile(r"^(\([a-z]{1,3}\)|[a-z]{1,2}[.)]|\([ivx]+\)|[ivx]+[.)]|[•▪●➢-])\s")
RE_TAIL_ITEM = re.compile(r"^\d{1,3}[.)]\s")
RE_NUMBER = re.compile(r"\b([A-Z]{2,6}(?:/[A-Za-z0-9\-]+){3,})\b")
RE_SUBJECT = re.compile(r"^Subject\s*:\s*(.+)$", re.I)
RE_DATE = re.compile(r"([A-Z][a-z]+ \d{1,2}, \d{4}|\d{1,2}(?:st|nd|rd|th)? [A-Z][a-z]+,? \d{4})")
RE_NOTE_LEAD = re.compile(r"^(\d{1,3})\s+(\S.*)$")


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
    rows = [[c for c in r if c and c.strip()] for r in table.extract()]
    rows = [r for r in rows if r]
    if not rows:
        return False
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


def _split_footnotes(pages, body_size):
    """Small-print lines below the last body-size line or table of a page are footnotes."""
    for p in pages:
        body_bottom = max([i["bottom"] for i in p["items"] if i["kind"] == "table" or i["size"] >= body_size - 1.5] or [0])
        notes, cur = [], None
        for i in p["items"]:
            if i["kind"] != "line" or i["size"] >= body_size - 1.5 or i["top"] < body_bottom:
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
    """The part I heading that the body starts with: the one followed by section 1 and then paragraph 1.1.

    The contents pages repeat the part headings (as text or inside a table), and the covering
    letter has roman paragraphs of its own, so the first match is not trusted.
    """
    lines = [i for p in pages for i in p["items"] if i["kind"] == "line"]
    for n, i in enumerate(lines):
        m = RE_PART.match(i["text"])
        if not (m and m.group(1) == "I"):
            continue
        nxt = [x["text"] for x in lines[n + 1:n + 12]]
        sec = next((k for k, t in enumerate(nxt[:6]) if RE_SECTION.match(t) and RE_SECTION.match(t).group(1) == "1"), None)
        if sec is not None and any(re.match(r"^1\.1\b", t) for t in nxt[sec + 1:sec + 5]):
            return id(i)
    return None


def parse(path) -> ParsedDocument:
    with pdfplumber.open(path) as pdf:
        pages, body_size = _read_pages(pdf)
    doc = ParsedDocument(source="sebi")
    _, removed = _strip_furniture(pages)
    _split_footnotes(pages, body_size)

    body_start = _find_body_start(pages)
    if body_start is None:
        raise ValueError("no start of the body found: no part I heading followed by section 1 and paragraph 1.1")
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
    last_child = collections.defaultdict(int)      # parent id -> last child number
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
        """Open paragraph nums if it is the next one expected; returns True if it did."""
        nonlocal section_n
        if nums[0] == section_n + 1 and all(n == 1 for n in nums[1:]):
            implied_from = 0                       # a section whose paragraphs start with no heading line
        elif nums[0] == section_n:
            implied_from = None
            for i in range(1, len(nums)):
                pid = ".".join(map(str, nums[:i]))
                uid = ".".join(map(str, nums[:i + 1]))
                if uid in units:
                    if last_child[pid] != nums[i]:
                        return False               # an earlier paragraph: a cross-reference
                    continue
                if nums[i] != last_child[pid] + 1 or any(n != 1 for n in nums[i + 1:]):
                    return False
                implied_from = i
                break
            if implied_from is None:
                return False                       # already open
        else:
            return False
        if implied_from == 0:
            section_n = nums[0]
            add(str(section_n), None, 1, "", "", page, "implied")
            implied_from = 1
        for i in range(implied_from, len(nums)):
            pid = ".".join(map(str, nums[:i]))
            uid = ".".join(map(str, nums[:i + 1]))
            last_child[pid] = nums[i]
            last = i == len(nums) - 1
            add(uid, pid, i + 1, rest if last else "", uid if last else "", page, "printed" if last else "implied")
        return True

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
                            if s:
                                toc_sections.add(int(s.group(1)))
                    doc.excluded.append(["table before the body", "page %d, %d rows" % (p["number"], len(rows))])
                    first_item = False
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
                        s = RE_TOC_SECTION.match(text)
                        if s:
                            toc_sections.add(int(s.group(1)))
                        doc.excluded.append(["table of contents", text])
                    else:
                        doc.preamble.append(text)
                    continue

            m = RE_PART.match(text)
            if m and tail is None and m.group(1) == ROMAN[part_n] and len(text) < 120:
                part_n += 1
                part = text
                add("PART " + m.group(1), None, 0, text, m.group(1) + ".", p["number"])
                doc.headings.append(text)
                continue
            m = RE_ANNEX.match(text)
            if m and int(m.group(1)) == annex_n + 1 and (not toc_sections or section_n >= max(toc_sections)):
                annex_n += 1
                tail = "annexure"
                part = "Annexure-%d" % annex_n
                add(part, None, 1, m.group(2) or text, text.split(m.group(1))[0] + m.group(1), p["number"])
                doc.headings.append(text)
                continue
            m = RE_APPENDIX.match(text)
            if m and "Appendix" not in units and (not toc_sections or section_n >= max(toc_sections)) and len(text) < 120:
                tail = "appendix"
                part = "Appendix"
                add("Appendix", None, 1, m.group(2) or text, m.group(1), p["number"])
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
                if dotted or not rest[:1].islower():
                    nums = [int(x) for x in m.group(1).split(".")]
                    if try_para(nums, rest, p["number"]):
                        marks_by_unit[cur.id] += item["marks"]
                        continue
                    doc.notes.append("page %d: a paragraph number out of sequence (%s)" % (p["number"], m.group(1)))
            m = RE_SECTION.match(text)
            if m and int(m.group(1)) == section_n + 1 and len(text) < 160 and not text.endswith((",", ";")):
                section_n = int(m.group(1))
                add(str(section_n), None, 1, m.group(2), m.group(1) + ".", p["number"])
                doc.headings.append(text)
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

    for t in doc.preamble[:40]:
        if doc.number is None:
            m = RE_NUMBER.search(t)
            if m:
                doc.number = m.group(1)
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
        "tables": sum(len(u.tables) for u in doc.units),
        "table_pieces_joined": tables_joined,
        "with_tables": sum(bool(u.tables) for u in doc.units),
        "with_footnotes": sum(bool(u.footnotes) for u in doc.units),
        "implied": [u.id for u in doc.units if u.marker_source == "implied"],
    })
    return doc
