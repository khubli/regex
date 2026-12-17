# Regex - roadmap

Last updated 11 Dec 2026.

What is built, where things stand, and what comes next. The decisions behind each item are in the [PRD](prd.md) and the [technical design](technical-design.md); this page is the order. Dates are when the work was merged.

## Done

| Stage | What | When |
| --- | --- | --- |
| Planning and spikes | Concept, PRD, technical design; spikes 1 to 6 on fetching, parsing and extraction from RBI, NPCI and SEBI ([findings](spike-findings.md)); spike 7 on RBI's payments page layout | 14 to 29 Nov |
| Foundation (build steps 1 and 2) | Baselines loaded by paragraph; amendments entered as change entries and applied by paragraph diff; hand-written topic maps | 15 to 20 Nov |
| Screens and deploy (build step 3) | The screens as a Cloudflare Worker over D1; a private deploy behind Cloudflare Access, from CI only; two redesigns of the look | 17 to 20 Nov |
| Nightly reader and drafting (build steps 4 and 5) | Lists new RBI, NPCI and SEBI circulars each night, keeps originals in R2, drafts AI-labelled entries checked by code, applies an RBI amendment when RBI publishes its updated version. Drafting prompt v2 (shorter, topics from the map) on 26 Nov; a site that does not answer alerts once, not every night, on 30 Nov; RBI's list of amendment Directions checked against the loaded baselines each night, on 9 Dec, after five amendments issued before their baselines were loaded were found missing | 20 Nov |
| SEBI | SEBI's own circulars, with the Master Circular for Stock Brokers as its baseline | 20 Nov |
| MCP server | Read-only tools at `/mcp` over the same queries as the screens, behind the same sign-in | 27 Nov |
| Open source | The engine released under MIT as v1.0.0, with an action an instance runs, a starter instance, a public demo on invented data and docs for strangers | 28 Nov |
| Request access | A public page where a visitor not on the allow list asks to be let in, and an owner's list of requests | 28 Nov |
| Readability rework (build step 6) | Sector, suite and product taxonomy; Circulars and Products as the only two sections; topic pages with the regulator's text; product pages that open with a rule summary in Regex's words, each line citing its paragraphs and marked out of date when one changes; a suite with one product shows as one card | 29 Nov |
| Product rollout | A regulator can have several baselines. Ten baselines added to the four original products' three | 29 Nov to 2 Dec |
| Cyber and IT, Outsourcing | Three RBI Directions as baselines under Across all sectors: Cybersecurity and Technology Risk, Digital Payment Security Controls (also on Cards) and Managing Risks in Outsourcing (its IT chapter also on Cyber and IT) | 5 Dec |
| Customer service and grievances | Three RBI documents under Across all sectors: the Responsible Business Conduct Directions (their deposit, card liability, lending and export credit parts also on CASA, term deposits, cards, loans and trade finance), the Internal Ombudsman Directions and the Integrated Ombudsman Scheme, 2026 (a third RBI PDF layout) | 8 Dec |
| Structured entries | From the UX review: entries with a lead line, themed points and a Key numbers table; System impact as a checklist; Copy as Markdown; abbreviations defined on tap; drafting prompt v5 and shorter rule-summary lines (v2) | 11 Dec |
| Search | A search box in the header over change entries, products and topics, and the rules in force today, on the MCP server's word search (UX review, fix 4) | 11 Dec |

### Products covered

Nineteen products from twenty-three baselines (nineteen RBI, one NPCI, three SEBI):

