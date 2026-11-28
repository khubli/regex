"""Read one newly listed circular: get its number, date and text, ready for drafting.

    RBI   a notification page (HTML). The body cell is turned into plain lines: footnote
          markers become [^n], ordered lists get their position numbers, table rows become
          | cell | cell |. The circular number and date are read from the lines above the
          body, as the Master Direction parser does.
    NPCI  a circular PDF. The text layer is read with pdfplumber. Recent NPCI circulars are
          scanned images with no text layer; then text is empty and the drafting step gives
          the model the PDF itself to read.

Nothing here is written anywhere; the caller stores the original first.
"""
import datetime
import re

import bs4

from .checks import ROMAN
from .normalise import squash
from .rbi_html import RE_NUMBER, _date

MIN_TEXT = 400          # fewer characters than this from a PDF means it is a scan


def _lines_from_html(body) -> list[str]:
    """The body cell's direct children as plain lines (the page is a flat run, as spike 4 found)."""
    lines = []
    for el in body.children:
        name = getattr(el, "name", None)
        if name is None:
            if squash(str(el)):
                lines.append(squash(str(el)))
            continue
        copy = bs4.BeautifulSoup(str(el), "lxml").find(name)
        for s in copy.find_all("sup"):
            s.replace_with("[^%s]" % squash(s.get_text()))
        if name in ("ol", "ul"):
            kind = el.get("type", "1")
            for i, li in enumerate(copy.find_all("li", recursive=False)):
                mark = ROMAN[i] if kind == "i" and i < len(ROMAN) else chr(97 + i) if kind == "a" else str(i + 1)
                lines.append(("(%s) " % mark if name == "ol" else "- ") + squash(li.get_text(" ")))
        elif name == "table":
            for tr in copy.find_all("tr"):
                cells = [squash(c.get_text(" ")) for c in tr.find_all(["td", "th"])]
                if any(cells):
                    lines.append("| " + " | ".join(cells) + " |")
        else:
            t = squash(copy.get_text(" "))
            if t:
                lines.append(("[footnote] " if "footnote" in (el.get("class") or []) else "") + t)
    return lines


def rbi_notification(page: bytes | str) -> dict:
    """number, issued, title and text of an RBI notification page."""
    soup = bs4.BeautifulSoup(page, "lxml")
    for s in soup(["script", "style", "noscript"]):
        s.decompose()
    cells = soup.find_all("td")
    body = max(cells, key=lambda t: len(t.find_all("p", recursive=False)), default=None) if cells else None
    if body is None or len(body.find_all("p", recursive=False)) < 3:
        raise ValueError("no notification body found on the page")
    lines = _lines_from_html(body)
    number = issued = title = None
    for line in lines[:15]:
        if number is None and RE_NUMBER.search(line):
            number = RE_NUMBER.search(line).group(0)
        if issued is None and _date(line):
            issued = _date(line)
    head = body.find("p", class_="head")
    if head:
        title = squash(head.get_text(" "))
    text = "\n".join(lines)
    if len(text) < 200:
        raise ValueError("notification body is too short to be the real page")
    return {"number": number, "issued": issued, "title": title, "text": text}


def pdf_text(path) -> str:
    """The PDF's text layer, page by page; empty or nearly empty for a scan."""
    import pdfplumber
    out = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            t = page.extract_text() or ""
            if t.strip():
                out.append("[page %d]\n%s" % (i, t.strip()))
    text = "\n\n".join(out)
    return text if len(re.sub(r"\s", "", text)) >= MIN_TEXT else ""


def today_in_india() -> str:
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)).date().isoformat()


RE_SEBI_NUMBER = re.compile(r"\b((?:SEBI|HSB)/HO/[A-Za-z0-9\-]+(?:/[A-Za-z0-9\-]+){2,})")
# The numbering SEBI moved to in 2026: HO/12/34/(56)2026-MIRSD-POD1, HO/21/43/65(7)2026-MRD-POD2/I/10001/2026,
# HO/(123)2026-MRD-POD1/I/10002/2026: HO/, an optional two numbers, then (n)YEAR-department.
# No regulator prefix, so the samples use the same shape.
RE_SEBI_NUMBER_2026 = re.compile(r"(?<![\w/])(HO/(?:\d+/\d+/)?[A-Za-z0-9()\-]*\(\d+\)20\d\d-[A-Za-z0-9()\-]+(?:/[A-Za-z0-9()\-]+)*)")
RE_LONG_DATE = re.compile(r"\b([A-Z][a-z]+ \d{1,2}, \d{4})\b")


def _sebi_number(m) -> str:
    n = m.group(1).rstrip("/-")
    while n.endswith(")") and n.count(")") > n.count("("):
        n = n[:-1]
    return n


def sebi_circular(text: str) -> dict:
    """A SEBI circular's number and issue date, from the first lines of its PDF text.

    The number is printed at the top (SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2026/123, or since 2026
    HO/12/34/(56)2026-MIRSD-POD1), with the date on the same line or the next. A circular in the
    2026 numbering often cites an older SEBI/HO/... circular near the top, so a number in the new
    numbering wins over one in the old; within one numbering the first wins. HSB is the invented
    regulator of the samples.
    """
    head = [ln.strip() for ln in text.splitlines() if ln.strip()][:15]
    for pattern in (RE_SEBI_NUMBER_2026, RE_SEBI_NUMBER):
        for n, ln in enumerate(head):
            m = pattern.search(ln)
            if m:
                rest = " ".join([ln[m.end():]] + head[n + 1:n + 3])
                d = RE_LONG_DATE.search(rest)
                issued = None
                if d:
                    try:
                        issued = datetime.datetime.strptime(d.group(1), "%B %d, %Y").date().isoformat()
                    except ValueError:
                        issued = None
                return {"number": _sebi_number(m), "issued": issued}
    return {"number": None, "issued": None}
