# Regex - MVP PRD

Last updated 4 Dec 2026.

The MVP shows a developer or architect what changed in RBI deposit rules, NPCI UPI rules and SEBI rules for stock brokers, by when it must be live, and what it means for their system.

## Goal and users

Regex turns regulatory circulars into change entries a developer can act on. The MVP proves this for two products.

- **Primary user:** developers and architects in banking, payments and broking IT.
- **Not the target:** compliance teams. They can use it, but it is not built to their audit needs.
- **Problems solved:** knowing which rules apply to a product, seeing what a new circular changed against what existed, and knowing the deadline.

## Scope

| | In the MVP | Later |
| --- | --- | --- |
| Regulators | RBI, NPCI, SEBI (its own circulars); FIU-IND since 22 Dec 2026 | Exchanges, depositories, CERT-In; insurance in phase two |
| Products | CASA, term deposits, UPI, stock broking (see "Sectors, suites and products"); since 29 Nov 2026 also loans, trade finance, cards, money transfer, BBPS, e-mandates, KYC and AML, mutual funds and depository participants ([roadmap](roadmap.md)) | The rest of the map: NEFT, RTGS, IMPS, NACH, FX, the Across all sectors suites, other SEBI intermediaries (portfolio managers, advisers, AIFs) |
| Baseline | RBI Commercial Banks - Interest Rate on Deposits Directions, 2025; NPCI UPI Consolidated Circular v1.0; SEBI Master Circular for Stock Brokers (17 June 2025) | Other bank types, other Master Directions, other SEBI master circulars |
| History | Baselines plus every amendment since | Older superseded circulars |
| Outputs | Landing page, product page, change detail, deadline view; MCP server (added 27 Nov 2026); search (added 11 Dec 2026) | Ask bar, weekly digest |
| Ingestion | Nightly check of the three sources | Draft and consultation tracking |

**SEBI (decided 20 Nov 2026).** SEBI was deferred because its rules cascade through exchange and depository circulars. It is now in, limited to SEBI's own circulars, with one baseline like the other two: the Master Circular for Stock Brokers, the consolidated text for one kind of intermediary. The exchange and depository circulars that pass SEBI's rules on to members stay later. Many SEBI circulars add a requirement without naming a paragraph of the master circular; those are standalone entries, as NPCI's are. SEBI folds them into the next master circular, which it reissues about once a year.

## Sectors, suites and products

**Decided 28 Nov 2026.** Regex aims to cover every regulator a bank, a broker or a wealth manager answers to, so the product list will grow well past three. The MVP organised products by regulator document (deposits was RBI's deposit-rate directions, UPI was NPCI's circular), with a tab per product and CASA as a child of deposits. That does not scale, and banks treat CASA and term deposits as separate product suites. The taxonomy is now four levels:

1. **Sector**: Banking, Broking, Wealth and asset management, and Across all sectors.
2. **Suite**: a product line as a bank or broker organises it.
3. **Product**: what a product page covers.
4. **Topic**: the groups inside a product page (interest rates, premature withdrawal, margins).

| Sector | Suites (products in brackets where they differ) |
| --- | --- |
| Banking | CASA (savings, current), Deposits (term deposits), Loans, Cards, Payments (UPI, NEFT, RTGS, IMPS, NACH, BBPS, Money transfer, E-mandates), Trade finance, FX, Third-party products |
| Broking | Stock broking, Depository participants, Commodity broking |
| Wealth and asset management | Mutual funds, Portfolio management, Investment advisers, Alternative investment funds, Distribution; insurance and NPS later |
| Across all sectors | KYC and AML, Cyber and IT, Outsourcing, Customer service and grievances, Regulatory reporting, AI and model risk (17 Dec 2026) |

Rules that apply to every sector live once, under Across all sectors, rather than being copied into each suite.

A suite that holds one product shows on the Products screen as a single card with no suite heading, linking to that product's page: Deposits is not a heading over Term deposits alone (decided 29 Nov 2026). Since 11 Dec 2026 the card is named by its product, Term deposits, as every other screen names it (the UX review found the map saying Deposits where the rest said Term deposits); finding "deposits" still finds it. The heading returns when the suite gains a second product.

**Next products (decided 29 Nov 2026).** Banking first, then SEBI, each product from one or more further baselines:

