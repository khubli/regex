"""Run a Regex instance: your own private repository of settings, entries and topic maps.

    python -m regex_job.instance build             # rebuild raw/regex.sqlite and raw/d1.sql from raw/ (fetches nothing)
    python -m regex_job.instance fetch-baselines   # fetch the baselines regex.toml names into raw/ (once, at the start)
    python -m regex_job.instance fetch-originals [--no-record] [--list FILE]
                                                   # fetch a baseline or version added since: named, not yet in originals.sha256
    python -m regex_job.instance nightly [--seed | --no-draft | --try SOURCE URL | --summaries]
    python -m regex_job.instance fingerprint       # one hash over everything the build reads; a database built from the same can be reused
    python -m regex_job.instance originals get|put|put-new FILE   # raw/ <-> the private R2 bucket
    python -m regex_job.instance site-config       # check [site] and write raw/wrangler.toml for the deploy

Every command takes --dir (the instance; defaults to the current folder). The instance holds:

    regex.toml          settings: baselines, the nightly reader, the site
    entries/rbi|npci|sebi|fiu-ind/*.toml   change entries, hand-written or AI-drafted (format: regex_job.entry)
    topics/*.toml       topic maps, one per baseline (format: regex_job.topics)
    provisional/rbi/*.toml   an awaiting amendment's old and new text, read from the circular at issue
                        (format: regex_job.provisional); private, since it holds the regulator's text
    summaries/*.toml    Regex's rule summary of each product, by topic (format: regex_job.summary)
    versions.toml       the baselines' published versions (RBI, FIU-IND), oldest first, with the entries each carries
    seen.json           every circular the nightly reader has listed, and what it did with it
    originals.sha256    the originals the build needs, with their hashes (paths under raw/)
    raw/                downloaded originals and the built database; never committed

Output and logs carry ids, numbers and counts, never document text.
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import time
import tomllib
import urllib.request

ENGINE = pathlib.Path(__file__).resolve().parents[2]
SCHEMA = ENGINE / "schema"
SOURCES = ("rbi", "npci", "sebi", "fiu-ind")
# valid_from: the date its paragraphs are in force from; scope: a line for the drafting prompt on what else
# is in scope; page (RBI): where RBI publishes its updated versions; reissue_title and listed (SEBI): the
# title a reissue of it is listed under, and its own listing date; by_hand: the site serves the file to a
# person only (RBI's PDF host answers a program with a captcha page), so the owner downloads it once in a
# browser and puts it at raw/FILE; it is then kept in R2 like any other original and never fetched.
BASELINE_KEYS = {"source", "file", "url", "valid_from", "scope", "page", "reissue_title", "listed", "by_hand"}
KINDS = {".html": (b"<html", "text/html"), ".pdf": (b"%PDF-", "application/pdf")}


class InstanceError(ValueError):
    pass


def log(*a):
    print(*a, file=sys.stderr, flush=True)


class Instance:
    """Paths and settings of one instance folder."""

    def __init__(self, root):
        self.root = pathlib.Path(root).resolve()
        self.config_path = self.root / "regex.toml"
        if not self.config_path.exists():
            raise InstanceError("%s not found; is --dir an instance folder?" % self.config_path)
        try:
            self.cfg = tomllib.loads(self.config_path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise InstanceError("regex.toml: %s" % e)
        self.raw = self.root / "raw"
        self.db = self.raw / "regex.sqlite"
        self.entries = self.root / "entries"
        self.topics = self.root / "topics"
        self.summaries = self.root / "summaries"
        self.provisional = self.root / "provisional"
        self.versions = self.root / "versions.toml"
        self.seen = self.root / "seen.json"
        self.originals = self.root / "originals.sha256"
        for b in self.baselines():
            if b.get("source") not in SOURCES or not b.get("file") or not b.get("url"):
                raise InstanceError("each [[baseline]] needs source (%s), file and url" % ", ".join(SOURCES))
            unknown = set(b) - BASELINE_KEYS
            if unknown:
                raise InstanceError("[[baseline]] %s: unknown key %s" % (b["file"], ", ".join(sorted(unknown))))
            if pathlib.PurePath(b["file"]).suffix.lower() not in KINDS:
                raise InstanceError("[[baseline]] %s: file must end in .html or .pdf" % b["file"])
            if b.get("page") and b["source"] == "npci":
                raise InstanceError("[[baseline]] %s: page is for RBI and SEBI baselines" % b["file"])
        urls = [b["url"] for b in self.baselines()]
        if len(set(urls)) != len(urls):
            raise InstanceError("two [[baseline]] tables have the same url")

    def baselines(self):
        return self.cfg.get("baseline", [])

    def rel(self, path):
        return str(pathlib.Path(path).relative_to(self.root))

    def version_chain(self):
        if not self.versions.exists():
            return []
        return tomllib.loads(self.versions.read_text(encoding="utf-8")).get("version", [])


def schema_sql():
    """Every migration, in order. Each is safe to re-apply."""
    return "".join(p.read_text(encoding="utf-8") for p in sorted(SCHEMA.glob("0*.sql")))


# ---- build

def baseline_numbers(db):
    """{source: [numbers of its loaded baselines]}."""
    con = sqlite3.connect(db)
    try:
        rows = con.execute("SELECT s.name, d.circular_number FROM document d JOIN source s ON s.id = d.source_id "
                           "WHERE d.type = 'baseline' ORDER BY d.id").fetchall()
    finally:
        con.close()
    out = {}
    for src, number in rows:
        out.setdefault(src, []).append(number)
    return out


def read_entry(path, numbers):
    from . import entry
    e = entry.read(path)
    if e["baseline"] in numbers:                   # "rbi" stands for the loaded RBI baseline, when there is one
        if len(numbers[e["baseline"]]) > 1:
            raise InstanceError("%s: [amends] baseline = %r, but %d %s baselines are loaded (%s); give the number"
                                % (path.name, e["baseline"], len(numbers[e["baseline"]]), e["baseline"],
                                   ", ".join(numbers[e["baseline"]])))
        e["baseline"] = numbers[e["baseline"]][0]
    return e


def build(inst):
    """Rebuild raw/regex.sqlite and raw/d1.sql from the originals in raw/, the entries and the maps."""
    from . import amend, checks, export, freshness, load, provisional, reader, summary, topics
    if not inst.baselines():
        raise InstanceError("regex.toml names no [[baseline]]")
    inst.raw.mkdir(exist_ok=True)
    db = inst.db
    for p in (db, inst.raw / "d1.sql"):
        p.unlink(missing_ok=True)
    report = {"baselines": [], "versions": [], "entries": 0, "provisional": [], "maps": [], "summaries": []}
    con = sqlite3.connect(db)
    try:
        # one transaction: committing each statement alone took 4 seconds or more on ubuntu-slim's disk
        con.executescript("BEGIN;\n%s\nCOMMIT;" % schema_sql())
    finally:
        con.close()
    for b in inst.baselines():
        path = inst.raw / b["file"]
        if not path.exists():
            raise InstanceError("raw/%s not found: fetch it (fetch-baselines) or get it from R2 (originals get)" % b["file"])
        doc = load.parse_file(b["source"], str(path))
        checks.run(doc)
        result = load.write(db, doc, source_url=b["url"], r2_key=b["file"], valid_from=str(b["valid_from"]) if b.get("valid_from") else None)
        report["baselines"].append({"source": b["source"], "number": doc.number, "paragraphs": len(doc.units), "result": result})
    numbers = baseline_numbers(db)
    chain = inst.version_chain()
    in_chain = {(v.get("source", "rbi"), name) for v in chain for name in v["entries"]}
    for v in chain:                     # the baselines' published versions, oldest first (each names its baseline by number)
        src = v.get("source", "rbi")
        if src not in SOURCES:
            raise InstanceError("versions.toml: %s: unknown source %r" % (v["file"], src))
        es = [read_entry(inst.entries / src / name, numbers) for name in v["entries"]]
        doc = load.parse_file(src, str(inst.raw / v["file"]))
        checks.run(doc)
        doc.version_label = doc.version_label or v.get("label")     # FIU-IND's file prints no version date
        out = amend.run(db, es, doc, version_url=v.get("url"), r2_key=v["file"])
        report["versions"].append({"file": v["file"], "result": out.get("version"), "paragraphs": out.get("paragraphs")})
    rest = [p for src in SOURCES for p in sorted((inst.entries / src).glob("*.toml"))
            if (src, p.name) not in in_chain]
    es = [read_entry(p, numbers) for p in rest]
    unapplied = [e["slug"] for e in es if e["paragraphs"]]
    if unapplied:
        raise InstanceError("%s name applied paragraphs, but no version in versions.toml carries them" % ", ".join(unapplied))
    if es:
        amend.run(db, es)
    report["entries"] = len(es) + len(in_chain)
    # Last, over every published version: what an amendment still awaiting its version changes, read from the circular
    early = [(e, provisional.read(f)) for p, e in zip(rest, es) if e["awaiting"]
             and (f := inst.provisional / p.parent.name / p.name).exists()]
    con = sqlite3.connect(db)
    try:
        for e, prov in provisional.order(early):
            report["provisional"].append(dict(provisional.apply(con, e, prov), slug=e["slug"]))
    finally:
        con.close()
    for p in sorted(inst.topics.glob("*.toml")) if inst.topics.is_dir() else []:
        report["maps"].append(topics.write(db, topics.read(p)))
    today = reader.today_in_india()
    seen = json.loads(inst.seen.read_text(encoding="utf-8")) if inst.seen.exists() else {}
    con = sqlite3.connect(db)
    try:
        report["sources"] = freshness.write(con, inst.cfg.get("reader") or {}, seen, today)
    finally:
        con.close()
    for p in sorted(inst.summaries.glob("*.toml")) if inst.summaries.is_dir() else []:
        s = summary.read(p)
        if p.stem != summary.slug(s["product"]):
            raise InstanceError("summaries/%s is for %s; name it %s.toml" % (p.name, s["product"], summary.slug(s["product"])))
        report["summaries"].append(summary.write(db, s, on=today))
    con = sqlite3.connect(db)
    try:
        lines = list(export.statements(con))
        report["review_state"] = dict(con.execute("SELECT review_state, count(*) FROM change GROUP BY 1").fetchall())
    finally:
        con.close()
    (inst.raw / "d1.sql").write_text("\n".join(lines) + "\n", encoding="utf-8")
    report["statements"] = len(lines)
    return report


def fingerprint(inst):
    """One hash over everything build() reads: the instance's files, the originals by their recorded hashes, the
    engine's Python and schema, and today's date in India (the build marks freshness and stale summaries by it).
    Two folders with the same fingerprint build the same database, so a deploy can take the one the nightly run
    just built. None when a baseline or version is not in originals.sha256 yet: nothing here says what it holds."""
    from . import reader
    listed = {n for _, n in originals(inst)}
    if not {b["file"] for b in inst.baselines()} | {v["file"] for v in inst.version_chain()} <= listed:
        return None
    files = [("engine", ENGINE, p) for p in (ENGINE / "job" / "requirements.txt", *SCHEMA.glob("*.sql"),
                                             *(ENGINE / "job" / "regex_job").rglob("*")) if "__pycache__" not in p.parts]
    files += [("instance", inst.root, p) for p in (inst.config_path, inst.versions, inst.seen, inst.originals)]
    files += [("instance", inst.root, p) for d in (inst.entries, inst.topics, inst.summaries, inst.provisional)
              for p in d.rglob("*.toml")]
    h = hashlib.sha256(("built on %s\n" % reader.today_in_india()).encode())
    for side, name, path in sorted((side, p.relative_to(root).as_posix(), p) for side, root, p in files if p.is_file()):
        h.update(("%s %s %s\n" % (side, name, hashlib.sha256(path.read_bytes()).hexdigest())).encode())
    return h.hexdigest()


# ---- baselines

def _fetch(url, name, ua):
    magic, ctype = KINDS[pathlib.PurePath(name).suffix.lower()]
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=60) as r:          # raises on a 4xx or 5xx
        body, got_type = r.read(), r.headers.get("Content-Type", "")
    if ctype not in got_type or magic not in body[:2000].lower() + body[:2000]:
        raise InstanceError("%s did not return the expected kind of file (%s, %d bytes)" % (url, got_type, len(body)))
    return body


def _write(inst, name, body):
    dest = inst.raw / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(dest)


def fetch_baselines(inst, *, user_agent=None, delay=5):
    """One request per baseline, a fixed delay apart, nothing written on a failure. Adds each to originals.sha256."""
    from . import sources
    ua = user_agent or sources.USER_AGENT
    by_hand = {b["file"]: _by_hand(inst, b) for b in inst.baselines() if b.get("by_hand")}     # before any request
    got, fetched = [], 0
    for b in inst.baselines():
        if b["file"] in by_hand:
            body = by_hand[b["file"]]
        else:
            if fetched:
                time.sleep(delay)
            body = _fetch(b["url"], b["file"], ua)
            fetched += 1
            _write(inst, b["file"], body)
        add_original(inst, b["file"], body)
        got.append({"file": b["file"], "bytes": len(body)})
    return got


def _by_hand(inst, b):
    """A baseline downloaded by hand: raw/FILE, which is never fetched."""
    path = inst.raw / b["file"]
    if not path.exists():
        raise InstanceError("raw/%s is downloaded by hand (by_hand): open %s in a browser, save the file as raw/%s, "
                            "then keep it in R2 (fetch-originals --list LIST, then originals put-new LIST)"
                            % (b["file"], b["url"], b["file"]))
    body = path.read_bytes()
    magic, _ = KINDS[path.suffix.lower()]
    if magic not in body[:2000].lower() + body[:2000]:
        raise InstanceError("raw/%s is not the kind of file its name says (%d bytes)" % (b["file"], len(body)))
    return body


def fetch_missing(inst, *, record=True, listing=None, user_agent=None, delay=5):
    """Fetch each baseline in regex.toml and each version in versions.toml that originals.sha256 does not list
    yet: one added to an instance that is already set up. One request each, a fixed delay apart.

    record: add each to originals.sha256 and name it in listing, for `originals put-new` (the nightly run, which
    commits). Without record (a pull request's check, a deploy) it is only fetched into raw/ for this build.
    A file already in raw/ is used as it is, not fetched again."""
    from . import sources
    ua = user_agent or sources.USER_AGENT
    listed = {n for _, n in originals(inst)}
    todo = [(b["file"], b["url"], b) for b in inst.baselines() if b["file"] not in listed]
    for v in inst.version_chain():
        if v["file"] not in listed:
            if not v.get("url"):
                raise InstanceError("versions.toml: %s is not in originals.sha256 and has no url to fetch it from" % v["file"])
            todo.append((v["file"], v["url"], None))
    by_hand = {name: _by_hand(inst, b) for name, _, b in todo if b and b.get("by_hand")}     # before any request
    got, fetched = [], 0
    for name, url, b in todo:
        path = inst.raw / name
        there = path.exists()
        if name in by_hand:
            body = by_hand[name]
        elif there:
            body = path.read_bytes()
        else:
            if fetched:
                time.sleep(delay)
            body = _fetch(url, name, ua)
            fetched += 1
            _write(inst, name, body)
        if record:
            add_original(inst, name, body)
        got.append({"file": name, "bytes": len(body), "fetched": not there})
    if listing:
        pathlib.Path(listing).write_text("".join(g["file"] + "\n" for g in got) if record else "", encoding="utf-8")
    return got


# ---- originals in R2

def originals(inst):
    if not inst.originals.exists():
        return []
    out = []
    for line in inst.originals.read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, name = line.split(None, 1)
            out.append((digest, name.strip()))
    return out


def add_original(inst, name, body):
    digest = hashlib.sha256(body).hexdigest()
    listed = dict((n, d) for d, n in originals(inst))
    if listed.get(name) == digest:
        return
    if name in listed:
        raise InstanceError("raw/%s is in originals.sha256 with a different hash; originals are never replaced" % name)
    with inst.originals.open("a", encoding="utf-8") as f:
        f.write("%s  %s\n" % (digest, name))


def bucket(inst):
    return os.environ.get("REGEX_R2_BUCKET") or inst.cfg.get("site", {}).get("r2_bucket") or "regex-raw"


def wrangler():
    if os.environ.get("WRANGLER"):
        return shlex.split(os.environ["WRANGLER"])
    return [shutil.which("npx") or "npx", "--yes", "wrangler@4"]


def _check_hash(inst, path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise InstanceError("raw/%s does not match originals.sha256" % path.relative_to(inst.raw))


def _r2(inst, verb, name, path):
    cmd = wrangler() + ["r2", "object", verb, "%s/%s" % (bucket(inst), name), "--file", str(path), "--remote"]
    if subprocess.run(cmd, stdout=subprocess.DEVNULL).returncode:
        raise InstanceError("wrangler r2 object %s %s failed" % (verb, name))


def originals_sync(inst, verb, listing=None):
    """get: R2 -> raw/ (checked); put: raw/ -> R2 (checked first); put-new: the files a nightly run kept."""
    done = []
    if verb == "put-new":
        digests = {n: d for d, n in originals(inst)}
        for name in [l.strip() for l in pathlib.Path(listing).read_text(encoding="utf-8").splitlines() if l.strip()]:
            path = inst.raw / name
            if ".." in pathlib.PurePosixPath(name).parts or not path.is_file():
                raise InstanceError("%s is not a file under raw/" % name)
            if name in digests:
                _check_hash(inst, path, digests[name])
            _r2(inst, "put", name, path)
            done.append(name)
        return done
    for digest, name in originals(inst):
        path = inst.raw / name
        if verb == "put":
            _check_hash(inst, path, digest)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
        _r2(inst, verb, name, path)
        if verb == "get":
            _check_hash(inst, path, digest)
        done.append(name)
    return done


# ---- the site

def site_config(inst):
    """Check [site] and return the Worker's wrangler config, with paths into this engine.

    The site must be private: only the custom domain, behind Cloudflare Access, no workers.dev
    or preview URLs. The Worker checks the Access token itself as well."""
    s = inst.cfg.get("site") or {}
    problems = [k for k in ("domain", "access_team_domain", "access_aud", "d1_database_id") if not s.get(k)]
    if problems:
        raise InstanceError("regex.toml [site] needs %s" % ", ".join(problems))
    if "REPLACE" in repr(s):
        raise InstanceError("regex.toml [site] still has a REPLACE value")
    if not s["access_team_domain"].endswith(".cloudflareaccess.com"):
        raise InstanceError("[site] access_team_domain should look like yourteam.cloudflareaccess.com")
    name = s.get("worker_name", "regex")
    lines = [
        "# Written by regex_job.instance site-config from regex.toml; not edited by hand.",
        'name = %s' % json.dumps(name),
        'main = %s' % json.dumps(str(ENGINE / "app" / "src" / "index.ts")),
        'compatibility_date = "2026-11-01"',
        "workers_dev = false",
        "preview_urls = false",
        'routes = [{ pattern = %s, custom_domain = true }]' % json.dumps(s["domain"]),
        "",
        "[assets]",
        'directory = %s' % json.dumps(str(ENGINE / "app" / "public")),
        'binding = "ASSETS"     # the public request page serves its own copy of the stylesheet and fonts',
        "",
        "[vars]",
        'ACCESS_TEAM_DOMAIN = %s' % json.dumps(s["access_team_domain"]),
        'ACCESS_AUD = %s' % json.dumps(s["access_aud"]),
    ]
    if s.get("corrections_url"):
        lines.append('CORRECTIONS_URL = %s' % json.dumps(s["corrections_url"]))
    if s.get("requests_repo"):
        lines.append('REQUESTS_REPO = %s' % json.dumps(s["requests_repo"]))
    admins = s.get("access_admins") or []
    if admins:
        lines.append('ACCESS_ADMINS = %s' % json.dumps(",".join(admins) if isinstance(admins, list) else admins))
    if s.get("owner_url") and not s.get("owner_name"):
        raise InstanceError("[site] owner_url needs owner_name: the request page's footer shows the link beside the name")
    if s.get("owner_name"):
        lines.append('OWNER_NAME = %s' % json.dumps(str(s["owner_name"]).strip()))
    if s.get("owner_url"):
        if not re.fullmatch(r"https://[^\s\"<>]+", str(s["owner_url"])):
            raise InstanceError("[site] owner_url should be an https:// address")
        lines.append('OWNER_URL = %s' % json.dumps(str(s["owner_url"])))
    disclaimer = s.get("disclaimer")
    if disclaimer is not None:
        text = " ".join(str(disclaimer).split())
        if not text or len(text) > 600:
            raise InstanceError("[site] disclaimer should be plain text of at most 600 characters")
        lines.append('DISCLAIMER = %s' % json.dumps(text))
    mail_from, mail_to = s.get("requests_email_from"), s.get("requests_email_to")
    if bool(mail_from) != bool(mail_to):
        raise InstanceError("[site] requests_email_from and requests_email_to go together")
    if mail_from:
        for key, v in (("requests_email_from", mail_from), ("requests_email_to", mail_to)):
            if not re.fullmatch(r"[^\s@<>\"]+@[^\s@<>\"]+\.[^\s@<>\"]{2,}", str(v)):
                raise InstanceError("[site] %s should be one email address" % key)
        lines.append('REQUESTS_EMAIL_FROM = %s' % json.dumps(str(mail_from)))
        lines.append('REQUESTS_EMAIL_TO = %s' % json.dumps(str(mail_to)))
    visits = s.get("visits_kv")
    if visits is not None:
        if not re.fullmatch(r"[0-9a-f]{32}", str(visits)):
            raise InstanceError("[site] visits_kv should be a KV namespace id: 32 lower-case hex characters")
        site = str(s.get("visits_site", "regex"))
        if not re.fullmatch(r"[a-z0-9-]{1,30}", site):
            raise InstanceError("[site] visits_site should be a short name of lower-case letters, digits and dashes")
        lines.append('VISITS_SITE = %s' % json.dumps(site))
    lines += ["", "[[d1_databases]]", 'binding = "DB"',
              'database_name = %s' % json.dumps(s.get("d1_database_name", "regex")),
              'database_id = %s' % json.dumps(s["d1_database_id"]),
              'migrations_dir = %s' % json.dumps(str(SCHEMA))]
    if visits is not None:
        lines += ["", "[[kv_namespaces]]", 'binding = "VISITS"      # the page-view counter (app/src/visits.ts)',
                  'id = %s' % json.dumps(str(visits))]
    if mail_from:
        # Cloudflare's send_email binding, locked to the one address: the Worker emails the owner each new access request.
        lines += ["", "[[send_email]]", 'name = "REQUESTS_EMAIL"', 'destination_address = %s' % json.dumps(str(mail_to))]
    return "\n".join(lines) + "\n"


# ---- command line

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", default=".", help="the instance folder (default: the current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="rebuild raw/regex.sqlite and raw/d1.sql; fetches nothing")
    sub.add_parser("fingerprint", help="print one hash over everything the build reads (nothing when an original is not recorded yet)")
    sub.add_parser("fetch-baselines", help="fetch the baselines regex.toml names into raw/")
    f = sub.add_parser("fetch-originals", help="fetch the baselines and versions named but not yet in originals.sha256")
    f.add_argument("--no-record", action="store_true", help="fetch into raw/ for this build only; leave originals.sha256 alone")
    f.add_argument("--list", help="write the names recorded to this file, for originals put-new")
    n = sub.add_parser("nightly", help="the nightly reader")
    n.add_argument("--seed", action="store_true", help="record everything listed now as seen; draft nothing")
    n.add_argument("--no-draft", action="store_true", help="list, fetch and store, but do not call the LLM")
    n.add_argument("--try", dest="try_", nargs=2, metavar=("SOURCE", "URL"), help="draft one circular into raw/tries/ only")
    n.add_argument("--summaries", action="store_true", help="only draft the rule summaries that are missing or out of date, all of them")
    o = sub.add_parser("originals", help="move the originals between raw/ and the private R2 bucket")
    o.add_argument("verb", choices=["get", "put", "put-new"])
    o.add_argument("listing", nargs="?", help="put-new: the file listing what to upload (raw/nightly-new-files.txt)")
    sub.add_parser("site-config", help="check [site] and write raw/wrangler.toml")
    args = ap.parse_args(argv)
    try:
        inst = Instance(args.dir)
        if args.cmd == "build":
            print(json.dumps(build(inst), indent=1))
        elif args.cmd == "fingerprint":
            print(fingerprint(inst) or "")
        elif args.cmd == "fetch-baselines":
            print(json.dumps(fetch_baselines(inst), indent=1))
        elif args.cmd == "fetch-originals":
            print(json.dumps(fetch_missing(inst, record=not args.no_record, listing=args.list), indent=1))
        elif args.cmd == "nightly":
            from . import nightly
            return nightly.main(inst, args)
        elif args.cmd == "originals":
            if args.verb == "put-new" and not args.listing:
                ap.error("put-new needs the listing file")
            for name in originals_sync(inst, args.verb, args.listing):
                print("%s %s" % (args.verb, name))
        elif args.cmd == "site-config":
            inst.raw.mkdir(exist_ok=True)
            (inst.raw / "wrangler.toml").write_text(site_config(inst), encoding="utf-8")
            print("config ok: raw/wrangler.toml")
    except Exception as e:      # noqa: BLE001 - one plain line, then fail
        from . import amend, checks, summary, topics
        if isinstance(e, (InstanceError, checks.CheckError, amend.AmendError, topics.MapError, summary.SummaryError,
                          ValueError, OSError)):
            print("FAILED: %s" % e, file=sys.stderr)
            return 1
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
