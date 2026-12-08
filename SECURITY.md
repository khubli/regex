# Security

## Reporting a problem

Please don't open a public issue for a security problem. Use GitHub's **Report a vulnerability** (Security tab → Advisories) on this repository, with steps to reproduce. You'll get a reply within a week.

## How Regex keeps your instance private

- **Regulator documents stay in your accounts.** Originals live in your private R2 bucket and in `raw/` during a run, which git ignores. The database is in your own D1. This repository holds only code and invented samples.
- **The site requires a sign-in.** It is deployed to your Cloudflare account on your own domain only, with the `workers.dev` address and preview URLs off, behind a Cloudflare Access application. The Worker checks the Access token on every request itself (signature against your team's keys, audience, issuer, expiry), so a misconfigured route still refuses. If only one of the two Access settings is present, it refuses everything.
- **Every deploy checks it.** After deploying, the action requests the site and `/mcp` without a sign-in and fails the run unless both are refused.
- **The MCP server is read-only.** It reads the same queries as the screens and changes nothing. Clients sign in through Access (Managed OAuth or a service token); the Worker holds no OAuth code or secret of its own.
- **Secrets are never printed.** Tokens reach the action as inputs from your repository's secrets; GitHub masks them in logs. An Anthropic API key is passed only to the `anthropic` provider, so the claude command line never bills it in place of your subscription.
- **Logs carry ids and counts**, never document text.
- **What leaves your accounts:** each new relevant circular's text or PDF, the baseline's paragraph ids and your example entries go to the model provider you chose. Requests to the regulators' sites carry only the user agent in `regex.toml`.
- **Page views, only if you switch them on.** With `[site] visits_kv` set, the Worker counts page views in your KV namespace: the kind of page, the referring site's host name, the country, the day and the network's name. No cookie, IP address, email or other identifier is stored, and an admin's email is only compared, never written.
- **On your devices:** the installed site keeps pages you have read for offline use. Remove the app or clear site data to delete them.

## Supported versions

Fixes go into the latest `v1` release.
