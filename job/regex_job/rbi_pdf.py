"""Parse an RBI document published only as a PDF (procedural guidelines, system regulations) into numbered units.

RBI's Directions are web pages (rbi_html). Some of its rulebooks for the payment systems it runs are
PDFs only: they carry no circular number, a version table instead of an issue date, and one of two
layouts.

- chapters: "Chapter - 4" on a line of its own, its title on the next line, then clauses 4.1 and
  sub-clauses 4.1.1. Roman, lettered and bracketed items below that stay inside their clause.
- sections: "6. Membership", then items (i), lettered items (a) under them (or under the section
  when it has no roman items), giving ids like 6(ii)(a), the form RBI's Directions use. Double
  letters (aa) and anything else below stay inside their item.
- scheme: a scheme RBI administers (the Integrated Ombudsman Scheme): "CHAPTER II" and its title
  on the next line, clauses "4. Appointment and Tenure" (a title that wraps goes on), sub-clauses
  (1), lettered items (a) under them, giving ids like 3(1)(a), the form the scheme cites itself
  in ("clause 14(8)"). Roman items stay inside their lettered item. No running header and no
  version table: the title is the cover's first line, and the date the scheme is in force from
  comes from the instance's settings (valid_from).

Annexures ("Annex 4", "Annexure VIII-A") follow the body, each one unit with everything in it.

As in npci_pdf, a line starts a unit only when its number is the next one expected, so
cross-references and wrapped lines that begin with a number are not taken for headings. A clause
number RBI's layout ran into the end of the previous line ("... concerned.12.7 Any delay") is
split off when it is the next one expected. Running headers and footers, footnotes, tables and
superscript markers are handled by npci_pdf's layout helpers.

The document number is the running header without its version (RBI gives these rulebooks no
number, and amendments name them by title); the version comes from the cover and the issue date
from the version table's row for that version.
"""
import collections
import re

import pdfplumber

from .model import Footnote, ParsedDocument, Unit
from .normalise import key, squash
from .npci_pdf import _date, _read_pages, _split_footnotes, _strip_furniture

RE_CHAPTER = re.compile(r"^Chapter\s*[–\-]?\s*(\d{1,2})$", re.I)
RE_PART = re.compile(r"^CHAPTER\s+([IVXL]+)$")                  # scheme: "CHAPTER II", its title on the next line
RE_NUMBERED = re.compile(r"^\((\d{1,2})\)\s+(\S.*)$")
RE_ANNEX_BARE = re.compile(r"^Annex(?:ure)?$")
TITLE_GLUE = {"and", "of", "the", "for", "to", "or", "in", "on", "under", "with", "by", "a", "an"}     # a title that wraps after these goes on
RE_SECTION = re.compile(r"^(\d{1,2})\.\s+([A-Z][^.;:]{1,90})$")
RE_CLAUSE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.?\s+(\S.*)$")
RE_SUB = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{1,2})\.?\s+(\S.*)$")
RE_ROMAN = re.compile(r"^\(([ivxl]+)\)\s+(\S.*)$")
RE_LETTER = re.compile(r"^\(([a-z])\)\s+(\S.*)$")
RE_ANNEX = re.compile(r"^(?:Form\s+[A-Z]+-\w+\s+)?(Annex(?:ure)?)\s*[–\-]?\s*([0-9]{1,2}|[IVX]+(?:\s*-\s*[A-Z])?)$")
RE_ITEM = re.compile(r"^(\([a-z]{1,2}\)|[a-z]\.|\([ivxl]+\)|[ivxl]+\.|[IVX]+\.|[A-Z]\.|\d{1,2}\.|[•▪])\s")
RE_VERSION = re.compile(r"^Version\s+([\d.]+)$", re.I)
RE_HEADER_VERSION = re.compile(r"\s*[-–]?\s*v\s?\d+(\.\d+)*$", re.I)
ROMANS = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv", "xvi",
          "xvii", "xviii", "xix", "xx", "xxi", "xxii", "xxiii", "xxiv", "xxv", "xxvi", "xxvii", "xxviii", "xxix", "xxx"]


def _layout(pages):
    """chapters if a line is a bare chapter heading, else sections if "1. <Title>" is followed by "2. <Title>"."""
    lines = [i["text"] for p in pages for i in p["items"] if i["kind"] == "line"]
    if any(RE_CHAPTER.match(t) for t in lines):
        return "chapters"
    nums = [int(RE_SECTION.match(t).group(1)) for t in lines if RE_SECTION.match(t)]
    if 1 in nums and 2 in nums[nums.index(1):]:
        if any(RE_PART.match(t) for t in lines) and any(RE_NUMBERED.match(t) for t in lines):
            return "scheme"
        return "sections"
    raise ValueError("no chapter heading and no numbered sections found: not a layout this parser reads")


