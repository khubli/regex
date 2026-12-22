"""Source adapters for the nightly reader: list what a regulator has published, and fetch it.

Each list parser returns Items and checks the shape of what it read: a list page or
response that no longer looks as expected raises SourceError, so a site redesign fails
the run instead of reading as "nothing new".

    RBI   the notifications index (HTML): date header rows, then one row per notification
          with a link to its page (NotificationUser.aspx?Id=N) and its PDF. Keyed on Id.
          The circular number is not on the index; it is read from the notification page.
          RBI's list of amendment Directions (Fs_AmendmentDirections.aspx) has the same shape
          and reaches back further: the reader checks it against the loaded baselines.
    NPCI  the JSON endpoint behind the UPI circulars page, by year. Roughly newest first,
          can repeat a circular, carries no dates. Keyed on the OC number parsed from the
          title plus the file path, never on list position or the list's ids.
    SEBI  the circulars and master circulars listings (HTML, 25 newest a page): one row per
          circular with its date and a link to its page (/legal/<kind>/<mon-yyyy>/<slug>_<id>.html).
          Keyed on the id at the end of the link. The page embeds the PDF; its number is read
          from the PDF. The RSS feed was empty when spike 6 looked (20 Nov 2026). Since 9 Dec 2026
          a row can link straight to the PDF (/sebi_data/commondocs/<mon-yyyy>/<name>.pdf), with
          no page and no id: keyed on that path. A dated row with any other link fails the list.
    FIU-IND  two pages (HTML): What's New, by month, and Downloads, which holds guidelines What's New can
          leave out. Each document is a link straight to a PDF, keyed on its file name, which usually ends
          in its date (VDASP15092025.pdf); a document on both pages is one item.

The Fetcher is polite: one attempt per URL, a fixed delay between requests, an honest
user agent, and status and timing logged for every request. The one retry allowed is
for NPCI: a timeout or 5xx is tried once more after a fixed delay of at least a minute.
A 4xx, a block page or a second failure raises FetchError.
"""
import dataclasses
import datetime
import html as htmllib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import bs4

USER_AGENT = "regex-reader/0.1 (regulator explorer; private, one low-volume read a night)"
RBI_INDEX = "https://www.rbi.org.in/Scripts/NotificationUser.aspx"
RBI_AMENDMENTS = "https://www.rbi.org.in/Scripts/Fs_AmendmentDirections.aspx"
NPCI_LIST = "https://www.npci.org.in/api/circulars/upi?year={year}&sortBy=desc&size=100"
NPCI_FILES = "https://www.npci.org.in"
SEBI_LISTS = {"circulars": "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=7&smid=0",
              "master-circulars": "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=6&smid=0"}
BLOCK_MARKERS = ("access denied", "request rejected", "captcha", "are you a human", "unusual traffic")


class SourceError(ValueError):
    """A list did not have the shape we expect."""


class FetchError(RuntimeError):
    """A request failed, or the site refused it."""


@dataclasses.dataclass
class Item:
    source: str                 # rbi | npci | sebi | fiu-ind
    key: str                    # stable id for "have we seen this"
    title: str
    url: str                    # the page a reader is sent to
    doc_url: str | None         # what is fetched to read it: RBI page, NPCI PDF; None if listed without one
    listed: str | None = None   # ISO date the list gives, if any
    number: str | None = None   # circular number, when the list carries it
    extra: dict = dataclasses.field(default_factory=dict)

    def as_dict(self):
        return dataclasses.asdict(self)


# ---- fetching

