# Changelog

## Unreleased

- **Several baselines per regulator.** An instance can load RBI's deposits and KYC Directions side by side, or several SEBI master circulars, each with its own topic map and products. Each `[[baseline]]` can carry its own `page` (RBI's updated versions), `reissue_title` and `listed` (a SEBI reissue) and a `scope` line for the drafting prompt. The prompt (`draft-entry-v4`) lists every baseline and asks which one a circular amends; the products it may name are the ones the topic maps cover. With two baselines from one regulator, entries and rule summaries name a baseline by its number, not its source. `[reader.rbi] baseline_page` and `[reader.sebi] baseline_title` still work while a regulator has one baseline.
- **Adding a baseline later.** A baseline or RBI version named in `regex.toml` or `versions.toml` but not yet in `originals.sha256` is fetched once (`fetch-originals`): a pull request's check and a deploy fetch it for their build, and the nightly run records it, keeps it in R2 and commits.
- **Two payments products.** Money transfer and E-mandates join the Payments suite (`schema/0010_payments_products.sql`), for RBI's Domestic Money Transfer Directions and E-mandate Framework.
- **RBI Directions numbered in heading lines.** Some RBI Directions (the payments ones) number their sections in heading lines, with lettered, roman and upper roman items below them and annexures at the end; the RBI parser now reads that layout (section 4, item 4(a), 7(i), 5(I), annexure A1). A page that opens with a covering letter keeps only the Directions after it, and an "I." repeal paragraph under a chapter heading is a paragraph of its own. Pages in the usual layout parse as before.
- **RBI amendments printed in place.** An updated RBI Direction that brackets its amendments in the text, after a numbered marker, now parses: inserted paragraphs and items keep their printed ids (5A, 219ZA, 4(1)(iva)), the bracket stays in the marker, and numbered amendment endnotes are tied to their paragraphs like roman ones. The checks let inserted items follow the item they were inserted after. Also read: a paragraph number on a line of its own, numbered and "(1)" heading lines, explanation lines that restart their numbering, bare romans under lettered lines, and a heading run into the paragraph below it.
- **RBI KYC Directions.** The parser reads a title printed in a heading span, takes "(i)" after "(h)" as a letter, and no longer mistakes a marker straight after a paragraph's number ("68. <sup>6</sup>") for a footnote.
- **Fix: a deploy that renumbers paragraphs.** The deploy's export deletes the paragraphs of a self-referencing table deepest first and inserts them shallowest first, so a chunk of deletes never takes a parent paragraph while a child in a later chunk still points at it. Loading a second baseline before an old one renumbered every paragraph and stopped the deploy on a foreign key.

## 1.0.0

First public release.

- **Baselines by paragraph.** RBI's Interest Rate on Deposits Directions (HTML), NPCI's UPI Consolidated Circular and SEBI's Master Circular for Stock Brokers (PDF) are split into their own numbered paragraphs, with tables and footnotes, and checked before anything is written.
- **Change entries.** Each circular becomes an entry: the paragraphs it amends, what changed, who must act, its timeline, its system impact (labelled as interpretation) and the products it touches. Entries are TOML files in your private repository.
- **The regulator's own version is the authority.** RBI's updated Direction is applied by paragraph diff, and must change exactly the paragraphs the entries name.
- **The nightly reader.** Lists new RBI, NPCI and SEBI circulars, fetches the relevant ones politely, keeps the originals in your R2 bucket, has your model draft entries (labelled AI-drafted, checked in code), and applies RBI's updated version when it is published.
- **Your choice of model.** A Claude subscription (`claude -p`), the Claude API or OpenRouter; every answer is checked against a schema.
- **The site.** Overview, product pages and change detail, rendered from Cloudflare D1 by a Worker, installable on a phone, light and dark, behind Cloudflare Access only.
- **The MCP server.** Read-only tools at `/mcp` for Claude, ChatGPT, Cursor, VS Code or a script, behind the same sign-in.
- **The GitHub Action and a starter repository.** `khubli/regex@v1` runs setup, the nightly read, the deploy and pull-request checks from a few lines of workflow; `examples/instance/` is the private repository to copy.
- **A demo** of every screen with invented regulators, circulars and banks, on GitHub Pages.
