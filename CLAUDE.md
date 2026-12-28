# Regex

Regex ("regulator explorer") turns Indian financial-regulator circulars into change entries a developer or architect can act on: what a circular amends, what changed, who must act, by when, and what it means for a system. It will live at regex.khubli.in as part of the khub suite.

This repo is the **engine**, public under the MIT licence. The owner's deployment, secrets and all real regulator content live in a separate private repo, `krishnatejh/regex-data`, which uses the engine the way any instance would.

## Status

Planning and the four spikes are done. Build step 1 is done: both baselines load by paragraph (`job/regex_job/`, `schema/0001_baselines.sql`), into a local SQLite file for now; D1 runs the same schema. Build step 2's engine side is done: hand-written entries (TOML) are entered and a regulator's newly published version is applied by paragraph diff (`regex_job.amend`, `schema/0002_changes.sql`); entering the real amendments is done from `regex-data`. Build step 3 is done: the three screens are a Worker in `app/` that renders HTML from D1 (`schema/0003_topic_map.sql` adds the topic map the product page groups by; `regex_job.export` writes the SQL that loads D1). CI and deployment: tests here on every change; an instance deploys with the engine's GitHub Action (`action.yml`), the owner's from `regex-data` to regex.khubli.in behind Cloudflare Access (`docs/technical-design.md`, "Deployment and CI"); deploys happen only from CI. Build steps 4 and 5 are built: the nightly reader (`regex_job.sources`, `reader`, `draft`, `llm`; wired in `regex_job.nightly`, run nightly by an instance's GitHub Actions through `action.yml`) lists new RBI, NPCI and SEBI circulars, keeps originals in R2, drafts AI-labelled entries checked by code, and applies an RBI amendment's paragraphs when RBI publishes its updated version (`schema/0004_awaiting.sql`). The MCP server is built (27 Nov 2026): `app/src/mcp.ts` answers at `/mcp` on the same Worker, read-only, behind the same Access sign-in (`docs/technical-design.md`, "MCP server"). A public request-access page (28 Nov 2026) lets a visitor not on the Access allow list ask to be let in (`app/src/requests.ts`, `schema/0007_access_requests.sql`; technical design, "Request access"); with a Cloudflare token set, approving adds the email to the Access policy (`app/src/grant.ts`, 5 Dec 2026). Released as open source (28 Nov 2026): `regex_job.instance` runs a private instance (`examples/instance/`), `app/scripts/demo.ts` builds the public demo, and `docs/setup.md`, `configuration.md` and `how-it-works.md` are written for strangers. The navigation and taxonomy rework decided 28 Nov 2026 is built (29 Nov): sectors, suites and peer products (`schema/0008_taxonomy.sql`), Circulars and Products as the only two sections, a product page of changes and topics, the regulator's text on topic pages (PRD, "Sectors, suites and products" and "Screens"). The product pages' rule summary is built (29 Nov): `regex_job.summary` loads and checks an instance's `summaries/<product>.toml` (`schema/0009_rule_summary.sql`) and the nightly reader drafts and redrafts them (technical design, "Rule summary"). A regulator can have several baselines (29 Nov 2026): each `[[baseline]]` carries its own page, reissue title and scope, and the drafting prompt (`draft-entry-v4`) lists them all; the next products are KYC, loans, cards and payments (RBI), then mutual funds and depository participants (SEBI), in that order (PRD, "Next products"); all are live since 2 Dec, and RBI's Cyber and IT and Outsourcing rules since 5 Dec 2026 (roadmap). Payment rails come next (decided 5 Dec 2026): RBI's NEFT and RTGS rulebooks, PDFs only, read by `regex_job.rbi_pdf` and downloaded by hand (`by_hand`, since RBI's PDF host shows programs a captcha); NPCI's UPI and IMPS circulars come from an R2 inbox the owner fills (`regex_job.inbox`, `[reader.npci] inbox`), since NPCI refuses GitHub's runners. Customer service and grievances is live (8 Dec 2026): RBI's Responsible Business Conduct and Internal Ombudsman Directions and the Integrated Ombudsman Scheme, 2026 (a third `rbi_pdf` layout, `scheme`); RBI refused GitHub's runners that day, so those Directions pages were saved by hand too. An optional page-view counter (8 Dec 2026): with `[site] visits_kv`, the Worker counts page views by kind into a KV namespace, with no identifiers (`app/src/visits.ts`; technical design, "Page-view counter"). The reader also checks RBI's list of amendment Directions each night (9 Dec 2026, `[reader.rbi] amendments`): an amendment to a loaded baseline with no entry, such as one issued before the baseline was loaded, alerts once (technical design, "Amendments issued before a baseline was loaded"). Search (11 Dec 2026): a box in the header opens `/search`, which matches words in change entries, product and topic names and the paragraphs in force today through the MCP server's queries; the ask bar is still later. The 11 Dec 2026 UX review is being built across several PRs; from it so far: an About and coverage page with how fresh each source is (`schema/0011_source_status.sql`, `regex_job.freshness`), Atom feeds and an iCalendar file (`app/src/follow.ts`), and following products and "new since your last visit" kept in the browser. Structured entries (11 Dec 2026): What changed and System impact follow plain-text line conventions (`regex_job.structure`, `app/src/structure.ts`) for a lead line, themed points and a Key numbers table; the change page shows System impact as a checklist, defines abbreviations on tap (`app/src/glossary.ts`) and copies an entry as Markdown; the drafting prompt is `draft-entry-v5`, the rule-summary prompt `rule-summary-v2`. RBI's two AI papers (17 Dec 2026): the Model Risk Management Guidance and the Responsible Adoption of AI (RAAI) Guidance load as RBI baselines of a new product, AI and model risk (`schema/0012_ai_product.sql`); the RBI parser reads their guidance-paper shapes. Cheaper D1 writes (17 Dec 2026): a deploy keeps D1's row ids, matching rows by natural key, and inserts, updates in place or deletes only the rows that differ (`regex_job.export`); `schema/0013_trim_indexes.sql` drops the indexes nothing reads (technical design, "Getting data into D1"). SEBI's wealth side (22 Dec 2026): investment advisers, portfolio management and alternative investment funds, from three more layouts the SEBI parser reads; a SEBI baseline's `page` alerts when SEBI updates a master circular in place. Decided the same day: SEBI, RBI (regulatory reporting, foreign exchange), FIU-IND and NPCI (IMPS, NACH) first, IRDAI parked (roadmap, "What to cover next"). Regulatory reporting and FX (22 Dec 2026): RBI's Supervisory Returns and Credit Information Reporting Directions, four FEMA Master Directions and the Export and Import Regulations, 2026; the FEMA ones have a parser of their own (`regex_job.rbi_fema`), which `rbi_html` hands over to (technical design, "RBI's foreign exchange rulebooks"). Old and new text at issue (28 Dec 2026): `regex_job.provisional` reads an awaiting RBI amendment for where it prints each paragraph's new text; the model gives line numbers, code copies and checks the lines, and the instance keeps them in `provisional/rbi/` until RBI's updated version replaces them (technical design, "Provisional text at issue"). Throwaway spike code lives in `regex-data/spikes/`; rewrite anything worth keeping here, against invented samples.