def _versions(rows):
    """Version table rows: {version: ISO date}. A row is a version number, then its date."""
    out = {}
    for r in rows:
        if len(r) >= 2 and re.fullmatch(r"\d+\.\d+", r[0] or "") and _date(r[1] or ""):
            out[r[0]] = _date(r[1])
    return out


def parse(path) -> ParsedDocument:
    with pdfplumber.open(path) as pdf:
        pages, body_size = _read_pages(pdf)
    doc = ParsedDocument(source="rbi")
    furniture, removed = _strip_furniture(pages)
    _split_footnotes(pages, body_size)
    layout = _layout(pages)
    for f in furniture:
        if RE_HEADER_VERSION.search(f) and re.search(r"[A-Za-z]{4}", f):
            doc.number = squash(RE_HEADER_VERSION.sub("", f))       # the running header: title and version
    versions = {}
    toc_chapters = set()
    source_chars = 0

    started = False
    section_n = 0
    cur = None
    heading = None
    annex = None                                # the annexure unit we are in, once past the body
    want_title = False                          # chapters: the line after "Chapter - 4" is its title
    last_clause, last_sub = {}, {}
    roman = letter = None                       # sections: the open (i) and (a) units, as (unit, ordinal)
    numbered = None                             # scheme: the open (1) unit, as (unit, ordinal)
    part = None                                 # scheme: the open "CHAPTER II", until its title line
    open_table = None
    tables_joined = 0
    marks_by_unit = collections.defaultdict(list)
    line_gap = body_size * 1.9

    def add(uid, parent, level, text, marker, page):
        nonlocal cur
        cur = Unit(id=uid, parent=parent, level=level, text=text, heading=heading, marker=marker, page=page)
        doc.units.append(cur)
        return cur

    def next_clause(a, b):
        return a == section_n and b == last_clause.get(a, 0) + 1

    def split_run_in(text):
        """A clause number run into the end of the previous sentence: the part before it, and the rest."""
        if layout != "chapters" or not section_n:
            return text, None
        b = last_clause.get(section_n, 0) + 1
        m = re.search(r"(?<=[.;:])\s*(%d\.%d)\s+(?=[A-Z])" % (section_n, b), text)
        if m and m.start() > 0:
            return text[:m.start()], text[m.end() - len(m.group(0)) + m.group(0).index(m.group(1)):]
        return text, None

    def body_line(text, item, page_no, gap):
        """One line of the body: a new unit, or text of the current one."""
        nonlocal section_n, heading, annex, want_title, roman, letter, numbered
        if layout == "scheme" and annex is None and RE_ANNEX_BARE.match(text) and doc.unit("Annex") is None:
            heading = "Annex"
            annex = add("Annex", None, 1, "", text, page_no)
            doc.headings.append(text)
            return
        m = RE_ANNEX.match(text)
        if m and len(text) < 40:
            label = "%s %s" % (m.group(1), re.sub(r"\s+", "", m.group(2)))
            if doc.unit(label) is None:
                heading = label
                annex = add(label, None, 1, squash(text[:m.start(1)]), label, page_no)    # "Form NEFT-1A" before the label
                doc.headings.append(text)
                return
        if annex is not None:
            line(text, item, gap)
            return
        if layout == "chapters":
            m = RE_CHAPTER.match(text)
            if m and int(m.group(1)) == section_n + 1:
                section_n = int(m.group(1))
                heading = text
                add(str(section_n), None, 1, "", "Chapter %d" % section_n, page_no)
                want_title = True
                return
            if want_title:
                want_title = False
                cur.text = text
                cur.heading = heading = "%s: %s" % (heading, text)
                doc.headings.append(heading)
                return
            m = RE_SUB.match(text)
            if m:
                a, b, c = (int(x) for x in m.groups()[:3])
                if a == section_n and b == last_clause.get(a) and c == last_sub.get((a, b), 0) + 1:
                    last_sub[(a, b)] = c
                    add("%d.%d.%d" % (a, b, c), "%d.%d" % (a, b), 3, m.group(4), "%d.%d.%d" % (a, b, c), page_no)
                    marks_by_unit[cur.id] += item["marks"]
                    return
            m = None if RE_SUB.match(text) else RE_CLAUSE.match(text)
            if m and next_clause(int(m.group(1)), int(m.group(2))):
                a, b = int(m.group(1)), int(m.group(2))
                last_clause[a] = b
                add("%d.%d" % (a, b), str(a), 2, m.group(3), "%d.%d" % (a, b), page_no)
                marks_by_unit[cur.id] += item["marks"]
                return
        else:
            m = RE_SECTION.match(text)
            if m and int(m.group(1)) == section_n + 1 and not text.endswith((",", ";")):
                section_n = int(m.group(1))
                heading = text
                add(str(section_n), None, 1, m.group(2), m.group(1) + ".", page_no)
                doc.headings.append(text)
                roman = letter = numbered = None
                return
            if layout == "scheme" and section_n:
                last_word = (cur.text.split() or [""])[-1]
                if (cur.id == str(section_n) and "\n" not in cur.text and not RE_NUMBERED.match(text)
                        and (text[:1].islower() or last_word in TITLE_GLUE)):
                    cur.text += " " + text                  # the clause title wraps onto a second line
                    cur.heading = heading = heading + " " + text
                    doc.headings[-1] = heading
                    return
                mn = RE_NUMBERED.match(text)
                if mn and int(mn.group(1)) == (numbered[1] + 1 if numbered else 1):
                    n = int(mn.group(1))
                    numbered = (add("%d(%d)" % (section_n, n), str(section_n), 2, mn.group(2), "(%d)" % n, page_no), n)
                    letter = None
                    marks_by_unit[cur.id] += item["marks"]
                    return
                ml = RE_LETTER.match(text)
                if ml and ord(ml.group(1)) - 96 == (letter[1] + 1 if letter else 1):
                    parent = numbered[0] if numbered else doc.unit(str(section_n))
                    n = ord(ml.group(1)) - 96
                    letter = (add("%s(%s)" % (parent.id, ml.group(1)), parent.id, parent.level + 1, ml.group(2),
                                  "(%s)" % ml.group(1), page_no), n)
                    marks_by_unit[cur.id] += item["marks"]
                    return
            elif section_n:
                ml, mr = RE_LETTER.match(text), RE_ROMAN.match(text)
                # (i), (v) and (x) are letters too: a letter list that expects one keeps it
                if ml and ord(ml.group(1)) - 96 == (letter[1] + 1 if letter else 1) and (letter or not mr or roman is None):
                    parent = roman[0].id if roman else str(section_n)
                    if not (letter is None and roman is None and ml.group(1) != "a"):
                        n = ord(ml.group(1)) - 96
                        letter = (add("%s(%s)" % (parent, ml.group(1)), parent, 3 if roman else 2, ml.group(2),
                                      "(%s)" % ml.group(1), page_no), n)
                        marks_by_unit[cur.id] += item["marks"]
                        return
                # a roman list nested in a lettered item directly under the section is text of that item
                if (mr and mr.group(1) in ROMANS and ROMANS.index(mr.group(1)) == (roman[1] if roman else 0)
                        and not (roman is None and letter is not None)):
                    n = ROMANS.index(mr.group(1)) + 1
                    roman = (add("%d(%s)" % (section_n, mr.group(1)), str(section_n), 2, mr.group(2),
                                 "(%s)" % mr.group(1), page_no), n)
                    letter = None
                    marks_by_unit[cur.id] += item["marks"]
                    return
        if cur is None:
            doc.excluded.append(["front matter", text])
            return
        line(text, item, gap)

    def line(text, item, gap):
        if RE_ITEM.match(text) or gap or not cur.text or (cur.level <= 1 and "\n" not in cur.text):
            cur.add_line(text)
        else:
            cur.text += " " + text
        marks_by_unit[cur.id] += item["marks"]

    for p in pages:
        first_item = True
        prev_bottom = None
        after_table = False
        last_was_table = None
        for item in p["items"]:
            if item["kind"] == "table":
                rows = item["rows"]
                if not started or cur is None:
                    versions.update(_versions(rows))
                    toc_chapters |= {int(m.group(1)) for r in rows for c in r[:1] if (m := RE_CHAPTER.match(c or ""))}
                    if any((c or "").strip().lower() in ("subject", "chapter") for c in rows[0]) and layout in ("sections", "scheme"):
                        toc_chapters |= {int(r[0]) for r in rows if (r[0] or "").isdigit()}
                    doc.excluded.append(["table before the body", "page %d, %d rows" % (p["number"], len(rows))])
                    first_item = False
                    continue
                source_chars += sum(len(key(c)) for r in rows for c in r)
                if first_item and open_table and open_table[0] is cur and len(rows[0]) == len(open_table[1][0]):
                    table = open_table[1]
                    if rows[0] == table[0]:
                        source_chars -= sum(len(key(c)) for c in rows[0])
                        rows = rows[1:]                      # header repeated on the new page
                    if rows and not rows[0][0] and table:
                        table[-1] = [squash(a + " " + b) for a, b in zip(table[-1], rows[0])]
                        rows = rows[1:]
                    table.extend(rows)
                    tables_joined += 1
                    last_was_table = table
                else:
                    cur.tables.append(rows)
                    last_was_table = rows
                first_item = False
                prev_bottom = None
                after_table = True
                continue

            text = item["text"]
            gap = after_table or (prev_bottom is not None and item["top"] - prev_bottom > line_gap - body_size)
            after_table = False
            prev_bottom = item["bottom"]
            last_was_table = None
            first_item = False

            if layout == "scheme" and annex is None:
                if RE_PART.match(text):
                    part = text                     # a chapter heading: kept as a heading, not a unit's text
                    doc.excluded.append(["chapter heading", text])
                    continue
                if part and part is not True:
                    doc.headings.append("%s: %s" % (part, text))
                    doc.excluded.append(["chapter heading", text])
                    part = True                     # its title may wrap onto more lines in capitals
                    continue
                if part is True and text.isupper() and not RE_SECTION.match(text):
                    doc.headings[-1] += " " + text
                    doc.excluded.append(["chapter heading", text])
                    continue
                part = None
                if started and set(text.strip()) <= set("* "):
                    continue                        # "*****" closing a chapter
            if not started:
                m = RE_VERSION.match(text)
                if m:
                    doc.version_label = m.group(1)
                if (layout == "chapters" and RE_CHAPTER.match(text) and text.strip()[-1:] == "1"
                        or layout in ("sections", "scheme") and RE_SECTION.match(text) and RE_SECTION.match(text).group(1) == "1"):
                    started = True
                else:
                    (doc.preamble if p["number"] == 1 else doc.excluded).append(
                        text if p["number"] == 1 else ["front matter", text])
                    continue
            source_chars += len(key(text)) + sum(len(key(m)) for m in item["marks"])
            text, rest = split_run_in(text)
            body_line(text, item, p["number"], gap)
            if rest:
                body_line(rest, {"marks": []}, p["number"], False)

        last = p["items"][-1] if p["items"] else None
        open_table = (cur, last_was_table) if last is not None and last["kind"] == "table" and last_was_table is not None else None

        for note in p["footnotes"]:
            if not started:
                continue
            source_chars += len(key(note["mark"] + note["text"]))
            owner = next((u for u in doc.units if note["mark"] and note["mark"] in marks_by_unit.get(u.id, []) and u.page <= p["number"]
                          and not any(f.mark == note["mark"] for f in u.footnotes)), None)
            if owner is None:
                owner = cur
                doc.notes.append("page %d: footnote has no marker in the text; attached to %s" % (p["number"], cur.id if cur else "nothing"))
            if owner is not None:
                owner.footnotes.append(Footnote(mark=note["mark"], text=note["text"]))

    if not started:
        raise ValueError("no start of the body found: no chapter 1 or section 1")
    cut = next((i for i, t in enumerate(doc.preamble) if RE_VERSION.match(t)), len(doc.preamble))
    if layout == "scheme":
        cut = 1                                                         # the cover's first line; a line on its purpose follows
    doc.title = squash(" ".join(doc.preamble[:cut])) or None          # the cover's lines above "Version 1.2"
    if doc.version_label and doc.version_label in versions:
        doc.issued = versions[doc.version_label]
    elif versions:
        doc.issued = max(versions.values())
        doc.notes.append("version %s is not in the version table; issued taken as its latest date" % doc.version_label)
    if doc.number is None:
        doc.number = doc.title
    if toc_chapters:
        doc.stats["expected_sections"] = max(toc_chapters)
    captured = sum(len(key(u.marker)) + len(key(u.text)) + sum(len(key(c)) for t in u.tables for r in t for c in r)
                   + sum(len(key(f.mark + f.text)) for f in u.footnotes) for u in doc.units)
    captured += sum(len(key(m)) for marks in marks_by_unit.values() for m in marks)
    doc.stats.update({
        "layout": layout,
        "units": len(doc.units),
        "pages": len(pages),
        "body_size": body_size,
        "furniture_lines_removed": removed,
        "tables": sum(len(u.tables) for u in doc.units),
        "table_pieces_joined": tables_joined,
        "with_tables": sum(bool(u.tables) for u in doc.units),
        "with_footnotes": sum(bool(u.footnotes) for u in doc.units),
        "versions": versions,
    })
    doc.stats["source_key_chars"], doc.stats["captured_key_chars"] = source_chars, captured
    return doc
