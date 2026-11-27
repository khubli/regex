# Regex - MVP PRD

Last updated 20 Nov 2026. Living version: https://claude.ai/artifact/4f53EFLSSQMgbXaKx2N5hc

The MVP shows a developer or architect what changed in RBI deposit rules, NPCI UPI rules and SEBI rules for stock brokers, by when it must be live, and what it means for their system.

## Goal and users

Regex turns regulatory circulars into change entries a developer can act on. The MVP proves this for two products.

- **Primary user:** developers and architects in banking, payments and broking IT.
- **Not the target:** compliance teams. They can use it, but it is not built to their audit needs.
- **Problems solved:** knowing which rules apply to a product, seeing what a new circular changed against what existed, and knowing the deadline.

## Scope

| | In the MVP | Later |
| --- | --- | --- |
| Regulators | RBI, NPCI, SEBI (its own circulars) | Exchanges, depositories, CERT-In; insurance in phase two |
| Products | Deposits (CASA, term deposits), UPI, stock broking | Payments beyond UPI, other SEBI intermediaries (mutual funds, portfolio managers, advisers) |
| Baseline | RBI Commercial Banks - Interest Rate on Deposits Directions, 2025; NPCI UPI Consolidated Circular v1.0; SEBI Master Circular for Stock Brokers (17 June 2025) | Other bank types, other Master Directions, other SEBI master circulars |
| History | Baselines plus every amendment since | Older superseded circulars |
| Outputs | Landing page, product page, change detail, deadline view; MCP server (added 27 Nov 2026) | Ask bar, weekly digest |
| Ingestion | Nightly check of the three sources | Draft and consultation tracking |

**SEBI (decided 20 Nov 2026, Krishna).** SEBI was deferred because its rules cascade through exchange and depository circulars. It is now in, limited to SEBI's own circulars, with one baseline like the other two: the Master Circular for Stock Brokers, the consolidated text for one kind of intermediary. The exchange and depository circulars that pass SEBI's rules on to members stay later. Many SEBI circulars add a requirement without naming a paragraph of the master circular; those are standalone entries, as NPCI's are. SEBI folds them into the next master circular, which it reissues about once a year.

## Change entry

Every change is one entry with the same fields.

| Field | What it holds |
| --- | --- |
| Amends | The baseline document and the paragraphs replaced, added or removed |
| What changed | Plain-language summary, old rule against new rule |
| Who must act | By role: bank type for RBI; PSP bank, remitter bank, acquirer or app for NPCI; stock broker, trading member, clearing member, exchange, depository participant for SEBI |
| Timeline | Draft date, final issued, comply by, expires, status |
| Depends on | Another document that fixes a relative deadline |
| System impact | Regex's own reading of what a system must do, labelled as interpretation |
| Products | The products and topics the change maps to |
| Source | Link to the regulator's original, with circular number |

Rules that follow from the walkthroughs:

- Comply-by dates are stored per change, not per circular, because one circular can phase in.
- Parallel amendments for different bank types show as one change with an applicability list.
- A circular that exists but is not public is listed as restricted, not left out.
- Regulator text and Regex interpretation are always visually separate.

## Screens

The MVP has three screens, all views over the change entries.

| Screen | What it does | MVP |
| --- | --- | --- |
| Landing | Product picker, deadlines due in the next 90 days, latest changes as cards | Yes |
| Product page | Rules in force for one product, grouped by topic (interest, penalties, disclosures), each linked to its source paragraph, plus that product's change history | Yes |
| Change detail | One entry in full: all fields, old and new text side by side, source link | Yes |
| Ask bar | Plain-language question, answer cites the clause | Later |
| Digest sign-up | Weekly email filtered by product | Later |
| MCP connect | Setup snippet for chat assistants | Yes: `/mcp`, set up in `regex-data`'s README |

The MCP server came first (27 Nov 2026, Krishna): it reads the same queries as the screens, and the ask bar can reuse them later. Its answers keep regulator text, Regex's summary and its interpretation apart, as the screens do.

## Pipeline

The nightly job runs six steps. Steps 1 to 3 are mechanical. AI is used in step 4, to read an amendment into structured operations, and in step 5, to draft the entry; applying the operations and checking the result is code.

