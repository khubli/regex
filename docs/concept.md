# Regex - Concept note

Working name Regex ("regulator explorer"), to live at regex.khubli.in as part of the khub suite.

Where this note and the PRD or technical design differ, the later documents win.

## Problem

Developers and architects in banking, wealth management and securities struggle to answer two questions:

1. **What regulation applies to the thing I'm building or changing?** Rules are scattered across regulators and written for compliance officers, not engineers.
2. **When a new circular lands, what actually changed?** There is no context linking it to the earlier circular or master direction it amends or supersedes, so it's unclear what is new versus already in force.

No product today offers a developer-oriented, product-centric, diff-aware view of regulation.

## Vision

A system that continuously ingests circulars from Indian financial regulators, understands how each one relates to what came before, organises them around banking and securities **products**, and exposes that knowledge through digests and an MCP server that any chat assistant in the bank can query.

## Primary user

- Developers and application architects (the author's own pain point).
- Secondary: anyone across the bank who wants to ask a regulatory question through a chat assistant via the MCP server.
- Not aimed at compliance teams in phase one; no claim to be an authoritative compliance tool.

## Differentiators

1. **Diff-aware history** - each new circular is linked to what it amends, supersedes or clarifies, with a plain-language summary of what changed.
2. **Product-level view** - regulation organised around products such as CASA, term deposits, payments, equity trade flow and order booking, rather than by regulator. Example query: *"What are the interest-credit rules for CASA?"*
3. **Developer framing** - summaries that call out system impact: data fields, calculations, cut-offs, reporting, timelines.
4. **MCP server** - plug-and-play integration into Claude, Copilot and internal assistants.

## Scope

### Phase one - sources

- RBI (circulars, Master Directions, Master Circulars)
- SEBI
- Exchanges: NSE, BSE
- Depositories: NSDL, CDSL
- NPCI (UPI, IMPS, NACH, etc.)
- IFTAS and similar quasi-regulators
- CERT-In (security advisories relevant to BFSI)

The MVP narrows this to RBI and NPCI; see `prd.md`.

### Phase two

- IRDAI / insurance
- Other regulators as needed

### Product taxonomy (initial)

Superseded on 28 Nov 2026 by sectors, suites and products (PRD, "Sectors, suites and products"): Banking, Broking, Wealth and asset management, and Across all sectors.

- Banking: CASA, term deposits, loans (later), payments (UPI, RTGS, NEFT, NACH, IMPS)
- Wealth / securities: equity trade flow, order booking, settlement, demat, mutual funds (later)
- Cross-cutting: KYC/AML, data protection, IT and cyber security outsourcing

## Historical context

- Context is essential.
- Approach: use the regulator's consolidated document as the baseline (RBI Master Directions, NPCI's UPI Consolidated Circular, SEBI Master Circulars) and diff every new circular against it, rather than ingesting years of raw circulars.

## Core capabilities

1. **Scheduled ingestion** - nightly job fetches new circulars from each source, normalises them (PDF/HTML to text), and stores raw plus structured metadata.
2. **Linking and diffing** - detect references to earlier circulars, build a supersession graph, generate a "what changed" summary.
3. **Product tagging** - classify each circular against the product taxonomy.
4. **Digest** - periodic digest per product or per regulator, with change highlights.
5. **Query / MCP server** - tools such as `search_circulars`, `get_product_regulations`, `what_changed_since`, `explain_circular`.

## Entry template

Every change Regex reports has five parts: what it amends, what changed, who must act, the timeline, and the system impact.

| Part | Content |
| --- | --- |
| Amends | The baseline document and the paragraphs replaced, added or removed |
| What changed | Plain-language summary, old rule against new rule |
| Who must act | By role, not just entity type |
| Timeline | Draft, final issued, comply by, expires, status, depends on |
| System impact | Regex's own reading of what a system must do, labelled as interpretation |

Three hand-written worked examples (an RBI deposit-rate amendment, a SEBI circular on unpaid securities, NPCI OC-234) were produced during planning. They summarise real circulars, so they are kept in the private `regex-data` repo under `entries/`, not here.

### Timeline fields

- **Draft published** and comment deadline, when a draft exists
- **Final issued**
- **Comply by**, stored per change, because one circular can phase in clause by clause
- **Expires**, for temporary rules
- **Status today**: draft, upcoming, in force or expired
- **Depends on**: a deadline can be relative to another body's document, so the date resolves only once that document is linked

These fields enable a deadline view: what must be live in the next 90 days, per product.

## Design lessons from the walkthroughs

1. **Amendments work at paragraph level.** Store each baseline by paragraph so the diff is mechanical. AI is needed only for the "what it means" layer.
2. **Rules have time windows.** Issue date, effective date and expiry differ, and one amendment can change another's dates. Every clause needs validity dates.
3. **The same change is issued once per bank type.** One RBI change can arrive as several parallel amendments (commercial, small finance, regional rural, payments, local area and urban co-operative banks). Regex shows one change with an applicability list.
4. **Drafts come first.** RBI publishes drafts for comment before the final, which gives an "upcoming changes" feed.
5. **Documents reference each other.** A change can depend on definitions in another direction, so cross-references are stored as links.
6. **Rules cascade.** A SEBI circular leads to exchange guidelines and then depository instructions. The build detail often sits in the lower layers, so Regex chains them as one change.
7. **The paragraph model holds across regulators.** SEBI amends its Master Circulars by paragraph, as RBI does.
8. **Numbering carries links.** An NPCI circular numbered 227A is an addendum to 227, so the suffix shows what a circular modifies.
9. **Some circulars are not public.** They are listed by the regulator without a document. Regex shows these as "exists, restricted".
10. **Who must act goes by role.** SEBI splits duties across exchanges, depositories and brokers; NPCI splits them across PSP banks, remitter banks, acquirers and apps.
11. **NPCI is the most developer-facing source.** Its rules read like requirements, so the system impact part is strongest there.
