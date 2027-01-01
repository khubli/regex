"""An instance folder built from the invented samples: the build, the site config, the originals list
and the nightly reader's seed and no-draft runs, with every request answered from samples/listings.

Cases: a build that loads two baselines, applies three published versions in order and enters the
rest; a build missing an original; an entry naming paragraphs no version carries; [site] incomplete,
pointing at a non-Access domain, or complete; an original listed twice with the same and a different
hash; a seed run that records everything as seen; a run that finds a circular already entered by hand
and drafts nothing without an LLM.
"""
import io
import json
import pathlib
import re
import shutil
import sqlite3
import tempfile
import types
import tomllib
import unittest
import urllib.error
from unittest import mock

from regex_job import instance, llm, nightly, reader, sources, summary
from tests.util import ENTRIES, SAMPLES, fiu_samples, npci_sample, rbi_pdf_samples, rbi_versions, sebi_sample

LISTINGS = SAMPLES / "listings"
CHAIN = (("meridia-jars-amendment-2031", "June 01, 2031"),
         ("meridia-jars-third-amendment-2031", "July 20, 2031"),
         ("meridia-jars-second-amendment-2031", "September 01, 2031"))

CONFIG = """
[[baseline]]
source = "rbi"
file = "baselines/meridia.html"
url = "https://example.invalid/cbm/41"

[[baseline]]
source = "npci"
file = "baselines/tidepay.pdf"
url = "https://example.invalid/tidepay/cc"

[reader]
[reader.rbi]
title_words = ["amendment"]
[reader.npci]
[reader.limits]
delay_seconds = 0

[site]
domain = "regex.example.com"
access_team_domain = "sample-team.cloudflareaccess.com"
access_aud = "sample-aud"
d1_database_id = "00000000-0000-0000-0000-000000000000"
"""


def make_instance(root):
    root = pathlib.Path(root)
    (root / "regex.toml").write_text(CONFIG, encoding="utf-8")
    raw = root / "raw"
    (raw / "baselines").mkdir(parents=True)
    (raw / "rbi").mkdir()
    versions = rbi_versions()
    (raw / "baselines" / "meridia.html").write_bytes(versions["as issued"])
    shutil.copyfile(npci_sample(), raw / "baselines" / "tidepay.pdf")
    chain = []
    for i, (slug, label) in enumerate(CHAIN):
        name = "rbi/version-%d.html" % i
        (raw / name).write_bytes(versions[label])
        chain.append('[[version]]\nfile = "%s"\nlabel = "%s"\nurl = "https://example.invalid/v%d"\nentries = ["%s.toml"]\n'
                     % (name, label, i, slug))
    (root / "versions.toml").write_text("\n".join(chain), encoding="utf-8")
    for src, prefix in (("rbi", "meridia"), ("npci", "tidepay")):
        (root / "entries" / src).mkdir(parents=True)
        for p in ENTRIES.glob(prefix + "*.toml"):
            shutil.copyfile(p, root / "entries" / src / p.name)
    shutil.copytree(SAMPLES / "topics", root / "topics")
    return instance.Instance(root)


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)

    def test_build(self):
        out = instance.build(self.inst)
        self.assertEqual([(b["source"], b["result"]) for b in out["baselines"]], [("rbi", "loaded"), ("npci", "loaded")])
        self.assertEqual([v["result"] for v in out["versions"]], ["applied"] * 3)
        self.assertEqual(out["entries"], 6)
        self.assertEqual(len(out["maps"]), 2)
        self.assertTrue((self.inst.raw / "d1.sql").read_text().startswith("DELETE FROM"))
        con = sqlite3.connect(self.inst.db)
        self.assertEqual(con.execute("SELECT count(*) FROM change").fetchone()[0], 5)      # the restricted one is a document only
        self.assertEqual(con.execute("SELECT count(*) FROM change_awaiting").fetchone()[0] > 0, True)
        con.close()
        again = instance.build(self.inst)           # rebuilt from scratch, same result
        self.assertEqual(again["statements"], out["statements"])

    def test_summaries_are_loaded_and_checked(self):
        shutil.copytree(SAMPLES / "summaries", self.inst.summaries)
        with mock.patch.object(reader, "today_in_india", lambda: "2031-08-01"):
            out = instance.build(self.inst)
        self.assertEqual(sorted(s["product"] for s in out["summaries"]), ["casa", "term deposits", "upi"])
        self.assertEqual([d for s in out["summaries"] for d in s["dropped"]], [])
        self.assertIn("INSERT INTO rule_summary_cite", (self.inst.raw / "d1.sql").read_text())
        (self.inst.summaries / "casa.toml").rename(self.inst.summaries / "savings.toml")
        with self.assertRaisesRegex(instance.InstanceError, "name it casa.toml"):
            instance.build(self.inst)

    def test_missing_original(self):
        (self.inst.raw / "baselines" / "tidepay.pdf").unlink()
        with self.assertRaisesRegex(instance.InstanceError, "tidepay.pdf not found"):
            instance.build(self.inst)

    def test_entry_whose_version_is_not_listed(self):
        text = self.inst.versions.read_text()
        self.inst.versions.write_text(text.split("[[version]]", 2)[0] + "[[version]]" + text.split("[[version]]", 2)[1])
        with self.assertRaisesRegex(instance.InstanceError, "no version in versions.toml carries them"):
            instance.build(self.inst)

    def test_no_config(self):
        with self.assertRaisesRegex(instance.InstanceError, "regex.toml"):
            instance.Instance(self.inst.raw)


class SiteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def inst(self, site):
        (self.root / "regex.toml").write_text(site, encoding="utf-8")
        return instance.Instance(self.root)

    def test_complete(self):
        cfg = instance.site_config(self.inst(CONFIG))
        self.assertIn("workers_dev = false", cfg)
        self.assertIn("preview_urls = false", cfg)
        self.assertIn('routes = [{ pattern = "regex.example.com", custom_domain = true }]', cfg)
        self.assertIn(str(instance.ENGINE / "app" / "src" / "index.ts"), cfg)
        self.assertIn('binding = "ASSETS"', cfg)
        self.assertNotIn("CORRECTIONS_URL", cfg)
        self.assertNotIn("ACCESS_ADMINS", cfg)
        more = CONFIG + 'requests_repo = "me/my-regex"\naccess_admins = ["a@example.com", "b@example.com"]\n'
        cfg = instance.site_config(self.inst(more))
        self.assertIn('REQUESTS_REPO = "me/my-regex"', cfg)
        self.assertIn('ACCESS_ADMINS = "a@example.com,b@example.com"', cfg)
        self.assertNotIn("VISITS", cfg)

    def test_visits_counter(self):
        kv = "0123456789abcdef0123456789abcdef"
        cfg = instance.site_config(self.inst(CONFIG + 'visits_kv = "%s"\n' % kv))
        self.assertIn('VISITS_SITE = "regex"', cfg)
        self.assertIn('[[kv_namespaces]]\nbinding = "VISITS"', cfg)
        self.assertIn('id = "%s"' % kv, cfg)
        self.assertLess(cfg.index("VISITS_SITE"), cfg.index("[[d1_databases]]"), "a var, inside [vars]")
        cfg = instance.site_config(self.inst(CONFIG + 'visits_kv = "%s"\nvisits_site = "rules"\n' % kv))
        self.assertIn('VISITS_SITE = "rules"', cfg)
        with self.assertRaisesRegex(instance.InstanceError, "visits_kv"):
            instance.site_config(self.inst(CONFIG + 'visits_kv = "my-namespace"\n'))
        with self.assertRaisesRegex(instance.InstanceError, "visits_site"):
            instance.site_config(self.inst(CONFIG + 'visits_kv = "%s"\nvisits_site = "a:b"\n' % kv))

    def test_requests_email(self):
        cfg = instance.site_config(self.inst(CONFIG))
        self.assertNotIn("REQUESTS_EMAIL", cfg)
        self.assertNotIn("send_email", cfg)
        more = CONFIG + 'requests_email_from = "regex@example.com"\nrequests_email_to = "me@example.org"\n'
        cfg = instance.site_config(self.inst(more))
        self.assertIn('REQUESTS_EMAIL_FROM = "regex@example.com"', cfg)
        self.assertIn('REQUESTS_EMAIL_TO = "me@example.org"', cfg)
        self.assertLess(cfg.index("REQUESTS_EMAIL_TO"), cfg.index("[[d1_databases]]"), "a var, inside [vars]")
        self.assertIn('[[send_email]]\nname = "REQUESTS_EMAIL"\ndestination_address = "me@example.org"', cfg)
        tomllib.loads(cfg)
        with self.assertRaisesRegex(instance.InstanceError, "go together"):
            instance.site_config(self.inst(CONFIG + 'requests_email_to = "me@example.org"\n'))
        with self.assertRaisesRegex(instance.InstanceError, "requests_email_from should be one email"):
            instance.site_config(self.inst(CONFIG + 'requests_email_from = "Regex"\nrequests_email_to = "me@example.org"\n'))

    def test_owner_byline(self):
        cfg = instance.site_config(self.inst(CONFIG))
        self.assertNotIn("OWNER_", cfg)
        cfg = instance.site_config(self.inst(CONFIG + 'owner_name = "Asha Rao"\nowner_url = "https://example.com"\n'))
        self.assertIn('OWNER_NAME = "Asha Rao"', cfg)
        self.assertIn('OWNER_URL = "https://example.com"', cfg)
        self.assertLess(cfg.index("OWNER_URL"), cfg.index("[[d1_databases]]"), "a var, inside [vars]")
        self.assertIn('OWNER_NAME = "Asha Rao"', instance.site_config(self.inst(CONFIG + 'owner_name = "Asha Rao"\n')))
        with self.assertRaisesRegex(instance.InstanceError, "owner_url needs owner_name"):
            instance.site_config(self.inst(CONFIG + 'owner_url = "https://example.com"\n'))
        with self.assertRaisesRegex(instance.InstanceError, "https://"):
            instance.site_config(self.inst(CONFIG + 'owner_name = "Asha Rao"\nowner_url = "http://example.com"\n'))

    def test_disclaimer(self):
        self.assertNotIn("DISCLAIMER", instance.site_config(self.inst(CONFIG)))
        cfg = instance.site_config(self.inst(CONFIG + "disclaimer = \"\"\"My own views,\n  not my employer's.\"\"\"\n"))
        self.assertIn('DISCLAIMER = "My own views, not my employer\'s."', cfg)
        self.assertLess(cfg.index("DISCLAIMER"), cfg.index("[[d1_databases]]"), "a var, inside [vars]")
        with self.assertRaisesRegex(instance.InstanceError, "disclaimer should be plain text"):
            instance.site_config(self.inst(CONFIG + 'disclaimer = "  "\n'))

    def test_incomplete(self):
        with self.assertRaisesRegex(instance.InstanceError, "access_aud, d1_database_id"):
            instance.site_config(self.inst('[site]\ndomain = "x.example.com"\naccess_team_domain = "t.cloudflareaccess.com"\n'))
        with self.assertRaisesRegex(instance.InstanceError, "cloudflareaccess.com"):
            instance.site_config(self.inst(CONFIG.replace("sample-team.cloudflareaccess.com", "example.com")))
        with self.assertRaisesRegex(instance.InstanceError, "REPLACE"):
            instance.site_config(self.inst(CONFIG.replace("sample-aud", "REPLACE")))

    def test_originals_are_never_replaced(self):
        inst = self.inst(CONFIG)
        instance.add_original(inst, "rbi/a.html", b"one")
        instance.add_original(inst, "rbi/a.html", b"one")
        self.assertEqual(len(instance.originals(inst)), 1)
        with self.assertRaisesRegex(instance.InstanceError, "different hash"):
            instance.add_original(inst, "rbi/a.html", b"two")


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_sites(req, timeout):
    url = req.full_url
    if "NotificationUser.aspx?Id=9102" in url:
        return FakeResponse((LISTINGS / "meridia-notification.html").read_bytes())
    if url == sources.RBI_INDEX:
        return FakeResponse((LISTINGS / "meridia-index.html").read_bytes())
    if url.startswith("https://www.npci.org.in/api/"):
        return FakeResponse((LISTINGS / "tidepay-list.json").read_bytes())
    if url.startswith("https://www.npci.org.in/uploads/"):
        return FakeResponse(npci_sample().read_bytes())
    raise AssertionError("unexpected request: " + url)


class NightlyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)
        instance.build(self.inst)
        real = sources.Fetcher
        for patch in (mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=fake_sites, sleep=lambda s: None))),
                      mock.patch.object(reader, "today_in_india", lambda: "2031-08-01")):
            patch.start()
            self.addCleanup(patch.stop)

    def run_reader(self, **kw):
        args = types.SimpleNamespace(**dict(dict(seed=False, no_draft=True, try_=None), **kw))
        with mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            code = nightly.main(self.inst, args)
        return code, json.loads(self.inst.seen.read_text())["items"], json.loads((self.inst.raw / "nightly-report.json").read_text())

    def test_seed(self):
        code, items, report = self.run_reader(seed=True)
        self.assertEqual(code, 0)
        self.assertEqual(report["listed"], {"rbi": 3, "npci": 4})
        self.assertEqual(items["rbi:9102"]["status"], "before reader")
        self.assertEqual(report["drafted"], [])

    def test_the_first_week_of_january_reads_last_years_npci_list_too(self):
        for day, listed in (("2032-01-07", 8), ("2032-01-08", 4)):
            with mock.patch.object(reader, "today_in_india", lambda: day):
                _, _, report = self.run_reader(seed=True)
            self.assertEqual(report["listed"]["npci"], listed, day)

    def test_a_circular_already_entered(self):
        code, items, report = self.run_reader()
        self.assertEqual(code, 0, report["alerts"])
        self.assertEqual(items["rbi:9102"]["status"], "entered")          # fetched, its number has an entry
        self.assertEqual(items["rbi:9102"]["entry"], "entries/rbi/meridia-jars-fourth-amendment-2031.toml")
        self.assertEqual(items["rbi:9101"]["status"], "not relevant")     # no configured word in the title
        self.assertEqual(report["drafted"], [])
        self.assertEqual(items["npci:NPCI/UPI/OC-13/2026-27|no-file"]["status"], "listed only")   # restricted: no document
        oc14 = items["npci:NPCI/UPI/OC-14/2026-27|/uploads/HPC_OC_14_Refund_timelines_a1b2c3.pdf"]
        self.assertEqual((oc14["status"], oc14["note"]), ("waiting", "waiting for an LLM to be configured"))
        kept = (self.inst.raw / "nightly-new-files.txt").read_text().split()
        self.assertEqual(kept[0], "circulars/rbi/rbi-9102.html")
        self.assertTrue(all((self.inst.raw / k).exists() for k in kept))


