# Regex - Technical design

Last updated 27 Nov 2026.

Regex serves from Cloudflare like the rest of the khub suite: a nightly job on a runner stores each circular by paragraph, applies amendments as versioned edits, and serves change entries from one database. It implements the MVP PRD (`prd.md`).

## At a glance

```mermaid
flowchart TD
    RBI[RBI notifications] -->|once a night| JOB
    NPCI[NPCI UPI circulars] --> JOB
    SEBI[SEBI circulars] --> JOB
    LLM[LLM provider] <-->|extract, draft| JOB
    subgraph JOB[Nightly job: GitHub Actions, scheduled]
        F[1 Fetch] --> P[2 Parse] --> A[3 Extract, apply] --> D[4 Draft entry] --> V[5 Verify against regulator's version]
    end
    JOB --> R2[(R2 bucket, private: original files)]
    JOB --> D1[(D1: paragraphs, versions, change entries)]
    D1 --> APP[Worker app: regex.khubli.in]
    APP --> UI[Screens: PWA]
    APP --> MCP[MCP server: /mcp]
```

The job writes originals to R2 and structured data to D1; the app, screens and MCP server alike, only ever reads D1.

## Stack

Serving sits on Cloudflare, matching the other khub apps. The nightly job runs on a GitHub Actions runner so it can use any LLM provider, including the `claude -p` command line.

| Part | Choice | Why |
| --- | --- | --- |
| Nightly job | GitHub Actions scheduled workflow, in the private repo | `claude -p` is a command-line tool and cannot run inside a Worker; a runner also has Python for PDFs |
| Raw documents | R2 bucket, private | Originals kept unchanged for re-parsing and diffing; never served publicly |
| Structured data | D1 | Paragraphs, versions and entries are relational and small |
| Web app | Worker serving a PWA at regex.khubli.in | One deploy for API and screens |
| AI | Pluggable provider: Claude API, `claude -p` on a Claude subscription, or OpenRouter | Used for two steps only: reading amendment instructions and drafting the entry |
| MCP server | A second route on the same Worker, `/mcp` | Same queries as the screens, behind the same Access sign-in; the ask bar can reuse them later |
| PDF text | Python in the nightly job, using pdfplumber | NPCI publishes PDFs only. pdfplumber gave the same clause text as pypdf and also exposes character sizes and table positions, which tables and footnotes need (spike 2) |

RBI publishes each notification as an HTML page as well as a PDF, so RBI ingestion reads HTML and avoids PDF parsing.

## Data model

The core idea is that a paragraph has versions with validity dates, and a change entry links the version before to the version after.

| Table | Holds | Key fields |
| --- | --- | --- |
| `source` | One regulator feed | name, list URL, fetch rules |
| `document` | One circular or Master Direction as published | circular number, title, issued date, type (baseline, amendment, standalone, draft), version label (the regulator's own: "as issued", "1.0"), source URL, R2 key, content hash (of the extracted paragraphs, not the raw file), access (public, restricted) |
| `paragraph` | One numbered paragraph of a baseline | document, paragraph id (RBI: 7(3), 27(3)(iv), 32(2)(i)(a), with a schedule prefix for schedule items; NPCI: 12, 12.8, 12.9.1, with a letter for annexures), parent, level, position in the document, chapter or part, marker source (printed marker, list position, or implied) |
| `paragraph_version` | The text of a paragraph over a period | paragraph, text (main text and unnumbered continuations), tables (rows and cells), the regulator's footnotes, content hash over all three, valid from, valid to, introduced by (document), origin (regulator's published version, or operations extracted by the model), verify state (provisional, verified; see "Diff and drafting") |
| `document_version` | One version of a baseline that the regulator published and the job applied | document, the regulator's label, published date, source URL, R2 key, content hash |
| `change` | One change entry | slug, the circular that made it, title, what changed, system impact, review state (hand-written, AI-drafted, corrected), provider, model and prompt version |
| `change_paragraph` | Which paragraph versions a change touched | change, paragraph, version before (empty for an insert), version after (empty for a delete), operation (substitute, insert, delete), scope (paragraph, footnote, phrase), source clause of the amendment |
| `timeline` | Dates per change | draft, comments until, issued, effective, comply by, expires (the date a temporary provision stops applying; moved, not cleared, by a later amendment that changes it, and the row records which change moved it), depends on (document) |
| `applicability` | Who must act | change, role |
| `sector`, `suite`, `product`, `topic` | The product taxonomy (PRD, "Sectors, suites and products") | sector: name, position. suite: name, sector, position. product: name, suite, position; no parent, products are peers. A product with no baseline mapped to it is not covered yet. The taxonomy is fixed by a hand-written file in the engine; a topic is added the first time an entry or a map names it |
| `change_product` | Product mapping | change, product, topic |
| `document_link` | Cross-references | from, to, kind (amends, addendum to, refers to, parallel of) |
| `topic_map` | Which products and topic a baseline's paragraphs belong to, for the product and topic pages | document, paragraph id (or `*` for the whole document), product, topic. One paragraph can belong to several products, so the key includes the product |
| `rule_summary` | Regex's summary of a product's rules in force, one row per line (`schema/0009_rule_summary.sql`, 29 Nov 2026) | product, topic, baseline, position, text, review state, provider, model, prompt version, date written |
| `rule_summary_cite` | The paragraphs a summary line cites | line, paragraph, position, the start of the content hash of the version it was written against |

A change's status (draft, upcoming, in force, expired) is not stored. It follows from the timeline dates and today's date, so it cannot go stale.

A version's validity runs from its valid-from date up to, but not including, its valid-to date; the next version starts on that same date. A new version's valid-from is the change's effective date, not the amendment's issue date or the date the regulator's page was updated.

An amendment, a standalone circular or a document another entry depends on is a `document` row with no paragraphs. Each version of a baseline that the regulator publishes is a `document_version` row; the loaded baseline is recorded as the first one when a later version is first applied.

A paragraph version is the whole paragraph, not just its numbered line. Provisos, notes, explanations, a table and the regulator's own footnotes all belong to the numbered paragraph above them, and an amendment can change only a footnote, so a footnote-only change opens a new version. Superscript markers and the amendment-history endnotes at the foot of an RBI page are stripped before text is stored, hashed or compared: RBI renumbers those endnotes in every version.

A table is stored as rows and cells, not as flattened text. Tables hold a fifth of the NPCI Consolidated Circular, and plain text extraction scrambles the order of their cells. An annexure is one unit holding one table; whether annexure rows need ids of their own is open.

Text is compared and hashed after normalising to letters and digits only, in lower case. The same paragraph differs in spacing and punctuation between an amendment page and the Master Direction page, so a character-for-character comparison almost never matches (spike 4). The stored text keeps its punctuation; only the comparison ignores it.

NPCI parts are units too (`PART II`), because a part can open with unnumbered introductory paragraphs that need a home. A section whose clauses start with no heading line of its own is stored as an empty unit with marker source "implied", so its clauses have a parent. Misprints are kept as printed (22 Dec 2026, the IMPS and NACH Consolidated Circulars): a second part with a numeral already used gets the id `PART IV-2`, and a clause numbered for the next section while that section's own heading, as the contents page gives it, is still to come (8.1 to 8.3 under section 7) keeps its number and hangs under the section it is printed in. With those, the Consolidated Circular v1.0 is 324 units; the RBI baseline as issued is 185.

Not every unit is small. Sections with no numbered clauses are stored as one unit, so a one-sentence change there shows as a change to the whole section.

What this buys:

- "Rules in force today for term deposits" is a query on `paragraph_version` where valid to is empty.
- "What did this say on 1 Sep 2026" is the same query with a date.
- Parallel amendments for other bank types attach to one `change` through `document_link`.
- A restricted circular is a `document` row with no paragraphs.

## Screens

The app is a Worker in `app/` that renders plain HTML from D1, with no frontend framework. A manifest and a small service worker make it installable; pages read before stay readable offline. The service worker fetches pages, the stylesheet and the scripts from the network first, keeping the last copy for offline, so the first page after a deploy never pairs new HTML with the previous stylesheet (13 Dec 2026); only the fonts and icon come from its cache. It only reads D1. Look: built to the taste skill (github.com/Leonxlnx/taste-skill) as a software page for a fintech audience, its deals recorded at the top of `app/public/styles.css` (palette cool grey and cobalt, Funnel Display and Funnel Sans with DM Mono, sharp radius). One stylesheet with light and dark themes: dark follows the device setting until the header's light/dark button saves a choice in the browser (`public/theme.js` applies it before the page paints; added 5 Dec 2026). Fonts served from `public/fonts` (SIL OFL), nothing loaded from another origin. **Navigation and density (decided 28 Nov 2026, built 29 Nov 2026).** The first screens had a header tab per product, a marketing-style landing (hero, counts, products, changes) and a product page that printed every paragraph of the baseline in force (1,520 for stock broking). The header now holds two fixed sections, Circulars and Products, and the footer lists no products, so neither grows with the taxonomy. The landing is the circulars feed, not a pitch; the public demo keeps its banner for visitors. Each product page is short: what is changing for the product, Regex's rule summary, then links to topic pages that hold the regulator's text. Rows drop chips that repeat what the page already says (the product's own name on every paragraph).

