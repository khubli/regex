"""Build the demo database from the invented samples only: both baselines, every sample entry, the topic maps.

    python samples/make_demo_db.py out/regex.sqlite

The app's tests and local runs use this file. It holds no regulator content.
"""
import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "job"))

from regex_job import amend, checks, entry, load, npci_pdf, rbi_html, topics  # noqa: E402
from tests import util  # noqa: E402

# Applied in the order their versions were published.
CHAIN = (("meridia-jars-amendment-2031", "June 01, 2031"),
         ("meridia-jars-third-amendment-2031", "July 20, 2031"),
         ("meridia-jars-second-amendment-2031", "September 01, 2031"))
# Entered without a version: standalone, restricted, and an amendment whose version is not out yet.
STANDALONE = ("tidepay-oc-12", "tidepay-oc-13-restricted", "meridia-jars-fourth-amendment-2031")


def make(path):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    try:
        con.executescript(util.SCHEMAS)
        versions = util.rbi_versions()
        for doc, url in ((rbi_html.parse(versions["as issued"]), "https://example.invalid/cbm/41"),
                         (npci_pdf.parse(str(util.npci_sample())), "https://example.invalid/tidepay/cc")):
            checks.run(doc)
            load.write(con, doc, source_url=url)
        for slug, label in CHAIN:
            amend.run(con, [entry.read(util.ENTRIES / (slug + ".toml"))], rbi_html.parse(versions[label]),
                      version_url="https://example.invalid/cbm/41/" + label.replace(" ", "-").replace(",", ""))
        amend.run(con, [entry.read(util.ENTRIES / (name + ".toml")) for name in STANDALONE])
        for m in sorted((ROOT / "samples" / "topics").glob("*.toml")):
            topics.write(con, topics.read(m))
    finally:
        con.close()
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(make(sys.argv[1]))
