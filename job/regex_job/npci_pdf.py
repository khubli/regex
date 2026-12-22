"""Parse an NPCI consolidated circular PDF into numbered clauses.

Numbering: parts (PART II), sections (12), clauses (12.8), sub-clauses (12.9.1)
and annexures (A). Sections are numbered through the whole document. Lettered and
roman items below sub-clause level stay inside their clause.

Misprints are kept as printed, never corrected:
- a part numeral used twice (a second PART IV) gets the id "PART IV-2";
- clauses numbered for the next section, printed before that section's own heading
  (8.1 under "7."), keep their number and hang under the section they are printed in.

A line is taken as the start of a clause only when its number is the next one
expected. Table rows and wrapped lines often begin with something that looks like
a number, so the pattern alone is not trusted.

Layout data does three jobs that plain text cannot:
- tables are found by position, lifted out of the text and stored as rows and
  cells; a table running over a page break is joined;
- footnotes and their markers are told apart from body text by character size;
- page headers and footers are recognised because they repeat on most pages.
"""
import collections
import datetime
import re
import statistics

import pdfplumber

from .model import Footnote, ParsedDocument, Unit
from .normalise import key, squash

RE_PART = re.compile(r"^PART\s+([IVX]+)\b\s*[:\-–]?\s*(.*)$", re.I)
RE_SECTION = re.compile(r"^(\d{1,2})\.\s*([A-Za-z].*)$")
RE_CLAUSE = re.compile(r"^(\d{1,2})\.(\d{1,2})\s+(\S.*)$")
RE_SUB = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{1,2})\s+(\S.*)$")
RE_ANNEX = re.compile(r"^Annexure\s+([A-Z])\s*[–\-:]\s*(.*)$", re.I)
RE_LEADER = re.compile(r"^(.*?)\s*\.{5,}\s*(\d+)$")
RE_ITEM = re.compile(r"^(\([a-z]\)|[a-z]\)|\([ivx]+\)|[ivx]+[.)]|[•▪])\s")
RE_VERSION = re.compile(r"^Version\s+([\d.]+)$", re.I)
RE_MARK = re.compile(r"^[0-9*#†‡]$")
RE_DOC_NUMBER = re.compile(r"^[A-Z]+(\s*/\s*[A-Z0-9]+){2,}$")


def _in(obj, box):
    x0, top, x1, bottom = box
    cx, cy = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
    return x0 <= cx <= x1 and top <= cy <= bottom


def _clean_table(rows):
    """Fallback: cells as squashed text; columns empty in every row are dropped."""
    rows = [[squash(c or "") for c in r] for r in rows]
    if not rows:
        return rows
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    keep = [i for i in range(width) if any(r[i] for r in rows)]
    rows = [[r[i] for i in keep] for r in rows]
    return [r for r in rows if any(r)]


def _table_rows(table):
    """Rows and cells of a table, rebuilt from cell positions.

    A shaded header is drawn as several small rectangles, so the raw grid has
    sliver columns and a header cell split over two raw rows. The real columns are
    taken from the rows whose cells tile the table's width with no slivers (the
    body rows); every piece of text then goes to the column that contains it, and
    a raw row lying inside the height of the row above is folded into it.
    """
    texts = table.extract()
    x0, _, x1, _ = table.bbox
    patterns = collections.Counter()
    for row in table.rows:
        spans = [(c[0], c[2]) for c in row.cells if c]
        if spans and min(b - a for a, b in spans) >= 10 and sum(b - a for a, b in spans) >= 0.97 * (x1 - x0):
            patterns[tuple((round(a), round(b)) for a, b in spans)] += 1
    if not patterns:
        return _clean_table(texts)
    columns = max(patterns.items(), key=lambda kv: (kv[1], len(kv[0])))[0]

    def column_of(cell):
        cx = (cell[0] + cell[2]) / 2
        for i, (a, b) in enumerate(columns):
            if a <= cx <= b:
                return i
        return min(range(len(columns)), key=lambda i: abs((columns[i][0] + columns[i][1]) / 2 - cx))

    out, extents = [], []
    for row, text_row in zip(table.rows, texts):
        cells = [(c, squash(t or "")) for c, t in zip(row.cells, text_row) if c]
        if not cells:
            continue
        top, bottom = min(c[1] for c, _ in cells), max(c[3] for c, _ in cells)
        if extents and top >= extents[-1][0] - 0.5 and bottom <= extents[-1][1] + 0.5:
            target = out[-1]                         # a fragment of the row above
        else:
            target = [""] * len(columns)
            out.append(target)
            extents.append((top, bottom))
        for c, t in cells:
            if t:
                i = column_of(c)
                target[i] = squash(target[i] + " " + t)
    return [r for r in out if any(r)]