| Route | Screen |
| --- | --- |
| `/` | Circulars: dates due in the next 90 days as a compact strip (comply by, takes effect, expires; a date an entry gives twice is shown once), then the latest change entries one line each. Three selects (regulator, sector, product) filter both in the browser (`app/public/app.js`); `?product=<slug>` picks a product on arrival, which is how a product page links to all its circulars. Without script every row shows. Restricted circulars are rows with no content |
| `/products` | Products: sectors, then suites, then products, with a filter box. A suite with one product is one card under the suite's name. Products not covered yet are greyed out and not links |
| `/products/<name>` | Product page (reworked 11 Dec 2026 after the UX review): one notice at the top while any topic summary is AI-drafted and unreviewed (other review states stay on their cards); "What's changing": the product's entries still to come (not yet issued or in effect, or a comply-by date not passed; `model.stillComing`), soonest first, then those issued since `?since=<date>` (default 90 days back; a bad or future date falls back), each with its date, who must act and its topics linked to topic pages. An entry counts when `change_product` tags it with the product or when it changes, or will change, a paragraph on one of the product's topics, so a paragraph shared by CASA and term deposits brings a change tagged with only one of them to both. Then the rule summary by topic, each card collapsed to its first line (`<details>`), a jump list of topics, the topics with no summary as cards, and the housekeeping topics (scope, definitions, repeal, exemptions, rescinded, miscellaneous, interpretation; `model.isHousekeeping`) last under their own heading. A topic is marked "change on the way" when a paragraph has a change to come, when a `change_awaiting` row names one of its paragraphs (an RBI amendment waiting for RBI's updated text; an insert's note goes on the nearest existing paragraph above it), or when an entry still to come is tagged with the topic |
| `/products/<name>/<topic>` | Topic page: the regulator's text in force for one topic of one product, each paragraph linked to its own page, with a mark and a note on any paragraph changed since issue or with a change still to take effect. A paragraph with provisional text says so, before and after its date. One an awaiting amendment names whose new text could not be read says so too: "changes on <date>; the regulator has not published the new text yet", or after that date, that the text shown is the old one until the regulator publishes its updated version. A run of new paragraphs one change will add is one line naming them until they are in force. The topic list puts housekeeping topics last |
| `/changes/<slug>` | Change detail: the timeline as steps with today marked, every entry field, What changed in its structured shape (below), old and new text side by side with words removed and added marked, footnotes compared too, one notice above them while the text is provisional, all but the first ten of a long list folded away, system impact as a checklist in a box labelled as interpretation, the source link, Copy as Markdown |
| `/paragraphs/<id>` | One paragraph's versions, newest first, each with the change that introduced it. The target of every paragraph link |
| `/search?q=<words>` | Search (added 11 Dec 2026), from the box in every page's header (below 1,024 px only its button, which opens this page; `/` focuses it). Every word must appear, case ignored, at most eight words, through the same queries as the MCP server's `search` (`searchChanges`, `searchParagraphs`): products and topics whose name holds the words, linked to their pages; change entries whose title, summary, interpretation or circular number does, newest first, with a stretch of the summary; the paragraphs in force today that do, grouped by baseline, the first 50 shown, each with its products and topic from the map (linked to the paragraph on the topic page) and a stretch of its text. The words are marked. Restricted circulars have no text, so they never match. The public demo is static pages and leaves search out |
| `/about` | About and coverage (11 Dec 2026): the instance's disclaimer; each regulator, how its circulars arrive (`source_status`) and its newest circular; the baselines with their products; sources and citations (18 Dec 2026: the regulators' websites, a citation with the public address of every baseline, how entries cite circulars and paragraphs, and that only public documents are used); feeds, calendar and the MCP address |
| `/feeds/<slug or all>.xml`, `/calendar/<slug or all>.ics` | An Atom feed of the latest 50 change entries, and an iCalendar file of the dates to act on from six months back to two years ahead, for one covered product or all (`app/src/follow.ts`) |

`/products/deposits` and the other retired product addresses redirect to `/products`.

**Structured entries (decided and built 11 Dec 2026).** What changed and System impact stay plain text in the entry's TOML, the database and the MCP server's answers, with a few line conventions that give a long summary its shape (`regex_job.structure`, `app/src/structure.ts`): a blank line ends a block; a line starting "- " is a point; a line starting "|" is a table row, the first the header, a row of dashes skipped; a short line ending ":" (at most six words) is a subheading; anything else is a paragraph, and the first paragraph is the lead. A table under "Key numbers:" is the before-and-now table. Both languages parse the shared cases in `samples/structure/cases.json`. `regex_job.entry` refuses a table whose rows differ in width, an empty point or a subheading with nothing under it, so the page never meets one. The change page shows the lead larger, themes as small headings over bullet points, and the table with the new value in bold; points of System impact show as a checklist; a paragraph or point that starts with a short theme and a colon ("Alerts: ...") shows the theme in bold, so older entries written that way read better too. Abbreviations are defined in `app/src/glossary.ts`, in Regex's words: the first use of each on a change page is a button that opens its definition with the popover attribute, which needs no script. "Copy as Markdown" copies the entry from a `<template>` on the page, with the page's link (`app/public/app.js`; the button stays hidden without script or clipboard): title, regulator and number, status, comply-by date, who must act, What changed, and System impact as tasks (`- [ ]`), each labelled as Regex's summary or interpretation.

**Freshness and keeping up (UX review, 11 Dec 2026).** The build writes `source_status` (`schema/0011_source_status.sql`, `regex_job.freshness`): per source, "nightly" when `regex.toml`'s `[reader]` lists its site each night, "by hand" when a person adds its circulars (an `inbox`, or no reader), and the day its site stopped answering the reader while it still does not (from `seen.json`'s `sources`). Circulars shows it as one line with each regulator's newest circular, and `/about` as a table. Following products and "new since your last visit" live in the browser's local storage (`app/public/app.js`): the server keeps no reader state, and without script the page shows everything.

**Rule summary (decided 28 Nov 2026, built 29 Nov 2026).** Written per product and topic, by hand or by the model through the provider interface, from the paragraphs in force mapped to that product and topic. AI writes, code checks: every line must cite at least one paragraph, and each cited paragraph must exist, be in force and be mapped to that product; a line that fails is dropped and the run reports it. The row records the paragraph versions it was written against, so the page can mark a line out of date as soon as one of them is replaced, and the nightly job redrafts it. It is shown and served as Regex's summary, never as regulator text. A topic that two baselines map to the same product has a summary for each baseline, shown under its own baseline (fixed 15 Dec 2026: kept once per topic, it was redrafted every night from each baseline in turn).