| Sector | Product | Baselines |
| --- | --- | --- |
| Banking | CASA, Term deposits | RBI Interest Rate on Deposits Directions, 2025 |
| Banking | Loans | RBI Interest Rates on Advances Directions, 2025 (29 Nov); RBI Credit Facilities Directions, 2025 (2 Dec) |
| Banking | Trade finance | RBI Credit Facilities Directions, 2025: bills, export credit, guarantees (2 Dec) |
| Banking | Cards | RBI Credit Cards and Debit Cards Directions, 2025; RBI Authentication mechanisms Directions, 2025 (29 Nov); RBI Digital Payment Security Controls Directions, 2026: card payment controls (5 Dec) |
| Banking | UPI | NPCI UPI Consolidated Circular v1.0; RBI Authentication mechanisms Directions, 2025 |
| Banking | Money transfer, BBPS, E-mandates | RBI Domestic Money Transfer Directions, 2026; BBPS Directions, 2024; E-mandate Framework, 2026 (29 Nov) |
| Banking | NEFT, RTGS | RBI NEFT Procedural Guidelines, version 1.2; RBI RTGS System Regulations, version 1.1 (6 Dec) |
| Broking | Stock broking | SEBI Master Circular for Stock Brokers, 2025 |
| Broking | Depository participants | SEBI Master Circular for Depositories, 2024 (2 Dec) |
| Wealth and asset management | Mutual funds | SEBI Master Circular for Mutual Funds, 2026 (2 Dec) |
| Across all sectors | KYC and AML | RBI Know Your Customer Directions, 2025 (2 Dec) |
| Across all sectors | Cyber and IT | RBI Cybersecurity, Technology: Risk, Resilience and Assurance Framework Directions, 2026; RBI Digital Payment Security Controls Directions, 2026; RBI Managing Risks in Outsourcing Directions, 2025: outsourcing of IT services (5 Dec); RBI Responsible Adoption of AI Guidance, 2026: AI security (17 Dec) |
| Across all sectors | Outsourcing | RBI Managing Risks in Outsourcing Directions, 2025 (5 Dec); RBI Responsible Adoption of AI Guidance, 2026: third-party AI (17 Dec) |
| Across all sectors | Customer service and grievances | RBI Responsible Business Conduct Directions, 2025; RBI Internal Ombudsman Directions, 2026; Reserve Bank - Integrated Ombudsman Scheme, 2026 (8 Dec); RBI Responsible Adoption of AI Guidance, 2026: customer protection (17 Dec) |
| Across all sectors | AI and model risk | RBI Guidance on Regulatory Principles for Model Risk Management, 2026; RBI Guidance on Responsible Adoption of Artificial Intelligence (RAAI) in the Financial Sector, 2026 (17 Dec) |

The rest of the map shows greyed out on the Products screen.

## Where we are

As of 3 Dec 2026, on the owner's instance:

- **Coverage.** The thirteen products above are live, with 20 change entries since their baselines (3 RBI and 9 NPCI, hand-written; 8 SEBI, drafted by the reader), and 2 restricted NPCI circulars listed with no content. The products added since 29 Nov have no entries yet, because their baselines are recent versions; circulars that amend them will appear as entries.
- **Rule summaries.** 253 topics and 1,011 lines across the thirteen products. Every line is AI-drafted and cites its paragraphs; none has been reviewed by a person yet. No line ends mid-sentence.
- **Nightly reader.** RBI and SEBI are read every night. NPCI's circular list has refused GitHub's runners (403) since 29 Nov 2026, so new UPI circulars are not being read (the latest UPI entry is OC-242, issued 11 Nov); the run records the outage and stays green.
- **RBI amendments** appear at issue with their paragraphs marked awaiting; the old and new text appear when RBI publishes its updated version. Extracting provisional text at issue is not built.
- **Access.** The site is private behind Cloudflare Access. MCP sign-in (Managed OAuth) and the public request page are on. A request does not yet open an issue, because the token for that is not set.
- **Terms.** The hosted site stays private until the source terms question is settled (PRD, "Source terms"); SEBI's terms are not yet read in full.

## Next

In order. The first two are the owner's own steps on their instance.