class Fetcher:
    def __init__(self, *, delay=5.0, user_agent=USER_AGENT, log=None, opener=None, sleep=time.sleep):
        self.delay = delay
        self.user_agent = user_agent
        self.log = log or (lambda line: print(line, file=sys.stderr))
        self.open = opener or urllib.request.urlopen
        self.sleep = sleep
        self._last = None
        self.requests = 0

    def _wait(self):
        if self._last is not None:
            gap = self.delay - (time.monotonic() - self._last)
            if gap > 0:
                self.sleep(gap)

    def _once(self, url, timeout, accept):
        self._wait()
        self.requests += 1
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent, "Accept": accept})
        t0 = time.monotonic()
        try:
            with self.open(req, timeout=timeout) as r:
                body, status = r.read(), r.status
        except urllib.error.HTTPError as e:
            body, status = e.read() if hasattr(e, "read") else b"", e.code
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self._last = time.monotonic()
            self.log("fetch %s: %s after %.1fs" % (url, type(e).__name__, time.monotonic() - t0))
            return None, b""
        self._last = time.monotonic()
        self.log("fetch %s: %s, %d bytes, %.1fs" % (url, status, len(body), self._last - t0))
        return status, body

    def get(self, url, *, timeout=30, accept="*/*", retry_once_after=None) -> bytes:
        """The body of a 200 answer, or FetchError. retry_once_after: seconds (NPCI only)."""
        status, body = self._once(url, timeout, accept)
        if retry_once_after is not None and (status is None or status >= 500):
            self.log("one retry in %ds" % retry_once_after)
            self.sleep(retry_once_after)
            status, body = self._once(url, timeout, accept)
        if status != 200:
            raise FetchError("%s answered %s" % (url, status if status is not None else "nothing (timeout or network)"))
        head = body[:2000].decode("utf-8", "replace").lower()
        if any(m in head for m in BLOCK_MARKERS) and not body.startswith(b"%PDF"):
            raise FetchError("%s served what looks like a block page" % url)
        return body


# ---- RBI

RE_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
RE_HEADER = re.compile(r'class="tableheader"[^>]*>\s*(?:<b>)?\s*([A-Z][a-z]{2} \d{1,2}, \d{4})\s*(?:</b>)?', re.S)
RE_LINK = re.compile(r"""href=["']?(?:[^"'\s>]*/)?NotificationUser\.aspx\?Id=(\d+)[^"'\s>]*["']?[^>]*>(.*?)</a>""", re.S | re.I)
RE_PDF = re.compile(r"""href=["'](https?://[^"']+\.pdf)["']""", re.I)
RBI_PAGE = "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=%s&Mode=0"


def _text(s):
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _us_date(s):
    try:
        return datetime.datetime.strptime(s, "%b %d, %Y").date().isoformat()
    except ValueError:
        return None


def parse_rbi_index(page: bytes | str, what: str = "RBI index") -> list[Item]:
    """The notifications index, or RBI's list of amendment Directions, which has the same shape."""
    text = page.decode("utf-8", "replace") if isinstance(page, bytes) else page
    items, date, headers = [], None, 0
    for row in RE_ROW.findall(text):
        h = RE_HEADER.search(row)
        if h:
            date, headers = _us_date(h.group(1)), headers + 1
            continue
        m = RE_LINK.search(row)
        if not m:
            continue
        if date is None:
            raise SourceError("%s: a notification row came before any date row" % what)
        title = _text(m.group(2))
        if not title:
            raise SourceError("%s: notification %s has no title" % (what, m.group(1)))
        pdf = RE_PDF.search(row)
        items.append(Item(source="rbi", key="rbi:%s" % m.group(1), title=title, url=RBI_PAGE % m.group(1),
                          doc_url=RBI_PAGE % m.group(1), listed=date, extra={"pdf": pdf.group(1) if pdf else None}))
    if not items or not headers:
        raise SourceError("%s: no dated notification rows found; the page layout may have changed" % what)
    if len({i.key for i in items}) != len(items):
        seen, out = set(), []
        for i in items:                      # keep the first of any repeat
            if i.key not in seen:
                seen.add(i.key)
                out.append(i)
        items = out
    return items


# ---- NPCI

RE_OC = re.compile(r"\bOC[\s.-]*(?:No\.?\s*)?(\d{1,4})(?:\s?([A-Z]))?(?![A-Za-z])")
RE_FY = re.compile(r"\bF\.?Y\.?\s*(?:20)?(\d{2})\s*[-\u2013\u2014/]\s*(?:20)?(\d{2})\b", re.I)


