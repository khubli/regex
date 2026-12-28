# Samples

Invented documents for tests and the demo. Nothing here comes from a real regulator: the bodies, names, numbers and rules are made up. They copy only the *shape* of the real sources, so the parsers meet the same cases.

| File | Stands in for | Made by |
| --- | --- | --- |
| `meridia-lantern-directions.html` | A central bank's Master Direction page, in an updated version with amendment endnotes | Hand-written |
| `meridia-lantern-customer-directions.html` | A second Master Direction from the same central bank, as issued, on knowing the customer: the tests load it beside the first, so one regulator has two baselines | Hand-written |
| `meridia-lantern-transfer-directions.html` | A third Master Direction from the same central bank, on transfers, in the layout that numbers its sections in heading lines, behind a covering letter | Hand-written |
| `meridia-lantern-lending-directions.html` | A fourth Master Direction, on lending, in an updated version that prints its amendments in place: brackets after numbered markers, inserted paragraphs and items (4A, (iiia)), a renumbered first item | Hand-written |
| `meridia-lantern-exchange-directions.html` | The central bank's Master Direction under its foreign exchange law, updated in place: Parts and sections that restart their numbering, inserted and removed paragraphs, amendment and explaining notes, an annex | Hand-written |
| `meridia-lantern-exchange-regulations.html` | Regulations under the same law, as amended, with inserted definitions and a schedule | Hand-written |
| `meridia-lantern-operator-directions.html` | The central bank's consolidated payments Directions, as issued: sections with decimal paragraphs, then (a), (i) and (A) items, a captioned table, a footnote, a repeal table | Hand-written |
| `meridia-lantern-token-directions.html` | The same, in the layout whose sections are lettered | Hand-written |
| `make_harbourline_pdf.py` (second file) | `harbourline-funds-master-circular.pdf`: the same securities regulator's master circular in chapters, like the mutual funds and depositories ones | Run the script; the tests build it |
| `make_harbourline_pdf.py` (third and fourth files) | `harbourline-pilots-master-circular.pdf` and `harbourline-managers-master-circular.pdf`: the layouts of the investment advisers and portfolio managers master circulars | Run the script; the tests build them |
| `make_beacon_pdfs.py` | Two rulebooks a central bank publishes only as PDFs, like RBI's RTGS System Regulations (chapters: `beacon-settlement-regulations.pdf`) and NEFT Procedural Guidelines (sections with (i) and (a) items: `lamp-transfer-guidelines.pdf`) | Run the script; the tests build them |
| `make_saltmarsh_pdf.py` | A government office's consolidated rules, like FIU-IND's copy of the Maintenance of Records Rules, as loaded and as amended: `saltmarsh-cargo-log-rules.pdf` and `saltmarsh-cargo-log-rules-amended.pdf` | Run the script; the tests build them |
| `make_tidepay_pdf.py` | A payment operator's consolidated circular, as a PDF | Run it to write `tidepay-consolidated-circular.pdf` here (needs reportlab). The PDF is not committed, because this repo ignores every `*.pdf`; the tests build it in a temporary folder |
| `make_tidepay_pdf.py` (second file) | `tidelink-consolidated-circular.pdf`: a second consolidated circular with misprinted numbers and harder tables, like the IMPS and NACH ones | Run the script; the tests build it |
| `make_meridia_versions.py` | The earlier versions a central bank keeps of that page | Rebuilds the three versions before the committed one by undoing the invented amendments; the tests call it, or run it to write them to a folder |
| `entries/*.toml` | Hand-written change entries | Four invented amendments to the Meridia Directions (the fourth AI-drafted, with its published version still to come), one standalone Tidepay circular and one restricted one |
| `topics/*.toml` | Topic maps for the two invented baselines | Hand-written |
| `provisional/*.toml` | The fourth amendment's old and new text, as the reader copies it from the circular at issue; the demo shows it marked provisional | Hand-written |
| `summaries/*.toml` | Rule summaries of the invented products (casa, term deposits, upi), one per file: hand-written, AI-drafted and corrected topics, and one line written against an older version, so the demo shows it out of date | Hand-written |
| `listings/` | A central bank's notifications index and notification page, a payment operator's JSON circulars list, and a government office's What's New and Downloads pages | Hand-written; the nightly reader's tests |
| `make_demo_db.py` | The database the app reads | Builds a SQLite file from everything above; the app's tests and local runs use it |

Cases covered are listed at the top of `job/tests/test_rbi_html.py`, `test_rbi_fema.py`, `test_rbi_payments.py`, `test_rbi_pdf.py`, `test_npci_pdf.py` and `test_fiu_pdf.py`.
