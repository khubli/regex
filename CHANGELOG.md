# Changelog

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