def npci_number(title: str, year_label: str | None = None) -> str | None:
    """NPCI/UPI/OC-242/2026-27 from a list title like 'UPI | OC No. 242 | FY 2026-27 | ...'.

    The financial year comes from the title, or from the list's year label when the title has none.
    """
    oc = RE_OC.search(title)
    fy = RE_FY.search(title) or RE_FY.search(year_label or "")
    if not oc or not fy:
        return None
    return "NPCI/UPI/OC-%s%s/20%s-%s" % (oc.group(1), oc.group(2) or "", fy.group(1), fy.group(2))


RE_NPCI_OC = re.compile(r"\b(?:NPC[I1]/)?([A-Z]{2,8})/OC[\s./-]*(?:No)?[\s./-]*(\d{1,4})\s?([A-Z])?/(20\d{2})-(?:20)?(\d{2})(?!\d)", re.I)
RE_NPCI_YEAR_FIRST = re.compile(r"\bNPC[I1]/(20\d{2})-(?:20)?(\d{2})/([A-Z]{2,8})/(?:(?:Circular|OC)[\s.-]*)?(?:No)?[\s.-]*(\d{1,4})\s?([A-Z])?(?![A-Za-z0-9])", re.I)
OC_SYSTEMS = ("UPI", "IMPS")          # NPCI numbers these in one running series of operating circulars


def npci_printed_number(printed: str | None) -> str | None:
    """The one form Regex keeps for a number as an NPCI circular prints it, or None if it is not one.

    NPCI writes 'NPCI/IMPS/OC No. 131/2025-2026' on some circulars and 'NPCI/2025-26/IMPS/132' on others
    of the same series: both become NPCI/IMPS/OC-131/2025-26. NACH's restart each year and have no OC:
    'NPCI/2020-21/NACH/Circular no. 28' becomes NPCI/2020-21/NACH/028."""
    text = re.sub(r"[\u2010-\u2015]", "-", printed or "")
    text = re.sub(r"\s*([/-])\s*", r"\1", text)
    if m := RE_NPCI_OC.search(text):
        system, n, letter, start, end = m.groups()
    elif m := RE_NPCI_YEAR_FIRST.search(text):
        start, end, system, n, letter = m.groups()
        if system.upper() not in OC_SYSTEMS:
            return "NPCI/%s-%s/%s/%03d%s" % (start, end, system.upper(), int(n), (letter or "").upper())
    else:
        return None
    return "NPCI/%s/OC-%d%s/%s-%s" % (system.upper(), int(n), (letter or "").upper(), start, end)


def _npci_title(raw: str) -> str:
    parts = [p.strip() for p in raw.split("|")]
    return parts[-1] if len(parts) > 1 and parts[-1] else raw.strip()


def parse_npci_list(body: bytes | str) -> tuple[list[Item], int]:
    """Items on one page of the list, and the list's total count."""
    try:
        d = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise SourceError("NPCI list: response is not JSON")
    data = d.get("data") if isinstance(d, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("files"), list) or not isinstance(data.get("totalCount"), int):
        raise SourceError("NPCI list: response has no data.files list and totalCount")
    items = []
    for f in data["files"]:
        if not isinstance(f, dict) or "fileName" not in f or "id" not in f:
            raise SourceError("NPCI list: an item has no id or fileName")
        raw = (f.get("fileName") or "").strip()
        path = _npci_path(f)
        number = npci_number(raw, f.get("yearLabel"))
        key = "npci:%s|%s" % (number or "id-%s" % f["id"], path or "no-file")
        doc_url = urllib.parse.urljoin(NPCI_FILES + "/", path) if path else None
        items.append(Item(source="npci", key=key, title=_npci_title(raw), url=doc_url or "https://www.npci.org.in/circulars/upi",
                          doc_url=doc_url, number=number,
                          extra={"list_id": f["id"], "list_title": raw, "year_label": f.get("yearLabel")}))
    return items, data["totalCount"]