FIU-IND is the fourth regulator (22 Dec 2026), source key `fiu-ind`: `regex_job.fiu_pdf` reads the consolidated Prevention of Money-laundering (Maintenance of Records) Rules, under KYC and AML; the nightly reader lists its circulars and compares its copy of the rules, replaced in place, with the version loaded (technical design, "FIU-IND").

RBI's payments consolidation (27 Dec 2026): five Directions that replace 61 circulars are baselines, in two page layouts read by `regex_job.rbi_payments`, which `rbi_html` hands over to; an entry on a loaded rulebook's own issue has type `baseline` (technical design, "RBI's consolidated payments Directions").

IMPS and NACH (22 Dec 2026): NPCI's consolidated circulars for both are baselines, read by `npci_pdf`, which now keeps NPCI's misprinted numbers as printed (`PART IV-2`; clauses 8.1 to 8.3 under section 7); NPCI circulars and baselines are added by hand.

## Hard rules

1. **No regulator content in this repo, ever.** Nothing fetched from RBI, NPCI, SEBI, FIU-IND or any regulator is committed here: no PDFs, no HTML, no paragraph text, no extracts in tests or fixtures. Tests use invented sample circulars under `samples/`. This repo's history must be safe to publish as it stands.
2. **No secrets.** Keys and tokens live in `regex-data` or in the deployment's secret store. Commit only `*.example` config.
3. **Regulator text and Regex interpretation stay separate.** "System impact" is Regex's reading and is always stored and shown apart from what the regulator said, labelled as interpretation.
4. **Every statement links to its source paragraph.** If an entry cannot cite a paragraph, it is flagged, not published as fact.
5. **AI reads and writes; code applies and checks.** Models extract amendment operations and draft entries. Applying operations to paragraph versions and verifying the result is plain code. Where the regulator publishes its own updated version, that version is the ground truth and replaces extracted text.
6. **The LLM provider is a setting.** Never call a provider SDK directly from job logic; go through the provider interface.
7. **Fetch politely.** One run a night, few requests, fixed delay, honest user agent. No retries, except one: an NPCI request that times out or returns a 5xx may be tried once more after a fixed delay of at least a minute. Fail loudly; never write partial data.

