<img src="app/public/icon.svg" width="56" alt="">

# Regex

[![Tests](https://github.com/khubli/regex/actions/workflows/ci.yml/badge.svg)](https://github.com/khubli/regex/actions/workflows/ci.yml) [![MIT](https://img.shields.io/badge/license-MIT-1F2DE6)](LICENSE)

**What RBI, NPCI, SEBI and FIU-IND changed, paragraph by paragraph, for the people who build bank and broker systems.**

Regex reads each regulator's consolidated rulebook as numbered paragraphs, then turns every new circular into a change entry: the paragraphs it amends, the old and new text side by side, who must act, the date to comply by, and what it means for a system. It reads the regulators' sites every night, has an AI model draft entries for the new circulars, and checks every draft in code against the rulebook before it shows. It runs in your own GitHub and Cloudflare accounts, on a private site only you can open, and you can query it from Claude, ChatGPT or any MCP client.

**[Live demo](https://khubli.github.io/regex/)** (invented regulators, circulars and banks, dated 2031) · **[Set it up](docs/setup.md)** in about 45 minutes

<img src="docs/screenshots/change.png" alt="A change entry in Regex: an RBI amendment, upcoming, its timeline from draft to comply by 1 September 2031 with today marked, what changed citing paragraphs 4(2) and 5(2)(iii), the system impact labelled as interpretation, and who must act" width="100%">

## Why Regex

Most regulatory trackers are a list of circulars with a summary and a PDF link. That tells you a circular exists. It doesn't tell a developer which rule changed, what it said before, what it says now, or when the system has to behave differently. Regex starts from the rulebook instead.

- **Rules by paragraph, with history.** Each baseline (RBI's Interest Rate on Deposits Directions, NPCI's UPI Consolidated Circular, SEBI's Master Circular for Stock Brokers) is split into its own numbered paragraphs: 7(3), 27(3)(iv), 12.9.1. Each paragraph keeps every version with the dates it was in force, so "what did 5(4) say in June?" has an answer.
- **A change is a diff, not a summary.** Every entry names the paragraphs it substitutes, inserts or deletes, shows the words that changed, and carries who must act (by role: bank type, PSP bank, stock broker…), the timeline (draft, issued, comply by, expires, depends on) and the products it touches.
- **The regulator's own text is the authority.** When RBI publishes its updated Direction, Regex diffs it against the version before. The paragraphs that changed must be exactly the ones the entries named, or nothing is written and you get an alert. Text extracted from an amendment is never shown as the rule.
- **AI reads and writes; code applies and checks.** A model drafts each new entry. Code then checks it: every paragraph it names must exist, dates must be real, products must be known, and the answer must match a schema. Drafts are labelled AI-drafted, with the model and prompt version, until you edit or confirm them.
- **What the regulator said, kept apart from what Regex thinks.** Regulator text, Regex's summary and its "system impact" reading are stored and shown separately, and the reading is always labelled as interpretation. Every statement links to its source paragraph.
- **Organised by product, not by regulator.** Products sit in sectors and suites (Banking: CASA, deposits, payments…; Broking; Wealth; rules across all sectors). CASA, term deposits, UPI and stock broking each get a page that opens with Regex's short summary of the rules in force, topic by topic, each line citing its paragraphs and marked when one has changed since; the regulator's text is a topic per page; the rest of the map shows greyed out until it is covered.
- **Ask it from your assistant.** A read-only MCP server at `/mcp` on your site answers Claude, ChatGPT, Cursor, VS Code or a script, with the same separation and a citation for every rule.
- **Private by construction, and polite.** The regulators' documents stay in your own private R2 bucket; this repository ships none. Your site runs only behind Cloudflare Access, and every deploy checks that a stranger is refused. The nightly read is a handful of requests, a fixed delay apart, with an honest user agent.
- **No servers, little or no bill.** It runs on GitHub Actions and Cloudflare's free plan (Workers, D1, R2). Your choice of model: a Claude subscription, the Claude API or any model on OpenRouter.

**What Regex is not:** not legal or compliance advice, not a public archive of circulars, and not a hosted service. It tells you what changed and where to read it; the regulator's text is the authority.

**Who it's for:** developers and architects at banks, payment companies and brokers whose systems RBI, NPCI, SEBI or FIU-IND rules touch, who want to know what changed in a rule before the comply-by date, not after.

<p align="center"><img src="docs/screenshots/phone-dark.png" alt="A change entry on a phone, in dark mode: an RBI amendment, upcoming, hand-written, its title and circular number, a link to the regulator's original, and the start of its timeline from draft to issue" width="300"></p>

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/how-it-works-dark.png">
  <img src="docs/images/how-it-works-light.png" alt="Your private repository (regex.toml, entries, topic maps, seen.json) feeds a nightly GitHub Actions run of Regex: list new circulars from RBI, NPCI and SEBI, fetch the relevant ones and keep the originals in your R2 bucket, draft an entry with your model and check it in code, then apply the regulator's own updated version when it is published. A deploy builds the database, loads Cloudflare D1 and serves the site and the MCP server behind Cloudflare Access." width="100%">
</picture>

Details, step by step: [docs/how-it-works.md](docs/how-it-works.md).

## How you use it

Regex's code (this repository) and your instance live apart:

| | Holds | Visibility |
|---|---|---|
| **khubli/regex** | the engine, the site and MCP server, the GitHub Action, these docs, invented samples | public |
| **your private repository** | `regex.toml`, change entries, topic maps, what the reader has seen, the workflows | private |
| **your Cloudflare account** | the regulators' originals (R2), the database (D1), the site (Worker) behind Access | private |

Your repository's nightly workflow is a few lines:

```yaml
- uses: actions/checkout@v5
- uses: khubli/regex@v1
  with:
    command: nightly
    cloudflare-api-token: ${{ secrets.CLOUDFLARE_API_TOKEN }}
    cloudflare-account-id: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
    claude-code-oauth-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

**Start here: [docs/setup.md](docs/setup.md)** (about 45 minutes). A ready-to-copy private repository is in [`examples/instance/`](examples/instance/).

## Documentation

- [Set up Regex](docs/setup.md): your private repository, Cloudflare (D1, R2, Access), the AI model, the first run, the MCP server
- [Configuration](docs/configuration.md): every setting, the action's inputs, secrets, the files Regex writes
- [How it works](docs/how-it-works.md): baselines, the nightly reader, drafting and checking, applying published versions, the site, privacy
- Design: [concept](docs/concept.md), [product requirements](docs/prd.md), [technical design](docs/technical-design.md), [spike findings](docs/spike-findings.md), [roadmap](docs/roadmap.md)

## Commands

The GitHub Action runs these for you. On your own computer, with Python 3.12 and `pip install -r job/requirements.txt`:

```sh
cd job
python -m unittest                                         # tests, offline, against the invented samples
python -m regex_job.instance --dir ../../my-regex build    # rebuild raw/regex.sqlite and raw/d1.sql from raw/
python -m regex_job.instance --dir ../../my-regex nightly --no-draft   # read the regulators' lists, draft nothing
python -m regex_job.instance --dir ../../my-regex nightly --try rbi <notification URL>   # draft one circular into raw/tries/
python -m regex_job.load --source rbi --file ../samples/meridia-lantern-directions.html --dry-run   # parse one document

cd ../app && npm ci
npm test                                     # the screens and MCP server over the demo database
npm run demo -- _site /                      # the demo as static pages
npm run db:local && npm run dev -- --var DEMO_TODAY:2031-08-01   # the site locally, at http://localhost:8787
```

## Responsible use

Regex reads public pages: RBI's notifications index and the baseline's page, NPCI's UPI circulars list, SEBI's circulars listings, FIU-IND's What's New and Downloads pages, and the circulars they link to. It reads once a night, a few requests a fixed delay apart, with a user agent that says what it is, and it stops and alerts rather than retrying a site that fails. The regulators' terms limit caching and re-publishing their documents, so Regex keeps originals in your private storage, shows your own summaries with a link to the original, and is meant to run behind a login. Read the terms of each site yourself before you publish anything Regex holds.

## Contributing

Bug reports, parser fixes for documents laid out differently, and new sources are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md). Changes: [CHANGELOG.md](CHANGELOG.md).

## Brand

Icon, colours, type and the share image: [docs/brand](docs/brand/).

## How Regex was built

Krishna Tej Hubli designed and directed Regex: the problem, the requirements and constraints (paragraph-level history, the regulator's own text as the authority, no regulator content in the public code, a private site), the product and architecture decisions, and the hand-written entries the AI drafts are checked against. The code, tests and docs were written by [Claude Code](https://claude.com/claude-code), Anthropic's coding agent, working from that direction. Every change was reviewed before it was merged, and Claude is credited on every commit.

## Disclaimer

This is a personal project by Krishna Tej Hubli, built in his own time on his own infrastructure. The views in it are his own, expressed in a personal capacity, and do not represent the views of any employer of his, past or present, or of any organisation he is associated with. It contains no code, data or confidential information from any employer or client, and it is not professional, legal or financial advice.

## License

[MIT](LICENSE). The site's fonts (Funnel Display, Funnel Sans, DM Mono) are under the SIL Open Font License; see [app/public/fonts](app/public/fonts/).
