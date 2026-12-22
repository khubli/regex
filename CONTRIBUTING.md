# Contributing to Regex

Thanks for helping. Regex is small on purpose: plain Python for the job, one Worker for the site, no frameworks, no server of its own. Changes that keep it that way are the easiest to accept.

## The one hard rule

**No regulator content in this repository, ever.** Nothing fetched from RBI, NPCI, SEBI, FIU-IND or any regulator is committed: no PDFs, no HTML, no paragraph text, no extracts in tests or fixtures. Tests run against invented documents in `samples/` (the Central Bank of Meridia, the Tidepay payment operator, the Harbourline securities board), which copy only the *shape* of the real sources. If a real document breaks a parser, describe the layout in your own words and add an invented sample that has it.

## Run it

```sh
pip install -r job/requirements.txt
cd job && python -m unittest            # the job: parsers, apply, checks, the reader, the instance
cd ../app && npm ci
npm run check && npm test               # the site and MCP server over the demo database (Node 22.18 or later)
npm run demo -- _site /                 # the demo as static pages
```

Python 3.12 or later. Nothing calls a regulator or a model in the tests: listings are read from `samples/listings/`, models are a fake provider with canned replies.

## Where things live

| Path | What |
|---|---|
| `job/regex_job/rbi_html.py`, `npci_pdf.py`, `sebi_pdf.py`, `fiu_pdf.py` | Parsers: a regulator document to numbered paragraphs with tables and footnotes |
| `job/regex_job/checks.py` | The checks every parse must pass before anything is written |
| `job/regex_job/load.py` | Load a baseline into the database |
| `job/regex_job/entry.py` | The change entry format (TOML) and its checks |
| `job/regex_job/amend.py`, `diff.py`, `normalise.py` | Enter entries; apply a regulator's published version by paragraph diff |
| `job/regex_job/sources.py`, `reader.py` | The regulators' lists and circular pages; the polite fetcher |
| `job/regex_job/draft.py`, `prompts/` | The drafting prompt and the code check of the model's answer |
| `job/regex_job/llm.py` | The provider interface: Claude subscription, Claude API, OpenRouter, a fake for tests |
| `job/regex_job/topics.py`, `export.py` | Topic maps; the SQL that loads D1 |
| `job/regex_job/instance.py`, `nightly.py` | Running an instance: build, setup, the nightly reader, originals in R2, the site's config |
| `schema/` | D1 migrations, also applied to the local SQLite file |
| `app/src/` | The Worker: routes, Access check, queries, screens, the MCP server |
| `app/public/` | Styles, fonts, icon, service worker |
| `samples/` | Invented documents, entries, topic maps and listings; `make_demo_db.py` builds the demo database |
| `action.yml` | The GitHub Action instances use |
| `examples/instance/` | The starter private repository |
| `docs/` | Setup, configuration, how it works; the concept, PRD, technical design and spike findings behind it |

## Common changes

- **A parser fix.** Add the case to the invented sample (or a new one), a test in `job/tests/test_rbi_html.py`, `test_npci_pdf.py`, `test_sebi_pdf.py` or `test_fiu_pdf.py` that fails without the fix, then the fix.
- **A new source or baseline.** Read `docs/technical-design.md` first: a source needs a list adapter, a parser that returns a `ParsedDocument`, invented samples and checks. Products and roles are in `schema/`.
- **A screen.** Change `app/src/views.ts` and `pages.ts`, with a test in `app/test/screens.test.ts` over the demo database.

## Pull requests

- Keep each change focused, with a test that would fail without it.
- `python -m unittest` and `npm test` must pass; CI runs both.
- Logs and command output carry ids and counts, never document text.
- Write messages and UI text the way the rest reads: plain, specific, to the reader. Dates in data are ISO.
- If a change contradicts `docs/prd.md` or `docs/technical-design.md`, update the doc in the same change.

## Questions and ideas

Open an issue. For anything security-related, see [SECURITY.md](SECURITY.md) instead.
