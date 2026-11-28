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
import shutil
import sqlite3
import tempfile
import types
import unittest
from unittest import mock

from regex_job import instance, nightly, sources
from tests.util import ENTRIES, SAMPLES, npci_sample, rbi_versions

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
        patch = mock.patch.object(sources, "Fetcher", lambda **kw: real(**dict(kw, opener=fake_sites, sleep=lambda s: None)))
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