RE_INBOX_NAME = re.compile(r"^(UPI|IMPS|NACH|NETC|AEPS|RUPAY|BHIM|CTS|NFS)[_ -](?:[A-Z]+[_ -])*?OC[_ -]?(?:No[_ .-]*)?(\d{1,4})([A-Z])?(?=[_ .-])", re.I)


def financial_year(iso_date: str) -> str:
    """2026-27 for any day from 1 April 2026 to 31 March 2027."""
    y, m = int(iso_date[:4]), int(iso_date[5:7])
    start = y if m >= 4 else y - 1
    return "%d-%02d" % (start, (start + 1) % 100)


def npci_inbox_item(obj: dict, prefix: str) -> Item:
    """An NPCI circular a person put in the R2 inbox, under the name NPCI gave the file.

    NPCI keeps its circulars at /uploads/<file name>, the name ending in ten hex digits, so that is the
    link the entry carries; a file under any other name (an older circular's) links to NPCI's list for
    its system. A name like UPI_OC_242_..._1842428cd7.pdf gives the system and circular number. Its
    financial year is only a guess, the one the file was uploaded in, so the number the document itself
    prints replaces it (number_guessed, draft.check)."""
    name = obj["key"][len(prefix):] if obj["key"].startswith(prefix) else obj["key"].rsplit("/", 1)[-1]
    number = None
    m = RE_INBOX_NAME.match(name)
    if m and obj.get("last_modified"):
        number = "NPCI/%s/OC-%s%s/%s" % (m.group(1).upper(), m.group(2), (m.group(3) or "").upper(),
                                        financial_year(obj["last_modified"][:10]))
    stem = re.sub(r"_[0-9a-f]{10}$", "", re.sub(r"\.pdf$", "", name, flags=re.I))
    title = " ".join(re.sub(r"^.*?OC[_ -]?(?:No[_ .-]*)?\d{1,4}[A-Z]?[_ -]", "", stem, flags=re.I).replace("_", " ").split()) or name
    doc_url = url = urllib.parse.urljoin(NPCI_FILES + "/", "uploads/" + urllib.parse.quote(name))
    if stem == re.sub(r"\.pdf$", "", name, flags=re.I):          # no hash: not a name NPCI's /uploads/ gives
        system = re.match(r"(UPI|IMPS|NACH)(?![A-Za-z])", name, re.I)
        url = "https://www.npci.org.in/circulars" + ("/" + system.group(1).lower() if system else "")
    return Item(source="npci", key="npci:inbox/%s" % name, title=title, url=url, doc_url=doc_url, number=number,
                extra={"r2_key": obj["key"], "uploaded": obj.get("last_modified"), "number_guessed": number is not None})


def _npci_path(f) -> str | None:
    """The file path an item points to. NPCI keeps it in media, a JSON string: {"url": "/uploads/..."}.
    None means the circular is listed without a document (restricted)."""
    m = f.get("media")
    if isinstance(m, str) and m.strip():
        try:
            m = json.loads(m)
        except json.JSONDecodeError:
            raise SourceError("NPCI list: item %s has a media field that is not JSON" % f.get("id"))
    if isinstance(m, dict):
        url = m.get("url")
        if url is not None and not isinstance(url, str):
            raise SourceError("NPCI list: item %s has a media url that is not text" % f.get("id"))
        return url.strip() if url and url.strip() else None
    if m is not None:
        raise SourceError("NPCI list: item %s has a media field of an unknown shape" % f.get("id"))
    for k in ("filePath", "fileUrl", "url"):
        if isinstance(f.get(k), str) and f[k].strip():
            return f[k].strip()
    v = f.get("file")
    if isinstance(v, dict):
        for k in ("url", "path"):
            if isinstance(v.get(k), str) and v[k].strip():
                return v[k].strip()
    if isinstance(v, list) and v and isinstance(v[0], dict):
        return _npci_path({"file": v[0]})
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


# ---- SEBI

