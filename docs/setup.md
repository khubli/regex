# Set up Regex

About 45 minutes, once. You end up with:

- **this repository** (Regex's code), which you use but never change;
- **your own private repository** holding your settings, change entries and topic maps, with workflows that run Regex every night;
- a private site on your own domain, behind a Cloudflare Access sign-in only you can pass, with an MCP server at `/mcp` for your assistant;
- the regulators' documents kept in a private R2 bucket in your Cloudflare account, never in a repository.

Why two repositories: the regulators' terms limit re-publishing their documents, and the entries you keep are your own work. So Regex's code ships no regulator content and can be public, and everything that holds or is drawn from the regulators' text stays in accounts only you can open.

## What you need

| | Needed for | Cost |
|---|---|---|
| GitHub account | running everything (GitHub Actions) | free for a private repository at this volume |
| Cloudflare account, with a domain on it | the site (Workers), the database (D1), the originals (R2), the sign-in (Zero Trust Access) | free plan; R2 asks for a payment method on file, and Regex stays well inside its free tier |
| An AI model: a Claude Pro or Max subscription, an Anthropic API key, or an OpenRouter key | drafting entries for new circulars | your existing plan, or pay per use: a few drafts a night |

Without an AI model Regex still lists, fetches and keeps new circulars every night; they wait to be drafted until a model is set, and you can write entries by hand.

## 1. Create your private repository

1. On GitHub, create a new repository, for example `my-regex`, and set it to **Private**.
2. Copy everything in [`examples/instance/`](../examples/instance/) into it, including the hidden `.github/` and `.gitignore`. From a terminal:
   ```sh
   npx degit khubli/regex/examples/instance my-regex
   cd my-regex && git init -b main && git add -A && git commit -m "Regex settings"
   git remote add origin https://github.com/<you>/my-regex.git && git push -u origin main
   ```
   Or download this repository as a ZIP and upload the files through GitHub's web page.

The starter `regex.toml` already names the three baselines (RBI deposits, NPCI UPI, SEBI stock brokers) and the nightly reader's settings. [configuration.md](configuration.md) explains every key.

## 2. Create the database and the storage

In the [Cloudflare dashboard](https://dash.cloudflare.com):

1. **D1:** Storage & databases → D1 SQL database → **Create database**, name `regex`. Copy its **Database ID**.
2. **R2:** R2 object storage → **Create bucket**, name `regex-raw`, location automatic. (R2 asks you to add a payment method the first time.)
3. **API token:** your profile (top right) → API Tokens → **Create token** → template **Edit Cloudflare Workers** → Use template. Under Permissions, **Add more**: Account · D1 · Edit. Account resources: your account. Zone resources: the zone of your domain. Continue → Create token, and copy it: it is shown once.
4. **Account ID:** on the Workers & Pages overview, in the right-hand column.

Or from a terminal: `npx wrangler d1 create regex` and `npx wrangler r2 bucket create regex-raw`.

## 3. Put the site behind a sign-in

The site runs only behind Cloudflare Access: nobody reaches a page, or the MCP server, without signing in as you.

1. Pick the address, for example `regex.example.com`, on a domain in your Cloudflare account.
2. [Zero Trust](https://one.dash.cloudflare.com) → (first time: choose a team name and the Free plan) → Access → Applications → **Add an application** → **Self-hosted**.
   - Application name `Regex`; session duration 24 hours or longer.
   - Public hostname: your subdomain and domain (`regex` · `example.com`), no path.
   - Add a policy: name `Me`, action **Allow**, include **Emails** → your email address.
   - Save.
3. Open the application again → Overview (or Basic information) and copy the **Application Audience (AUD) Tag**.
4. Your **team domain** is in Zero Trust → Settings → Team name and domain: `yourteam.cloudflareaccess.com`.

Now fill in `[site]` in your repository's `regex.toml`:

```toml
[site]
domain = "regex.example.com"
access_team_domain = "yourteam.cloudflareaccess.com"
access_aud = "the AUD tag"
d1_database_id = "the D1 database id"
r2_bucket = "regex-raw"
```

None of these is secret, but they are yours, which is one reason the repository is private. The deploy refuses to run while any `REPLACE` is left, and it never turns on a `workers.dev` address or preview URLs, which would sit outside Access.

## 4. Choose the AI that drafts entries

Secrets go in your private repository: **Settings → Secrets and variables → Actions → New repository secret**.

**A. Your Claude Pro or Max subscription** (no API billing; what Regex was built and tested with)

1. Install [Claude Code](https://claude.com/claude-code) on your computer and run `claude setup-token`. Sign in when asked. It prints a token valid for about a year.
2. Add it as the secret `CLAUDE_CODE_OAUTH_TOKEN`.

Put a reminder in your calendar for when the token expires. Until you replace it, new circulars wait to be drafted.

**B. An Anthropic API key** (billed per use): add it as the secret `ANTHROPIC_API_KEY`, and on the **Variables** tab add `REGEX_LLM_PROVIDER` = `anthropic`.

**C. Any model on OpenRouter** (billed per use by OpenRouter): add the secret `OPENROUTER_API_KEY`, and the variables `REGEX_LLM_PROVIDER` = `openrouter` and `REGEX_LLM_MODEL` = a model id from [openrouter.ai/models](https://openrouter.ai/models).

Whichever you choose, every answer is checked against a schema and against the baseline in Regex's own code, and each entry records the provider, model and prompt version. Only Claude through a subscription has been compared against hand-written entries so far; check a few drafts from another model before you rely on it.

## 5. Add the Cloudflare secrets

In the same place, add two more secrets:

- `CLOUDFLARE_API_TOKEN`: the token from step 2.
- `CLOUDFLARE_ACCOUNT_ID`: the account ID from step 2.

## 6. Run it

1. In your repository: **Actions → setup → Run workflow**. It fetches the three baselines (three requests, a few seconds apart), keeps them in your R2 bucket, records every circular listed today as already seen, commits `originals.sha256` and `seen.json`, and deploys the site. It takes about five minutes.
2. Open your site's address. Cloudflare asks you to sign in with your email; then you see the overview.

From now on the **nightly** workflow runs at 02:00 India time. When it finds new circulars it drafts entries, commits them to your repository and deploys. GitHub starts scheduled runs late at busy times, sometimes by hours.

To start from an earlier date instead of today, edit `seen.json` before the first nightly run: remove the circulars you want drafted (ones still on the regulators' lists), and the reader treats them as new.

## 7. Read and correct entries

AI-drafted entries are TOML files in `entries/rbi/`, `entries/npci/`, `entries/sebi/` and `entries/fiu-ind/`, labelled `review_state = "ai_drafted"` and shown on the site as AI-drafted. To correct one, edit it on GitHub and set `review_state = "corrected"`; the push deploys. To take a circular out, delete its file: it stays in `seen.json`, so it is not drafted again. The format is in [`job/regex_job/entry.py`](../job/regex_job/entry.py), and [`samples/entries/`](../samples/entries/) has invented examples.

When an RBI amendment changes paragraphs of the Direction, the draft names them as **awaiting**: RBI publishes its updated Direction only when the change takes effect. Until then the reader copies the old and new text from the amendment into `provisional/rbi/`, and the site shows it marked provisional. To correct it, edit the file and set `review_state = "corrected"`; to have it read again, delete the file. The reader watches the Direction's page, and when RBI publishes the new version it checks the paragraphs that changed against the entries awaiting them. If they agree, it applies the version; if not, the run fails and tells you which paragraphs differ.

When a run needs you (a list in a shape the reader doesn't know, a site down since the day before, a draft that failed three times, an RBI version that disagrees), it still commits what worked and then fails, so GitHub emails you. The run's summary says what happened.

## 8. Group the rules by topic (optional)

The product pages group a baseline's paragraphs by topic using a topic map in `topics/`. The starter maps give each baseline its products (the RBI deposits directions feed both CASA and term deposits) and group paragraphs under their own headings. To group them your way (say, "interest rates", "disclosures", "who may open an account") and to give a paragraph to only one product, add rules:

```toml
[[rules]]
paragraphs = ["5", "6"]       # each paragraph and everything under it
product = "term deposits"
topic = "interest rates"
```

A rule can name several products (`products = ["casa", "term deposits"]`); products are the ones in the engine's taxonomy (`schema/0008_taxonomy.sql`). The deepest rule wins, and a paragraph an amendment inserts later is covered by the rule above it. A rule that names a paragraph the baseline doesn't have stops the build, so mistakes show at once. Pull requests run the **check** workflow, which builds the database with your branch.

## 9. Rule summaries

Each product page opens with Regex's own summary of the rules in force: per topic in your map, a few lines in plain words, each citing the paragraphs it rests on. The nightly reader drafts them with your model, a few topics a night, into `summaries/<product>.toml`; to draft them sooner, run the **nightly** workflow with mode `summaries` (30 topics a run; run it again for the rest). Code checks every line: a line that cites no paragraph, or one that is not in force or not mapped to that product, is not shown.

A summary is labelled AI-drafted until a person changes it. To correct a topic, edit its lines and set `review_state = "corrected"`; the push deploys. Each topic records the version of every paragraph it cites. When one of those paragraphs changes, the page marks the line out of date and the reader redrafts an AI-drafted topic; a corrected or hand-written one is never overwritten, and the run summary tells you to look at it. If you change a line's citations by hand, `python -m regex_job.summary --db raw/regex.sqlite --file summaries/<product>.toml --stamp` records the versions in force for them (it rewrites the file without its comments).

## 10. Ask from your assistant (optional)

Your site answers MCP at `https://<your domain>/mcp`: read-only tools to search the rules, read a paragraph with its history, list changes and deadlines. It sits behind the same Access application, so clients sign in as you.

1. Zero Trust → Access → Applications → your Regex application → Edit → **Advanced settings** → turn on **Managed OAuth**. Leave dynamic client registration on, and turn on **Allow localhost clients** and **Allow loopback clients** (Claude Code, Cursor, VS Code and other local clients sign in through a local callback).
2. Under **Allowed redirect URIs**, add the web clients you use:
   - Claude: `https://claude.ai/api/mcp/auth_callback`, `https://claude.com/api/mcp/auth_callback`
   - ChatGPT: `https://chatgpt.com/connector_platform_oauth_redirect`
   - VS Code: `https://vscode.dev/redirect`
   - Another client: the redirect URI its sign-in error names.
3. Add the server:
   - **Claude** (web, desktop, phone): Settings → Connectors → Add custom connector → `https://<your domain>/mcp`.
   - **Claude Code:** `claude mcp add --transport http regex https://<your domain>/mcp`, then `/mcp` to sign in.
   - **ChatGPT:** turn on developer mode in its settings, then create a connector with the URL and OAuth as the sign-in.
   - **Cursor, VS Code, others:** add a remote (HTTP) MCP server with the URL; they start the sign-in.

For a script, or a client without OAuth, create an Access **service token** (Zero Trust → Access → Service credentials → Service Tokens → Create), add a second policy to the application with action **Service Auth** that includes it, and send `CF-Access-Client-Id` and `CF-Access-Client-Secret` headers with each request. Keep the secret in the client's own secret store.

## 11. Let people ask for access (optional)

Visitors who aren't on your Access policy see Cloudflare's "access denied" page. To let them ask instead:

1. Zero Trust → Access → Applications → **Add an application** → Self-hosted, name `Regex request page`, public hostname your domain with path `request-access`. Policy: action **Bypass**, include **Everyone**. Save. This one path is then served without a sign-in; it shows a form and no Regex content.
2. In your main Regex application → Edit → Experience settings (or Block page), set the block page to redirect to `https://<your domain>/request-access`.
3. In `regex.toml` `[site]`, set `access_admins = ["you@example.com"]` to read requests at `/access-requests`.
4. To be emailed each request (optional): turn on Cloudflare Email Routing for your domain (Websites → your domain → Email → Email Routing) and add your own inbox under Destination addresses, then click the link Cloudflare sends there to verify it. In `[site]`, set `requests_email_from = "regex@<your domain>"` and `requests_email_to = "<your inbox>"`. The deploy binds the Worker to send to that one address. Replying to the email writes to the visitor. Alternatively, `requests_repo = "<you>/my-regex"` with a fine-grained token (Issues read and write on that repository only) as the secret `REQUESTS_GITHUB_TOKEN` opens an issue for each request; make the token on another GitHub account than yours, since GitHub emails nobody about issues they opened themselves.

Approving a request means adding the person's email to the Access policy. To have the Approve button do that for you: My Profile → API Tokens → **Create Token** → Custom token, permission **Account**, **Access: Apps and Policies**, **Edit**, on your account only. Save it as the secret `CLOUDFLARE_ACCESS_TOKEN` and pass it to the deploy as `cloudflare-access-token` (the starter workflow already does). Declining or reopening an approved request then takes the email off again. Your main application needs one Allow policy that no other application uses (it can start with just your own email); the Worker adds and removes emails there and never changes a policy shared with other applications.

**Show the request page first (optional).** With the setup above, a signed-out visitor still meets Cloudflare's sign-in page, and with the one-time PIN login Access sends no code to an email it doesn't allow, so they never reach the block page. To have every signed-out visitor land on the request page instead, with a **Sign in** button for those who have access: edit your main Regex application's destinations so it covers only the paths `signin` and `mcp` on your domain (not the bare domain). Access then signs people in at `/signin` and guards the MCP server; every other path reaches the Worker, which checks the Access token itself on every request and sends a browser without one to `/request-access`. The trade-off: Cloudflare no longer stops signed-out requests at the edge for pages, so the Worker's own token check is the only gate (it checks signature, audience, issuer and expiry; the static files in `app/public` become readable, as they are in this repository).

## Updating

Your workflows use `khubli/regex@v1`, which moves with fixes and new features that don't change your settings. A change that needs you to edit `regex.toml` comes as `v2`, with the steps in [CHANGELOG.md](../CHANGELOG.md).

## If something goes wrong

- **The deploy fails at "Check the site is not public".** The site answered a request without a sign-in. Check the Access application covers exactly your `domain`, with no path, then run **deploy** again.
- **"raw/... not found" or a hash mismatch.** The originals in R2 don't match `originals.sha256`. Run **setup** again only on a fresh repository; otherwise compare the bucket with the list.
- **A regulator's site doesn't answer.** The first night is only in the run summary; if it is still down the next day the run alerts once, and stays green after that until the site answers (`sources` in `seen.json` says since when). Check whether the site is down from elsewhere, or refusing the reader, before changing anything; NPCI and SEBI have both had outages of a night or two, and NPCI refused GitHub's runners (403) on consecutive nights from 29 Nov 2026.
- **Drafts stop.** The model token has expired or the key ran out: the run summary says "drafting is off". Replace the secret.