1. KYC and AML: RBI's (Commercial Banks - Know Your Customer) Directions, 2025, the same family of Directions as the deposits baseline; it applies to every bank product and RBI amended it again in November 2026.
2. Loans: RBI's (Commercial Banks - Credit Facilities) Directions, 2025 and (Commercial Banks - Interest Rates on Advances) Directions, 2025; one product page draws on both.
3. Cards: RBI's (Commercial Banks - Credit Cards and Debit Cards: Issuance and Conduct) Directions, 2025.
4. Payments beyond UPI: RBI's Domestic Money Transfer Directions, 2026 (its own product, Money transfer: cash pay-out and pay-in), the Bharat Bill Payment System Directions, 2024 (BBPS) and the Digital Payments - E-mandate Framework, 2026 (its own product, E-mandates: recurring payments on cards, prepaid instruments and UPI); the Authentication mechanisms for digital payment transactions Directions, 2025 show on Cards and UPI. Both new products are placed in the Payments suite by `schema/0010_payments_products.sql` (29 Nov 2026). These come from RBI's payments department in a second page layout, which the RBI parser reads since 29 Nov (spike 7).
5. Mutual funds: SEBI's Master Circular for Mutual Funds (reissued March 2026).
6. Depository participants: SEBI's Master Circular for Depositories.

**Next after these (decided 4 Dec 2026, built 5 Dec):** Cyber and IT, then Outsourcing, under Across all sectors, from RBI's own Directions; they apply to every bank product. Cyber and IT draws on the Cybersecurity, Technology: Risk, Resilience and Assurance Framework Directions, 2026, the Digital Payment Security Controls Directions, 2026 (whose card payment controls also show on Cards) and the IT chapter of the Managing Risks in Outsourcing Directions, 2025, which is Outsourcing's baseline. The options weighed are in the [roadmap](roadmap.md). Investment advisers and portfolio managers (SEBI) follow. NPCI's own circulars beyond UPI wait: NPCI has no consolidated circular for IMPS or NACH. A regulator can now have several baselines (technical design, "The nightly reader"), so each new product is a baseline, its topic map and its title words in an instance's settings, with no engine change.

**The rest of SEBI's wealth side (decided and built 22 Dec 2026).** Investment advisers, portfolio management and alternative investment funds, each from its SEBI master circular. The AIF one is different in one way: SEBI updates it in place, so the version loaded is named by its "Last updated on" date. Next to them, decided the same day: RBI's regulatory reporting and foreign exchange, FIU-IND as a new regulator, and NPCI's IMPS and NACH. IRDAI is parked ([roadmap](roadmap.md)).

**AI and model risk (17 Dec 2026).** RBI's Guidance on Regulatory Principles for Model Risk Management, 2026 (3 Dec) and its Guidance on Responsible Adoption of Artificial Intelligence in the Financial Sector, 2026 (10 Dec) are the product's two baselines. Both are guidance rather than Directions: the model risk paper sets RBI's expectations of every regulated entity's models, AI ones included, and the AI paper calls itself voluntary and non-prescriptive. The AI paper's third-party AI part also shows on Outsourcing, its customer protection on Customer service and grievances, and its security part on Cyber and IT.

**Regulatory reporting and FX (22 Dec 2026).** Regulatory reporting draws on two RBI Directions for commercial banks: Supervisory Returns, 2026 and Credit Information Reporting, 2025 (which also shows on Loans, and its complaint rules on Customer service and grievances). FX draws on four of RBI's FEMA Master Directions (Liberalised Remittance Scheme, Other Remittance Facilities, Deposits and Accounts, Risk Management and Inter-Bank Dealings) and the Foreign Exchange Management (Export and Import of Goods and Services) Regulations, 2026, which also show on Trade finance. NRE, NRO and FCNR(B) account rules show on CASA and Term deposits too, and the reports RBI asks for in the FX documents on Regulatory reporting.

Products are peers: no product is the parent of another. One regulator document can feed several products, and a product can draw on several documents and regulators. The RBI deposit-rate directions feed both CASA and term deposits; paragraphs that apply to both (the interest rate framework, definitions) show on both pages. Covered as of 5 Dec 2026: fifteen products, listed in the [roadmap](roadmap.md); Cyber and IT and Outsourcing were added on 5 Dec. The rest of the map is shown greyed out as not covered yet, so the Products screen also reads as the roadmap.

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

**Structured entries and plain language (decided 11 Dec 2026, from the UX review).** Real entries ran to 268 and 510 words in one block, full of acronyms. A long What changed now opens with a lead line a busy reader can stop after, then short points grouped by theme ("Alerts", "Reporting", "Liability"), then a Key numbers table of each limit, amount or deadline, before and now. System impact is a checklist of things to build or change, one per line, so it turns into backlog items; "Copy as Markdown" on each entry copies it, with its link, for a ticket or a document. The first use of an abbreviation on an entry (KRA, CKYCRR, OVD, PROI, URCS, MPOR, LCR, DC1/DC2 and others) opens a short definition when tapped. Entries stay plain text with a few line conventions, so an older one-paragraph entry shows as before. Rule-summary lines are one short sentence each, without the legal scaffolding of who counts as what.