RE_SEBI_LINK = re.compile(r"""href=["'](https?://www\.sebi\.gov\.in)?(/legal/(circulars|master-circulars)/[a-z]{3}-\d{4}/[^"'#?]+_(\d+)\.html)["'][^>]*>(.*?)</a>""",
                          re.S | re.I)
RE_SEBI_FILE = re.compile(r"""href=["'](https?://www\.sebi\.gov\.in)?(/sebi_data/(?:commondocs|attachdocs)/([a-z]{3}-\d{4})/([^"'#?/]+)\.pdf)["'][^>]*>(.*?)</a>""",
                          re.S | re.I)
RE_SEBI_DATE = re.compile(r"\b([A-Z][a-z]{2} \d{1,2}, \d{4})\b")
RE_SEBI_PDF = re.compile(r"""(https?://www\.sebi\.gov\.in)?(/sebi_data/attachdocs/[a-z]{3}-\d{4}/[\w.-]+\.pdf)""", re.I)
SEBI_SITE = "https://www.sebi.gov.in"


def parse_sebi_list(page: bytes | str, kind: str = "circulars") -> list[Item]:
    """Rows of one SEBI listing page: date, title, link. Every row with a circular link must have a date."""
    text = page.decode("utf-8", "replace") if isinstance(page, bytes) else page
    items = []
    for row in RE_ROW.findall(text):
        d = RE_SEBI_DATE.search(_text(row))
        m = RE_SEBI_LINK.search(row)
        if m:
            key, path, title, extra = m.group(4), m.group(2), m.group(5), {"kind": m.group(3).lower()}
        else:
            f = RE_SEBI_FILE.search(row)
            if not f:
                if d:                       # a dated row the reader cannot follow: never skipped in silence
                    raise SourceError("SEBI list (%s): the row dated %s links to no circular page or PDF the reader knows; "
                                      "the page layout may have changed" % (kind, d.group(1)))
                continue                    # the header row
            # Listed straight as a PDF (9 Dec 2026), with no page and no id: keyed on the file's month and name.
            name = re.sub(r"[^a-z0-9]+", "-", urllib.parse.unquote(f.group(4)).lower()).strip("-")
            key, path, title, extra = "file-%s-%s" % (f.group(3).lower(), name), f.group(2), f.group(5), {"kind": kind, "file": True}
        listed = _us_date(d.group(1)) if d else None
        if listed is None:
            raise SourceError("SEBI list: circular %s has no date in its row" % key)
        title = _text(title)
        if not title:
            raise SourceError("SEBI list: circular %s has no title" % key)
        items.append(Item(source="sebi", key="sebi:%s" % key, title=title, url=SEBI_SITE + path,
                          doc_url=SEBI_SITE + path, listed=listed, extra=extra))
    if not items:
        raise SourceError("SEBI list (%s): no dated circular rows found; the page layout may have changed" % kind)
    return dedupe(items)


def sebi_pdf_url(page: bytes | str) -> str:
    """The PDF a SEBI circular page embeds (the file itself, not the site's PDF viewer)."""
    text = page.decode("utf-8", "replace") if isinstance(page, bytes) else page
    m = RE_SEBI_PDF.search(text)
    if not m:
        raise SourceError("SEBI circular page: no attached PDF found")
    return SEBI_SITE + m.group(2)


def dedupe(items: list[Item]) -> list[Item]:
    seen, out = set(), []
    for i in items:
        if i.key not in seen:
            seen.add(i.key)
            out.append(i)
    return out


# ---- FIU-IND

FIU_SITE = "https://fiuindia.gov.in"
FIU_NEWS = FIU_SITE + "/files/misc/archive.html"
FIU_DOWNLOADS = FIU_SITE + "/files/Downloads/Downloads.html"
RE_FIU_MONTH = re.compile(r"^(January|February|March|April|May|June|July|August|September|October|November|December) (\d{4})$")
RE_FIU_DATE = re.compile(r"(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)")


