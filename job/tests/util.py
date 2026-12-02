import atexit
import importlib.util
import pathlib
import tempfile

SAMPLES = pathlib.Path(__file__).resolve().parents[2] / "samples"
SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "schema" / "0001_baselines.sql"
RBI_SAMPLE = SAMPLES / "meridia-lantern-directions.html"

_tmp = None


def npci_sample() -> pathlib.Path:
    """The invented Tidepay PDF, built once per test run (PDFs are never committed)."""
    global _tmp
    if _tmp is None:
        _tmp = tempfile.TemporaryDirectory()
        atexit.register(_tmp.cleanup)
        spec = importlib.util.spec_from_file_location("make_tidepay_pdf", SAMPLES / "make_tidepay_pdf.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.make(_tmp.name)
    return pathlib.Path(_tmp.name) / "tidepay-consolidated-circular.pdf"

_sebi_tmp = None


def sebi_sample() -> pathlib.Path:
    """The invented Harbourline master circular PDF, built once per test run."""
    global _sebi_tmp
    if _sebi_tmp is None:
        _sebi_tmp = tempfile.TemporaryDirectory()
        atexit.register(_sebi_tmp.cleanup)
        spec = importlib.util.spec_from_file_location("make_harbourline_pdf", SAMPLES / "make_harbourline_pdf.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.make(_sebi_tmp.name)
    return pathlib.Path(_sebi_tmp.name) / "harbourline-master-circular.pdf"


def sebi_funds_sample() -> pathlib.Path:
    """The invented Harbourline funds master circular PDF, in the chapter layout."""
    sebi_sample()
    return pathlib.Path(_sebi_tmp.name) / "harbourline-funds-master-circular.pdf"


SCHEMAS = "".join(p.read_text() for p in sorted(SCHEMA.parent.glob("0*.sql")))
ENTRIES = SAMPLES / "entries"


def rbi_versions() -> dict:
    """Label -> page bytes for the four versions of the invented Meridia page, oldest first."""
    spec = importlib.util.spec_from_file_location("make_meridia_versions", SAMPLES / "make_meridia_versions.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.versions()