def _within(inner, outer):
    return (inner[0] >= outer[0] - 1 and inner[1] >= outer[1] - 1 and inner[2] <= outer[2] + 1 and inner[3] <= outer[3] + 1)


def _rise(page, x, top):
    """How far up the ruled line at x runs on from top, piece by piece."""
    pieces = [(e["top"], e["bottom"]) for e in page.edges if e["orientation"] == "v" and abs(e["x0"] - x) <= 1.5]
    y, moved = top, True
    while moved:
        moved = False
        for a, b in pieces:
            if a < y - 0.1 and b >= y - 1:
                y, moved = a, True
    return y


def _find_tables(page):
    """The page's tables, without the frames some cells are drawn with, and with a first row that has no top border.

    A row carried over from the previous page is ruled at the sides only; the grid then starts one row too low."""
    tables = page.find_tables()
    tables = [t for t in tables if not any(o is not t and _within(t.bbox, o.bbox) for o in tables)]
    tables.sort(key=lambda t: t.bbox[1])
    if tables:
        x0, top, x1, bottom = tables[0].bbox
        start = max(_rise(page, x0, top), _rise(page, x1, top))
        if top - start >= 8:
            part = page.crop((0, max(0, start - 1), page.width, min(page.height, bottom + 1)))
            again = part.find_tables({"explicit_horizontal_lines": [start]})
            again = [t for t in again if _within(tables[0].bbox, t.bbox)]
            if again and len(again[0].rows) > len(tables[0].rows):
                tables[0] = again[0]
    return tables


def _is_raised(char, chars):
    """A footnote marker is smaller than the text it sits next to, not just small."""
    cy = (char["top"] + char["bottom"]) / 2
    near = [c["size"] for c in chars if c is not char and c["text"].strip()
            and c["top"] - 4 <= cy <= c["bottom"] + 4 and abs(c["x0"] - char["x0"]) < 40]
    return bool(near) and max(near) >= char["size"] * 1.2


def _read_pages(pdf):
    """Per page: lines and tables in reading order, plus superscript marks."""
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
        tables = [] if number == 1 else _find_tables(page)   # the cover page is laid out as a table; read it as text
        boxes = [t.bbox for t in tables]
        sup = [c for c in page.chars if RE_MARK.match(c["text"]) and c["size"] < body_size * 0.75
               and not any(_in(c, b) for b in boxes) and _is_raised(c, page.chars)]
        sup_ids = {id(c) for c in sup}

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
            marks = [c["text"] for c in sup if ln["top"] - 4 <= (c["top"] + c["bottom"]) / 2 <= ln["bottom"] + 1
                     and ln["x0"] - 12 <= c["x0"] <= ln["x1"] + 12]
            lead = bool(marks) and any(c["x0"] < ln["x0"] for c in sup if c["text"] in marks)
            items.append({"kind": "line", "text": text, "top": ln["top"], "bottom": ln["bottom"], "size": size,
                          "marks": marks, "lead_mark": lead})
        for t in tables:
            rows = _table_rows(t)
            if rows:
                items.append({"kind": "table", "rows": rows, "top": t.bbox[1], "bottom": t.bbox[3]})
        items.sort(key=lambda i: i["top"])
        pages.append({"number": number, "items": items, "height": page.height})
    return pages, body_size


def _strip_furniture(pages):
    """Drop lines that repeat, digits aside, on most pages: running headers and footers."""
    seen = collections.Counter()
    for p in pages:
        for k in {re.sub(r"\d+", "#", i["text"]) for i in p["items"] if i["kind"] == "line"}:
            seen[k] += 1
    need = max(3, int(len(pages) * 0.6))
    furniture = {k for k, n in seen.items() if n >= need}
    samples = {}
    removed = 0
    for p in pages:
        kept = []
        for i in p["items"]:
            if i["kind"] == "line" and re.sub(r"\d+", "#", i["text"]) in furniture:
                removed += 1
                samples.setdefault(re.sub(r"\d+", "#", i["text"]), i["text"])
                continue
            kept.append(i)
        p["items"] = kept
    return list(samples.values()), removed


def _split_footnotes(pages, body_size):
    """Small-print lines below the last body-size line of a page are footnotes.

    So is a body-size line that opens with a raised mark also standing in the text above it on the page,
    and the lines after it: some notes are set at the size of the text they annotate."""
    for p in pages:
        lines = [i for i in p["items"] if i["kind"] == "line"]
        for n, i in enumerate(lines):
            if i["lead_mark"] and i["size"] >= body_size - 1.5 and any(i["marks"][0] in j["marks"] for j in lines[:n]):
                for j in lines[n:]:
                    j["size"] = 0                        # below the text, whatever it is set in
                break
        body_bottom = max([i["bottom"] for i in p["items"] if i["kind"] == "table" or i["size"] >= body_size - 1.5] or [0])
        notes, cur = [], None
        for i in lines:
            if i["size"] < body_size - 1.5 and i["top"] >= body_bottom:
                if i["lead_mark"] or cur is None:
                    cur = {"mark": i["marks"][0] if i["marks"] else "", "text": i["text"]}
                    notes.append(cur)
                else:
                    cur["text"] += " " + i["text"]
                i["footnote"] = True
        p["footnotes"] = notes
        p["items"] = [i for i in p["items"] if not i.get("footnote")]