class SebiFileTest(unittest.TestCase):
    """A SEBI circular listed straight as a PDF (9 Dec 2026): read from the PDF, with no page asked for."""

    def test_the_pdf_is_read_with_no_page(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        inst = make_instance(tmp.name)
        instance.build(inst)
        asked = []
        pdf = "https://www.sebi.gov.in/sebi_data/commondocs/mar-2031/Tide%20tables_p.pdf"

        def site(req, timeout):
            asked.append(req.full_url)
            return FakeResponse(sebi_sample().read_bytes())
        run = nightly.Run(inst, types.SimpleNamespace(seed=False, no_draft=True, try_=None))
        run.fetch = sources.Fetcher(opener=site, sleep=lambda s: None, log=lambda line: None)
        it = sources.Item(source="sebi", key="sebi:file-mar-2031-tide-tables-p", title="Tide tables", url=pdf, doc_url=pdf,
                          listed="2031-03-28", extra={"kind": "circulars", "file": True})
        got = run.read(it)
        self.assertEqual(asked, [pdf])
        self.assertTrue(got["text"])
        self.assertEqual(run.new_files, ["circulars/sebi/file-mar-2031-tide-tables-p.pdf"])


class InboxTest(unittest.TestCase):
    """[reader.npci] inbox: NPCI's circulars come from files a person put in the R2 bucket, not from NPCI's site,
    which is never asked. An NPCI outage recorded before is dropped."""
    run_reader = NightlyTest.run_reader

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)
        cfg = self.inst.config_path.read_text().replace("[reader.npci]\n", '[reader.npci]\ninbox = "inbox/npci/"\n')
        self.inst.config_path.write_text(cfg)
        self.inst = instance.Instance(self.inst.root)
        instance.build(self.inst)
        self.inst.seen.write_text(json.dumps({"items": {}, "sources": {"npci": {"down_since": "2031-07-01", "alerted": "2031-07-02"}}}))
        self.requests, self.calls = [], []

        def sites(req, timeout):
            self.requests.append(req.full_url)
            return fake_sites(req, timeout)
        real = sources.Fetcher
        for p in (mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=sites, sleep=lambda s: None))),
                  mock.patch.dict("os.environ", {"CLOUDFLARE_API_TOKEN": "t", "CLOUDFLARE_ACCOUNT_ID": "acc"})):
            p.start()
            self.addCleanup(p.stop)

    def r2(self, req, timeout):
        """Cloudflare's R2 API: one listing page with a PDF and a stray file, and the PDF itself."""
        self.calls.append(req.full_url)
        self.assertEqual(req.headers["Authorization"], "Bearer t")
        if "/objects?" in req.full_url:
            return FakeResponse(json.dumps({"success": True, "result_info": {"is_truncated": False}, "result": [
                {"key": "inbox/npci/IMPS_OC_14_Refund_timelines_a1b2c3d4e5.pdf", "size": 10, "last_modified": "2031-08-02T04:00:00Z"},
                {"key": "inbox/npci/notes.txt", "size": 1, "last_modified": "2031-08-02T04:00:00Z"}]}).encode())
        return FakeResponse(npci_sample().read_bytes())

    def test_drafts_from_the_inbox_and_never_asks_npci(self):
        with mock.patch("urllib.request.urlopen", self.r2):
            code, items, report = self.run_reader()
        self.assertFalse([u for u in self.requests if "npci.org.in" in u])
        self.assertTrue(self.calls[0].startswith("https://api.cloudflare.com/client/v4/accounts/acc/r2/buckets/regex-raw/objects?"))
        self.assertIn("prefix=inbox%2Fnpci%2F", self.calls[0])
        self.assertTrue(self.calls[1].endswith("/objects/inbox%2Fnpci%2FIMPS_OC_14_Refund_timelines_a1b2c3d4e5.pdf"))
        self.assertEqual(report["listed"]["npci inbox"], 1)
        it = items["npci:inbox/IMPS_OC_14_Refund_timelines_a1b2c3d4e5.pdf"]
        self.assertEqual((it["status"], it["number"], it["title"]), ("waiting", "NPCI/IMPS/OC-14/2031-32", "Refund timelines"))
        self.assertEqual(it["url"], "https://www.npci.org.in/uploads/IMPS_OC_14_Refund_timelines_a1b2c3d4e5.pdf")
        kept = (self.inst.raw / "nightly-new-files.txt").read_text().split()
        self.assertIn("circulars/npci/IMPS_OC_14_Refund_timelines_a1b2c3d4e5.pdf", kept)
        self.assertNotIn("npci", json.loads(self.inst.seen.read_text()).get("sources", {}))
        self.assertEqual(code, 0, report["alerts"])

    def test_a_circular_already_entered_is_not_entered_again(self):
        """Its real number is known only once it is read: the year in the file name's number is a guess."""
        run = nightly.Run(self.inst, types.SimpleNamespace(seed=False, no_draft=True, try_=None))
        run.provider = types.SimpleNamespace(name="fake", model="fake")
        it = sources.Item(source="npci", key="npci:inbox/x.pdf", title="x", url="u", doc_url="u", number="NPCI/IMPS/OC-14/2031-32",
                          extra={"r2_key": "inbox/npci/x.pdf", "number_guessed": True})
        run.record(it, "waiting", attempts=0)
        out = {"decision": "drafted", "flags": [], "entry": {"circular": {"number": "NPCI/IMPS/OC-14/2030-31"}}}
        with mock.patch.object(run, "read", lambda it: {"number": it.number, "issued": None, "text": "t", "files": []}), \
                mock.patch.object(nightly.draft, "draft", lambda *a, **kw: out):
            run.one(it, {nightly.squash("NPCI/IMPS/OC-14/2030-31"): "entries/npci/imps-oc-14-2030.toml"})
        rec = run.items[it.key]
        self.assertEqual((rec["status"], rec["number"], rec["entry"]),
                         ("entered", "NPCI/IMPS/OC-14/2030-31", "entries/npci/imps-oc-14-2030.toml"))

    def test_no_credentials_is_an_alert(self):
        with mock.patch.dict("os.environ", {"CLOUDFLARE_API_TOKEN": ""}), mock.patch("urllib.request.urlopen", self.r2):
            code, _, report = self.run_reader()
        self.assertEqual(code, 1)
        self.assertIn("needs CLOUDFLARE_API_TOKEN", " ".join(report["alerts"]))
        self.assertEqual(self.calls, [])


