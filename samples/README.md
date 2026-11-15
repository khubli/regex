# Samples

Invented documents for tests and the demo. Nothing here comes from a real regulator: the bodies, names, numbers and rules are made up. They copy only the *shape* of the real sources, so the parsers meet the same cases.

| File | Stands in for | Made by |
| --- | --- | --- |
| `meridia-lantern-directions.html` | A central bank's Master Direction page, in an updated version with amendment endnotes | Hand-written |
| `make_tidepay_pdf.py` | A payment operator's consolidated circular, as a PDF | Run it to write `tidepay-consolidated-circular.pdf` here (needs reportlab). The PDF is not committed, because this repo ignores every `*.pdf`; the tests build it in a temporary folder |

Cases covered are listed at the top of `job/tests/test_rbi_html.py` and `job/tests/test_npci_pdf.py`.