1. **Fetch.** Check the RBI notifications list, the NPCI UPI circulars list and SEBI's circulars and master circulars lists for new items.
2. **Store.** Keep the original PDF or page unchanged, with its circular number and dates.
3. **Parse.** Split the document into numbered paragraphs.
4. **Link.** Find what it amends: the baseline document and paragraph numbers, or the parent circular from its number (OC 227A points to OC 227). For an amendment, extract the operations it makes on those paragraphs and apply them.
5. **Draft the entry.** Generate what changed, who must act, timeline and system impact from the old and new text.
6. **Publish.** Entries publish automatically, labelled as AI-drafted, with a report-a-correction link.

For RBI, an entry is provisional until RBI publishes its own updated version of the Master Direction, which happens when the change takes effect rather than when it is issued. The job then checks the entry's before and after text against RBI's version and marks it verified or flags a mismatch. NPCI has published only one version of the Consolidated Circular so far, so NPCI entries stay provisional until it publishes another. See the technical design, "Diff and drafting".

## Done means

- All three baselines are loaded by paragraph, and every amendment since is an entry.
- Generated entries for the RBI second amendment and NPCI OC-234 match the hand-written versions on amends, timeline and who must act.
- A new circular published by RBI, NPCI or SEBI appears as an entry the next morning.
- The product page for deposits answers "what are the interest rules for savings accounts" by reading, without search.
- Every statement on screen links to its source paragraph.

## Build order

0. Done: four spikes on fetching, parsing and extraction (`spike-findings.md`).
1. Load the two baselines by paragraph and check the parse by eye. The RBI baseline is loaded from RBI's as-issued version.
2. Enter the amendments since each baseline as entries, to prove the data model. For RBI, the paragraph changes come from diffing RBI's published versions; the entry text is hand-written. For NPCI, hand-enter: no amendment to the Consolidated Circular exists yet, so these are standalone circulars. The engine side is built (`regex_job.amend`, `schema/0002_changes.sql`).
3. Build the three screens over that data. Built in `app/` (see the technical design, "Screens"), against the invented samples; the product page groups rules by a hand-written topic map per baseline.
4. Automate fetch, parse and link for new circulars. Built 20 Nov 2026: the nightly reader in `regex-data`, with the engine's `sources`, `reader` and `draft` modules (technical design, "The nightly reader"). An RBI amendment's paragraphs are applied when RBI publishes its updated version; extracting provisional text at issue is not built.
5. Add AI drafting of entries, with the AI-drafted label and correction link. Built with step 4; drafting needs the LLM token in `regex-data`.
6. After the MVP: ask bar, then the digest. SEBI was brought forward on 20 Nov 2026 (scope above) and the MCP server on 27 Nov 2026 (technical design, "MCP server").

## Decisions

- **Review:** entries publish automatically, labelled as AI-drafted. Each carries a report-a-correction link that reaches the owner.
- **Visibility:** the end state is open source. The code and data model are open; regulator text is not redistributed (see source terms).
- **Restricted circulars:** Regex works only with public information. Restricted circulars are listed as existing, with no content.
- **Name:** Regex stays, read as regulator explorer.
- **LLM:** the provider is a setting: Claude API, `claude -p` on a subscription, or OpenRouter.

## Source terms

The sites carry terms that affect how Regex fetches and shows content. This is a reading of the published terms, not legal advice.

| Source | What the terms say | Design response |
| --- | --- | --- |
| RBI | The [disclaimer](https://rbi.org.in/commonman/English/Scripts/Disclaimer.aspx) prohibits caching and framing, asks for permission before linking to internal pages, and reserves the right to block an address. | Show Regex's own summaries with a link to the original. Keep fetched copies private, for diffing only. Fetch once a night at low volume. |
| NPCI | The [brand centre](https://www.npci.org.in/npci-in-news/brand-centre) terms bar use of copyrighted material from the site without written permission. NPCI can also block an address. | Same approach: summaries and links, no re-hosting of circular PDFs. |
| SEBI | Not yet read in full. Its robots.txt allows everything but scripts and stylesheets (spike 6). | Same approach until read: summaries and links, originals kept private. |

Asking RBI and NPCI for permission is not an option, so the design stays conservative instead: the open-source release is the engine only. Anyone who runs it fetches the circulars themselves; the project ships no regulator content. The hosted site at regex.khubli.in stays private until the terms question is settled.