class UnreachableTest(unittest.TestCase):
    """A site that refuses the reader (NPCI's 403s from 29 Nov 2026): the first day is in the summary only,
    the second is one alert, later days are quiet, and a day it answers clears it. RBI's index refused:
    its baseline pages are not asked for that run."""
    run_reader = NightlyTest.run_reader

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)
        instance.build(self.inst)
        self.refuse = set()
        self.requests = []

        def sites(req, timeout):
            self.requests.append(req.full_url)
            if any(req.full_url.startswith(r) for r in self.refuse):
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b"denied"))
            return fake_sites(req, timeout)
        real = sources.Fetcher
        patch = mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=sites, sleep=lambda s: None)))
        patch.start()
        self.addCleanup(patch.stop)

    def on(self, day):
        with mock.patch.object(reader, "today_in_india", lambda: day):
            code, _, report = self.run_reader()
        return code, report, json.loads(self.inst.seen.read_text()).get("sources")

    def test_alerts_once_on_the_second_day_then_clears(self):
        self.refuse.add("https://www.npci.org.in/")
        code, report, down = self.on("2031-10-01")
        self.assertEqual((code, report["alerts"]), (0, []))
        self.assertEqual(report["unreachable"][0]["source"], "npci")
        self.assertIn("answered 403", report["unreachable"][0]["error"])
        self.assertEqual(down, {"npci": {"down_since": "2031-10-01"}})
        self.assertEqual(report["listed"], {"rbi": 3})               # RBI is still read
        code, report, down = self.on("2031-10-01")                   # a second run the same day: still quiet
        self.assertEqual(code, 0)
        code, report, down = self.on("2031-10-02")
        self.assertEqual(code, 1)
        self.assertEqual(len(report["alerts"]), 1)
        self.assertIn("NPCI has not answered the reader since 2031-10-01", report["alerts"][0])
        self.assertEqual(down["npci"]["alerted"], "2031-10-02")
        code, report, down = self.on("2031-10-05")
        self.assertEqual((code, report["alerts"]), (0, []))
        self.refuse.clear()
        code, report, down = self.on("2031-10-06")
        self.assertEqual((code, report["alerts"]), (0, []))
        self.assertEqual(report["recovered"], [{"source": "npci", "since": "2031-10-01"}])
        self.assertIsNone(down)
        self.assertNotIn("sources", json.loads(self.inst.seen.read_text()))

    def test_a_list_in_a_new_shape_still_alerts_at_once(self):
        with mock.patch.object(sources, "list_npci", mock.Mock(side_effect=sources.SourceError("no content key"))):
            code, report, down = self.on("2031-10-01")
        self.assertEqual(code, 1)
        self.assertIn("npci list: no content key", report["alerts"][0])
        self.assertIsNone(down)

    def test_rbi_refused_its_pages_are_not_asked(self):
        cfg = self.inst.config_path.read_text().replace('url = "https://example.invalid/cbm/41"\n',
                                                        'url = "https://example.invalid/cbm/41"\npage = "https://example.invalid/page/41"\n')
        self.inst.config_path.write_text(cfg)
        self.inst = instance.Instance(self.inst.root)
        self.refuse.add(sources.RBI_INDEX)
        code, report, down = self.on("2031-10-01")
        self.assertEqual(code, 0)
        self.assertNotIn("https://example.invalid/page/41", self.requests)
        self.assertEqual(report["versions"][0]["result"], "not read: RBI did not answer")
        self.assertEqual(list(down), ["rbi"])


class AmendmentListTest(unittest.TestCase):
    """RBI's list of amendment Directions (regex-data#39): an amendment to a loaded baseline that no entry
    describes is alerted once; one the reader entered, one recorded as in the baseline, and amendments to
    other Directions are quiet; an entry naming the notification in its url accounts for it."""
    run_reader = NightlyTest.run_reader

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)
        cfg = self.inst.config_path.read_text().replace('title_words = ["amendment"]\n',
                                                        'title_words = ["amendment"]\namendments = true\n')
        self.inst.config_path.write_text(cfg)
        self.inst = instance.Instance(self.inst.root)
        instance.build(self.inst)
        self.inst.seen.write_text(json.dumps({"items": {}, "amendments": {"rbi:9031": {"status": "in baseline"}}}))
        self.requests = []

        def sites(req, timeout):
            self.requests.append(req.full_url)
            if req.full_url == sources.RBI_AMENDMENTS:
                return FakeResponse((LISTINGS / "meridia-amendments.html").read_bytes())
            return fake_sites(req, timeout)
        real = sources.Fetcher
        patch = mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=sites, sleep=lambda s: None)))
        patch.start()
        self.addCleanup(patch.stop)

    def amendments(self):
        return json.loads(self.inst.seen.read_text())["amendments"]

    def test_alerts_once_on_an_amendment_with_no_entry(self):
        code, _, report = self.run_reader()
        self.assertEqual(code, 1)
        self.assertEqual(len(report["alerts"]), 1)
        self.assertIn("1 amendment(s) to a loaded baseline", report["alerts"][0])
        self.assertIn("Fifth Amendment Directions, 2031 (2031-06-03", report["alerts"][0])
        self.assertEqual(report["amendments"], {"listed": 5, "of_baselines": 3, "missed": ["rbi:9041"]})
        got = self.amendments()
        self.assertEqual(got["rbi:9041"]["status"], "alerted")
        self.assertEqual(got["rbi:9041"]["baseline"], "CBM/DOR/2031-32/41")
        self.assertEqual((got["rbi:9102"]["status"], got["rbi:9102"]["entry"]),
                         ("entered", "entries/rbi/meridia-jars-fourth-amendment-2031.toml"))
        self.assertEqual(got["rbi:9031"], {"status": "in baseline"})      # set by a person: left alone
        self.assertNotIn("rbi:9040", got)                                 # Small Lantern Banks: another Directions
        self.assertNotIn("rbi:9030", got)                                 # Liquidity: no baseline loaded
        self.assertEqual(self.requests.count(sources.RBI_AMENDMENTS), 1)
        code, _, report = self.run_reader()                               # the next night: quiet
        self.assertEqual((code, report["alerts"]), (0, []))

    def test_an_entry_naming_the_notification_accounts_for_it(self):
        src = self.inst.entries / "rbi" / "meridia-jars-fourth-amendment-2031.toml"
        text = src.read_text().replace("meridia-jars-fourth-amendment-2031", "meridia-jars-fifth-amendment-2031")
        text = text.replace('url = "https://example.invalid/cbm/91"',
                            'url = "https://example.invalid/Scripts/NotificationUser.aspx?Id=9041&Mode=0"')
        (self.inst.entries / "rbi" / "meridia-jars-fifth-amendment-2031.toml").write_text(text)
        code, _, report = self.run_reader()
        self.assertEqual((code, report["alerts"]), (0, []))
        self.assertEqual(self.amendments()["rbi:9041"]["entry"], "entries/rbi/meridia-jars-fifth-amendment-2031.toml")

    def test_off_unless_asked_for(self):
        cfg = self.inst.config_path.read_text().replace("amendments = true\n", "")
        self.inst.config_path.write_text(cfg)
        self.inst = instance.Instance(self.inst.root)
        code, _, report = self.run_reader()
        self.assertEqual(code, 0, report["alerts"])
        self.assertNotIn(sources.RBI_AMENDMENTS, self.requests)
        self.assertNotIn("amendments", report)

    def test_subject(self):
        self.assertEqual(nightly.subject("Reserve Bank of India (Commercial Banks – Responsible Business Conduct) "
                                         "Third Amendment Directions, 2026"), "commercialbanksresponsiblebusinessconduct")
        self.assertEqual(nightly.subject("Reserve Bank of India (Commercial Banks - Responsible Business Conduct) "
                                         "Directions, 2025"), "commercialbanksresponsiblebusinessconduct")
        self.assertIsNone(nightly.subject("Reserve Bank - Integrated Ombudsman Scheme, 2026"))
        self.assertEqual(nightly.unrevised("X Amendment Directions, 2026 (Revised)"), "X Amendment Directions, 2026")


