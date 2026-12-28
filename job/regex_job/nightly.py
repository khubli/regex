"""The nightly reader: find what RBI, NPCI, SEBI and FIU-IND published since the last run and enter it.

Run through regex_job.instance:

    python -m regex_job.instance --dir ../my-regex nightly            # the nightly run
    python -m regex_job.instance --dir ../my-regex nightly --seed     # first run: record everything listed now as seen
    python -m regex_job.instance --dir ../my-regex nightly --no-draft # list, fetch and store; leave drafting for later
    python -m regex_job.instance --dir ../my-regex nightly --try rbi <notification URL>
                                    # draft one circular into raw/tries/ only, to compare with a hand entry
    python -m regex_job.instance --dir ../my-regex nightly --summaries
                                    # only step 6, up to summaries_at_once topics: the first drafting of the summaries

Expects raw/regex.sqlite built first (regex_job.instance build). Settings are regex.toml's [reader].

Each night:
1. Read the listings of the sources [reader] names: the RBI notifications index, NPCI's UPI list for
   this year, the first page of SEBI's circulars and master circulars, FIU-IND's What's New and
   Downloads pages. Items not in seen.json are new. RBI, SEBI and FIU-IND items whose title has none of the configured words are recorded as not relevant without
   a fetch. A SEBI reissue of a baseline master circular raises an alert for a person.
2. Fetch each new item (a few a night, a fixed delay apart), keep the original under raw/circulars/
   for R2, read its number, date and text.
3. Draft an entry with the configured LLM (REGEX_LLM_PROVIDER), labelled AI-drafted, into
   entries/<source>/. A circular already entered by hand is left alone; one the
   model calls not relevant is recorded with its reason; a restricted one is listed only.
4. Read each RBI baseline's page. If RBI has published an updated version, check it against the
   AI-drafted entries awaiting it; if they agree, add it to versions.toml and originals.sha256 and
   turn those entries' awaiting paragraphs into applied ones. If not, raise an alert and change
   nothing for that version.
   With [reader.rbi] amendments = true, also read RBI's list of amendment Directions and alert, once
   each, on an amendment to a loaded baseline that no entry describes: one issued before the baseline
   was loaded that the notifications index no longer shows.
   Read each SEBI baseline's page, where one is set, and alert once when it carries a new PDF: SEBI
   updates some master circulars in place, which its listings do not show.
   Read each FIU-IND baseline's PDF, which FIU-IND replaces in place with no notice of what changed.
   When its paragraphs differ from the version loaded, keep the new file and alert, once, with the ids
   that differ: a person enters the gazette amendment behind it.
5. For each RBI entry still awaiting RBI's version, have the model place its old and new text from the
   circular (regex_job.provisional), into provisional/rbi/, so the site shows it from the day of issue,
   marked provisional. Once each; one that fails three nights alerts once and stays awaiting. The file
   goes when RBI's version is applied, and the report says which paragraphs RBI's text differs on.
6. Draft the rule summary (regex_job.summary) of each covered product's topics that has none, and
   redraft an AI-drafted one that is out of date because a paragraph it cites has changed, a few a
   night, into summaries/<product>.toml; then, with what the night's limit leaves, an AI-drafted one
   written with an older prompt version. A hand-written or corrected topic that is out of date is
   reported, never overwritten.
7. Write seen.json, raw/nightly-report.json and raw/nightly-new-files.txt (originals for R2).
   Exit 1 if anything needs a person: a list that changed shape, a draft that failed, a version that
   disagrees, a site that has not answered since an earlier day. What did work is still written, so
   the next run does not repeat it.

A site that does not answer (a timeout, a 4xx or 5xx, a block page) is not asked again that run and
is recorded in seen.json's "sources" with the day it went down. The first day is in the run summary
only, since NPCI and SEBI have had outages of a night; from the second day it is one alert, not
repeated until the site answers again and its record is cleared.

Output and logs carry ids, numbers, titles and counts, never document text.
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import sqlite3
import sys
import tempfile
import tomllib
import traceback

from . import amend, checks, diff, draft, entry, inbox, instance, llm, load, normalise, provisional, rbi_html, reader, sources, summary
from .instance import add_original

LIMITS = {"drafts_per_night": 6, "attempts": 3, "delay_seconds": 6, "provisional_per_night": 6, "summaries_per_night": 8, "summaries_at_once": 30}
VERSIONS_HEADER = """# The RBI baselines' own published versions since the ones loaded, oldest first, each with the
# entries (in entries/rbi/) whose paragraph changes it carries. The build applies them in this
# order and refuses a version whose paragraph diff differs from what its entries name. The
# nightly reader appends a version when RBI publishes one, after checking it against the entries
# that were awaiting it. file is the path under raw/ (and the key in R2).
"""
PROVISIONAL_HEADER = [
    "The old and new text of an amendment, read from the circular before RBI publishes its updated version.",
    "The model named the lines; code copied RBI's words from them. Regulator text: never copy it to the public engine.",
    'To correct it, edit it and set review_state = "corrected". The reader deletes it when RBI\'s version is applied.']


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


class Run:
    def __init__(self, inst, args):
        self.inst = inst
        self.args = args
        self.cfg = inst.cfg.get("reader") or {}
        self.limits = dict(LIMITS, **self.cfg.get("limits", {}))
        self.state = json.loads(inst.seen.read_text(encoding="utf-8")) if inst.seen.exists() else {"items": {}}
        self.items = self.state.setdefault("items", {})
        self.sources = self.state.setdefault("sources", {})    # a site that has not answered: {"down_since", "alerted"}
        self.down = set()                                      # sites that did not answer this run
        self.asked = set()                                     # sites asked this run
        self.fetch = sources.Fetcher(delay=self.limits["delay_seconds"], log=log,
                                     user_agent=self.cfg.get("user_agent") or sources.USER_AGENT)
        self.report = {"started": now(), "listed": {}, "new": [], "drafted": [], "listed_only": [], "entered_already": [],
                       "not_relevant": [], "waiting": [], "failed": [], "versions": [], "provisional": [], "alerts": [],
                       "unreachable": [], "recovered": [],
                       "summaries": {"drafted": [], "failed": [], "by_hand_out_of_date": [], "waiting": 0}}
        self.new_files = []
        self.provider = None
        if not args.no_draft:
            try:
                self.provider = llm.from_env()
                if self.provider.name == "claude_cli" and not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
                    raise llm.LLMError("CLAUDE_CODE_OAUTH_TOKEN is not set")
            except llm.LLMError as e:
                self.provider = None
                self.report["llm"] = "not configured: %s" % e
                log("drafting is off: %s" % e)
        self.ctx = self.context()

    # ---- context the drafting step needs

    def context(self, as_of=None):
        """The baselines' paragraph ids in force now, or on as_of (for --try on a circular already applied),
        with the products their topic maps give them and their settings from regex.toml."""
        if as_of:
            when, args = "v.valid_from <= ? AND (v.valid_to IS NULL OR v.valid_to > ?)", (as_of, as_of)
        else:
            # a paragraph an amendment takes out later is still there to amend, and one it adds later is there too
            when, args = "(v.valid_to IS NULL OR v.valid_to > ?)", (reader.today_in_india(),)
        con = sqlite3.connect(self.inst.db)
        try:
            baselines = []
            for src, number, title, doc_id, url in con.execute(
                    "SELECT s.name, d.circular_number, d.title, d.id, d.source_url FROM document d JOIN source s ON s.id = d.source_id "
                    "WHERE d.type = 'baseline' AND EXISTS (SELECT 1 FROM paragraph p WHERE p.document_id = d.id) ORDER BY d.id").fetchall():
                ids = [r[0] for r in con.execute(
                    "SELECT p.para_id FROM paragraph p WHERE p.document_id = ? AND EXISTS (SELECT 1 FROM paragraph_version v "
                    "WHERE v.paragraph_id = p.id AND " + when + ") ORDER BY p.position", (doc_id,) + args)]
                products = [r[0] for r in con.execute(
                    "SELECT DISTINCT p.name FROM (SELECT product_id FROM topic_map WHERE document_id = ? UNION "
                    "SELECT product_id FROM topic_map_also WHERE document_id = ?) m JOIN product p ON p.id = m.product_id "
                    "ORDER BY p.name", (doc_id, doc_id))]
                baselines.append({"source": src, "number": number, "title": title, "ids": ids, "document_id": doc_id, "url": url,
                                  "products": products, **self.settings(src, url)})
            topics = {r[0] for r in con.execute("SELECT name FROM topic")}
            roles = sorted({r[0] for r in con.execute("SELECT role FROM applicability")})
            known = {r[0] for r in con.execute("SELECT name FROM product")}
        finally:
            con.close()
        # products with no rulebook loaded (the regulator has no consolidated document for them): their circulars are entered
        # as standalone changes, and a product with changes shows as covered
        loose = [str(p).strip().lower() for p in self.cfg.get("products_without_rules") or []]
        unknown = [p for p in loose if p not in known]
        if unknown:
            raise instance.InstanceError("[reader] products_without_rules: %s not in the product map (schema/0008_taxonomy.sql)"
                                         % ", ".join(unknown))
        for src in ("rbi", "sebi"):          # the one-baseline settings under [reader.<source>], from before several were allowed
            mine = [b for b in baselines if b["source"] == src]
            old = self.cfg.get(src) or {}
            if len(mine) == 1:
                mine[0].setdefault("page", old.get("baseline_page"))
                mine[0].setdefault("reissue_title", old.get("baseline_title"))
                mine[0].setdefault("listed", old.get("baseline_listed"))
        return {"baselines": baselines, "topics": sorted(topics), "roles": roles, "products_without_rules": loose}

    def settings(self, src, url):
        """A loaded baseline's own keys in its [[baseline]] table, found by its url."""
        for b in self.inst.baselines():
            if b["source"] == src and b["url"] == url:
                return {k: str(b[k]) for k in ("scope", "page", "reissue_title", "listed") if b.get(k)}
        return {}

    def examples(self, src):
        names = (self.cfg.get("examples") or {}).get(src, [])
        return [(self.inst.entries / src / name).read_text(encoding="utf-8") for name in names
                if (self.inst.entries / src / name).exists()]

    def known_numbers(self):
        out = {}
        for p in self.inst.entries.glob("*/*.toml"):
            c = tomllib.loads(p.read_text(encoding="utf-8")).get("circular", {})
            if c.get("number"):
                out[squash(c["number"])] = self.inst.rel(p)
        return out

    # ---- 1. list

    def list_all(self):
        found = []
        today = reader.today_in_india()
        year = int(today[:4])
        lists = []
        if "rbi" in self.cfg:
            lists.append(("rbi", lambda: sources.list_rbi(self.fetch)))
        if "sebi" in self.cfg:
            lists.append(("sebi", lambda: sources.list_sebi(self.fetch)))
        if "fiu-ind" in self.cfg:
            lists.append(("fiu-ind", lambda: sources.list_fiu(self.fetch)))
        inbox_prefix = (self.cfg.get("npci") or {}).get("inbox")
        if inbox_prefix:
            # NPCI's circulars come from the R2 inbox a person fills; NPCI's site is not asked
            self.sources.pop("npci", None)      # an outage recorded before the inbox no longer applies
            try:
                objs = inbox.list_objects(instance.bucket(self.inst), inbox_prefix)
            except inbox.InboxError as e:
                self.alert("NPCI inbox (%s): %s" % (inbox_prefix, e))
                objs = []
            got = [sources.npci_inbox_item(o, inbox_prefix) for o in objs if o["key"].lower().endswith(".pdf")]
            self.report["listed"]["npci inbox"] = len(got)
            found += got
        elif "npci" in self.cfg:
            lists.append(("npci", lambda: sources.list_npci(self.fetch, year)))
            if today[5:7] == "01" and int(today[8:10]) <= 7:      # the first week of January: last year's list too
                lists.append(("npci", lambda: sources.list_npci(self.fetch, year - 1)))
        for src, fn in lists:
            if src in self.down:
                continue
            try:
                got = fn()
            except sources.FetchError as e:
                self.unreachable(src, "%s list: %s" % (src, e))
                continue
            except sources.SourceError as e:
                self.alert("%s list: %s" % (src, e))
                continue
            self.report["listed"][src] = self.report["listed"].get(src, 0) + len(got)
            found += got
        self.asked |= {s for s, _ in lists}
        return sources.dedupe(found)

    def alert(self, msg):
        log("ALERT: " + msg)
        self.report["alerts"].append(msg)

    def unreachable(self, src, msg):
        """A site that did not answer, refused, or served a block page. It is not asked again this run.
        It alerts once, on the second day in India it has been down, and not again until it answers;
        a site down for one night only (NPCI's 503s, SEBI's timeouts) is in the run summary, not an alert."""
        self.down.add(src)
        today = reader.today_in_india()
        rec = self.sources.setdefault(src, {"down_since": today})
        self.report["unreachable"].append({"source": src, "since": rec["down_since"], "error": msg[:300]})
        log("UNREACHABLE: %s (down since %s)" % (msg, rec["down_since"]))
        if rec["down_since"] < today and not rec.get("alerted"):
            rec["alerted"] = today
            self.alert("%s has not answered the reader since %s (%s). Its circulars are not being read; they are read when "
                       "it answers again, as long as they are still on its list. Check whether the site is down from elsewhere "
                       "or is refusing the reader. This alert is not repeated until it answers." % (src.upper(), rec["down_since"], msg))

    def answered(self):
        """Clear the record of each site asked this run that answered every request."""
        for src in sorted(self.asked - self.down):
            rec = self.sources.pop(src, None)
            if rec:
                self.report["recovered"].append({"source": src, "since": rec["down_since"]})
                log("%s answers again (down since %s)" % (src, rec["down_since"]))

    def record(self, item, status, **kw):
        rec = self.items.setdefault(item.key, {"source": item.source, "title": item.title, "url": item.url,
                                               "listed": item.listed, "first_seen": now()})
        rec.update(status=status, updated=now(), **{k: v for k, v in kw.items() if v is not None})
        if item.number and not rec.get("number"):
            rec["number"] = item.number
        return rec

    # ---- the run

    def run(self):
        items = self.list_all()
        known = self.known_numbers()
        words = {src: [w.lower() for w in self.cfg[src]["title_words"]] for src in ("rbi", "sebi", "fiu-ind")
                 if (self.cfg.get(src) or {}).get("title_words")}
        reissues = [(b["reissue_title"], b.get("listed") or "", b["number"]) for b in draft.baselines_of(self.ctx, "sebi")
                    if b.get("reissue_title")]
        todo = []
        for it in items:
            rec = self.items.get(it.key)
            if rec is None:
                self.report["new"].append(it.key)
                if it.number and squash(it.number) in known:
                    self.record(it, "entered", entry=known[squash(it.number)])
                    self.report["entered_already"].append(it.key)
                elif self.args.seed:
                    self.record(it, "before reader")
                elif (r := reissue_of(it, reissues)) and (it.listed or "") <= r[1]:
                    self.record(it, "baseline", note="the loaded baseline %s" % r[2])
                elif r:
                    self.record(it, "baseline reissued", note="load it as the next baseline, with its map, by hand")
                    self.alert("SEBI has issued a new %s (%s, %s): it supersedes the loaded baseline %s; load it as the "
                               "next baseline by hand" % (r[0], it.url, it.listed, r[2]))
                elif it.source in words and not any(w in it.title.lower() for w in words[it.source]):
                    self.record(it, "not relevant", reason="title has none of the configured words")
                    self.report["not_relevant"].append(it.key)
                else:
                    self.record(it, "waiting", attempts=0)
                    todo.append(it)
            elif rec["status"] == "waiting" and rec.get("attempts", 0) < self.limits["attempts"]:
                todo.append(it)
        for it in todo[:self.limits["drafts_per_night"]]:
            self.one(it, known)
        for it in todo[self.limits["drafts_per_night"]:]:
            self.report["waiting"].append(it.key)
        if not self.args.seed:
            self.watch_rbi_version()
            self.watch_rbi_amendments()
            self.watch_sebi_pages()
            self.watch_fiu_rules()
            self.provisional_text(self.limits["provisional_per_night"])
            self.answered()
            self.summaries(self.limits["summaries_per_night"])
        else:
            self.answered()
            self.report["seeded"] = sum(1 for r in self.items.values() if r["status"] == "before reader")

    def one(self, it, known):
        rec = self.items[it.key]
        try:
            got = self.read(it)
        except (sources.FetchError, ValueError) as e:
            rec["attempts"] = rec.get("attempts", 0) + 1
            rec["note"] = str(e)[:300]
            self.report["failed"].append({"key": it.key, "error": str(e)[:300]})
            self.alert("%s: could not read: %s" % (it.key, e))
            return
        if got["number"] and squash(got["number"]) in known:
            self.record(it, "entered", number=got["number"], entry=known[squash(got["number"])])
            self.report["entered_already"].append(it.key)
            return
        if it.doc_url is None:
            self.listed_only(it, got)
            return
        if self.provider is None:
            rec["note"] = "waiting for an LLM to be configured"
            self.report["waiting"].append(it.key)
            return
        item = {"source": it.source, "key": it.key, "title": it.title, "url": it.url, "listed": it.listed or got["issued"],
                "number": it.number or got["number"], "number_guessed": bool(it.extra.get("number_guessed"))}
        ctx = dict(self.ctx, examples=self.examples(it.source))
        try:
            out = draft.draft(self.provider, item, got["text"], ctx, files=got["files"])
        except (llm.LLMError, draft.DraftError) as e:
            rec["attempts"] = rec.get("attempts", 0) + 1
            rec["note"] = "draft failed: %s" % str(e)[:300]
            self.report["failed"].append({"key": it.key, "error": rec["note"]})
            if rec["attempts"] >= self.limits["attempts"]:    # earlier nights are in the run summary only
                self.alert("%s: %s (the last of %d nights; enter it by hand)" % (it.key, rec["note"], rec["attempts"]))
            return
        if out["decision"] == "not relevant":
            self.record(it, "not relevant", reason=out["reason"][:300], number=item["number"])
            self.report["not_relevant"].append(it.key)
            return
        number = out["entry"]["circular"]["number"]
        if squash(number) in known:            # known only once the document was read (an inbox file's real number)
            self.record(it, "entered", number=number, entry=known[squash(number)])
            self.report["entered_already"].append(it.key)
            return
        path = self.write_entry(it, out)
        status = "drafted" if out["decision"] == "drafted" else "listed only"
        self.record(it, status, number=out["entry"]["circular"]["number"], entry=self.inst.rel(path),
                    flags=out["flags"] or None, model="%s/%s" % (self.provider.name, self.provider.model))
        self.report["drafted" if status == "drafted" else "listed_only"].append(
            {"key": it.key, "number": out["entry"]["circular"]["number"], "entry": self.inst.rel(path),
             "title": out["entry"].get("title"), "flags": out["flags"]})
        known[squash(out["entry"]["circular"]["number"])] = self.inst.rel(path)

    def read(self, it):
        """Fetch the original once, keep it for R2, and read its number, date and text."""
        if it.doc_url is None:
            return {"number": it.number, "issued": it.listed, "text": "", "files": []}
        if it.source == "rbi":
            body = self.fetch.get(it.doc_url, accept="text/html")
            name = "rbi-%s.html" % it.key.split(":", 1)[1]
            path = self.keep("circulars/rbi/" + name, body)
            n = reader.rbi_notification(body)
            return {"number": n["number"], "issued": n["issued"], "text": n["text"], "files": []}
        if it.source == "sebi":
            if it.doc_url.lower().endswith(".pdf"):        # listed straight as a PDF, with no page
                pdf_url = it.doc_url
            else:
                pdf_url = sources.sebi_pdf_url(self.fetch.get(it.doc_url, accept="text/html"))
            body = self.fetch.get(pdf_url, accept="application/pdf")
            if not body.startswith(b"%PDF"):
                raise ValueError("SEBI file is not a PDF")
            name = "%s.pdf" % it.key.split(":", 1)[1] if it.extra.get("file") else \
                "%s-%s" % (it.key.split(":", 1)[1], pathlib.PurePosixPath(pdf_url).name)
            path = self.keep("circulars/sebi/" + name, body)
            text = reader.pdf_text(path)
            n = reader.sebi_circular(text)
            return {"number": n["number"], "issued": n["issued"] or it.listed, "text": text, "files": [] if text else [path]}
        if it.source == "fiu-ind":
            body = self.fetch.get(it.doc_url, timeout=60, accept="application/pdf")
            if not body.startswith(b"%PDF"):
                raise ValueError("FIU-IND file is not a PDF")
            path = self.keep("circulars/fiu-ind/%s.pdf" % it.key.split(":", 1)[1], body)
            text = reader.pdf_text(path)            # most of FIU-IND's circulars are scans: the model reads the file
            return {"number": None, "issued": None, "text": text, "files": [] if text else [path]}
        if it.extra.get("r2_key"):              # put in the inbox by a person: read from R2, not from NPCI
            try:
                body = inbox.get_object(instance.bucket(self.inst), it.extra["r2_key"])
            except inbox.InboxError as e:
                raise ValueError("inbox: %s" % e)
        else:
            body = self.fetch.get(it.doc_url, timeout=60, accept="application/pdf", retry_once_after=65)
        if not body.startswith(b"%PDF"):
            raise ValueError("NPCI file is not a PDF")
        name = pathlib.PurePosixPath(it.doc_url).name
        path = self.keep("circulars/npci/" + name, body)
        return {"number": it.number, "issued": None, "text": reader.pdf_text(path), "files": [path]}

    def keep(self, key, body):
        path = self.inst.raw / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        self.new_files.append(key)
        self.items_last_original = {"r2_key": key, "sha256": hashlib.sha256(body).hexdigest()}
        return path

    def listed_only(self, it, got):
        number = it.number or got["number"]
        if not number:
            self.record(it, "listed only", note="no document and no circular number; not entered")
            return
        e = {"slug": draft.slug_for(it.source, number, it.key),
             "circular": {"source": it.source, "number": number, "title": it.title, "issued": got["issued"],
                          "url": it.url, "type": "standalone", "access": "restricted"}}
        path = self.write_entry(it, {"entry": e, "flags": [], "decision": "listed only"})
        self.record(it, "listed only", entry=self.inst.rel(path))
        self.report["listed_only"].append({"key": it.key, "number": number, "entry": self.inst.rel(path)})

    def write_entry(self, it, out):
        e = out["entry"]
        name = re.sub(r"^(rbi|npci|sebi|fiu-ind)-", "", e["slug"]) + ".toml"
        path = self.inst.entries / it.source / name
        path.parent.mkdir(parents=True, exist_ok=True)     # entries/sebi/ starts empty
        if path.exists():
            raise draft.DraftError("%s exists already; not overwritten" % self.inst.rel(path))
        header = ["AI-drafted by the nightly reader on %s from %s." % (reader.today_in_india(), it.url),
                  "Regex's own words; check against the original. Edit freely: set review_state = \"corrected\" when you do."]
        header += ["Flag: %s" % f for f in out["flags"]]
        if getattr(self, "items_last_original", None):
            header.append("Original kept in R2 as %s (sha256 %s)." % (self.items_last_original["r2_key"],
                                                                   self.items_last_original["sha256"][:16]))
            self.items_last_original = None
        text = draft.to_toml(e, header=header)
        entry.check(tomllib.loads(text))               # what is written must read back
        path.write_text(text, encoding="utf-8")
        return path

    # ---- 4. RBI's updated version of the baseline

    def watch_rbi_version(self):
        """Each RBI baseline with a page, in turn."""
        watched = [b for b in draft.baselines_of(self.ctx, "rbi") if b.get("page")]
        for base in watched:
            if "rbi" in self.down:
                self.report["versions"].append({"baseline": base["number"], "result": "not read: RBI did not answer"})
                continue
            self.watch_one(base, many=len(draft.baselines_of(self.ctx, "rbi")) > 1)
        if watched:
            self.asked.add("rbi")

    def watch_one(self, base, *, many):
        page = base["page"]
        report = {"baseline": base["number"]}
        self.report["versions"].append(report)
        try:
            body = self.fetch.get(page, accept="text/html")
        except sources.FetchError as e:
            report["result"] = "not read: RBI did not answer"
            self.unreachable("rbi", "RBI baseline page (%s): %s" % (base["number"], e))
            return
        try:
            doc = rbi_html.parse(body)
            checks.run(doc)
        except (checks.CheckError, ValueError) as e:
            self.alert("RBI baseline page (%s): %s" % (base["number"], e))
            return
        if squash(doc.number) != squash(base["number"]):
            self.alert("RBI baseline page for %s holds %s: check its page in regex.toml" % (base["number"], doc.number))
            return
        h = normalise.document_hash(doc.units)
        con = sqlite3.connect(self.inst.db)
        try:
            seen = {r[0] for r in con.execute("SELECT content_hash FROM document_version WHERE document_id = ?", (base["document_id"],))}
            seen |= {r[0] for r in con.execute("SELECT content_hash FROM document WHERE id = ?", (base["document_id"],))}
        finally:
            con.close()
        if h in seen:
            report.update(label=doc.version_label, result="unchanged")
            return
        date = amend.load_date(doc.version_label or "")
        if not date:
            self.alert("RBI baseline page (%s): a new version, but its label %r has no date" % (base["number"], doc.version_label))
            return
        chain = self.inst.version_chain()
        in_chain = {n for v in chain if v.get("source", "rbi") == "rbi" for n in v["entries"]}
        waiting = []
        for p in sorted((self.inst.entries / "rbi").glob("*.toml")):
            if p.name in in_chain:
                continue
            e = entry.read(p)
            if not e["awaiting"] or not awaits(e, base["number"], many):
                continue
            if min(a["effective"] for a in e["awaiting"]) <= date:
                waiting.append((p, e))
        promoted = [dict(e, baseline=base["number"], paragraphs=e["awaiting"], awaiting=[]) for _, e in waiting]
        with tempfile.TemporaryDirectory() as tmp:
            trial = pathlib.Path(tmp) / "trial.sqlite"
            shutil.copyfile(self.inst.db, trial)
            try:
                if not promoted:
                    raise amend.AmendError("RBI published a version of %s and no entry is awaiting one" % base["number"])
                out = amend.run(trial, promoted, doc, dry_run=True)
            except (amend.AmendError, ValueError) as e:
                report.update(label=doc.version_label, result="disagrees", problems=str(e)[:1500])
                self.alert("RBI published an updated version of %s (%s) that does not match the entries awaiting it: %s"
                           % (base["number"], doc.version_label, str(e)[:600]))
                return
        key = ("rbi/md-%s-%s.html" % (draft.slug_for("rbi", base["number"], ""), date)) if many else "rbi/md-%s.html" % date
        path = self.inst.raw / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        self.new_files.append(key)
        add_original(self.inst, key, body)
        names = [p.name for p, _ in waiting]
        if not self.inst.versions.exists():
            self.inst.versions.write_text(VERSIONS_HEADER, encoding="utf-8")
        with self.inst.versions.open("a", encoding="utf-8") as f:
            f.write('\n[[version]]\nfile = "%s"\nlabel = "%s"\nurl = "%s"\nentries = [%s]\n'
                    % (key, doc.version_label, page, ", ".join('"%s"' % n for n in names)))
        early = out.get("provisional") or {}
        for p, e in waiting:
            text = p.read_text(encoding="utf-8").replace("[[awaiting]]", "[[paragraphs]]")
            # what changed was written from the circular: say where RBI's published text turned out to differ from it
            differs = [a["id"] for a in e["awaiting"] if a["id"] in early.get("differs", [])]
            if differs:
                text = "# RBI's updated version (%s) words these differently from the circular: %s. Check what_changed.\n%s" % (
                    date, ", ".join(differs), text)
            p.write_text(text, encoding="utf-8")
            (self.inst.provisional / "rbi" / p.name).unlink(missing_ok=True)      # RBI's text takes its place
            (self.state.get("provisional") or {}).pop("rbi/" + p.name, None)
        report.update(label=doc.version_label, result="applied", entries=names,
                      paragraphs=out.get("paragraphs"), warnings=out.get("warnings"), provisional=early)

    # ---- 5. an awaiting amendment's old and new text, from the circular

    def provisional_text(self, limit):
        """Place the old and new text of each RBI entry still awaiting RBI's version that has none yet, or whose
        file no longer fits because the text under it has moved on. Each is applied to this run's database, since
        a later amendment can build on an earlier one's paragraphs."""
        if self.provider is None:
            return
        numbers = instance.baseline_numbers(self.inst.db)
        state = self.state.setdefault("provisional", {})
        waiting = []
        for src in provisional.SOURCES:
            for p in sorted((self.inst.entries / src).glob("*.toml")):
                e = instance.read_entry(p, numbers)
                # an entry whose url is not a notification page has no circular the reader can read
                if e["awaiting"] and RE_NOTIFICATION_ID.search(e["circular"]["url"] or ""):
                    waiting.append((e, (src, p)))
        con = sqlite3.connect(self.inst.db)
        try:
            for e, (src, p) in provisional.order(waiting):
                key, path = "%s/%s" % (src, p.name), self.inst.provisional / src / p.name
                if path.exists():
                    try:
                        old = provisional.read(path)
                    except provisional.ProvisionalError as err:
                        self.alert("provisional/%s: %s" % (key, err))
                        continue
                    done = {r[0] for r in con.execute(
                        "SELECT p.para_id FROM change_paragraph cp JOIN paragraph p ON p.id = cp.paragraph_id "
                        "JOIN change c ON c.id = cp.change_id WHERE c.slug = ?", (e["slug"],))}
                    stale = [o["id"] for o in old["operations"] if o["id"] not in done]
                    if not stale:
                        state.pop(key, None)
                        continue
                    if old["review_state"] == "corrected":       # a person's: never rewritten
                        if state.get(key) != {"stale": stale}:
                            state[key] = {"stale": stale}
                            self.alert("provisional/%s no longer fits the text it changes (%s); correct it by hand, or delete "
                                       "it and the reader reads the circular again" % (key, ", ".join(stale)))
                        continue
                rec = state.get(key) or {}
                if rec.get("attempts", 0) >= self.limits["attempts"]:
                    continue
                if limit <= 0:
                    self.report["waiting"].append("provisional/" + key)
                    continue
                limit -= 1
                try:
                    text = self.circular_text(e)
                    amend.run(con, [e])                           # an entry drafted tonight is not in the database yet
                    con.execute("BEGIN")
                    amend.withdraw(con, *con.execute(
                        "SELECT d.id, c.id FROM document d JOIN source s ON s.id = d.source_id, change c WHERE s.name = ? "
                        "AND d.circular_number = ? AND d.type = 'baseline' AND c.slug = ?", (src, e["baseline"], e["slug"])).fetchone())
                    con.execute("COMMIT")
                    got = dict(provisional.extract(self.provider, con, e, text), read=reader.today_in_india())
                    # what is written must read back, and apply to the text as it stands
                    body = provisional.to_toml(got, header=PROVISIONAL_HEADER)
                    applied = provisional.apply(con, e, provisional.check(tomllib.loads(body)))
                    if applied["skipped"]:                        # kept out of the file, or it would be read again every night
                        if not applied["applied"]:
                            raise provisional.ProvisionalError("; ".join("%s: %s" % kv for kv in applied["skipped"].items()))
                        got["operations"] = [o for o in got["operations"] if o["id"] not in applied["skipped"]]
                        got["left"] += [{"id": i, "why": why} for i, why in applied["skipped"].items()]
                        body = provisional.to_toml(got, header=PROVISIONAL_HEADER)
                except sources.FetchError as err:
                    self.unreachable("rbi", "%s: %s" % (key, err))
                    break
                except (llm.LLMError, provisional.ProvisionalError, amend.AmendError, ValueError) as err:
                    if con.in_transaction:
                        con.execute("ROLLBACK")
                    rec = state[key] = {"attempts": rec.get("attempts", 0) + 1, "note": str(err)[:300]}
                    self.report["failed"].append({"key": "provisional/" + key, "error": rec["note"]})
                    if rec["attempts"] >= self.limits["attempts"]:
                        self.alert("provisional/%s: %s (the last of %d nights; the entry stays awaiting RBI's version)"
                                   % (key, rec["note"], rec["attempts"]))
                    continue
                state.pop(key, None)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8")
                left = {x["id"]: x["why"] for x in got["left"]}
                self.report["provisional"].append({"entry": key, "paragraphs": applied["applied"], "left": left, "flags": got["flags"]})
        finally:
            con.close()
        if not state:
            self.state.pop("provisional")

    def circular_text(self, e):
        """The text of the circular an entry describes: the copy read tonight, else fetched once more."""
        m = RE_NOTIFICATION_ID.search(e["circular"]["url"])
        kept = self.inst.raw / "circulars" / "rbi" / ("rbi-%s.html" % m.group(1))
        if not kept.exists() and "rbi" in self.down:
            raise sources.FetchError("RBI did not answer this run")
        body = kept.read_bytes() if kept.exists() else self.fetch.get(e["circular"]["url"], accept="text/html")
        n = reader.rbi_notification(body)
        if n["number"] and squash(n["number"]) != squash(e["circular"]["number"]):
            raise ValueError("the page holds %s, the entry is on %s" % (n["number"], e["circular"]["number"]))
        return n["text"]

    # ---- 4b. RBI's list of amendment Directions

    def watch_rbi_amendments(self):
        """Amendments RBI lists to a loaded baseline that no entry describes: one alert for each, once.

        The notifications index shows only RBI's newest notifications, so an amendment issued before its
        baseline was loaded, taking effect after the version loaded, was never listed to the reader
        (regex-data#39: three Responsible Business Conduct amendments, in effect 1 Jan 2027). RBI's list
        of amendment Directions reaches back further. An amendment matches a baseline when the words in
        brackets in its title are the baseline's ("Commercial Banks - Responsible Business Conduct"). It
        is accounted for by an entry whose circular is that notification (its url's Id, or the same
        title), or by seen.json's "amendments" record: "entered", "alerted", or "in baseline", which a
        person sets when the loaded version already carries it."""
        if not (self.cfg.get("rbi") or {}).get("amendments") or "rbi" in self.down:
            return
        bases = {}
        for b in draft.baselines_of(self.ctx, "rbi"):
            if subject(b["title"]):
                bases[subject(b["title"])] = b
        if not bases:
            return
        self.asked.add("rbi")
        try:
            listed = sources.list_rbi_amendments(self.fetch)
        except sources.FetchError as e:
            self.unreachable("rbi", "RBI amendment list: %s" % e)
            return
        except sources.SourceError as e:
            self.alert("RBI amendment list: %s" % e)
            return
        state = self.state.setdefault("amendments", {})
        by_id, by_title = self.entries_by_notification()
        rep = self.report["amendments"] = {"listed": len(listed), "of_baselines": 0, "missed": []}
        missed = []
        for it in listed:
            base = bases.get(subject(it.title))
            if base is None or "amendment" not in it.title.lower():
                continue
            rep["of_baselines"] += 1
            seen_entry = (self.items.get(it.key) or {}).get("entry")
            path = by_id.get(it.key) or by_title.get(squash(unrevised(it.title))) or seen_entry
            rec = state.get(it.key)
            if path:
                if not rec or rec.get("status") != "entered" or rec.get("entry") != path:
                    state[it.key] = {"title": it.title, "listed": it.listed, "baseline": base["number"],
                                     "status": "entered", "entry": path}
            elif rec and rec.get("status") in ("alerted", "in baseline"):
                continue
            else:
                state[it.key] = {"title": it.title, "listed": it.listed, "baseline": base["number"],
                                 "status": "alerted", "alerted": reader.today_in_india()}
                missed.append(it)
        if missed:
            rep["missed"] = [it.key for it in missed]
            shown = "; ".join("%s (%s, %s) amends %s" % (it.title, it.listed, it.url, state[it.key]["baseline"])
                              for it in missed[:15])
            more = " and %d more" % (len(missed) - 15) if len(missed) > 15 else ""
            self.alert("RBI's list of amendment Directions has %d amendment(s) to a loaded baseline that no entry "
                       "describes: %s%s. Enter each by hand, its paragraphs awaiting RBI's updated version; or, where "
                       "the loaded version already carries it, set its status in seen.json's \"amendments\" to "
                       "\"in baseline\". Each is alerted once." % (len(missed), shown, more))

    def watch_sebi_pages(self):
        """Each SEBI baseline with a page: SEBI updates some master circulars in place (the AIF one five
        times in 2026), putting a new PDF on the same page under the same listing date, so the listings
        never show it. A PDF other than the one loaded alerts once; a person loads it by hand."""
        watched = [b for b in draft.baselines_of(self.ctx, "sebi") if b.get("page")]
        if watched:
            self.asked.add("sebi")
        state = self.state.setdefault("pages", {})
        for base in watched:
            if "sebi" in self.down:
                break
            try:
                pdf = sources.sebi_pdf_url(self.fetch.get(base["page"], accept="text/html"))
            except sources.FetchError as e:
                self.unreachable("sebi", "SEBI baseline page (%s): %s" % (base["number"], e))
                break
            except sources.SourceError as e:
                self.alert("SEBI baseline page (%s): %s" % (base["number"], e))
                continue
            if pdf == base["url"]:
                state.pop(base["number"], None)
            elif state.get(base["number"]) != pdf:
                state[base["number"]] = pdf
                self.alert("SEBI has updated %s (%s) in place: its page now carries %s. Load it by hand: a new file and url "
                           "in its [[baseline]], and its topic map checked against the new text." % (base["title"], base["number"], pdf))
        if not state:
            self.state.pop("pages")

    def entries_by_notification(self):
        """Entry paths by the RBI notification their circular's url names ("rbi:N"), and by squashed circular title."""
        by_id, by_title = {}, {}
        for p in sorted((self.inst.entries / "rbi").glob("*.toml")):
            c = tomllib.loads(p.read_text(encoding="utf-8")).get("circular", {})
            m = RE_NOTIFICATION_ID.search(c.get("url") or "")
            if m:
                by_id["rbi:" + m.group(1)] = self.inst.rel(p)
            if c.get("title"):
                by_title[squash(unrevised(c["title"]))] = self.inst.rel(p)
        return by_id, by_title

    # ---- 4c. FIU-IND's copy of the rules

    def watch_fiu_rules(self):
        """Each FIU-IND baseline's PDF against the version loaded: one alert for each new text, with the paragraph
        ids that differ. The file carries no version date and the amendment is a gazette notification FIU-IND does
        not list, so nothing is applied: a person enters it (docs/configuration.md, FIU-IND)."""
        if "fiu-ind" not in self.cfg or "fiu-ind" in self.down:
            return
        for b in self.inst.baselines():
            if b["source"] != "fiu-ind" or b.get("by_hand"):
                continue
            report = {"baseline": b["url"]}
            self.report["versions"].append(report)
            self.asked.add("fiu-ind")
            try:
                body = self.fetch.get(b["url"], timeout=60, accept="application/pdf")
            except sources.FetchError as e:
                report["result"] = "not read: FIU-IND did not answer"
                self.unreachable("fiu-ind", "FIU-IND rules (%s): %s" % (b["url"], e))
                return
            with tempfile.TemporaryDirectory() as tmp:
                path = pathlib.Path(tmp) / "rules.pdf"
                path.write_bytes(body)
                try:
                    if not body.startswith(b"%PDF"):
                        raise ValueError("not a PDF")
                    doc = load.parse_file("fiu-ind", str(path))
                    checks.run(doc)
                except (checks.CheckError, ValueError) as e:
                    self.alert("FIU-IND rules (%s): %s" % (b["url"], e))
                    continue
            report.update(baseline=doc.number, label=doc.version_label)
            con = sqlite3.connect(self.inst.db)
            try:
                base = next((x for x in draft.baselines_of(self.ctx, "fiu-ind") if squash(x["number"]) == squash(doc.number)), None)
                if base is None:
                    self.alert("FIU-IND rules (%s): the file holds %s, which is not loaded" % (b["url"], doc.number))
                    continue
                current = [u for _, _, u in amend.in_force(con, base["document_id"]).values()]
            finally:
                con.close()
            changed = [c.id for c in diff.diff(current, doc.units)]
            state = self.state.setdefault("rules", {})
            if not changed:
                report["result"] = "unchanged"
                state.pop(doc.number, None)
                if not state:
                    self.state.pop("rules")
                continue
            h = normalise.document_hash(doc.units)
            report.update(result="changed", paragraphs=changed)
            if (state.get(doc.number) or {}).get("hash") == h:
                continue
            key = "fiu-ind/%s-%s.pdf" % (draft.slug_for("fiu-ind", doc.number, ""), reader.today_in_india())
            dest = self.inst.raw / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(body)
            self.new_files.append(key)
            add_original(self.inst, key, body)
            state[doc.number] = {"hash": h, "file": key, "alerted": reader.today_in_india()}
            self.alert("FIU-IND has changed its copy of %s (%s): %s. Kept as raw/%s. Find the gazette amendment behind it, "
                       "enter it in entries/fiu-ind/ naming these paragraphs, and add the file to versions.toml with "
                       "source = \"fiu-ind\". This alert is not repeated for this text."
                       % (doc.title, doc.number, ", ".join(changed[:40]) + (" and %d more" % (len(changed) - 40) if len(changed) > 40 else ""), key))

    # ---- 5. rule summaries

    def summaries(self, limit):
        """Draft missing topics and redraft out-of-date AI-drafted ones, up to limit; rewrite the files that changed."""
        if self.provider is None:
            return
        rep = self.report["summaries"]
        on = reader.today_in_india()
        con = sqlite3.connect(self.inst.db)
        try:
            files, order, todo, older, where = {}, {}, [], [], {}

            def doc_of(t):
                """The loaded baseline a file's topic was written from. A topic name can come from two baselines
                for one product (RBI's Responsible Business Conduct Directions and its Credit Facilities Directions
                both map "microfinance" to loans): each has its own summary, so a topic is known by name and baseline."""
                if t["baseline"] not in where:
                    try:
                        found = summary.baseline(con, t["baseline"])
                    except summary.SummaryError:
                        found = None
                    where[t["baseline"]] = found[0] if found else None
                return where[t["baseline"]]
            for doc_id, src, number, title in con.execute(
                    "SELECT d.id, s.name, d.circular_number, d.title FROM document d JOIN source s ON s.id = d.source_id "
                    "WHERE d.type = 'baseline' AND EXISTS (SELECT 1 FROM topic_map m WHERE m.document_id = d.id)").fetchall():
                doc = {"id": doc_id, "source": src, "number": number, "title": title}
                force = summary.in_force(con, doc_id, on)
                products = [r[0] for r in con.execute(
                    "SELECT DISTINCT p.name FROM (SELECT product_id FROM topic_map WHERE document_id = ? UNION "
                    "SELECT product_id FROM topic_map_also WHERE document_id = ?) m JOIN product p ON p.id = m.product_id "
                    "JOIN product_place pp ON pp.product_id = p.id ORDER BY p.name", (doc_id, doc_id))]
                for product in products:
                    if product not in files:
                        path = self.inst.summaries / (summary.slug(product) + ".toml")
                        files[product] = summary.read(path) if path.exists() else {"product": product, "topics": []}
                    have = {t["name"]: t for t in files[product]["topics"] if doc_of(t) == doc_id}
                    names = summary.topics_for(con, doc_id, product, on)
                    order.setdefault(product, []).extend((name, doc_id) for name in names)
                    for name in names:
                        t = have.get(name)
                        gone = [c for line in t["lines"] for c in line["cites"] if c not in force] if t else []
                        stale = (summary.out_of_date(t, force) + gone) if t else []
                        if t is None:
                            todo.append((doc, product, name, "new"))
                        elif stale and t["review_state"] == "ai_drafted":
                            todo.append((doc, product, name, "out of date"))
                        elif stale:
                            rep["by_hand_out_of_date"].append({"product": product, "topic": name, "paragraphs": sorted(set(stale))})
                        elif t["review_state"] == "ai_drafted" and t["prompt_version"] != summary.PROMPT_VERSION:
                            older.append((doc, product, name, "older prompt"))
            todo += older                       # a newer prompt redrafts last, a few topics a night
            changed = set()
            for doc, product, name, why in todo[:limit]:
                try:
                    t, flags = summary.draft(self.provider, con, doc, product, name, on)
                except (llm.LLMError, summary.SummaryError) as e:
                    rep["failed"].append({"product": product, "topic": name, "error": str(e)[:300]})
                    self.alert("rule summary %s / %s: %s" % (product, name, str(e)[:300]))
                    continue
                topics = [x for x in files[product]["topics"] if (x["name"], doc_of(x)) != (name, doc["id"])] + [t]
                rank = {k: i for i, k in enumerate(order[product])}
                files[product]["topics"] = sorted(topics, key=lambda x: rank.get((x["name"], doc_of(x)), len(rank)))
                changed.add(product)
                rep["drafted"].append({"product": product, "topic": name, "why": why, "lines": len(t["lines"]), "flags": flags})
            rep["waiting"] = max(0, len(todo) - limit)
        finally:
            con.close()
        for product in sorted(changed):
            self.inst.summaries.mkdir(exist_ok=True)
            header = ["Regex's rule summary of %s, by topic: Regex's words, each line citing the paragraphs it rests on." % product,
                      "Drafted by the nightly reader (regex_job.summary). To correct a topic by hand, edit it and set",
                      'review_state = "corrected"; the reader then reports it when it goes out of date instead of redrafting.']
            (self.inst.summaries / (summary.slug(product) + ".toml")).write_text(
                summary.to_toml(files[product], header=header), encoding="utf-8")

    # ---- 7. write

    def finish(self):
        self.state.pop("last_run", None)       # the run's own time is in the report, so a quiet night commits nothing
        if not self.sources:
            self.state.pop("sources", None)
        self.inst.seen.write_text(json.dumps(self.state, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        self.report["finished"] = now()
        self.report["requests"] = self.fetch.requests
        self.inst.raw.mkdir(exist_ok=True)
        (self.inst.raw / "nightly-report.json").write_text(json.dumps(self.report, indent=1, ensure_ascii=False), encoding="utf-8")
        (self.inst.raw / "nightly-new-files.txt").write_text("".join(k + "\n" for k in self.new_files), encoding="utf-8")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(markdown(self.report))
        print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in self.report.items()}, indent=1))
        return 1 if self.report["alerts"] else 0