How it is built (`regex_job.summary`). An instance keeps one TOML file per product, `summaries/<product>.toml`: a `[[topic]]` per topic with its baseline, review state, provider, model, prompt version, the date written, `against` (each cited paragraph id with the first 12 characters of its version's `content_hash`, so a hand edit or a rebuild does not depend on database ids) and `[[topic.line]]`s of text and cites. The build loads every file after the topic maps, checks each line on the build's date (India time) and drops the ones that fail, with the reason in the build report; a file named after another product, or naming a product outside the taxonomy, stops the build. Out of date is not stored: the Worker works it out per request, from the dates, as "a cited paragraph has no version in force today with the hash the line was written against". The nightly reader's step 5 drafts, a few a night (`summaries_per_night`), each topic the maps give a covered product that has no summary, and redrafts an AI-drafted topic that is out of date or cites a paragraph no longer in force; it reports a hand-written or corrected one instead of overwriting it. With what the night's limit leaves, it then redrafts AI-drafted topics written with an older prompt version, so a new prompt reaches every product over a few nights. The prompt (`prompts/rule-summary-v2.txt`) gives the model the topic's paragraphs in force with their ids and asks for at most five lines, in its own words, saying only what the paragraphs say, each citing ids from the list; v2 (11 Dec 2026) asks for one short sentence of at most 160 characters, obligation first, without restating which sections of which Act define an entity, after the UX review found a median line of about 250 characters. Code drops a line citing anything else or longer than 220 characters (400 under v1; a length in the schema made one long line fail the whole topic: two of the first 60 real topics, 29 Nov 2026) and, if no line survives, asks once more with the reasons (ids and rules, never text) before failing the topic. A failed topic is an alert, so the run fails after committing what did succeed, and the next run tries it again. A schema failure names where the answer broke the schema and which rule, never the answer's text, since it reaches the logs. The action's `summaries` mode drafts up to `summaries_at_once` (30) missing or out-of-date topics in one run, for a first drafting. On the screens, the product page shows each summarised topic as a block of lines with their paragraph links and who wrote it, then the topics with no summary as cards; the topic page repeats its lines above the regulator's text. The MCP server's `get_rules` carries them per topic as `regex_rule_summary`.

**Taxonomy changes from the MVP (built 29 Nov 2026).** `deposits` stops being a product (its row stays, with no place in the taxonomy, so nothing shows it and maps and entries naming it are refused): its paragraphs that apply to both CASA and term deposits are mapped to both, so the RBI topic map's rules may name several products. Change entries tagged `deposits` are re-tagged to the product they affect. The sector, suite and product list ships in the engine as `schema/0008_taxonomy.sql` (it holds no regulator content); an instance maps its baselines onto it. A product is covered when a topic map or a change entry names it.

Every page shows the rules in force today, the date in India; there is no way to view another date (an "as on" date picker was built and then removed on 26 Nov 2026 as confusing). Past versions stay visible on each paragraph's page and in the change entries. Status is derived on each request. Local runs of the demo data, which is dated 2031, can fix today with the `DEMO_TODAY` variable.

Paragraph numbers that an entry's "what changed" cites become links, but only the numbers of the paragraphs that entry changes, so a stray number is never linked to the wrong place.

**Topic map (decided 17 Nov 2026).** Paragraphs carry no product or topic of their own, and the regulators' chapter headings are too coarse to group by. Each baseline gets a small hand-written map (TOML, written by `regex_job.topics`): the products of the whole document, then rules that give a paragraph, and everything under it, products, a topic or both. A paragraph can belong to several products (`topic_map` holds the first, `topic_map_also` the rest); a product must be in the taxonomy (`schema/0008_taxonomy.sql`), and the retired `deposits` is refused. The deepest rule wins, so paragraphs an amendment inserts later are covered without editing the map. A paragraph no rule gives a topic is shown under its chapter heading, marked as not yet mapped. Maps for real baselines live in `regex-data`; the samples' maps are in `samples/topics/`.

**Getting data into D1.** The job writes a local SQLite file. A deploy reads what D1 holds now (`wrangler d1 export --no-schema`, the build's tables only, never `access_request`), and `regex_job.export --current` writes only what differs. First it gives the build D1's ids (`stick`): the build numbers rows in load order, so a baseline or topic added early shifts the id of every row after it, but each table with an id has a natural key (`export.NATURAL`: a paragraph is its document and paragraph number, a change its slug, a rule summary line its product, topic, baseline and position), and a row found in D1 by that key keeps D1's id. A new row gets an id above any D1 holds. So an id on the site stays put from deploy to deploy for as long as its row is the same paragraph, change or line, and links to it keep working. Then a new row is inserted, a gone row deleted and a changed row updated in place, only in the columns that changed: inserts parents first, updates, then deletes children first, because D1 checks foreign keys after each statement (it ignores `PRAGMA defer_foreign_keys` in a file). If an insert or update would take a unique value another row still holds, the export falls back to deleting and inserting again every row that differs, with the rows that point at them. D1's free plan allows 100k rows written a day for the whole account, and it counts an inserted row once plus once per index on its table, a deleted row once and an updated row once plus the indexes over the columns that changed (fitted to D1's own counts, 17 Dec 2026). Before ids were kept, loading RBI's two AI papers wrote about 36,600 rows, since the new rows shifted the ids of 16k others, and each nightly deploy rewrote every rule summary line (12k to 28k rows) because a redrafted topic shifted the lines after it; now the AI papers would have written about 2,600 and a nightly deploy a few hundred. Until 28 Nov 2026 every deploy deleted and reinserted every row. D1 refuses a statement over 100 KB (`SQLITE_TOOBIG`), so a row longer than that is inserted or updated with its long text columns empty and their text appended by `UPDATE`s of at most 60 KB each, found by the row's key (2 Dec 2026: an annexure table of SEBI's mutual funds master circular is about 400 KB). Without `--current` the export still writes every row (the `build` command's `raw/d1.sql`, a fresh database). The schema files are D1's migrations (`wrangler.toml` points at `schema/`). Indexes are kept to what the screens, the MCP server and search read, since each one costs a row written per insert (`schema/0013_trim_indexes.sql`), with two exceptions: a foreign key column whose parent can go hundreds at a time keeps its index (`paragraph.parent_id`, `rule_summary_cite.paragraph_id`), because D1 checks foreign keys and deleting a parent row scans the child table once per row without one; on 27 Nov 2026, when every deploy deleted every row, that was millions of row reads a deploy, past D1's free daily limit (`schema/0006_fk_indexes.sql`). `job/tests/test_schema.py` lists the foreign keys left unindexed on purpose.

AI-drafted entries carry a label and a correction link (see "The nightly reader").

## MCP server

**Decided 27 Nov 2026 ahead of the ask bar.** Chat assistants and other MCP clients query Regex through an MCP server at `https://regex.khubli.in/mcp`. It is `app/src/mcp.ts`, a route on the same Worker, reading D1 through the same queries as the screens (`app/src/db.ts`). It changes nothing.

- **Transport.** MCP Streamable HTTP, stateless: each POST carries one JSON-RPC message and gets one JSON answer, or 202 for a notification. No sessions and no server-sent events, so a GET is refused with 405. Protocol versions 2025-03-26 to 2025-11-25.
- **Sign-in.** The route sits inside the same Cloudflare Access application as the site, under the same one-email policy, and the Worker checks the Access token on `/mcp` exactly as on every page. MCP clients sign in with Access's Managed OAuth (an Access application setting): Access answers a client that has no token with a 401 pointing at its OAuth metadata, runs the sign-in, and forwards the request with the usual signed assertion. The Worker holds no OAuth code or secret of its own. Nothing is specific to one assistant: any MCP client that signs in with OAuth works once its redirect URI is allowed (Claude, ChatGPT, Cursor, VS Code; local clients through Access's localhost and loopback settings), and a script or a client without OAuth uses an Access service token under a Service Auth policy, which Access turns into the same signed assertion. Setup is in `regex-data`'s README.
- **Tools.** `list_products` (with each product's sector and suite, once the taxonomy is built); `search` (words in paragraphs in force today and in change entries, optionally one product); `get_rules` (a product's rules in force by topic, excerpts or one topic in full); `get_paragraph` (every version, with the change that made it); `list_changes` (filter by product, regulator, status, issue date; restricted circulars listed with no content); `get_change` (one entry in full); `upcoming_deadlines`. Each tool is marked read-only. A bad argument comes back as a tool error the model can read and correct.
- **Keeping the hard rules.** Every answer keeps `regulator_text` (what the regulator published, with each version's verify state), `regex_summary` (Regex's own words, with its review state, and provider and model when AI-drafted) and `regex_interpretation` (system impact, labelled as Regex's reading) apart, and every paragraph carries its link on regex.khubli.in. The server's instructions tell the assistant to keep them apart and to cite the paragraph for every rule it states.

## Deployment and CI

**Decided 17 Nov 2026.** The hosted site is private (see the PRD, "Source terms"), so it runs only at regex.khubli.in behind a Cloudflare Access application that allows the owner alone. `workers.dev` and preview URLs are off, so there is no second address outside Access. The Worker also checks the Access token itself on every request (`app/src/access.ts`: signature, audience, issuer, expiry). A deployment sets `ACCESS_TEAM_DOMAIN` and `ACCESS_AUD`; with only one set, the Worker refuses everything. Local runs and tests set neither and are open.

- **Engine CI** (`.github/workflows/ci.yml` here): every pull request and push runs the job tests, the type check and the app tests. No secrets. When main passes, it sends `engine-updated` to `regex-data`, which is the only step that needs a token.
- **Deploy** (the `deploy` command of the engine's GitHub Action, `action.yml`, run by an instance's `deploy.yml`; for the owner's deployment, `regex-data`): runs on that dispatch, on pushes to the instance's main that change entries, maps or settings, and on demand. It takes the regulator originals the build needs from the private R2 bucket (each checked against a SHA-256 list), rebuilds the SQLite file from them, the entries and the topic maps, applies the schema as D1 migrations, loads the data with `regex_job.export`, deploys the Worker, and checks that an unauthenticated request to the site is refused. It fetches nothing from a regulator. The Worker's `wrangler.toml` is written at deploy time from the instance's `regex.toml` `[site]` (`regex_job.instance site-config`); the real D1 id and every secret live in the instance.
- **One build, not two, after a nightly run (29 Dec 2026).** The nightly run's last step before it commits is a full build, and the deploy that follows would build the same database again (4 to 5 minutes, plus a minute fetching originals). So the run keeps `raw/regex.sqlite` in the Actions cache under a fingerprint (`regex_job.instance fingerprint`): one hash over everything the build reads, which is the instance's files, the originals' recorded hashes, the engine's Python and schema, and the date in India. The deploy works out the fingerprint of its own checkout and takes the database only on an exact match, skipping the originals and the build. If anything merged in between, the day changed, an original is not recorded yet or the cache is gone, it builds as before. Nothing in the workflows passes the database along, so there is nothing to keep in step.
- **Not on `ubuntu-slim` (tried 1 Jan 2027).** GitHub's one-CPU runner costs a third as much a minute but stops a job at 15 minutes. With the owner's forty or so originals a check took 11.5 minutes there, against 4 to 7 on `ubuntu-latest`, and a deploy that builds does about 1.5 minutes more work. Little is saved, and a few more baselines would pass the limit. A small instance may still do well on it.
- Deploys happen only from CI. The deploy refuses to run while the Access values or the D1 id are unset.

### Request access (added 28 Nov 2026)

A visitor whose email is not on the Access allow list can ask to be let in at `/request-access`, the one path the Worker serves without a sign-in. The deployment leaves that path outside Access with a second Access application (Bypass, everyone) for `regex.khubli.in/request-access`, and points the main application's block page there. The page shows no Regex content: it leads with what Regex does, shows one entry from the public demo (invented), says what the site covers from its own tables (the regulators with a baseline, the covered products by name and a count of change entries; without readable tables, only "RBI, NPCI and SEBI rulebooks"), what happens after a request, and that the same rules answer MCP clients at `/mcp`. On a phone the form follows the opening paragraph directly; signing in is a link under the form and in the header (refreshed 11 Dec 2026). It loads nothing that sits behind Access: its stylesheet, fonts and icon come from `/request-access/assets/`, which the Worker reads from the static files through the `ASSETS` binding (the stylesheet names its fonts by relative address so both copies work).

- The form asks for name, email (the one they will sign in with), organisation and role (both optional) and what they would use Regex for. It checks lengths and the email's shape, refuses a post from another site, has a hidden field that bots fill in, stores nothing new while the same email has an open request from the last 30 days, and takes at most 50 requests a day from everyone together. Nothing the visitor wrote is logged.
- Requests go in `access_request` (`schema/0007_access_requests.sql`). It is written by the Worker in D1 only; `regex_job.export` skips it, so a deploy never deletes it. If D1 refuses the write (on the free plan, once the account's daily row-write limit is spent, which a few full deploys in one day can do), the form comes back with what the visitor typed and asks them to try again later.
- **Email (added 17 Dec 2026).** With `[site] requests_email_from` and `requests_email_to`, the deploy binds Cloudflare's `send_email` as `REQUESTS_EMAIL`, locked to the one destination address, and the Worker emails each new request there after storing it (`waitUntil`, so a mail error never reaches the visitor): plain text, from "Regex", Reply-To the visitor, with a link to `/access-requests`. On Cloudflare's free plan this needs Email Routing on the sender's domain and the destination verified in it; sending to verified addresses is free. A refused send logs only Cloudflare's error code. regex.khubli.in uses this. **Decided 17 Dec 2026**, after a test request showed the GitHub route reaches no one when the token is the owner's own: GitHub emails nobody about an issue they opened themselves.
- With `REQUESTS_REPO` and the secret `REQUESTS_GITHUB_TOKEN` set, each request also opens an issue in that repo, which GitHub emails to watchers other than the token's account. What the visitor wrote goes in fenced blocks, so it cannot mention anyone. A request is marked notified once either route succeeds; the owner's list says "owner not notified" otherwise.
- **Front door (added 28 Nov 2026).** A browser that reaches the Worker without a valid Access token on a page (GET or HEAD, any path but `/mcp` and `/signin`) is redirected to `/request-access`; anything else gets 403 as before. `/signin` redirects a signed-in reader to `next` (a path on the same site only). This lets a deployment put Access in front of `/signin` and `/mcp` only, so signed-out visitors land on the request page, with a Sign in button, instead of Cloudflare's login; the Worker's token check then guards every page. regex.khubli.in runs this way. A deployment that keeps Access over the whole domain behaves as before.
- **By-line (added 10 Dec 2026, optional).** With `[site] owner_name` (and `owner_url`), the request page's footer reads "By <name> · <link>", from the Worker's `OWNER_NAME` and `OWNER_URL`, so a visitor can see whose site it is. The link shows only for an `https` address. regex.khubli.in links to khubli.in.
- **Disclaimer (added 18 Dec 2026, optional).** With `[site] disclaimer`, the Worker's `DISCLAIMER` is shown in every page's footer, the request page's included, and in a Disclaimer section at the top of `/about`. regex.khubli.in says the views are the owner's own, in a personal capacity, and not their employer's.
- The owner reads requests at `/access-requests`, behind Access, shown only to the emails in `ACCESS_ADMINS` (any reader on local runs). Marking a request approved records the decision. Without a Cloudflare token, adding the email to the Access policy is a manual step in Cloudflare.
- **Approve lets them in (added 5 Dec 2026).** With the secrets `ACCESS_API_TOKEN` (a Cloudflare API token with Access: Apps and Policies Edit) and `ACCESS_ACCOUNT_ID` set, approving a request adds its email to the Allow policy of the Access application whose Audience tag is `ACCESS_AUD`, and declining or reopening an approved request takes it off again (`app/src/grant.ts`). The Worker finds the application by its Audience tag and changes the one Allow policy on it that no other application uses. A reusable policy shared with other applications (the owner's people across a suite of sites, say) can sit beside it and is never changed, since that would let the person into the other sites too; with no Allow policy of its own, or more than one, approving is refused. Declining takes the email off the site's own policy only, so someone also named in a shared policy keeps their way in. It reads the policy, adds or removes one `email` rule and writes the rest back as it was. An email in `ACCESS_ADMINS` is never removed. If Cloudflare refuses, the request keeps its state and the list says so, so it never shows someone as approved who cannot sign in. A session already open when an email is removed lasts until it expires.

### Page-view counter (added 8 Dec 2026, optional)

A deployment that sets `[site] visits_kv` binds that KV namespace as `VISITS`, and the Worker counts page views into it (`app/src/visits.ts`): a served HTML page (status 200) opened by a browser, after the response, through `waitUntil`, so a KV error never reaches the reader. Pages count by kind (circulars, products, product, topic, change, paragraph, request-access), never by path, so no product, change or paragraph is named. One key per site, page kind, referring host, country, day, kind of visitor and network: `visit:<site>:<page>:<referrer>:<country>:<YYYY-MM-DD>:<visitor|own|preview|bot>:<network>`, with the count also in the key's metadata so one list call reads every counter, and a 120-day expiry. Link previews and bots are told apart by user agent; an access admin's views (`ACCESS_ADMINS`) are "own". No cookie, IP, email or other identifier is stored. `visits_site` names the site in the key (default `regex`), so a namespace can be shared with the owner's other sites and read on one stats page; regex.khubli.in shares khubli.in's. Regex itself has no stats page.

The nightly reader (below) writes new originals to R2, commits what it found to the instance's main and then calls the same deploy, since a push made by a workflow cannot start another.

## Ingestion

Each source gets a small adapter with the same three jobs: list new items, fetch one item, split it into paragraphs.

| | RBI | NPCI |
| --- | --- | --- |
| List source | The notifications index (HTML); the Master Direction's own page for new versions. The RSS feed carries the same items but not more | The JSON endpoint behind the UPI circulars page, queried by year. The page itself is a script-rendered shell with no circulars in its HTML. The list is only roughly newest first, can repeat a circular under two ids and can include items from other products, so the adapter reads the whole year and keys each item on the circular number parsed from its title plus the file path, not on list position or the list's ids |
| Timeout and retry | Default timeout, no retry | 60-second timeout; one retry after a fixed delay of a minute or more on a 5xx or timeout |
| Format | HTML page per notification and per Master Direction version; HTML is the parse source and the PDF is a backup only | PDF only: text-based, not scanned. Parsed with pdfplumber |
| Tables, footnotes, page furniture | One table inside a paragraph; numbered footnotes printed under their paragraph; amendment endnotes after a rule at the foot | Tables found by position, filler columns dropped, pieces of a table that runs over pages joined. Footnotes and their markers told apart by character size. Page headers and footers removed |
| Published versions | Every version of a Master Direction is kept, each at its own address, from the as-issued text onward. A new version appears when a change takes effect, not when the amendment is issued | None yet. The Consolidated Circular carries a version number and a version history table, so later versions are expected; whether earlier ones stay available is unknown |
| Identifier | RBI/2026-27/214 style number | OC number with letter suffix (227A); the Consolidated Circular has its own document number and no OC number. A file can be replaced without a version change, so the content hash decides whether it is new |
| Baseline | Commercial Banks - Interest Rate on Deposits Directions, 2025, loaded from RBI's as-issued version | UPI Consolidated Circular v1.0 |
| Paragraph numbering | Paragraph, sub-paragraph, item, sub-item: 7(3), 27(3)(iv), 32(2)(i)(a). Rebuilt from each paragraph's leading marker, because the page is a flat run of paragraphs. Some items have no printed marker and take their number from list position | Part, section, clause, sub-clause: 12, 12.8, 12.9.1; annexures A to G. Split from the extracted text on the leading number, accepting a marker only when it is the next in sequence (spike 2). Sections 34 and 35 have clauses but no heading line; five sections have no numbered clauses and are single units; lettered items below sub-clause level stay inside their clause |
| Restricted items | None seen | Listed without a document; stored as restricted |

### SEBI (added 20 Nov 2026)

SEBI follows the same three jobs. Spike 6 (20 Nov 2026, from a GitHub runner) settled the shape.

| | SEBI |
| --- | --- |
| List source | The circulars listing and the master circulars listing (HTML, the 25 newest a page): one row per circular with its date (`Nov 17, 2026`) and a link to its page, `/legal/<kind>/<mon-yyyy>/<slug>_<id>.html`. Keyed on the id at the end of the link. Since 9 Dec 2026 a row can link straight to its PDF (`/sebi_data/commondocs/<mon-yyyy>/<name>.pdf`), with no page or id: read from the PDF and keyed on that path. A dated row with any other link fails the list rather than being skipped. The RSS feed was empty. A night reads the first page of each; SEBI issues a few a week |
| Timeout and retry | Default timeout, no retry |
| Format | A page per circular that embeds the PDF through the site's viewer; the PDF's own address (`/sebi_data/attachdocs/...`) is on the page too, and that is what is fetched. PDFs are text-based. Parsed with pdfplumber (`regex_job.sebi_pdf`) |
| Tables, footnotes, page furniture | Tables found by position, as for NPCI; a table running over a page is joined. Footnotes in smaller print under their paragraph, most of them "Reference: Circular ..." naming the circular the paragraph came from, with a raised marker of one to three digits. Page numbers removed |
| Published versions | None between reissues. SEBI reissues a master circular in full, roughly once a year, superseding the last; the new one is a new document with a new number. The exception is the AIF master circular, which SEBI updates in place (found 22 Dec 2026): a new PDF on the same page, with the same number and listing date and a "Last updated on" line, which the parser keeps as the version label. The listings do not show it, so a baseline's `page` is read each night and a new PDF alerts once (`seen.json`, `pages`); a person loads it |
| Identifier | SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/90 style, or since 2026 HO/12/34/(56)2026-MIRSD-POD1 style (no SEBI prefix; preferred over an older-style number the circular cites near the top), printed at the top of the PDF with the date; read from the PDF, since the list carries only the title and date |
| Baseline | Master Circular for Stock Brokers, 17 June 2025 (399 pages) |
| Paragraph numbering | Parts with a roman numeral and an upper-case title (I. REGISTRATION OF STOCK BROKERS), sections numbered through the whole document (1 to 98), dotted paragraphs up to four levels below a section printed with a trailing dot (15.3.2.1.), then annexures (Annexure-1 onwards) and an appendix of rescinded circulars. Ids: `PART I`, `15`, `15.3.2.1`, `Annexure-1`, `Appendix`. As for NPCI, a number starts a paragraph only when it is the next one expected; a number with no trailing dot followed by a lower-case word is a wrapped cross-reference. The body starts at the part I heading followed by section 1 and paragraph 1.1, because the covering letter has roman paragraphs and the contents pages repeat the headings. The contents give section numbers only, and the check is that every one is found |
| Other layouts | Told apart by how the body starts. Chapters (mutual funds, depositories, AIFs): "CHAPTER 1: TITLE" as the top level, with a part or a lettered group of chapters as a heading only. Numbered chapters (portfolio managers): "1. TITLE" in capitals, paragraphs inserted with a letter (`2.4A`, `6.1.3A.1`), annexures numbered 1A, 2A, 2B with gaps, and the letters SEBI printed after the appendix (`Letter-1`). Items (investment advisers): parts and sections, but a section with no dotted paragraphs is split at its roman items (`1(iii)`), and annexures carry a letter (`Annexure-A`). An inserted number (`4.29A`) is accepted in every layout when it follows 4.29 |
| Restricted items | None seen |

**Decided 20 Nov 2026:** an AI-drafted SEBI circular that names paragraphs of the master circular is entered with them awaiting, as RBI's are. Most SEBI circulars name none and are standalone. When SEBI reissues the master circular, the reader raises an alert and applies nothing: a reissue renumbers sections as it folds in the year's circulars, so a diff by paragraph id would not line up. Loading a reissue as the next baseline, with its own map, is a person's job for now.

### RBI's PDF rulebooks: NEFT and RTGS (5 Dec 2026), and the Ombudsman Scheme (8 Dec 2026)

RBI has no Master Direction for the two payment systems it runs itself. Their rules are the NEFT Procedural Guidelines and the RTGS System Regulations, rulebooks RBI's payments department revises in place and publishes only as PDFs (with a Word copy of the RTGS one), each with a version table. Changes to them arrive first as ordinary RBI circulars, which the reader already lists. The Reserve Bank - Integrated Ombudsman Scheme, 2026 is also a PDF only, with no version table and no issue date in it.

| | RBI rulebooks |
| --- | --- |
| Fetch | RBI's PDF host answers GitHub's runners and other programs with a captcha page (200, HTML), so these are never fetched: `by_hand = true` on the `[[baseline]]`, and the owner downloads each version once in a browser and keeps it in R2 |
| Format | Text PDFs, parsed with pdfplumber (`regex_job.rbi_pdf`), reusing the NPCI parser's layout helpers for tables, footnotes and running headers |
| Identifier | None printed. The running header without its version ("RTGS System Regulations") is the document's number; the version is on the cover and its date in the version table. The Scheme has no running header: its number is the cover's first line, its title as printed, and the date its clauses are in force from is the `[[baseline]]`'s `valid_from` |
| Paragraph numbering | Three layouts. Chapters: "Chapter - 4" on its own line, its title on the next, clauses 4.1 and sub-clauses 4.1.1; items below stay inside (RTGS: 17 chapters, 11 annexes, 183 units). Sections: "6. Membership", roman items 6(ii), lettered items 6(ii)(a), in the form RBI's Directions use; double letters (aa) stay inside, and a roman list nested in a lettered definition stays inside it (NEFT: 14 sections, 10 annexures, 207 units). Scheme: "CHAPTER II" and its title in capitals, kept as headings; clauses "4. Appointment and Tenure", whose title may wrap; sub-clauses 4(1) and lettered items 3(1)(a), the form the Scheme cites itself in; roman items stay inside their letter (Ombudsman Scheme: 20 clauses and the complaint form, 150 units). As elsewhere, a number starts a unit only when it is the next one expected; a clause number RBI's layout ran into the previous sentence is split off when it is |
| Published versions | Each version is a new file at a new address, listed on RBI's RTGS page (older RTGS versions back to 2013 are kept there). A new version is loaded by hand as the next version of the baseline; the reader does not watch for one |

### RBI's foreign exchange rulebooks (22 Dec 2026)

RBI's Master Directions under FEMA, and the FEMA Regulations, are web pages on the same site, but not in the layout of its 2025 Directions. `rbi_html.parse` hands a page to `regex_job.rbi_fema` when its first lines carry a Foreign Exchange or Financial Markets department Master Direction number or a FEMA notification number; every other page takes the path it always did.

| | FEMA Master Directions and Regulations |
| --- | --- |
| Paragraph numbering | Restarts in each Part and section, so the id carries them: A.7, II.4.1, A.I.2.4, E.A(iv); a Regulation is 18 or 18(1). Inserted paragraphs keep their printed number (C.3A). Annexes, schedules and the appendix are one unit each |
| Placing a marker | Only when it is the next one expected in an open series, or the first of a new one; anything else stays as text and is noted by the parser |
| Notes at the foot | A note that records an amendment is kept apart as an endnote; one that explains the text is the regulator's and goes with its paragraph. A paragraph RBI has emptied keeps its number, with the note that says what became of it |
| In force from | A Master Direction carries the date it was first issued (2015 to 2017), not that of the text shown, so its `[[baseline]]` sets `valid_from` to the last update. Regulations set it to the date they commence |
| Published versions | A Master Direction is updated in place at its own address (`page`). Regulations are a notification with no versions page: a change arrives as amendment Regulations, which the reader lists |

### RBI's consolidated payments Directions (27 Dec 2026)

RBI's payments department is folding its circulars into Directions. They are web pages on the same site as the rest, but number their paragraphs in two ways the 2025 Directions do not. `rbi_html.parse` asks `regex_job.rbi_payments` for the page's layout, after the FEMA check, and hands the page over when it is one of the two; every other page takes the path it always did.

| | Decimal layout | Lettered layout |
| --- | --- | --- |
| Paragraph numbering | A numbered section in a heading, paragraphs `5.8`, then `5.8(a)`, `5.8(a)(i)`, `5.8(a)(i)(A)`; a section can hold lettered items directly (`4(a)`) | Sections lettered A to Q, items `F(a)`, `F(d)(i)` |
| Placing a marker | Only when it is the next one expected in an open series, or the first of a new one, as for FEMA | The same |
| Tables and footnotes | A table whose first row is its caption belongs to the section the caption names; other tables to the paragraph above. Footnotes go with the paragraph that carries the mark | The same |
| Annexes | Links to PDFs on the host that shows programs a captcha page; not loaded | The same |

A rulebook that arrives this way is both a circular that needs an entry (what it replaces, what is new) and a baseline. Its entry has `type = "baseline"`: it names no paragraphs, amends nothing, and attaches to the loaded document, whose text the change page points to. An entry of any other type with a loaded baseline's number is refused.

### FIU-IND (added 22 Dec 2026)

FIU-IND does two things for Regex: it publishes the anti-money-laundering rules as amended, and it issues a few circulars and guidelines a year.

| | FIU-IND |
| --- | --- |
| List source | Two pages (HTML): What's New, by month, with tenders and hiring notices among the circulars, and Downloads, which holds guidelines What's New leaves out. Every document is a link straight to a PDF, keyed on its file name. The name usually ends in the date (15092025); otherwise the month it is listed under is kept. Filtered on title words |
| Timeout and retry | Default timeout for the lists, 60 seconds for a PDF, no retry |
| Format | PDFs. The rules have a text layer (`regex_job.fiu_pdf`); most circulars are scans, so the model is given the file |
| Baseline | The Prevention of Money-laundering (Maintenance of Records) Rules, 2005, as amended to 19 July 2024 (25 pages, 218 units). FIU-IND also has them as a web page, typed by hand with mistakes and with one rule missing; the PDF is used |
| Paragraph numbering | As the gazette numbers them: rule 9, 9A; sub-rule 9(1), 9(1A), printed (1-A) or (1A); clause 9(1A)(a), 9(12)(iv); definitions 2(1)(aa). Lists inside a clause stay in it. A marker is taken only where it is set on the page and only when it is the next one expected or an inserted one, because the narrow columns wrap cross-references ("(b) of sub-section") to the start of a line. Annexures are `Annexure-1`, their items `Annexure-1(A)` |
| Identifier | The first notification's gazette number, G.S.R. 444(E). Amendments have their own. Circulars often have no number |
| Published versions | The file is replaced in place with no version or date in it |

**Watching the rules.** Each night the reader reads the baseline's PDF again and diffs its paragraphs against the ones in force. A difference alerts once, with the ids, and the new file is kept (`rules` in `seen.json` holds the hash alerted on). Nothing is applied: the amendment is a gazette notification that FIU-IND may not list, and it gives the number, the date and the reason that the file does not. A person enters it, and the kept file becomes a `[[version]]` with `source = "fiu-ind"`, applied and checked by the same paragraph diff as RBI's.

### NPCI from an inbox (decided 5 Dec 2026)

NPCI refused GitHub's runners from 29 Nov 2026 (403, even for `robots.txt`), and tells automated clients not to crawl it. Decided 5 Dec 2026 (the owner): NPCI's circulars are downloaded by a person, not read by the reader. With `[reader.npci] inbox` set, the owner uploads each new UPI or IMPS circular PDF to that prefix of the instance's R2 bucket; the nightly run lists the prefix through Cloudflare's API (`regex_job.inbox`, with the token the action already holds), drafts each file it has not seen and keeps it under `circulars/npci/` like any original. NPCI's site is never asked, so its outage record is dropped. The circular's number is the one it prints, in one form per series (22 Dec 2026): NPCI writes both `NPCI/IMPS/OC No. 131/2025-2026` and `NPCI/2025-26/IMPS/132` in IMPS's running series, kept as `NPCI/IMPS/OC-131/2025-26`; NACH's restart each year and keep NPCI's form, `NPCI/2026-27/NACH/001`. NPCI's file name (`IMPS_OC_14_...`) gives a first guess, with the financial year of the upload, so an older circular can be added too; the guess is used, and flagged, only when the document's number cannot be read. A file not named the way NPCI's `/uploads/` names them links to NPCI's list for its system.

IMPS and NACH have Consolidated Circulars of their own (v1.0 of 31 Oct and 1 Dec 2026, both taking in circulars up to 31 Aug 2026), loaded as baselines on 22 Dec 2026. NPCI keeps the operating circulars they gather in force until it withdraws them and lists the withdrawn ones in an annexure, so the recent circulars that carry detail the consolidated text leaves out (dispute codes, file formats, settlement on realisation) are entered as standalone changes too. NPCI's operating circulars still cite no clause of a consolidated circular.

For a product whose regulator has no consolidated document, `[reader] products_without_rules = ["<product>"]` lets the drafter enter its circulars as standalone changes, and the product shows as covered once it has one. With no rules to group by topic, its product page lists the older circulars still in force under "Earlier circulars" and says that no consolidated rulebook is loaded.

### The nightly reader (built 20 Nov 2026)

Decided 20 Nov 2026: the reader runs as a scheduled GitHub Actions workflow in the instance's private repository (02:00 India time), because project cloud sessions cannot reach the regulators' sites and hosted runners can. The engine holds the parts, each tested against invented samples, and `regex_job.nightly` wires them together (moved from `regex-data` into the engine on 28 Nov 2026 for the public release, with the sources read, the example entries and the limits as `[reader]` settings in `regex.toml`).

| Part | Module | What it does |
| --- | --- | --- |
| List | `regex_job.sources` | SEBI: the first page of the circulars and master circulars listings, keyed on the id in each link; the PDF's address is read from the circular's page. RBI: the notifications index, a date row then one row per notification, keyed on the page's `Id`; the index carries no circular number, so it is read from the page. NPCI: the JSON list for the year in one request (`size=100`), keyed on the OC number from the title plus the file path. The file path is in `media`, itself a JSON string, and is empty for a restricted circular. Both check the shape of what they read and fail on anything else |
| Fetch | `sources.Fetcher` | One attempt per URL, a fixed delay, an honest user agent, status and timing logged; the NPCI retry described below; a 4xx or a block page fails |
| Read | `regex_job.reader` | A SEBI PDF's text layer is read, and its number and date from the top of the first page. An RBI notification page becomes plain lines (footnote markers, list positions and table rows kept); its number and date come from the lines above the body. An NPCI PDF's text layer is read; a scan has none, and the model is given the PDF itself |
| Draft | `regex_job.draft`, prompt `prompts/draft-entry-v5.txt` | The model decides relevance (amends a baseline, relevant, not relevant), names the baseline it amends, and drafts the entry. Code checks it: the baseline must be one loaded for that regulator, every paragraph named must exist in it (an insert's parent must), dates are ISO, products are known, and what changed cites every paragraph named, or the entry is flagged; a topic not in the topic map is flagged too. v2 (26 Nov 2026) caps the length of title, what changed and system impact and keeps topics to the map, after the first real tries (the RBI second amendment and NPCI OC-234) matched the hand entries on paragraphs, operations, dates and roles but ran long and invented topics. v4 (29 Nov 2026) allows several baselines per regulator: the prompt lists every loaded baseline with the products its topic map gives it and the `scope` line from `regex.toml`, gives the paragraph ids of each of the regulator's baselines, and asks which one a circular amends; the products the model may name are the ones the topic maps cover, so a new baseline needs no code change. v5 (11 Dec 2026) answers What changed in parts, a lead of about 35 words, up to five themes of up to six points and a list of key numbers (what, before, now), and System impact as up to eight steps that each start with a verb; code joins them into the structured shape (Screens, "Structured entries"), flags a lead, point or whole that runs long, and asks the model to spell out an abbreviation the first time |
| Provider | `regex_job.llm` | The provider interface below |

State is a file in the instance, `seen.json`: every item listed, with what was done (entered already, not relevant with the reason, drafted, listed only, waiting, failed). A first run with `--seed` records everything listed at the time as seen. RBI items are filtered on their title first (configured words such as deposit, savings, UPI) so unrelated notifications are never fetched. A circular whose number already has an entry is left alone, so hand-written entries are never overwritten.

**AI-drafted RBI amendments are entered at issue with their paragraphs "awaiting"** (`[[awaiting]]` in the entry, table `change_awaiting`), and their old and new text is read from the circular the same night and shown as provisional ("Diff and drafting"). Each night the reader reads each RBI baseline's own page (its `page` in `regex.toml`), one after another. When RBI publishes a new version of one, it is checked with `regex_job.amend` (a dry run) against the entries awaiting that baseline (their `[amends] baseline` is its number) whose effective date has come. If the diff equals what they name, the version is added to the chain (`regex-data/amendments/rbi-versions.toml`) and their awaiting paragraphs become applied ones, with RBI's text. If not, including a paragraph that changed with no entry naming it (a missed amendment), the run raises an alert and changes nothing for that version. Provisional text is taken out before the comparison, so RBI's version is always compared with RBI's own earlier text.

**Amendments issued before a baseline was loaded** (decided 9 Dec 2026, after regex-data#39). A baseline loaded from a recent version does not carry an amendment that was issued earlier and takes effect later, and the notifications index shows only RBI's newest notifications, so the reader never lists it: three Responsible Business Conduct amendments in effect from 1 Jan 2027, and one each to the cards and Credit Facilities Directions from 1 Apr 2027, were missing until entered by hand. With `[reader.rbi] amendments = true`, the reader also reads RBI's list of amendment Directions (`Fs_AmendmentDirections.aspx`, the index's shape, reaching back further) once a night. An amendment matches a loaded baseline when the words in brackets in its title are the baseline's ("Commercial Banks - Responsible Business Conduct"), so a parallel amendment for small finance banks does not. One with no entry (none whose circular url names its `Id`, or has its title) raises one alert and is recorded under `amendments` in `seen.json` as `alerted`, not alerted again; a person enters it with its paragraphs awaiting, or records it as `in baseline` when the loaded version already carries it. The list names no effective date, so the reader cannot tell those two apart itself. Payment-system Directions amended by circulars rather than amendment Directions are not on the list.

Entries publish automatically. An AI-drafted entry says so at the top of its page, with the model and prompt version, and every entry has a "Report a correction" link where the deployment sets `CORRECTIONS_URL` (the hosted site opens an issue in `regex-data`). To correct a draft, edit its file and set `review_state = "corrected"`.

A run with alerts (a list that changed shape, a site down since an earlier day, a draft that failed three nights running, a version that disagrees) still commits what worked, so the next night does not repeat it, and then fails, so GitHub emails the owner.

Rules for the job:

- **Idempotent.** A document is identified by circular number and content hash, so a re-run changes nothing. The hash is taken over the extracted paragraphs (number and normalised text), not the raw page: RBI serves the same notification with small byte differences from one fetch to the next, so a raw-file hash would report a change every night.
- **Polite.** One run a night, a few requests, a fixed delay between them, an honest user agent. No retries, with one exception: an NPCI request that times out or returns a 5xx is tried once more after a fixed delay of at least a minute, because its list endpoint fails intermittently from hosted runners (spike 1). A second failure, or any 4xx or block page, fails the run.
- **Fail loudly, once.** If a list page or the NPCI JSON response changes shape, the job records the failure and alerts; it never writes partial data. If a site does not answer (timeout, 4xx, 5xx, block page), the job asks it nothing more that run and records the day it went down under `sources` in `seen.json`; it alerts on the second day in India, once, and not again until the site answers and the record is cleared. **Decided 30 Nov 2026**, after NPCI refused the reader from GitHub's runners (403) on consecutive nights and every nightly run failed: one site down should not fail every night. The NPCI endpoint is undocumented, so its response is checked against the expected shape on every run. The job logs status and timing for every request.
- **Parser checks itself.** Every parse must pass its checks or the run fails. For both sources: top-level units numbered with no gaps, children under each parent numbered consecutively, no duplicate ids. For RBI, also: the captured text equals the source text (nothing dropped), with the signature block and the table of contents excluded by rule, not by accident. For NPCI, also: every section heading matches the document's own contents pages on title and page number.
- **Check, then write.** A document is parsed and checked in memory; only then is it written, in one transaction. Loading the same content again changes nothing. A baseline with the same number but different content is refused, because new versions arrive through the amendment path, not the baseline loader.
- **Originals first.** The raw file goes to R2 before any parsing, so parsing can be redone.

## Diff and drafting

For RBI, the regulator's own published versions are the ground truth for what a paragraph says. Diffing two consecutive versions by paragraph id gives the exact set of paragraphs that changed, with their before and after text, and no model is involved. In spike 3 this reproduced all three 2026 deposit amendments exactly.

The catch is timing. RBI publishes the updated version when a change takes effect, not when the amendment is issued, and the gap can be months (issued 30 July 2026, in the updated version from 1 October). Readers need the entry at issue. So the model's extraction covers the gap between issue and effect, and the version diff replaces it once RBI publishes.

An amendment becomes an entry in five steps. AI reads and writes; code applies and checks.

1. **Draft the entry (AI).** The model writes what changed, who must act, the timeline and the system impact, and names each paragraph the amendment touches, with its operation and effective date. Those paragraphs are awaiting RBI's updated version ("The nightly reader").
2. **Extract operations (AI).** The same night the model reads the amendment again and says, for each awaiting paragraph, where its new text is. Output is JSON against a fixed schema. Code prepares the input: the circular's lines numbered, the baseline's paragraph ids, and the current text of the paragraphs to be changed, because an amendment that edits a few words only makes sense against the text it edits.
3. **Apply (code).** Each operation closes the current `paragraph_version` and opens a new one, dated from the operation's effective date, with origin "extracted" and verify state "provisional". One that fails a check is not applied; its paragraph stays awaiting.
4. **Watch for the updated version (code).** Each night the job reads the Master Direction's page. A new version there is parsed and diffed against the last published version by paragraph id.
5. **Verify and replace (code).** The diff must name the paragraphs the entries name. RBI's text then replaces the provisional text, with origin "regulator's published version", and the run reports which paragraphs RBI worded as the circular did and which it did not. A paragraph that changed in RBI's version with no amendment on file raises an alert: it means an amendment was missed.

### Provisional text at issue (built 28 Dec 2026)

`regex_job.provisional`, for RBI. **The model never writes regulator text.** It returns line numbers of the circular (or a footnote's line, or the words to find and the words put in their place), and code copies the lines. A model that restates four pages of an amendment can drop or smooth a sentence and nobody would see it; a line number is either right or refused.

- **Checked before it is kept.** The paragraph is one the entry names and the operation fits; the lines exist and no two paragraphs share one; an inserted paragraph starts with its own number and follows one at its own level that exists; words to replace occur once in the current text (or everywhere, when the amendment says so); words put in are printed in the circular; a table alone does not replace a paragraph that has words; the result differs from the current text. Quotation marks and the paragraph's own number are taken off by code.
- **Dropped text is looked for.** A line between two placed paragraphs that belongs to neither, and is not a heading or an instruction, is flagged and the model is asked once more.
- **Partial is allowed, by paragraph.** What fails twice is left awaiting with its reason, and the change page names it. An amendment none of whose paragraphs can be placed is tried on three nights and then alerts once.
- **An inserted paragraph is one block with its items.** The entry inserts 76A, not 76A(1) to (4). When RBI's version splits it, the items count as named by their parent.
- **Kept in the instance**, as `provisional/rbi/<entry>.toml`, because every build starts from an empty database. The build applies the files after every published version, in the order the amendments take effect and then were issued, since a later one can insert after a paragraph an earlier one inserted. The file holds regulator text, so it lives only in the private repository. A person can correct it (`review_state = "corrected"`), and the reader then leaves it alone.
- **Taken out, not amended, when RBI publishes.** `amend.withdraw` removes the provisional versions first, so the published version is compared with RBI's own earlier text and the result is the same as if nothing had been read early. Where RBI's wording differs, a comment at the top of the entry names the paragraphs; that is not an alert.
- **On trial.** With lines placed by hand, code reproduced RBI's own next version for all eight changes in the three 2026 deposit amendments, including the footnote on 32(7) that spike 4 found had to be a footnote and not a replacement. The model (Claude Sonnet) then placed the same eight itself on the first ask, all matching RBI, and the 172 paragraphs of the five amendments then waiting, with none left over ([spike-findings.md](spike-findings.md), "Reading an amendment's new text at issue").

SEBI's awaiting entries keep waiting: SEBI reissues a master circular instead of amending it by paragraph.

### Hand-entered changes

Until the AI steps exist (build step 2), an entry is a hand-written TOML file and the paragraph changes come only from the regulator's published versions. One command, `regex_job.amend`, takes the entries and the next published version:

1. The version is parsed and passes the parser checks.
2. It is compared by paragraph id with what is in force in the database.
3. The difference must equal the paragraphs the entries name, with the same operation (and a footnote-only claim must hold). A paragraph that changed with no entry naming it, or the reverse, stops the run with nothing written.
4. Changed paragraphs get a new version from the regulator's text (origin regulator, verified), dated from the entry's effective date; the entry is linked to the version before and after.
5. The regulator's amendment endnotes are checked as a second opinion: a changed paragraph with no endnote, or with endnote dates that differ from the entry, is reported as a warning.

Several entries can share one published version, since two amendments can take effect between two versions. A standalone or restricted circular is entered without a version. Running the command again refreshes an entry's text and leaves applied versions alone. The issue of a rulebook that is itself loaded is entered with type `baseline` and attaches to the loaded document ("RBI's consolidated payments Directions"). The file format is described in `job/regex_job/entry.py`.

Each operation has a type (substitute, insert, delete) and a scope:

| Scope | Meaning | Carries |
| --- | --- | --- |
| Paragraph | The whole paragraph is replaced or created | Full new text, and its footnote if it has one |
| Footnote | Only a footnote is added or replaced; the main text is untouched | New footnote text |
| Phrase | Some words inside the paragraph or its footnote are replaced | The exact words to find and the words to put in their place |

The model is told to use the narrowest scope that fits: compare what the amendment restates with the current text, and where only a footnote or a phrase differs, say so rather than replace the paragraph. An amendment can restate a paragraph incompletely or in slightly different words from the consolidated text, and replacing the whole paragraph then produces text the regulator never published. In spike 4 one paragraph in eight went wrong this way, with every model, and it was not a model error.

Each operation also carries its effective date, the amendment clause it came from, and an expiry date where the amendment sets a temporary window. The expiry is set on every operation the window covers.

Verify states stored: **provisional** (copied from the circular, nothing to check against yet) and **verified** (the regulator's own published text). Whether the effective date has passed with RBI yet to publish is worked out from the dates, not stored. The schema also allows awaiting and mismatch, which nothing writes: RBI's text replaces provisional text the moment it is read, so the two never stand side by side.

The endnotes RBI adds to an updated version say which amendment substituted or inserted each paragraph and from when. They are a second check on the operation type and effective date, matched by the paragraph they hang from, never by their number.

NPCI has no second published version to diff against yet. Until it publishes a new version of the Consolidated Circular, the extracted operations are the only source and NPCI entries stay provisional; this is a known weaker guarantee. If later versions appear and can be fetched, the same version diff applies.

Guardrails on the AI steps:

- The model only sees the regulator's text, and every statement in "what changed" must cite a paragraph.
- System impact is stored and shown separately, labelled as interpretation.
- Each entry records the provider, model and prompt version, so entries can be regenerated when prompts improve.
- Standalone circulars with no paragraph to amend (NPCI OC-234 style) skip extraction, apply and verify and go straight to drafting.

## LLM provider

The provider is a setting, not a code change. The job makes two kinds of call (extract operations, draft entry), and both go through one interface: prompt and JSON schema in, validated JSON out. The interface pulls the JSON object out of the response before validating, since a model sometimes wraps it in other text.

| Provider | How it is called | Credential | Note |
| --- | --- | --- | --- |
| Claude API | HTTPS request | API key | Pay per use |
| `claude -p` on a Claude subscription | Command line on the runner, JSON output | Long-lived token from `claude setup-token`, set as `CLAUDE_CODE_OAUTH_TOKEN` | Draws from the subscription's usage limits; the token lasts one year |
| OpenRouter | HTTPS request | API key | Any model; quality varies, so the verify step matters more |

Rules that keep the three interchangeable:

- Two settings pick the provider and model: `REGEX_LLM_PROVIDER` and `REGEX_LLM_MODEL`.
- Every response is validated against the schema in Regex's own code, whichever provider produced it. A failed validation retries, then fails the run. A draft that fails the code's checks (a substitute of a paragraph the baseline does not have, say) is asked for once more in the same run, told the reason in ids and rules only (15 Dec 2026); one that still fails is tried again the next night, and alerts on the third.
- Each entry records provider, model and prompt version.
- With `claude -p`, the runner must not have `ANTHROPIC_API_KEY` set, because the command line uses that key in preference to the subscription.
- A parity check runs the worked examples through each configured provider before it is trusted for nightly use. So far only `claude -p` has been through it (spike 4, three models, little difference between them on the result); the Claude API and OpenRouter have not.

Sources: [Claude Code authentication](https://code.claude.com/docs/en/team), [Use the Claude Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan).

## Repo split

The engine repo (`khubli/regex`, public, MIT) holds no regulator content. Each deployment is an instance: a private repository copied from `examples/instance/` that runs the engine's GitHub Action. The owner's instance is `krishnatejh/regex-data`.

| | Engine repo | An instance (private) |
| --- | --- | --- |
| Code | Source adapters, parser, apply and verify logic, prompts, the nightly reader, the build, screens, MCP server, the GitHub Action | Four short workflows that call the action |
| Schema | D1 migrations, product taxonomy | Nothing |
| Data | Invented sample circulars, entries and listings for tests and the demo | Entries (TOML), topic maps, `seen.json`, `versions.toml`, `originals.sha256`; the D1 database and R2 bucket hold the real documents |
| Config | The starter `regex.toml` | `regex.toml` with the real `[site]`, API keys and tokens as GitHub secrets |

Anyone who deploys the engine runs their own nightly fetch into their own database (`docs/setup.md`).

## Spikes and risks

Four spikes ran before the build, in the private repo, and two more since (5: the listings for the reader; 6: SEBI). All are done; numbers and detail are in `spike-findings.md`, and their effects are folded into the sections above.

| Spike | Answer | What it changed here |
| --- | --- | --- |
| 1. Fetch from the runner | Hosted runners reach both sites. NPCI's list endpoint fails intermittently | NPCI lists from a JSON endpoint, with a 60-second timeout and one delayed retry. Hashing is over paragraphs, not raw files |
| 2. NPCI PDF to paragraphs | Yes for numbered clauses; tables and the footnote need layout data | pdfplumber. Dotted clause ids. Tables stored as rows and cells |
| 3. RBI paragraph parse | Yes; every paragraph the amendments name resolves to one parsed paragraph | RBI's published versions are the ground truth. Paragraph versions include continuations, tables and footnotes. Verify states. Parser self-checks |
| 4. Operation extraction | What changed, where and from when were right every time; extracted text was not always what RBI later published | Extraction is provisional and is replaced by the version diff. Three operation scopes. Narrowest scope preferred. Normalised comparison |
| 6. SEBI (20 Nov 2026) | Hosted runners reach sebi.gov.in; the listings are plain HTML; the stock brokers master circular is a 399-page text PDF numbered like NPCI's, four levels deep | `regex_job.sebi_pdf`, the SEBI list adapter, the SEBI section above |

Still open after the spikes:

- A second LLM provider has not been tested. The Claude API and OpenRouter providers exist in `regex_job.llm` but have not been through the parity check.
- NPCI has not yet amended the Consolidated Circular, so it is unknown whether a new version renumbers clauses. The eight UPI operating circulars issued between its cut-off and mid-November 2026 cite no clause of it: each refers only to earlier operating circulars by number, so all were entered as standalone changes linked to their parent circular.
- NPCI's recent circular PDFs are image scans with no text layer, and the list endpoint carries no dates. Reading them needs page images or OCR, and the issue date has to come from the document itself, not the list or the file's metadata.
- Only one RBI Master Direction, one NPCI document and one SEBI master circular have been parsed. Other documents may be laid out differently.
- SEBI's site terms have not been read in full.
- No amendment tested deletes a paragraph, and none is worded loosely without paragraph numbers.
- Whether NPCI's intermittent failures recur night after night.
- Whether an unchanged re-fetch is stored again in R2.

| Risk | Effect | Response |
| --- | --- | --- |
| A site changes its page layout | Nightly job breaks | Adapter per source, parser self-checks, fail loudly, alert |
| NPCI's list endpoint is undocumented and can change or fail | NPCI circulars missed | Response shape checked every run; one delayed retry; a changed shape alerts at once, a site down alerts once on its second day |
| An amendment restates a paragraph differently from the consolidated text | Extracted text is not what the regulator publishes | Narrowest-scope operations; RBI's version diff replaces extracted text; NPCI entries stay provisional |
| A PDF table is extracted with cells out of order | Wrong table shown or false change detected | Tables read by position, stored as rows and cells |
| The model misreads an amendment | Wrong rule shown as in force | Apply step rejects unknown paragraphs; the entry is marked provisional until RBI's updated version is published, then the version diff replaces the extracted text; correction link on every entry |
| An amendment is worded loosely, with no paragraph numbers | Cannot apply mechanically | Entry is drafted as standalone and flagged for a manual link |
| Site terms | Limits on public hosting | Engine public, data private, summaries and links only |