class SebiPageTest(unittest.TestCase):
    """A SEBI baseline with a page (22 Dec 2026): SEBI updates some master circulars in place, so a PDF on
    the page other than the one loaded is alerted once, and forgotten when the new one is loaded."""
    run_reader = NightlyTest.run_reader
    PAGE = "https://www.sebi.gov.in/legal/master-circulars/mar-2031/master-circular-for-wharf-brokers_9100.html"
    LOADED = "https://www.sebi.gov.in/sebi_data/attachdocs/mar-2031/1931234567000.pdf"
    ON_PAGE = "https://www.sebi.gov.in/sebi_data/attachdocs/mar-2031/1931234567890.pdf"      # harbourline-circular-page.html

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)
        shutil.copyfile(sebi_sample(), self.inst.raw / "baselines" / "harbourline.pdf")
        self.configure(self.LOADED)

        def sites(req, timeout):
            if req.full_url == self.PAGE:
                return FakeResponse((LISTINGS / "harbourline-circular-page.html").read_bytes())
            return fake_sites(req, timeout)
        real = sources.Fetcher
        patch = mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=sites, sleep=lambda s: None)))
        patch.start()
        self.addCleanup(patch.stop)

    def configure(self, url):
        base = ('\n[[baseline]]\nsource = "sebi"\nfile = "baselines/harbourline.pdf"\nurl = "%s"\npage = "%s"\n\n[reader]\n'
                % (url, self.PAGE))
        self.inst.config_path.write_text(CONFIG.replace("\n[reader]\n", base))
        self.inst = instance.Instance(self.inst.root)
        instance.build(self.inst)

    def test_alerts_once_until_the_new_file_is_loaded(self):
        code, _, report = self.run_reader()
        self.assertEqual((code, len(report["alerts"])), (1, 1))
        self.assertIn("in place", report["alerts"][0])
        self.assertIn(self.ON_PAGE, report["alerts"][0])
        self.assertEqual(json.loads(self.inst.seen.read_text())["pages"], {"HSB/HO/WBD/WBD-PoD/P/CIR/2031/44": self.ON_PAGE})
        code, _, report = self.run_reader()
        self.assertEqual((code, report["alerts"]), (0, []))
        self.configure(self.ON_PAGE)
        code, _, report = self.run_reader()
        self.assertEqual((code, report["alerts"]), (0, []))
        self.assertNotIn("pages", json.loads(self.inst.seen.read_text()))

    def test_page_is_refused_for_npci(self):
        self.inst.config_path.write_text(CONFIG.replace('source = "npci"', 'source = "npci"\npage = "https://example.invalid/p"'))
        with self.assertRaisesRegex(instance.InstanceError, "page is for RBI and SEBI baselines"):
            instance.Instance(self.inst.root)


FIU_URL = sources.FIU_SITE + "/pdfs/rules/saltmarsh.pdf"
FIU_CONFIG = """
[[baseline]]
source = "fiu-ind"
file = "baselines/saltmarsh.pdf"
url = "%s"
valid_from = "2024-07-19"

[reader]
[reader.fiu-ind]
title_words = ["circular", "guidelines"]
[reader.limits]
delay_seconds = 0
""" % FIU_URL
FIU_ENTRY = """
slug = "fiu-ind-saltmarsh-amendment-2031"
title = "Fog landings are logged within two days"
what_changed = "Fog landings are logged within two days (3(2)) and marked in the log (3(3))."
system_impact = "A log form needs a second date."
who_must_act = ["keepers"]
products = [{ product = "kyc and aml", topic = "record keeping" }]

[circular]
source = "fiu-ind"
number = "G.S.R. 12(E)"
title = "Keeping of Cargo Logs (Amendment) Rules, 2031"
issued = 2031-10-01
url = "https://example.invalid/gazette/12"
type = "amendment"

[amends]
baseline = "G.S.R. 71(E)"

[timeline]
effective = 2031-10-01

[[paragraphs]]
id = "3(2)"
operation = "substitute"

[[paragraphs]]
id = "3(3)"
operation = "insert"
"""


class FiuTest(unittest.TestCase):
    """FIU-IND: its two lists, its circulars read as PDFs, and its copy of the rules, which it replaces in place:
    a new text alerts once and is kept, and a person enters it through versions.toml."""
    run_reader = NightlyTest.run_reader

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        (root / "regex.toml").write_text(FIU_CONFIG, encoding="utf-8")
        (root / "raw" / "baselines").mkdir(parents=True)
        (root / "entries" / "fiu-ind").mkdir(parents=True)
        shutil.copyfile(fiu_samples()["loaded"], root / "raw" / "baselines" / "saltmarsh.pdf")
        self.inst = instance.Instance(root)
        instance.build(self.inst)
        self.rules = fiu_samples()["loaded"].read_bytes()
        self.requests = []

        def site(req, timeout):
            self.requests.append(req.full_url)
            pages = {sources.FIU_NEWS: (LISTINGS / "saltmarsh-news.html").read_bytes(),
                     sources.FIU_DOWNLOADS: (LISTINGS / "saltmarsh-downloads.html").read_bytes(), FIU_URL: self.rules}
            if self.rules is None:
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b"denied"))
            return FakeResponse(pages.get(req.full_url) or fiu_samples()["loaded"].read_bytes())
        real = sources.Fetcher
        patch = mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=site, sleep=lambda s: None)))
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_lists_are_read_and_title_words_pick(self):
        code, items, report = self.run_reader()
        self.assertEqual((code, report["alerts"]), (0, []))
        self.assertEqual(report["listed"], {"fiu-ind": 7})
        self.assertEqual(items["fiu-ind:lanterntender12112031"]["status"], "not relevant")
        self.assertEqual(items["fiu-ind:wk05112031"]["status"], "waiting")            # no LLM is configured here
        self.assertEqual(items["fiu-ind:guidelines-groups"]["status"], "waiting")
        kept = (self.inst.raw / "nightly-new-files.txt").read_text().split()
        self.assertEqual(sorted(kept), ["circulars/fiu-ind/guidelines-groups.pdf", "circulars/fiu-ind/wk05112031.pdf"])
        self.assertEqual(report["versions"][0]["result"], "unchanged")
        self.assertNotIn("rules", json.loads(self.inst.seen.read_text()))

    def test_a_new_text_of_the_rules_alerts_once_and_is_kept(self):
        self.rules = fiu_samples()["amended"].read_bytes()
        with mock.patch.object(reader, "today_in_india", lambda: "2031-10-02"):
            code, _, report = self.run_reader()
        self.assertEqual((code, len(report["alerts"])), (1, 1))
        self.assertIn("(G.S.R. 71(E)): 3(2), 3(3).", report["alerts"][0])
        key = "fiu-ind/g-s-r-71-e-2031-10-02.pdf"
        self.assertEqual((self.inst.raw / key).read_bytes(), self.rules)
        self.assertIn(key, (self.inst.root / "originals.sha256").read_text())
        self.assertIn(key, (self.inst.raw / "nightly-new-files.txt").read_text())
        code, _, report = self.run_reader()                                           # the next night: quiet
        self.assertEqual((code, report["alerts"], report["versions"][0]["result"]), (0, [], "changed"))
        # a person enters the amendment and adds the kept file to the chain
        (self.inst.entries / "fiu-ind" / "saltmarsh-amendment-2031.toml").write_text(FIU_ENTRY)
        (self.inst.root / "versions.toml").write_text(
            '[[version]]\nsource = "fiu-ind"\nfile = "%s"\nlabel = "October 01, 2031"\nurl = "%s"\n'
            'entries = ["saltmarsh-amendment-2031.toml"]\n' % (key, FIU_URL))
        self.inst = instance.Instance(self.inst.root)
        built = instance.build(self.inst)
        self.assertEqual(built["versions"][0]["paragraphs"], ["3(2)", "3(3)"])
        con = sqlite3.connect(self.inst.db)
        self.addCleanup(con.close)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM paragraph_version WHERE valid_from = '2031-10-01'").fetchone()[0], 2)
        code, _, report = self.run_reader()
        self.assertEqual((code, report["versions"][0]["result"]), (0, "unchanged"))
        self.assertNotIn("rules", json.loads(self.inst.seen.read_text()))

    def test_a_file_that_is_not_the_rules_alerts(self):
        self.rules = b"the rules have moved"
        code, _, report = self.run_reader()
        self.assertEqual(code, 1)
        self.assertTrue(any("not a PDF" in a for a in report["alerts"]))

    def test_refused_its_rules_are_not_asked_for(self):
        self.rules = None
        code, _, report = self.run_reader()
        self.assertEqual((code, report["alerts"]), (0, []))
        self.assertEqual(report["unreachable"][0]["source"], "fiu-ind")
        self.assertNotIn(FIU_URL, self.requests)