def squash(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


RE_NOTIFICATION_ID = re.compile(r"NotificationUser\.aspx\?(?:[^#]*&)?Id=(\d+)", re.I)


def subject(title):
    """The words in brackets of an RBI Directions title, squashed: an amendment carries its baseline's.
    'Reserve Bank of India (Commercial Banks - Responsible Business Conduct) Third Amendment Directions, 2026'
    gives 'commercialbanksresponsiblebusinessconduct'. None for a title with no brackets."""
    m = re.search(r"\(([^()]+)\)", title or "")
    return squash(m.group(1)) or None if m else None


def unrevised(title):
    """A listed title without RBI's trailing '(Revised)'."""
    return re.sub(r"\s*\(revised\)\s*$", "", title or "", flags=re.I)


def reissue_of(it, reissues):
    """(title, listed, number) of the SEBI baseline this listed master circular reissues, or None."""
    if it.source != "sebi" or it.extra.get("kind") != "master-circulars":
        return None
    return next((r for r in reissues if it.title.lower().startswith(r[0].lower())), None)


def awaits(e, number, many):
    """Whether an RBI entry's awaiting paragraphs are for this baseline. "rbi" stands for the only one."""
    if e.get("baseline") == "rbi" and not many:
        return True
    return squash(e.get("baseline")) == squash(number)


def markdown(r):
    out = ["## Nightly reader", "", "Listed: %s. New: %d. Requests: %d." % (
        ", ".join("%s %d" % kv for kv in r["listed"].items()) or "nothing", len(r["new"]), r.get("requests", 0))]
    if r.get("llm"):
        out.append("Drafting: %s." % r["llm"])
    for d in r["drafted"]:
        out.append("- Drafted %s: %s (`%s`)%s" % (d["number"], d["title"], d["entry"],
                                                  "; flags: " + "; ".join(d["flags"]) if d["flags"] else ""))
    for d in r["listed_only"]:
        out.append("- Listed only (restricted) %s (`%s`)" % (d["number"], d["entry"]))
    for k in ("entered_already", "not_relevant", "waiting"):
        if r[k]:
            out.append("- %s: %s" % (k.replace("_", " ").capitalize(), ", ".join(r[k])))
    am = r.get("amendments")
    if am:
        out.append("- RBI amendment list: %d listed, %d to loaded baselines, %d with no entry" % (
            am["listed"], am["of_baselines"], len(am["missed"])))
    for v in r.get("versions") or []:
        if v.get("result"):
            out.append("- Baseline page, %s: %s%s" % (v["baseline"], v["result"], " (%s)" % v["label"] if v.get("label") else ""))
        pr = v.get("provisional") or {}
        if pr.get("same") or pr.get("differs"):
            out.append("  - Text read at issue: %d paragraph(s) as RBI published them%s" % (
                len(pr["same"]), "; worded differently: " + ", ".join(pr["differs"]) if pr["differs"] else ""))
    for d in r.get("provisional") or []:
        out.append("- Old and new text read at issue, %s: %d paragraph(s)%s%s" % (
            d["entry"], len(d["paragraphs"]), "; still awaiting: " + "; ".join("%s (%s)" % kv for kv in d["left"].items()) if d["left"] else "",
            "; flags: " + "; ".join(d["flags"]) if d["flags"] else ""))
    sm = r.get("summaries") or {}
    for d in sm.get("drafted", []):
        out.append("- Rule summary %s / %s: %s, %d lines%s" % (d["product"], d["topic"], d["why"], d["lines"],
                                                             "; flags: " + "; ".join(d["flags"]) if d["flags"] else ""))
    for d in sm.get("by_hand_out_of_date", []):
        out.append("- Rule summary %s / %s is out of date (%s); it was written or corrected by a person, so redraft it by hand"
                   % (d["product"], d["topic"], ", ".join(d["paragraphs"])))
    if sm.get("waiting"):
        out.append("- Rule summaries still to draft: %d" % sm["waiting"])
    for d in r.get("unreachable") or []:
        out.append("- Not answering since %s: %s" % (d["since"], d["error"]))
    for d in r.get("recovered") or []:
        out.append("- %s answers again (down since %s)" % (d["source"].upper(), d["since"]))
    for a in r["alerts"]:
        out.append("- **Alert:** %s" % a)
    return "\n".join(out) + "\n\n"


def try_one(inst, args):
    """Draft one circular into raw/tries/, touching nothing else: to compare with a hand entry."""
    run = Run(inst, args)
    src, url = args.try_
    if run.provider is None:
        sys.exit("FAILED: no LLM configured: %s" % run.report.get("llm"))
    if src == "rbi":
        key = "rbi:%s" % re.search(r"Id=(\d+)", url).group(1)
        it = sources.Item(source="rbi", key=key, title="", url=url, doc_url=url)
    elif src == "sebi":
        m = re.search(r"_(\d+)\.html", url)
        key = "sebi:%s" % (m.group(1) if m else "try")
        it = sources.Item(source="sebi", key=key, title="", url=url, doc_url=url)
    elif src == "fiu-ind":
        it = sources.Item(source="fiu-ind", key="fiu-ind:try", title=pathlib.PurePosixPath(url).name, url=url, doc_url=url)
    else:
        it = sources.Item(source="npci", key="npci:try", title=pathlib.PurePosixPath(url).name, url=url, doc_url=url)
    got = run.read(it)
    item = {"source": src, "key": it.key, "title": it.title, "url": url, "listed": got["issued"], "number": got["number"]}
    # The baseline as it stood when the circular was issued, since the hand entry may already be applied;
    # no examples, since the hand entry is what the draft is compared with.
    ctx = dict(run.context(as_of=got["issued"]) if got.get("issued") else run.ctx, examples=[])
    for base in draft.baselines_of(ctx, src):
        log("try: baseline %s as on %s, %d paragraphs in force" % (base["number"], got.get("issued"), len(base["ids"])))
    dest = inst.raw / "tries"
    dest.mkdir(parents=True, exist_ok=True)
    # draft.draft, in steps, so the model's answer is kept even when the code check refuses it
    files = got["files"]
    prompt = draft.build_prompt(item, got["text"], ctx, file_names=[pathlib.Path(f).name for f in files])
    answer = run.provider.complete(prompt, draft.schema_for(ctx), files=files)
    (dest / "answer.json").write_text(json.dumps(answer, indent=1, ensure_ascii=False), encoding="utf-8")
    try:
        try:
            out = draft.check(answer, item, ctx)
        except draft.DraftError as e:          # asked once more, told why, as the nightly run does
            print("asked once more: %s" % e)
            answer = run.provider.complete(draft.again(prompt, e), draft.schema_for(ctx), files=files)
            (dest / "answer-2.json").write_text(json.dumps(answer, indent=1, ensure_ascii=False), encoding="utf-8")
            out = draft.check(answer, item, ctx)
    except draft.DraftError as e:
        e2 = answer.get("entry") or {}           # ids and dates only: logs carry no document text
        print(json.dumps({"relevance": answer.get("relevance"), "timeline": e2.get("timeline"),
                          "paragraphs": [(p["id"], p["operation"]) for p in e2.get("paragraphs") or []]}, indent=1))
        sys.exit("FAILED: the code check refused the draft: %s" % e)
    if out["entry"] is not None:
        out["entry"].update(provider=run.provider.name, model=run.provider.model, prompt_version=draft.PROMPT_VERSION)
    name = (out["entry"] or {}).get("slug") or "not-relevant"
    if out["entry"]:
        (dest / (name + ".toml")).write_text(draft.to_toml(out["entry"], header=["try"] + ["Flag: %s" % f for f in out["flags"]]),
                                             encoding="utf-8")
    (dest / (name + ".json")).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"decision": out["decision"], "slug": name, "flags": out["flags"]}, indent=1))


def main(inst, args):
    """Called by regex_job.instance with the parsed arguments (seed, no_draft, try_)."""
    if not inst.db.exists():
        sys.exit("FAILED: raw/regex.sqlite not found; run the build first")
    if args.try_:
        return try_one(inst, args)
    run = Run(inst, args)
    try:
        if getattr(args, "summaries", False):
            if run.provider is None:
                run.alert("no LLM configured: %s" % run.report.get("llm"))
            run.summaries(run.limits["summaries_at_once"])
        else:
            run.run()
    except Exception as e:                 # write what was done, then fail loudly
        run.alert("the run stopped: %s: %s" % (type(e).__name__, e))
        traceback.print_exc()
    return run.finish()
