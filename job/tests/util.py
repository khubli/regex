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