class Echo(llm.Provider):
    """Answers every summary prompt with one line citing the first paragraph it was given."""
    name = "fake"

    def raw(self, prompt, files):
        m = re.search(r"only from this list: (.*?)\. Every line", prompt)
        if not m:
            raise llm.LLMError("Echo only writes summaries")
        first = m.group(1).split(", ")[0]
        return json.dumps({"lines": [{"text": "A rule from %s." % first, "cites": [first]}]})


class SummaryDraftTest(unittest.TestCase):
    run_reader = NightlyTest.run_reader

    def setUp(self):
        NightlyTest.setUp(self)
        p1 = mock.patch.object(reader, "today_in_india", lambda: "2031-08-01")
        p2 = mock.patch.object(llm, "from_env", lambda env=None: Echo("echo-1"))
        for p in (p1, p2):
            p.start()
            self.addCleanup(p.stop)

    def test_first_drafting_then_only_what_is_out_of_date(self):
        code, _, report = self.run_reader(no_draft=False, summaries=True)
        self.assertEqual(code, 0, report["alerts"])
        drafted = {(d["product"], d["topic"]) for d in report["summaries"]["drafted"]}
        self.assertIn(("casa", "who may open an account"), drafted)
        self.assertIn(("term deposits", "penalties"), drafted)
        self.assertIn(("upi", "settlement"), drafted)
        self.assertNotIn(("casa", "penalties"), drafted)                        # penalties are term deposits only
        self.assertEqual(sorted(p.name for p in self.inst.summaries.glob("*.toml")), ["casa.toml", "term-deposits.toml", "upi.toml"])
        out = instance.build(self.inst)
        self.assertEqual([d for s in out["summaries"] for d in s["dropped"]], [])

        # Nothing changed: nothing to draft.
        code, _, report = self.run_reader(no_draft=False, summaries=True)
        self.assertEqual(report["summaries"]["drafted"], [])

        # A cited paragraph changed since one topic was written; another, corrected by hand, changed too.
        path = self.inst.summaries / "term-deposits.toml"
        s = summary.read(path)
        for t in s["topics"]:
            if t["name"] in ("penalties", "interest rates"):
                t["against"] = {k: "000000000000" for k in t["against"]}
            if t["name"] == "interest rates":
                t["review_state"] = "corrected"
        path.write_text(summary.to_toml(s), encoding="utf-8")
        code, _, report = self.run_reader(no_draft=False, summaries=True)
        self.assertEqual([(d["topic"], d["why"]) for d in report["summaries"]["drafted"]], [("penalties", "out of date")])
        self.assertEqual([d["topic"] for d in report["summaries"]["by_hand_out_of_date"]], ["interest rates"])
        again = {t["name"]: t for t in summary.read(path)["topics"]}
        self.assertNotEqual(set(again["penalties"]["against"].values()), {"000000000000"})
        self.assertEqual(again["interest rates"]["review_state"], "corrected")

        # A topic drafted with an older prompt is redrafted, after anything new or out of date.
        s = summary.read(path)
        for t in s["topics"]:
            if t["name"] == "penalties":
                t["prompt_version"] = "rule-summary-v1"
        path.write_text(summary.to_toml(s), encoding="utf-8")
        code, _, report = self.run_reader(no_draft=False, summaries=True)
        self.assertEqual([(d["topic"], d["why"]) for d in report["summaries"]["drafted"]], [("penalties", "older prompt")])
        self.assertEqual({t["name"]: t for t in summary.read(path)["topics"]}["penalties"]["prompt_version"], summary.PROMPT_VERSION)

    def test_a_draft_that_fails_alerts_only_on_its_last_night(self):
        # Echo cannot draft a circular, so each night's draft fails: the run summary says so, and only the third
        # night, the last attempt, alerts and fails the run.
        last = nightly.LIMITS["attempts"]
        for night in range(1, last + 1):
            code, items, report = self.run_reader(no_draft=False)
            self.assertTrue(report["failed"], night)
            failed = [a for a in report["alerts"] if "draft failed" in a]
            if night < last:
                self.assertEqual((code, failed), (0, []), night)
            else:
                self.assertEqual((code, len(failed)), (1, len(report["failed"])))
        self.assertIn("enter it by hand", failed[0])
        code, items, report = self.run_reader(no_draft=False)              # not tried a fourth time
        self.assertEqual(report["failed"], [])

    def test_a_quiet_night_drafts_a_few(self):
        code, _, report = self.run_reader(no_draft=False)            # the circulars' drafts fail: Echo only writes summaries
        self.assertEqual(len(report["summaries"]["drafted"]), nightly.LIMITS["summaries_per_night"])
        self.assertGreater(report["summaries"]["waiting"], 0)


KYC_MAP = """
source = "rbi"
baseline = "CBM/DOR/2031-32/64"
products = ["kyc and aml"]

[[rules]]
paragraphs = ["1", "2"]
topic = "scope"

[[rules]]
paragraphs = ["3", "4", "5", "6"]
topic = "knowing the holder"
"""