def _section_headings(pages):
    """Where each section heading named by the contents is printed: {number: position of the line}. Numbers the lines too."""
    named, at, seq = {}, {}, 0
    for p in pages:
        for i in p["items"]:
            i["seq"] = seq = seq + 1
            if i["kind"] != "line":
                continue
            lead = RE_LEADER.match(i["text"])
            m = RE_SECTION.match(squash(lead.group(1)) if lead else i["text"])
            if m and lead:
                named[int(m.group(1))] = key(m.group(2))
            elif m and named.get(int(m.group(1))) == key(m.group(2)):
                at[int(m.group(1))] = seq
    return at


def _date(text):
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", squash(text))
    for fmt in ("%d %B %Y", "%B %d, %Y", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse(path) -> ParsedDocument:
    with pdfplumber.open(path) as pdf:
        pages, body_size = _read_pages(pdf)
    doc = ParsedDocument(source="npci")
    furniture, removed = _strip_furniture(pages)
    _split_footnotes(pages, body_size)
    heading_at = _section_headings(pages)
    for f in furniture:
        if RE_DOC_NUMBER.match(f):
            doc.number = re.sub(r"\s*/\s*", "/", f)     # the running header carries the document number

    part = None
    section = clause = cur = None
    section_n = 0
    last_clause, last_sub, early_clause = {}, {}, {}
    started = False
    prev_bottom = None
    line_gap = body_size * 1.9
    open_table = None           # (unit, table) last table of the previous page, if it ended the page
    tables_joined = 0
    marks_by_unit = collections.defaultdict(list)

    def part_id(numeral, taken):
        uid, n = "PART " + numeral.upper(), 2
        while uid in taken:
            uid, n = "PART %s-%d" % (numeral.upper(), n), n + 1
        return uid

    def add(uid, parent, level, text, marker, page, source="printed"):
        nonlocal cur
        cur = Unit(id=uid, parent=parent, level=level, text=text, heading=part, marker=marker,
                   marker_source=source, page=page)
        doc.units.append(cur)
        return cur

    for p in pages:
        first_item = True
        prev_bottom = None
        after_table = False
        last_was_table = None
        for item in p["items"]:
            if item["kind"] == "table":
                rows = item["rows"]
                if not started or cur is None:
                    doc.excluded.append(["table before the body", "page %d, %d rows" % (p["number"], len(rows))])
                    first_item = False
                    continue
                if first_item and open_table and open_table[0] is cur and len(rows[0]) == len(open_table[1][0]):
                    table = open_table[1]
                    if rows[0] == table[0]:
                        rows = rows[1:]                      # header repeated on the new page
                    if rows and not rows[0][0] and table:
                        # a row split by the page break: its first cell is empty on the second page
                        table[-1] = [squash(a + " " + b) for a, b in zip(table[-1], rows[0])]
                        rows = rows[1:]
                    table.extend(rows)
                    tables_joined += 1
                    last_was_table = table
                else:
                    cur.tables.append(rows)
                    last_was_table = rows
                first_item = False
                prev_bottom = None                       # whatever follows a table starts a new line
                after_table = True
                continue

            text = item["text"]
            gap = after_table or (prev_bottom is not None and item["top"] - prev_bottom > line_gap - body_size)
            after_table = False
            prev_bottom = item["bottom"]
            last_was_table = None
            first_item = False

            m = RE_LEADER.match(text)
            if m and not started or (m and RE_LEADER.match(text) and re.search(r"\.{5,}", text)):
                title, page_no = squash(m.group(1)), int(m.group(2))
                s = RE_SECTION.match(title)
                a = RE_ANNEX.match(title)
                if s:
                    doc.contents[s.group(1)] = (s.group(2), page_no)
                elif a:
                    doc.contents[a.group(1).upper()] = (a.group(2), page_no)
                elif RE_PART.match(title):
                    pm = RE_PART.match(title)
                    doc.contents[part_id(pm.group(1), doc.contents)] = (title, page_no)
                continue

            if not started:
                if RE_PART.match(text):
                    started = True
                else:
                    if p["number"] == 1:
                        doc.preamble.append(text)
                    else:
                        doc.excluded.append(["front matter", text])
                    continue

            m = RE_PART.match(text)
            if m and len(text) < 100:
                part = text
                section = clause = None
                add(part_id(m.group(1), {u.id for u in doc.units}), None, 0, text, "PART " + m.group(1).upper(), p["number"])
                doc.headings.append(text)
                continue
            m = RE_ANNEX.match(text)
            letter = m.group(1).upper() if m else None
            if m and doc.unit(letter) is None:
                part = "Annexure " + letter
                section = clause = None
                add(letter, None, 1, m.group(2), "Annexure " + letter, p["number"])
                doc.headings.append(text)
                continue
            if part and part.startswith("Annexure"):
                if RE_ITEM.match(text) or gap or "\n" not in cur.text:
                    cur.add_line(text)
                else:
                    cur.text += " " + text
                marks_by_unit[cur.id] += item["marks"]
                continue

            m = RE_SUB.match(text)
            if m:
                a, b, c = (int(x) for x in m.groups()[:3])
                if a == section_n and b == last_clause.get(a) and c == last_sub.get((a, b), 0) + 1:
                    last_sub[(a, b)] = c
                    add("%d.%d.%d" % (a, b, c), "%d.%d" % (a, b), 3, m.group(4), "%d.%d.%d" % (a, b, c), p["number"])
                    marks_by_unit[cur.id] += item["marks"]
                    continue
                doc.notes.append("page %d: looks like a sub-clause number but is out of sequence" % p["number"])
            m = None if RE_SUB.match(text) else RE_CLAUSE.match(text)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                if a == section_n + 1 and heading_at.get(a, 0) > item["seq"] and b == early_clause.get(a, 0) + 1:
                    # numbered for the next section, whose heading is still to come
                    early_clause[a] = b
                    add("%d.%d" % (a, b), str(section_n), 2, m.group(3), "%d.%d" % (a, b), p["number"])
                    marks_by_unit[cur.id] += item["marks"]
                    doc.notes.append("page %d: clause %d.%d is printed under section %d" % (p["number"], a, b, section_n))
                    continue
                if (a == section_n and b == last_clause.get(a, 0) + 1) or (a == section_n + 1 and b == 1):
                    if a == section_n + 1:
                        # a section whose clauses start with no heading line of its own
                        section_n = a
                        add(str(a), None, 1, "", "", p["number"], "implied")
                    last_clause[a] = b
                    add("%d.%d" % (a, b), str(a), 2, m.group(3), "%d.%d" % (a, b), p["number"])
                    marks_by_unit[cur.id] += item["marks"]
                    continue
                doc.notes.append("page %d: looks like a clause number but is out of sequence" % p["number"])
            m = RE_SECTION.match(text)
            if m and int(m.group(1)) == section_n + 1 and len(text) < 110 and not text.endswith((",", ";")):
                section_n = int(m.group(1))
                add(str(section_n), None, 1, m.group(2), m.group(1) + ".", p["number"])
                doc.headings.append(text)
                continue

            if cur is None:
                doc.preamble.append(text)
                continue
            # a new line of the unit: a list item or a paragraph break; otherwise a wrapped line
            if RE_ITEM.match(text) or gap or not cur.text or (cur.level <= 1 and "\n" not in cur.text):
                cur.add_line(text)
            else:
                cur.text += " " + text
            marks_by_unit[cur.id] += item["marks"]

        last = p["items"][-1] if p["items"] else None
        open_table = (cur, last_was_table) if last is not None and last["kind"] == "table" and last_was_table is not None else None

        for note in p["footnotes"]:
            owner = next((u for u in doc.units if note["mark"] and note["mark"] in marks_by_unit.get(u.id, []) and u.page <= p["number"]
                          and not any(f.mark == note["mark"] for f in u.footnotes)), None)
            if owner is None:
                owner = cur
                doc.notes.append("page %d: footnote has no marker in the text; attached to %s" % (p["number"], cur.id if cur else "nothing"))
            if owner is not None:
                owner.footnotes.append(Footnote(mark=note["mark"], text=note["text"]))

    # cover page: title is the longest non-number line, then version and date of issue
    cover = [t for t in doc.preamble]
    for t in cover:
        m = RE_VERSION.match(t)
        if m:
            doc.version_label = m.group(1)
        if _date(t):
            doc.issued = _date(t)
    titles = [t for t in cover if not RE_VERSION.match(t) and not _date(t) and not re.match(r"(?i)^date of", t)]
    if titles:
        doc.title = titles[0]
    doc.stats = {
        "units": len(doc.units),
        "pages": len(pages),
        "body_size": body_size,
        "furniture_lines_removed": removed,
        "tables": sum(len(u.tables) for u in doc.units),
        "table_pieces_joined": tables_joined,
        "with_tables": sum(bool(u.tables) for u in doc.units),
        "with_footnotes": sum(bool(u.footnotes) for u in doc.units),
        "implied_sections": [u.id for u in doc.units if u.marker_source == "implied"],
    }
    return doc