def _fiu_item(a, base, month=None) -> Item | None:
    """A link to a PDF on FIU-IND's own site, or None."""
    url = urllib.parse.urljoin(base, urllib.parse.quote(htmllib.unescape(a["href"]).strip(), safe="/:%?=&()"))
    parts = urllib.parse.urlsplit(url)
    if parts.hostname not in ("fiuindia.gov.in", "www.fiuindia.gov.in") or not parts.path.lower().endswith(".pdf"):
        return None
    name = urllib.parse.unquote(parts.path.rsplit("/", 1)[-1])[:-4].strip()
    # an unclosed link on the page swallows the next one: only the text before it is this link's title
    text = "".join(str(s) for s in a.find_all(string=True) if s.find_parent("a") is a)
    title = re.sub(r"\s*\([\d.]+\s?[KM]B\)\.?\s*$", "", " ".join(text.split()), flags=re.I) or name
    listed = month
    m = RE_FIU_DATE.search(name)
    if m:
        try:
            listed = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            pass
    return Item(source="fiu-ind", key="fiu-ind:%s" % re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"), title=title,
                url=url, doc_url=url, listed=listed)


def parse_fiu_news(page: bytes | str) -> list[Item]:
    """What's New: a row with a month, then a row of links. The archive tab beside it is not read."""
    tab = bs4.BeautifulSoup(page, "html.parser").select_one("#whatsnew")
    if tab is None:
        raise SourceError("FIU-IND What's New: the list is not on the page; its layout may have changed")
    items, month = [], None
    for row in tab.find_all("tr"):
        m = RE_FIU_MONTH.match(" ".join(row.get_text(" ").split()))
        if m:
            month = datetime.datetime.strptime("%s %s" % m.groups(), "%B %Y").date().isoformat()
            continue
        got = [i for i in (_fiu_item(a, FIU_NEWS, month) for a in row.find_all("a", href=True)) if i]
        if got and month is None:
            raise SourceError("FIU-IND What's New: a document came before any month row")
        items += got
    if not items:
        raise SourceError("FIU-IND What's New: no documents found; the page layout may have changed")
    return dedupe(items)


def parse_fiu_downloads(page: bytes | str) -> list[Item]:
    """Every PDF under Downloads: reporting formats, user guides and guidelines. It gives no dates of its own."""
    tabs = bs4.BeautifulSoup(page, "html.parser").select(".tab-pane")
    items = [i for t in tabs for i in (_fiu_item(a, FIU_DOWNLOADS) for a in t.find_all("a", href=True)) if i]
    if not items:
        raise SourceError("FIU-IND Downloads: no documents found; the page layout may have changed")
    return dedupe(items)


# ---- listing them

def list_rbi(fetch: Fetcher) -> list[Item]:
    return parse_rbi_index(fetch.get(RBI_INDEX, accept="text/html"))


def list_rbi_amendments(fetch: Fetcher) -> list[Item]:
    """RBI's list of every amendment Directions, newest first, in the index's shape."""
    return parse_rbi_index(fetch.get(RBI_AMENDMENTS, accept="text/html"), "RBI amendment list")


def list_sebi(fetch: Fetcher) -> list[Item]:
    """The newest page of SEBI's circulars and of its master circulars."""
    out = []
    for kind, url in SEBI_LISTS.items():
        out += parse_sebi_list(fetch.get(url, accept="text/html"), kind)
    return dedupe(out)


def list_fiu(fetch: Fetcher) -> list[Item]:
    """What's New, then the documents only Downloads has."""
    return dedupe(parse_fiu_news(fetch.get(FIU_NEWS, accept="text/html"))
                  + parse_fiu_downloads(fetch.get(FIU_DOWNLOADS, accept="text/html")))


def list_npci(fetch: Fetcher, year: int) -> list[Item]:
    """Every item the list holds for the year, in one request: NPCI's order is unreliable, so read it all."""
    got, total = parse_npci_list(fetch.get(NPCI_LIST.format(year=year), timeout=60, accept="application/json",
                                           retry_once_after=65))
    if len(got) < total:
        raise SourceError("NPCI list: %d items listed for %d but only %d returned" % (total, year, len(got)))
    return dedupe(got)