class TwoBaselinesTest(unittest.TestCase):
    """A regulator with two baselines: RBI's deposits Directions and its customer Directions, each with its own
    page and products. Cases: both load and both are watched; the "rbi" shorthand is refused where it is
    ambiguous, in an entry and in a summary; the drafting context lists both with their products."""
    run_reader = NightlyTest.run_reader

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)
        root = self.inst.root
        shutil.copyfile(SAMPLES / "meridia-lantern-customer-directions.html", root / "raw" / "baselines" / "customer.html")
        cfg = CONFIG.replace('url = "https://example.invalid/cbm/41"\n',
                             'url = "https://example.invalid/cbm/41"\npage = "https://example.invalid/page/41"\n'
                             'scope = "any circular on what lantern banks must do for jars"\n')
        cfg = cfg.replace("[reader]", '[[baseline]]\nsource = "rbi"\nfile = "baselines/customer.html"\n'
                                      'url = "https://example.invalid/cbm/64"\npage = "https://example.invalid/page/64"\n\n[reader]')
        (root / "regex.toml").write_text(cfg, encoding="utf-8")
        (root / "topics" / "meridia-customer.toml").write_text(KYC_MAP, encoding="utf-8")
        self.inst = instance.Instance(root)
        versions = rbi_versions()
        pages = {"https://example.invalid/page/41": versions["September 01, 2031"],
                 "https://example.invalid/page/64": (SAMPLES / "meridia-lantern-customer-directions.html").read_bytes()}
        self.requests = []

        def sites(req, timeout):
            self.requests.append(req.full_url)
            if req.full_url in pages:
                return FakeResponse(pages[req.full_url])
            return fake_sites(req, timeout)
        real = sources.Fetcher
        patch = mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=sites, sleep=lambda s: None)))
        patch.start()
        self.addCleanup(patch.stop)

    def test_both_load_and_both_are_watched(self):
        out = instance.build(self.inst)
        self.assertEqual([(b["number"], b["result"]) for b in out["baselines"]],
                         [("CBM/DOR/2031-32/41", "loaded"), ("HPC/TIDE/CC/01", "loaded"), ("CBM/DOR/2031-32/64", "loaded")])
        self.assertEqual(len(out["maps"]), 3)
        code, _, report = self.run_reader()
        self.assertEqual(code, 0, report["alerts"])
        self.assertEqual([(v["baseline"], v["result"]) for v in report["versions"]],
                         [("CBM/DOR/2031-32/41", "unchanged"), ("CBM/DOR/2031-32/64", "unchanged")])
        self.assertIn("https://example.invalid/page/64", self.requests)

    def test_a_page_that_holds_another_baseline_alerts(self):
        instance.build(self.inst)
        cfg = self.inst.config_path.read_text().replace('page = "https://example.invalid/page/64"', 'page = "https://example.invalid/page/41"')
        self.inst.config_path.write_text(cfg)
        self.inst = instance.Instance(self.inst.root)
        code, _, report = self.run_reader()
        self.assertEqual(code, 1)
        self.assertIn("RBI baseline page for CBM/DOR/2031-32/64 holds CBM/DOR/2031-32/41", report["alerts"][0])

    def test_context_lists_both_with_their_products(self):
        instance.build(self.inst)
        run = nightly.Run(self.inst, types.SimpleNamespace(seed=False, no_draft=True, try_=None))
        got = {b["number"]: b for b in run.ctx["baselines"]}
        self.assertEqual(got["CBM/DOR/2031-32/64"]["products"], ["kyc and aml"])
        self.assertEqual(got["CBM/DOR/2031-32/41"]["products"], ["casa", "term deposits"])
        self.assertEqual(got["CBM/DOR/2031-32/41"]["scope"], "any circular on what lantern banks must do for jars")
        self.assertEqual(got["CBM/DOR/2031-32/64"]["page"], "https://example.invalid/page/64")

    def test_the_source_shorthand_is_refused_when_ambiguous(self):
        p = self.inst.entries / "rbi" / "meridia-jars-fourth-amendment-2031.toml"
        p.write_text(p.read_text().replace('baseline = "CBM/DOR/2031-32/41"', 'baseline = "rbi"'), encoding="utf-8")
        with self.assertRaisesRegex(instance.InstanceError, "2 rbi baselines are loaded"):
            instance.build(self.inst)
        p.write_text(p.read_text().replace('baseline = "rbi"', 'baseline = "CBM/DOR/2031-32/41"'), encoding="utf-8")
        shutil.copytree(SAMPLES / "summaries", self.inst.summaries)        # these say baseline = "rbi"
        with mock.patch.object(reader, "today_in_india", lambda: "2031-08-01"), \
                self.assertRaisesRegex(summary.SummaryError, "give the baseline's number"):
            instance.build(self.inst)
        for f in self.inst.summaries.glob("*.toml"):
            f.write_text(f.read_text().replace('baseline = "rbi"', 'baseline = "CBM/DOR/2031-32/41"'), encoding="utf-8")
        with mock.patch.object(reader, "today_in_india", lambda: "2031-08-01"):
            out = instance.build(self.inst)
        self.assertEqual([d for s in out["summaries"] for d in s["dropped"]], [])

    def test_a_topic_two_baselines_give_one_product_has_a_summary_for_each(self):
        # 15 Dec 2026: a topic name mapped to one product from two baselines was redrafted every night, from
        # each baseline in turn, because the file held it once. Each baseline now keeps its own.
        (self.inst.root / "topics" / "meridia-customer.toml").write_text(KYC_MAP.replace('"5", "6"]', '"5"]') + """
[[rules]]
paragraphs = ["6"]
products = ["kyc and aml", "casa"]
topic = "who may open an account"
""", encoding="utf-8")
        instance.build(self.inst)
        with mock.patch.object(reader, "today_in_india", lambda: "2031-08-01"), \
                mock.patch.object(llm, "from_env", lambda env=None: Echo("echo-1")):
            code, _, report = self.run_reader(no_draft=False, summaries=True)
            self.assertEqual(code, 0, report["alerts"])
            mine = [t["baseline"] for t in summary.read(self.inst.summaries / "casa.toml")["topics"]
                    if t["name"] == "who may open an account"]
            self.assertEqual(sorted(mine), ["CBM/DOR/2031-32/41", "CBM/DOR/2031-32/64"])
            code, _, report = self.run_reader(no_draft=False, summaries=True)
            self.assertEqual(report["summaries"]["drafted"], [])                # nothing flips back and forth
            out = instance.build(self.inst)
        self.assertEqual([d for s in out["summaries"] for d in s["dropped"]], [])

    def test_baseline_keys_are_checked(self):
        cfg = self.inst.config_path.read_text().replace('page = "https://example.invalid/page/64"', 'pages = "x"')
        self.inst.config_path.write_text(cfg)
        with self.assertRaisesRegex(instance.InstanceError, "unknown key pages"):
            instance.Instance(self.inst.root)

    def test_which_entries_await_which_baseline(self):
        self.assertTrue(nightly.awaits({"baseline": "rbi"}, "CBM/DOR/2031-32/41", False))
        self.assertFalse(nightly.awaits({"baseline": "rbi"}, "CBM/DOR/2031-32/41", True))
        self.assertTrue(nightly.awaits({"baseline": "CBM/DOR/2031-32/64"}, "CBM/DOR/2031-32/64", True))
        self.assertFalse(nightly.awaits({"baseline": "CBM/DOR/2031-32/64"}, "CBM/DOR/2031-32/41", True))

    def test_a_sebi_reissue_is_matched_to_its_baseline(self):
        reissues = [("Master Circular for Harbour Brokers", "2031-06-17", "HSB/MC/1"),
                    ("Master Circular for Harbour Funds", "2031-03-20", "HSB/MC/2")]
        it = types.SimpleNamespace(source="sebi", extra={"kind": "master-circulars"}, title="Master Circular for Harbour Funds")
        self.assertEqual(nightly.reissue_of(it, reissues)[2], "HSB/MC/2")
        it.extra = {"kind": "circulars"}
        self.assertIsNone(nightly.reissue_of(it, reissues))