1. **Review the rule summaries.** Start with CASA, term deposits and UPI, since "Done means" in the PRD rests on CASA's. Correct a topic in `summaries/<product>.toml` and set it to `corrected`; the reader then reports it when it goes out of date instead of redrafting it.
2. **Set the request-alert token**, so each access request opens an issue and GitHub emails the owner ([setup](setup.md), step 11).
3. **Read NPCI again.** Decided 5 Dec 2026: NPCI refuses GitHub's runners outright (403 even for `robots.txt`) and tells automated clients not to crawl it, so the owner downloads each new NPCI circular and drops it into an R2 inbox the reader drafts from (technical design, "NPCI from an inbox"). Built with item 6; the owner's step is uploading the circulars issued since 11 Nov.
4. **Extract provisional text at issue** (technical design, "Diff and drafting", steps 1 and 2): the model reads an RBI amendment into operations, code applies and verifies them, and the regulator's updated version replaces the text when it comes. This is the last unbuilt part of the pipeline, and it lets an RBI change show its old and new text on the day it is issued.
5. ~~**Cover RBI's Cyber and IT and Outsourcing rules**~~ Done 5 Dec 2026: RBI's Department of Supervision issued its own Directions for commercial banks on 31 Jul 2026, among them Cybersecurity, Technology: Risk, Resilience and Assurance Framework and Digital Payment Security Controls; the Department of Regulation's Managing Risks in Outsourcing Directions (28 Nov 2025) cover both financial and IT services. Next within option A: Customer service and grievances, then Regulatory reporting. Customer service and grievances done 8 Dec 2026 (Products covered, above); RBI refused GitHub's runners that day (418), so its two Directions pages were saved by hand like the PDFs.

6. **Cover the payment rails: NEFT and RTGS, then IMPS and UPI** (decided 5 Dec 2026, option C). RBI has no Master Direction for either: the consolidated rules are the NEFT Procedural Guidelines (updated 27 Oct 2026) and the RTGS System Regulations (v1.1, May 2026), published as PDFs only, on a host that answers automated requests with a captcha page. So the engine reads RBI PDF rulebooks (`regex_job.rbi_pdf`), and the owner downloads each original once by hand (`by_hand`). Changes to them arrive as RBI circulars, which the reader already lists. IMPS and UPI follow, from NPCI circulars the owner adds by hand (item 3); NPCI publishes no consolidated IMPS circular, so IMPS circulars are entered as standalone changes (`products_without_rules`).

Later, unchanged: the ask bar, then the weekly digest.

## What to cover next

**Decided 5 Dec 2026: option C next.** NEFT and RTGS, then IMPS and UPI (Next, item 6).

**Decided 4 Dec 2026: option A.** Cyber and IT and Outsourcing, under Across all sectors, come next, from RBI. Customer service and grievances and Regulatory reporting follow within option A. Option B stays the recommended follow-on; it is not decided. The options as weighed are below.

The aim is every regulator a bank, a broker or a wealth manager answers to (PRD, "Sectors, suites and products"). Each option is a baseline, its topic map and its title words in an instance's settings, unless it says otherwise.

| Option | What it adds | Cost | Value |
| --- | --- | --- | --- |
| A. Across all sectors, from RBI | Cyber and IT, Outsourcing, then Customer service and grievances, Regulatory reporting | Low: RBI's own Directions, which the reader and parser already handle. A look on a runner picks the current documents | High for the primary user: IT governance, cyber security and IT outsourcing are the rules a bank's systems carry most directly, and they apply to every bank product already covered |
| B. The rest of SEBI's wealth side | Investment advisers (master circular, 6 Feb 2026), Portfolio management (16 Jul 2025), then Alternative investment funds | Low: SEBI master circulars, which the parser reads since 2 Dec (chapter layout) | Medium: fills the Wealth and asset management sector, which has one product |
| C. Payment rails | NEFT and RTGS from RBI's procedural guidelines and regulations; IMPS and NACH | Medium for NEFT and RTGS: PDF only, fetched by hand (found 5 Dec). IMPS and NACH wait: NPCI has no consolidated circular for them, and NPCI is not being read | Medium: payments developers; UPI and the RBI payments products already cover much of it |
| D. A new regulator: IRDAI or PFRDA | Insurance, or NPS, in Wealth and asset management | High: a new site to read politely, a source adapter, a parser spike, its terms read; the PRD puts insurance in phase two | Medium now: a new audience before the current one is served in depth |
| E. Exchanges and depositories | NSE, BSE, NSDL and CDSL circulars that pass SEBI's rules on to members | High: several sites, a large volume of circulars, new terms | High for broking developers, since this is where SEBI's rules reach their systems; the PRD keeps it for later |

**Recommendation, as put on 3 Dec: A, then B.** Cyber and IT and Outsourcing first: they serve the primary user (developers and architects in bank IT) most directly, apply across every bank product already live, and need no engine change. SEBI's investment advisers and portfolio managers next, for the same low cost. Hold D and E until the NPCI gap is closed and the terms question is settled, since each adds sites to read and terms to honour.
