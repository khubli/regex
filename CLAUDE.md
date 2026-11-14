# Regex

Regex ("regulator explorer") turns Indian financial-regulator circulars into change entries a developer or architect can act on: what a circular amends, what changed, who must act, by when, and what it means for a system. It will live at regex.khubli.in as part of the khub suite.

This repo is the **engine**. It is private now and will be made public later. The owner's deployment, secrets and all real regulator content live in a separate private repo, `krishnatejh/regex-data`.

## Status

Planning is done; no code exists yet. Next step is four spikes (see `docs/technical-design.md`, "Spikes and risks"). Spikes run in `regex-data`, and their findings are written to `docs/spike-findings.md` here.

## Hard rules

1. **No regulator content in this repo, ever.** Nothing fetched from RBI, NPCI, SEBI or any regulator is committed here: no PDFs, no HTML, no paragraph text, no extracts in tests or fixtures. Tests use invented sample circulars under `samples/`. This repo's history must be safe to publish as it stands.
2. **No secrets.** Keys and tokens live in `regex-data` or in the deployment's secret store. Commit only `*.example` config.
3. **Regulator text and Regex interpretation stay separate.** "System impact" is Regex's reading and is always stored and shown apart from what the regulator said, labelled as interpretation.
4. **Every statement links to its source paragraph.** If an entry cannot cite a paragraph, it is flagged, not published as fact.
5. **AI reads and writes; code applies and checks.** Models extract amendment operations and draft entries. Applying operations to paragraph versions and verifying the result is plain code.
6. **The LLM provider is a setting.** Never call a provider SDK directly from job logic; go through the provider interface.
7. **Fetch politely.** One run a night, few requests, fixed delay, honest user agent. No retries, except one: an NPCI request that times out or returns a 5xx may be tried once more after a fixed delay of at least a minute. Fail loudly; never write partial data.

## MVP scope

- Regulators: RBI and NPCI only.
- Products: deposits (CASA, term deposits) and UPI.
- Baselines: RBI Commercial Banks - Interest Rate on Deposits Directions, 2025; NPCI UPI Consolidated Circular v1.0.
- Screens: landing, product page, change detail.
- Later, not now: ask bar, MCP server, weekly digest, SEBI and the exchanges, insurance.

Do not build "later" items unless asked, even if they look easy.

## Stack

| Part | Choice |
| --- | --- |
| Nightly job | Python, run by a GitHub Actions scheduled workflow that lives in `regex-data` |
| Raw documents | Cloudflare R2, private |
| Structured data | Cloudflare D1 |
| Web app | Cloudflare Worker serving a PWA (TypeScript) |
| LLM | Pluggable: Claude API, `claude -p` on a subscription, or OpenRouter |

Settings: `REGEX_LLM_PROVIDER`, `REGEX_LLM_MODEL`. Every model response is validated against a JSON schema in our own code, whichever provider produced it. Each entry records provider, model and prompt version.

## Planned layout

Nothing below exists yet; create folders as they are needed.

```
job/        Python: source adapters, parser, apply, verify, LLM provider interface, prompts
app/        TypeScript Worker: API and PWA screens
schema/     D1 migrations and the product taxonomy
samples/    Invented circulars for tests and the demo
docs/       Concept note, PRD, technical design, spike findings
```

## Core model

A baseline document is split into numbered paragraphs. A paragraph has versions with validity dates. An amendment produces operations (substitute, insert, delete) that close one version and open the next. A change entry links the version before to the version after and carries: amends, what changed, who must act (by role), timeline (draft, issued, comply by, expires, depends on), system impact, products, source. Full table list is in `docs/technical-design.md`.

## Working conventions

- One feature per session. Plan first, get the plan approved, then build.
- Read `docs/prd.md` and `docs/technical-design.md` before proposing a design change; if a change contradicts them, update the doc in the same change.
- Keep dates in ISO format in data; comply-by dates are stored per change, not per circular.
- Prefer small, plain modules over frameworks. This is a one-person project.
- Write tests against `samples/` for parser, apply and verify logic.

## Docs

- `docs/concept.md` - the idea, the entry template, lessons from the three walkthroughs
- `docs/prd.md` - MVP scope, screens, pipeline, decisions, source terms
- `docs/technical-design.md` - stack, data model, ingestion, diff and drafting, LLM provider, repo split, spikes
- `docs/spike-findings.md` - results of the four spikes
