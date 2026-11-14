# Regex - Technical design

Last updated 14 Nov 2026. Living version: https://claude.ai/artifact/Nfehb9sxfmXfE3rYnZmVe5

Regex serves from Cloudflare like the rest of the khub suite: a nightly job on a runner stores each circular by paragraph, applies amendments as versioned edits, and serves change entries from one database. It implements the MVP PRD (`prd.md`).

## At a glance

```mermaid
flowchart TD
    RBI[RBI notifications] -->|once a night| JOB
    NPCI[NPCI UPI circulars] --> JOB
    LLM[LLM provider] <-->|extract, draft| JOB
    subgraph JOB[Nightly job: GitHub Actions, scheduled]
        F[1 Fetch] --> P[2 Parse] --> A[3 Apply, verify] --> D[4 Draft entry]
    end
    JOB --> R2[(R2 bucket, private: original files)]
    JOB --> D1[(D1: paragraphs, versions, change entries)]
    D1 --> APP[Worker app: regex.khubli.in]
    APP --> UI[Screens: PWA]
    APP -.-> MCP[MCP server: later]
```

The job writes originals to R2 and structured data to D1; the app only ever reads D1. The MCP server comes after the MVP.

## Stack

Serving sits on Cloudflare, matching the other khub apps. The nightly job runs on a GitHub Actions runner so it can use any LLM provider, including the `claude -p` command line.

| Part | Choice | Why |
| --- | --- | --- |
| Nightly job | GitHub Actions scheduled workflow, in the private repo | `claude -p` is a command-line tool and cannot run inside a Worker; a runner also has Python for PDFs |
| Raw documents | R2 bucket, private | Originals kept unchanged for re-parsing and diffing; never served publicly |
| Structured data | D1 | Paragraphs, versions and entries are relational and small |
| Web app | Worker serving a PWA at regex.khubli.in | One deploy for API and screens |
| AI | Pluggable provider: Claude API, `claude -p` on the Pro subscription, or OpenRouter | Used for two steps only: reading amendment instructions and drafting the entry |
| MCP server (later) | A second route on the same Worker | Reuses the same queries as the ask bar |
| PDF text | Python in the nightly job | NPCI publishes PDFs only; the runner has mature PDF libraries |

RBI publishes each notification as an HTML page as well as a PDF, so RBI ingestion reads HTML and avoids PDF parsing.

## Data model

The core idea is that a paragraph has versions with validity dates, and a change entry links the version before to the version after.

| Table | Holds | Key fields |
| --- | --- | --- |
| `source` | One regulator feed | name, list URL, fetch rules |
| `document` | One circular or Master Direction as published | circular number, title, issued date, type (baseline, amendment, standalone, draft), source URL, R2 key, content hash (of the extracted paragraphs, not the raw file), access (public, restricted) |
| `paragraph` | One numbered paragraph of a baseline | document, paragraph number, chapter |
| `paragraph_version` | The text of a paragraph over a period | paragraph, text, valid from, valid to, introduced by (document) |
| `change` | One change entry | title, what changed, system impact, status, review state, provider, model and prompt version |
| `change_paragraph` | Which paragraph versions a change touched | change, version before, version after, operation (substitute, insert, delete) |
| `timeline` | Dates per change | draft, issued, comply by, expires, depends on (document) |
| `applicability` | Who must act | change, role |
| `product`, `topic` | The product taxonomy | name, parent |
| `change_product` | Product mapping | change, product, topic |
| `document_link` | Cross-references | from, to, kind (amends, addendum to, refers to, parallel of) |

What this buys:

- "Rules in force today for deposits" is a query on `paragraph_version` where valid to is empty.
- "What did this say on 1 Sep 2026" is the same query with a date.
- Parallel amendments for other bank types attach to one `change` through `document_link`.
- A restricted circular is a `document` row with no paragraphs.

## Ingestion

Each source gets a small adapter with the same three jobs: list new items, fetch one item, split it into paragraphs.

| | RBI | NPCI |
| --- | --- | --- |
| List source | Notifications and Master Directions indexes (HTML) | The JSON endpoint behind the UPI circulars page, queried by year, newest first. The page itself is a script-rendered shell with no circulars in its HTML |
| Timeout and retry | Default timeout, no retry | 60-second timeout; one retry after a fixed delay of a minute or more on a 5xx or timeout |
| Format | HTML page per notification, PDF as backup | PDF only |
| Identifier | RBI/2026-27/214 style number | OC number with letter suffix (227A) |
| Baseline | Commercial Banks - Interest Rate on Deposits Directions, 2025 | UPI Consolidated Circular v1.0 |
| Paragraph numbering | Chapter, paragraph, sub-paragraph: 7(3), 27(3)(iv) | To confirm from the PDF in a spike |
| Restricted items | None seen | Listed without a document; stored as restricted |

Rules for the job:

- **Idempotent.** A document is identified by circular number and content hash, so a re-run changes nothing. The hash is taken over the extracted paragraphs (number and normalised text), not the raw page: RBI serves the same notification with small byte differences from one fetch to the next, so a raw-file hash would report a change every night.
- **Polite.** One run a night, a few requests, a fixed delay between them, an honest user agent. No retries, with one exception: an NPCI request that times out or returns a 5xx is tried once more after a fixed delay of at least a minute, because its list endpoint fails intermittently from hosted runners (spike 1). A second failure, or any 4xx or block page, fails the run.
- **Fail loudly.** If a list page or the NPCI JSON response changes shape, or a fetch is blocked, the job records the failure and alerts; it never writes partial data. The NPCI endpoint is undocumented, so its response is checked against the expected shape on every run. The job logs status and timing for every request.
- **Originals first.** The raw file goes to R2 before any parsing, so parsing can be redone.

## Diff and drafting

An amendment becomes an entry in four steps. AI reads and writes; code applies and checks.

1. **Extract operations (AI).** The model reads the amendment and returns structured operations: "substitute paragraph 7(3) with this text", "insert 10(4) after 10(3)". Output is JSON against a fixed schema.
2. **Apply (code).** Each operation closes the current `paragraph_version` and opens a new one, dated from the amendment's effective date. An operation that names a paragraph that does not exist fails the run.
3. **Verify (code).** RBI republishes the Master Direction "updated as on" a date after amending it. The job compares its own rebuilt text to RBI's updated version; a mismatch flags the entry.
4. **Draft the entry (AI).** With the before and after text in hand, the model writes what changed, who must act, the timeline and the system impact.

Guardrails on the AI steps:

- The model only sees the regulator's text, and every statement in "what changed" must cite a paragraph.
- System impact is stored and shown separately, labelled as interpretation.
- Each entry records the provider, model and prompt version, so entries can be regenerated when prompts improve.
- Standalone circulars with no paragraph to amend (NPCI OC-234 style) skip steps 1 to 3 and go straight to drafting.

## LLM provider

The provider is a setting, not a code change. The job makes two kinds of call (extract operations, draft entry), and both go through one interface: prompt and JSON schema in, validated JSON out.

| Provider | How it is called | Credential | Note |
| --- | --- | --- | --- |
| Claude API | HTTPS request | API key | Pay per use |
| `claude -p` on the Pro subscription | Command line on the runner, JSON output | Long-lived token from `claude setup-token`, set as `CLAUDE_CODE_OAUTH_TOKEN` | Draws from the subscription's usage limits; the token lasts one year |
| OpenRouter | HTTPS request | API key | Any model; quality varies, so the verify step matters more |

Rules that keep the three interchangeable:

- Two settings pick the provider and model: `REGEX_LLM_PROVIDER` and `REGEX_LLM_MODEL`.
- Every response is validated against the schema in Regex's own code, whichever provider produced it. A failed validation retries, then fails the run.
- Each entry records provider, model and prompt version.
- With `claude -p`, the runner must not have `ANTHROPIC_API_KEY` set, because the command line uses that key in preference to the subscription.
- A parity check runs the worked examples through each configured provider before it is trusted for nightly use.

Sources: [Claude Code authentication](https://code.claude.com/docs/en/team), [Use the Claude Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan).

## Repo split

The engine repo (`khubli/regex`, public later) holds no regulator content. The private repo (`krishnatejh/regex-data`) holds the deployment.

| | Engine repo | Private repo |
| --- | --- | --- |
| Code | Source adapters, parser, apply and verify logic, prompts, screens, MCP server | The nightly workflow that checks out and runs the engine |
| Schema | D1 migrations, product taxonomy | Nothing |
| Data | Invented sample circulars for tests and the demo | Hand-written entries, spike outputs; the D1 database and R2 bucket hold the real documents |
| Config | Example config | API keys, tokens, the deployed Worker's secrets |

Anyone who deploys the engine runs their own nightly fetch into their own database.

## Spikes and risks

Four short spikes come before the build, because each can change the design. They run in the private repo; findings go to `spike-findings.md`.

1. **Fetch from the runner.** Can a GitHub Actions runner fetch the RBI and NPCI list pages and documents reliably, or are its addresses blocked? If blocked, the job moves to a self-hosted runner.
2. **NPCI PDF to paragraphs.** Can the Consolidated Circular PDF be split into numbered paragraphs with a Python PDF library?
3. **RBI paragraph parse.** Does the HTML of the Master Direction split cleanly into paragraphs, including nested ones like 27(3)(iv) and footnotes?
4. **Operation extraction.** Run the three 2026 deposit amendments through step 1 and check the operations by hand against the worked example.

| Risk | Effect | Response |
| --- | --- | --- |
| A site changes its page layout | Nightly job breaks | Adapter per source, fail loudly, alert |
| The model misreads an amendment | Wrong rule shown as in force | Apply step rejects unknown paragraphs; verify step compares with RBI's updated text; correction link on every entry |
| An amendment is worded loosely, with no paragraph numbers | Cannot apply mechanically | Entry is drafted as standalone and flagged for a manual link |
| Site terms | Limits on public hosting | Engine public, data private, summaries and links only |