**Rule summary (decided 28 Nov 2026).** A product page opens with Regex's own summary of the rules in force, so a reader gets the product's rules without reading the regulator's document. It is Regex's summary in the same sense as "what changed": labelled as Regex's words, with its review state (hand-written, AI-drafted, corrected), and every line cites the paragraphs it rests on. A line that cannot cite a paragraph is not shown. When a cited paragraph changes, the summary is marked out of date until it is redrafted. The regulator's text stays one click away, on the topic page. Built 29 Nov 2026: the summary is a file per product in the instance (`summaries/<product>.toml`), drafted and redrafted by the nightly reader, correctable by hand; the topic page repeats its topic's lines above the regulator's text.

## Screens

The site has two sections, and the header names only those two, so it does not grow as products are added (decided 28 Nov 2026, replacing a tab per product). Beside them sits a search box (added 11 Dec 2026, from the UX review: readers arrive with a term such as "URCS" or "nomination" and should not have to browse):

- **Circulars**: what the regulators published recently, one crisp line each.
- **Products**: for each product, the rules that apply, gathered into one short, sharp page.

Each screen does one job. A screen that holds a whole regulator document, as the first product pages did (the stock broking page was 1,520 paragraphs), is split.

| Screen | What it does | MVP |
| --- | --- | --- |
| Circulars (the landing) | A short strip of dates due in the next 90 days, then the latest change entries, one line each (regulator, status, title, product, issue date, comply-by date, who must act), filtered by regulator, sector, product, status or who must act; the filters are kept in the address and fold behind one button on phones. No hero. One orientation line ("2 new circulars in the last 30 days · 3 dates to act on by 30 Oct 2031", decided 11 Dec 2026 after the UX review) and one line on how fresh each regulator's circulars are. Entries new since the reader's last visit are marked; a reader who follows products sees only those, with a switch to show all (both kept in the browser) | Yes |
| Products | The map of sectors, suites and products, with a filter box. Products not covered yet are greyed out and not links. A covered product shows how many of its changes are still to come, in amber ("2 coming"), rather than an all-time count (11 Dec 2026) | Yes |
| Product page | Opens with "What's changing" (decided 11 Dec 2026, after the UX review, replacing the 28 Nov rule of no list of changes): the product's changes still to come, soonest first, each with its comply-by or effective date, who must act and the topics it touches, linking to the entry and the topic; then the changes issued since a date the reader can pick (90 days back by default). A change counts when it is tagged with the product or changes one of the product's paragraphs. Then the rule summary: per topic, the few rules that matter, in Regex's words, each citing its paragraphs, each topic collapsed to its first line, with a jump list of topics above. Scope, definitions, repeal and exemptions come last, under their own heading. While summaries are AI-drafted and unreviewed the page says so once, at the top. A topic is flagged when a change is still to come to it, including an RBI amendment whose updated text RBI has not published yet | Yes |
| Topic page | The regulator's text in force for one topic of one product, each paragraph linked to its history | Yes |
| Change detail | One entry in full: all fields, What changed as a lead line, themed points and Key numbers, System impact as a checklist, terms defined on tap, Copy as Markdown, old and new text side by side, source link | Yes |
| Search | Words, in the header on every page: change entries whose title, summary, interpretation or circular number holds every word, products and topics by name, and the paragraphs in force today that hold them, with the words marked. The same matching as the MCP server's `search` | Yes (added 11 Dec 2026) |
| About and coverage | How each regulator's circulars arrive and how fresh they are, the rulebooks covered and from when, what is not covered, feeds, the calendar, the MCP address, the disclaimer (11 Dec 2026) | Yes |
| Feeds and calendar | An Atom feed of change entries and an iCalendar file of dates to act on, for all products or one (11 Dec 2026). Behind the same sign-in, so they are downloaded rather than subscribed to by services that cannot sign in | Yes |
| Ask bar | Plain-language question, answer cites the clause. Not the same as search, which only matches words | Later |
| Digest sign-up | Weekly email filtered by product | Later |
| MCP connect | Setup snippet for chat assistants | Yes: `/mcp`, set up in `regex-data`'s README |

The MCP server came first (27 Nov 2026): it reads the same queries as the screens, and the ask bar can reuse them later. Search is built (11 Dec 2026) on the MCP server's word search; the ask bar is still later. Its answers keep regulator text, Regex's summary and its interpretation apart, as the screens do.

## Pipeline