class FetchMissingTest(unittest.TestCase):
    """A baseline or version added to an instance already set up: fetched once, recorded only by the nightly run."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)
        for name in ("baselines/meridia.html", "baselines/tidepay.pdf", "rbi/version-0.html", "rbi/version-1.html"):
            instance.add_original(self.inst, name, (self.inst.raw / name).read_bytes())
        self.body = (self.inst.raw / "rbi" / "version-2.html").read_bytes()
        (self.inst.raw / "rbi" / "version-2.html").unlink()          # the version added since setup
        self.urls = []

        def urlopen(req, timeout):
            self.urls.append(req.full_url)
            r = FakeResponse(self.body)
            r.headers = {"Content-Type": "text/html; charset=utf-8"}
            return r
        patch = mock.patch("urllib.request.urlopen", urlopen)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_check_fetches_without_recording(self):
        got = instance.fetch_missing(self.inst, record=False, delay=0)
        self.assertEqual([(g["file"], g["fetched"]) for g in got], [("rbi/version-2.html", True)])
        self.assertEqual(self.urls, ["https://example.invalid/v2"])
        self.assertNotIn("rbi/version-2.html", self.inst.originals.read_text())
        instance.build(self.inst)

    def test_the_nightly_run_records_and_lists_it(self):
        listing = self.inst.raw / "new.txt"
        instance.fetch_missing(self.inst, listing=listing, delay=0)
        self.assertIn("rbi/version-2.html", self.inst.originals.read_text())
        self.assertEqual(listing.read_text(), "rbi/version-2.html\n")
        self.assertEqual(instance.fetch_missing(self.inst, listing=listing, delay=0), [])     # nothing left to fetch
        self.assertEqual(len(self.urls), 1)


class FingerprintTest(unittest.TestCase):
    """A deploy reuses the nightly run's database only when both folders have the same fingerprint."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "one"
        self.root.mkdir()
        self.inst = make_instance(self.root)
        for p in sorted((self.inst.raw).rglob("*.*")):
            instance.add_original(self.inst, p.relative_to(self.inst.raw).as_posix(), p.read_bytes())
        self.key = instance.fingerprint(self.inst)

    def test_a_checkout_of_the_same_files_has_the_same_one(self):
        other = pathlib.Path(self.tmp.name) / "two"
        shutil.copytree(self.root, other, ignore=shutil.ignore_patterns("raw"))     # raw/ is not in the checkout
        self.assertRegex(self.key, "^[0-9a-f]{64}$")
        self.assertEqual(instance.fingerprint(instance.Instance(other)), self.key)
        instance.build(self.inst)                                                    # building changes nothing it covers
        self.assertEqual(instance.fingerprint(self.inst), self.key)

    def test_anything_the_build_reads_changes_it(self):
        entry = next(self.inst.entries.rglob("*.toml"))
        new = {"seen.json": "{}\n", "summaries/jars.toml": "x = 1\n", "provisional/rbi/a.toml": "x = 1\n",
               "topics/new.toml": "x = 1\n", entry.relative_to(self.root).as_posix(): entry.read_text() + "\n# note\n",
               "regex.toml": CONFIG + "\n# note\n"}
        keys = {self.key}
        for name, text in new.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            keys.add(instance.fingerprint(self.inst))
        with mock.patch.object(reader, "today_in_india", lambda: "2031-01-01"):
            keys.add(instance.fingerprint(self.inst))
        engine = pathlib.Path(self.tmp.name) / "engine"
        shutil.copytree(instance.ENGINE / "job", engine / "job")
        shutil.copytree(instance.SCHEMA, engine / "schema")
        for rel in ("job/regex_job/amend.py", "schema/0001_baselines.sql"):
            with (engine / rel).open("a", encoding="utf-8") as f:
                f.write("\n")
            with mock.patch.object(instance, "ENGINE", engine), mock.patch.object(instance, "SCHEMA", engine / "schema"):
                keys.add(instance.fingerprint(self.inst))
        self.assertEqual(len(keys), 1 + len(new) + 3)

    def test_none_while_an_original_is_not_recorded(self):
        lines = self.inst.originals.read_text().splitlines()
        self.inst.originals.write_text("\n".join(lines[:-1]) + "\n")
        self.assertIsNone(instance.fingerprint(self.inst))


class ByHandTest(unittest.TestCase):
    """A baseline the site serves to a person only (RBI's PDF host answers a program with a captcha page):
    never fetched; the owner puts it at raw/FILE and it is kept in R2 like any other original."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = make_instance(self.tmp.name)
        for name in ("baselines/meridia.html", "baselines/tidepay.pdf", "rbi/version-0.html", "rbi/version-1.html",
                     "rbi/version-2.html"):
            instance.add_original(self.inst, name, (self.inst.raw / name).read_bytes())
        cfg = self.inst.config_path.read_text().replace("[reader]\n", (
            '[[baseline]]\nsource = "rbi"\nfile = "baselines/lamp.pdf"\nurl = "https://example.invalid/lamp.pdf"\n'
            'by_hand = true\n\n[reader]\n'), 1)
        self.inst.config_path.write_text(cfg)
        self.inst = instance.Instance(self.inst.root)
        self.urls = []
        patch = mock.patch("urllib.request.urlopen", lambda req, timeout: self.urls.append(req.full_url))
        patch.start()
        self.addCleanup(patch.stop)

    def test_missing_it_says_how_to_get_it_and_fetches_nothing(self):
        with self.assertRaisesRegex(instance.InstanceError, "by hand.*open https://example.invalid/lamp.pdf in a browser"):
            instance.fetch_missing(self.inst, record=False, delay=0)
        with self.assertRaisesRegex(instance.InstanceError, "by hand"):
            instance.fetch_baselines(self.inst, delay=0)
        self.assertEqual(self.urls, [])

    def test_put_in_raw_it_is_recorded_and_loaded(self):
        shutil.copyfile(rbi_pdf_samples()[1], self.inst.raw / "baselines" / "lamp.pdf")
        listing = self.inst.raw / "new.txt"
        got = instance.fetch_missing(self.inst, listing=listing, delay=0)
        self.assertEqual([g["file"] for g in got], ["baselines/lamp.pdf"])
        self.assertEqual(listing.read_text(), "baselines/lamp.pdf\n")
        self.assertEqual(self.urls, [])
        out = instance.build(self.inst)
        lamp = [b for b in out["baselines"] if b["number"] == "Lamp Transfer System - Procedural Guidelines"]
        self.assertEqual(lamp[0]["paragraphs"], 24)

    def test_a_page_in_place_of_the_file_is_refused(self):
        (self.inst.raw / "baselines" / "lamp.pdf").write_bytes(b"<!DOCTYPE html><html>captcha</html>")
        with self.assertRaisesRegex(instance.InstanceError, "not the kind of file its name says"):
            instance.fetch_missing(self.inst, delay=0)

    def test_a_file_must_be_html_or_pdf(self):
        cfg = self.inst.config_path.read_text().replace("baselines/lamp.pdf", "baselines/lamp.docx")
        self.inst.config_path.write_text(cfg)
        with self.assertRaisesRegex(instance.InstanceError, "must end in .html or .pdf"):
            instance.Instance(self.inst.root)


class ExampleTest(unittest.TestCase):
    """The starter instance in examples/instance must read, and refuse to deploy until [site] is filled in."""

    def test_example_instance(self):
        inst = instance.Instance(instance.ENGINE / "examples" / "instance")
        self.assertEqual([b["source"] for b in inst.baselines()], ["rbi", "npci", "sebi"])
        self.assertEqual(sorted(inst.cfg["reader"]), ["examples", "limits", "npci", "rbi", "sebi"])
        with self.assertRaisesRegex(instance.InstanceError, "REPLACE"):
            instance.site_config(inst)
        from regex_job import topics
        self.assertEqual(sorted(topics.read(p)["source"] for p in inst.topics.glob("*.toml")), ["npci", "rbi", "sebi"])


if __name__ == "__main__":
    unittest.main()