## MVP scope

- Regulators: RBI, NPCI and SEBI (SEBI added 20 Nov 2026; its own circulars only, not the exchanges'); FIU-IND added 22 Dec 2026.
- Products: CASA, term deposits, UPI and stock broking, placed in a sector and suite taxonomy (Banking, Broking, Wealth and asset management, Across all sectors) whose uncovered products show greyed out.
- Baselines: RBI Commercial Banks - Interest Rate on Deposits Directions, 2025; NPCI UPI Consolidated Circular v1.0; SEBI Master Circular for Stock Brokers, 17 Jun 2025.
- Screens: Circulars (the landing), Products, product page, topic page, change detail. MCP server at `/mcp` (brought forward 27 Nov 2026).
- Later, not now: ask bar, weekly digest, other SEBI master circulars, the exchanges and depositories, insurance.

Do not build "later" items unless asked, even if they look easy.

## Stack

| Part | Choice |
| --- | --- |
| Nightly job | Python, run by a GitHub Actions scheduled workflow in each instance's private repository, through the engine's action. RBI is parsed from HTML (its NEFT and RTGS rulebooks from PDF); NPCI, SEBI and FIU-IND PDFs with pdfplumber |
| Raw documents | Cloudflare R2, private |
| Structured data | Cloudflare D1 |
| Web app | Cloudflare Worker serving a PWA (TypeScript) |
| LLM | Pluggable: Claude API, `claude -p` on a subscription, or OpenRouter |

Settings: `REGEX_LLM_PROVIDER`, `REGEX_LLM_MODEL`. Every model response is validated against a JSON schema in our own code, whichever provider produced it. Each entry records provider, model and prompt version.

## Layout

```
job/        Python: source adapters, parser, apply, verify, LLM provider interface, prompts, the instance runner
app/        TypeScript Worker: API and PWA screens, MCP server; scripts/demo.ts builds the demo
schema/     D1 migrations and the product taxonomy
samples/    Invented circulars for tests and the demo
examples/   instance/: the starter private repository
docs/       Setup, configuration, how it works; concept note, PRD, technical design, spike findings
action.yml  The GitHub Action instances run
```

## Core model

A baseline document is split into numbered paragraphs (RBI: 7(3), 27(3)(iv); NPCI: 12.8, 12.9.1). A paragraph has versions with validity dates; a version holds the paragraph's text, tables and footnotes together. An amendment produces operations (substitute, insert, delete; scoped to the paragraph, a footnote or a phrase) that close one version and open the next. Extracted versions are provisional until checked against the regulator's own updated version. A change entry links the version before to the version after and carries: amends, what changed, who must act (by role), timeline (draft, issued, comply by, expires, depends on), system impact, products, source. Full table list is in `docs/technical-design.md`.

## Working conventions

- One feature per session. Plan first, get the plan approved, then build.
- Read `docs/prd.md` and `docs/technical-design.md` before proposing a design change; if a change contradicts them, update the doc in the same change.
- Keep dates in ISO format in data; comply-by dates are stored per change, not per circular.
- Prefer small, plain modules over frameworks. This is a one-person project.
- Write tests against `samples/` for parser, apply and verify logic. Run them with `cd job && python -m unittest` (standard library runner; dependencies are in `job/requirements.txt`). App tests: `cd app && npm test` (Node's own runner over the demo database that `samples/make_demo_db.py` builds; Node 22.18 or later). The PDF sample is built by `samples/make_tidepay_pdf.py` at test time, since `*.pdf` is ignored here. `.github/workflows/ci.yml` runs both suites on every pull request and push.
- Parsers return a `ParsedDocument`; nothing is written until `checks.run` passes. Command output and logs carry ids and counts, never document text.
- A change's status is derived from its timeline dates, never stored. A paragraph version's valid-to date is exclusive.
- Compare and hash paragraph text after normalising to lower-case letters and digits; store the text as published.

## Docs

- `docs/concept.md` - the idea, the entry template, lessons from the three walkthroughs
- `docs/prd.md` - MVP scope, screens, pipeline, decisions, source terms
- `docs/technical-design.md` - stack, data model, ingestion, diff and drafting, LLM provider, repo split, spikes
- `docs/spike-findings.md` - results of the spikes (1-4 run 14-15 Nov 2026; 5 and 6 on 20 Nov)
- `docs/roadmap.md` - what is built, where things stand, what comes next, and what to cover next (decided 4 Dec 2026: RBI Cyber and IT, Outsourcing)