The nightly job runs six steps. Steps 1 to 3 are mechanical. AI is used in step 4, to read an amendment into structured operations, and in step 5, to draft the entry; applying the operations and checking the result is code.

1. **Fetch.** Check the RBI notifications list, the NPCI UPI circulars list and SEBI's circulars and master circulars lists for new items.
2. **Store.** Keep the original PDF or page unchanged, with its circular number and dates.
3. **Parse.** Split the document into numbered paragraphs.
4. **Link.** Find what it amends: the baseline document and paragraph numbers, or the parent circular from its number (OC 227A points to OC 227). For an amendment, extract the operations it makes on those paragraphs and apply them.
5. **Draft the entry.** Generate what changed, who must act, timeline and system impact from the old and new text.
6. **Publish.** Entries publish automatically, labelled as AI-drafted, with a report-a-correction link.

For RBI, an entry is provisional until RBI publishes its own updated version of the Master Direction, which happens when the change takes effect rather than when it is issued. The job then checks the entry's before and after text against RBI's version and marks it verified or flags a mismatch. NPCI has published only one version of the Consolidated Circular so far, so NPCI entries stay provisional until it publishes another. See the technical design, "Diff and drafting".

**FIU-IND (decided and built 22 Dec 2026).** The Financial Intelligence Unit takes the reports banks, brokers and other reporting entities must file under the Prevention of Money-laundering Act. Its baseline is the Prevention of Money-laundering (Maintenance of Records) Rules, 2005, as amended: the rules on what records to keep, which transactions to report, by when, and how to identify a client. They sit under KYC and AML, beside RBI's Know Your Customer Directions, which carry them out for banks. Left out for now: FIU-IND's guidelines for virtual asset service providers and other non-bank entities, red-flag indicators for banks, which its lists do not carry, and its reporting portal's user guides.

## Done means

- All three baselines are loaded by paragraph, and every amendment since is an entry.
- Generated entries for the RBI second amendment and NPCI OC-234 match the hand-written versions on amends, timeline and who must act.
- A new circular published by RBI, NPCI, SEBI or FIU-IND appears as an entry the next morning.
- The CASA product page answers "what are the interest rules for savings accounts" from its rule summary, without search, each rule linked to its paragraph.
- Every statement on screen links to its source paragraph.

## Build order

0. Done: four spikes on fetching, parsing and extraction (`spike-findings.md`).
1. Load the two baselines by paragraph and check the parse by eye. The RBI baseline is loaded from RBI's as-issued version.
2. Enter the amendments since each baseline as entries, to prove the data model. For RBI, the paragraph changes come from diffing RBI's published versions; the entry text is hand-written. For NPCI, hand-enter: no amendment to the Consolidated Circular exists yet, so these are standalone circulars. The engine side is built (`regex_job.amend`, `schema/0002_changes.sql`).
3. Build the three screens over that data. Built in `app/` (see the technical design, "Screens"), against the invented samples; the product page groups rules by a hand-written topic map per baseline.
4. Automate fetch, parse and link for new circulars. Built 20 Nov 2026: the nightly reader in `regex-data`, with the engine's `sources`, `reader` and `draft` modules (technical design, "The nightly reader"). An RBI amendment's paragraphs are applied when RBI publishes its updated version; since 28 Dec 2026 its old and new text is read from the circular at issue and shown as provisional until then (technical design, "Diff and drafting").
5. Add AI drafting of entries, with the AI-drafted label and correction link. Built with step 4; drafting needs the LLM token in `regex-data`.
6. Rework navigation and the taxonomy (decided 28 Nov 2026): sectors, suites and products; Circulars and Products as the only two sections; product pages that open with a rule summary, with the regulator's text on topic pages. See "Sectors, suites and products" and "Screens"; the technical design has the data and routes. Built 29 Nov 2026; the rule summary followed the same day.
7. After the MVP: ask bar, then the digest. SEBI was brought forward on 20 Nov 2026 (scope above) and the MCP server on 27 Nov 2026 (technical design, "MCP server").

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
| FIU-IND | The [website policy](https://fiuindia.gov.in/files/Footer_Links/websitepolicy.html) lets its content be reproduced without formal permission for research or private study that is not commercial, with the source named, unaltered in meaning. Commercial use needs written permission. Links to its pages are allowed, framing is not. Nothing on automated reading; `robots.txt` answers with a block page (read 22 Dec 2026). | Same approach: summaries and links, the source named, originals kept private, once a night at low volume. |

Asking RBI and NPCI for permission is not an option, so the design stays conservative instead: the open-source release is the engine only. Anyone who runs it fetches the circulars themselves; the project ships no regulator content. The hosted site at regex.khubli.in stays private until the terms question is settled.
