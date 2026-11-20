"""Source adapters for the nightly reader: list what a regulator has published, and fetch it.

Each list parser returns Items and checks the shape of what it read: a list page or
response that no longer looks as expected raises SourceError, so a site redesign fails
the run instead of reading as "nothing new".

    RBI   the notifications index (HTML): date header rows, then one row per notification
          with a link to its page (NotificationUser.aspx?Id=N) and its PDF. Keyed on Id.
          The circular number is not on the index; it is read from the notification page.
    NPCI  the JSON endpoint behind the UPI circulars page, by year. Roughly newest first,
          can repeat a circular, carries no dates. Keyed on the OC number parsed from the
          title plus the file path, never on list position or the list's ids.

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

USER_AGENT = "regex-reader/0.1 (regulator explorer; private, one low-volume read a night)"
RBI_INDEX = "https://www.rbi.org.in/Scripts/NotificationUser.aspx"
NPCI_LIST = "https://www.npci.org.in/api/circulars/upi?year={year}&sortBy=desc&size=100"
NPCI_FILES = "https://www.npci.org.in"
BLOCK_MARKERS = ("access denied", "request rejected", "captcha", "are you a human", "unusual traffic")


class SourceError(ValueError):
    """A list did not have the shape we expect."""


class FetchError(RuntimeError):
    """A request failed, or the site refused it."""


@dataclasses.dataclass
class Item:
    source: str                 # rbi | npci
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


def parse_rbi_index(page: bytes | str) -> list[Item]:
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
            raise SourceError("RBI index: a notification row came before any date row")
        title = _text(m.group(2))
        if not title:
            raise SourceError("RBI index: notification %s has no title" % m.group(1))
        pdf = RE_PDF.search(row)
        items.append(Item(source="rbi", key="rbi:%s" % m.group(1), title=title, url=RBI_PAGE % m.group(1),
                          doc_url=RBI_PAGE % m.group(1), listed=date, extra={"pdf": pdf.group(1) if pdf else None}))
    if not items or not headers:
        raise SourceError("RBI index: no dated notification rows found; the page layout may have changed")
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


def dedupe(items: list[Item]) -> list[Item]:
    seen, out = set(), []
    for i in items:
        if i.key not in seen:
            seen.add(i.key)
            out.append(i)
    return out


# ---- listing both

def list_rbi(fetch: Fetcher) -> list[Item]:
    return parse_rbi_index(fetch.get(RBI_INDEX, accept="text/html"))


def list_npci(fetch: Fetcher, year: int) -> list[Item]:
    """Every item the list holds for the year, in one request: NPCI's order is unreliable, so read it all."""
    got, total = parse_npci_list(fetch.get(NPCI_LIST.format(year=year), timeout=60, accept="application/json",
                                           retry_once_after=65))
    if len(got) < total:
        raise SourceError("NPCI list: %d items listed for %d but only %d returned" % (total, year, len(got)))
    return dedupe(got)
