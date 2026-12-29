# Configuration

Everything about your instance lives in your private repository. This page lists every setting, the GitHub Action's inputs, the secrets and variables, and the files Regex writes. [setup.md](setup.md) walks through it in order.

## Your repository

| Path | Written by | What |
|---|---|---|
| `regex.toml` | you | Settings (below) |
| `entries/rbi/`, `entries/npci/`, `entries/sebi/`, `entries/fiu-ind/` | the reader, and you | Change entries, one TOML file per circular. Format: [`job/regex_job/entry.py`](../job/regex_job/entry.py); invented examples in [`samples/entries/`](../samples/entries/) |
| `topics/*.toml` | you | Topic maps, one per baseline. Format: [`job/regex_job/topics.py`](../job/regex_job/topics.py) |
| `summaries/<product>.toml` | the reader, and you | Regex's rule summary of each product, by topic: a few lines in Regex's words, each citing its paragraphs. Format: [`job/regex_job/summary.py`](../job/regex_job/summary.py); invented examples in [`samples/summaries/`](../samples/summaries/) |
| `provisional/rbi/<entry>.toml` | the reader, and you | The old and new text of an RBI amendment still awaiting RBI's updated version, copied from the circular; deleted when RBI publishes. It holds the regulator's text, so it belongs in your private repository only. Format: [`job/regex_job/provisional.py`](../job/regex_job/provisional.py); an invented example in [`samples/provisional/`](../samples/provisional/) |
| `seen.json` | the reader | Every circular it has listed, with what it did: `before reader`, `not relevant` (and why), `waiting`, `drafted`, `listed only`, `entered`, `baseline`. Its `pages` names each SEBI master circular's new PDF already alerted on |
| `originals.sha256` | setup and the reader | Every original the build needs, with its SHA-256. The path is under `raw/` and is the key in R2 |
| `versions.toml` | the reader, and you | The RBI baselines' own published versions since the ones loaded (each version names its baseline by the number it prints), oldest first, each with the entries whose paragraph changes it carries |
| `raw/` | every run | Downloaded originals, the database and run reports. Ignored by git, never committed |
| `.github/workflows/` | you (from the starter) | `setup`, `nightly`, `deploy`, `check` |

Files in `raw/` after a run: `regex.sqlite` (the database), `d1.sql` (the SQL that brings D1's data in line with the build: after a deploy, only the rows that differed), `d1-now.sql` (what D1 held before the deploy wrote), `wrangler.toml` (the Worker's config, written from `[site]`), `nightly-report.json` and `nightly-new-files.txt` (what the reader did and kept), `tries/` (drafts from `--try`).

## regex.toml

### `[[baseline]]`, one per regulator document

A regulator can have several baselines: RBI's deposits Directions and its KYC Directions, say, each with its own topic map and products.

| Key | Example | Meaning |
|---|---|---|
| `source` | `"rbi"` | `rbi` (an RBI Master Direction's HTML page, or a rulebook RBI publishes only as a PDF), `npci` (an NPCI PDF), `sebi` (a SEBI PDF) or `fiu-ind` (the consolidated rules FIU-IND publishes as a PDF) |
| `file` | `"baselines/rbi-deposits.html"` | Where the original is kept, under `raw/` and in R2. It ends in `.html` or `.pdf`, and that is how it is read: an RBI `.pdf` goes to the parser for RBI's PDF rulebooks (the NEFT Procedural Guidelines, the RTGS System Regulations, the Integrated Ombudsman Scheme) |
| `url` | `"https://www.rbi.org.in/..."` | Where the regulator publishes it. Fetched once by setup; shown as the source link. Each baseline's is its own |
| `valid_from` | `2025-11-28` | Optional: the date the baseline's paragraphs are in force from. Default: the issue date printed in the document. Required where the document prints none (the Integrated Ombudsman Scheme). Set it for FIU-IND's rules to the date of the latest amendment the file carries: it prints only the date the rules were first made |
| `scope` | `"any RBI circular that changes what commercial banks must do for deposit accounts"` | Optional: one line the drafting prompt adds after the baseline's products and title, saying what else is in scope for them |
| `page` | `"https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=13157"` | Optional, RBI and SEBI. For RBI, the Master Direction's own page: when RBI publishes an updated version there, the reader checks it against the entries awaiting it. For SEBI, the master circular's page: SEBI updates some in place, with a new PDF its listings never show, so the run alerts once when the page carries a PDF other than `url`, and you load it by hand |
| `reissue_title` | `"Master Circular for Stock Brokers"` | SEBI only, optional: a new master circular listed with this title supersedes this baseline: the run alerts, and you load it by hand |
| `listed` | `"2025-06-17"` | SEBI only, with `reissue_title`: this baseline's own listing date, so it isn't taken for a reissue |
| `by_hand` | `true` | Optional: the site serves this file to a person only, so it is never fetched. RBI's PDF host answers a program with a captcha page (found 5 Dec 2026), and RBI's web pages answered GitHub's runners with 418 on 8 Dec 2026. Open `url` in a browser, save the file (a web page as "Webpage, HTML only") as `raw/<file>`, then `python -m regex_job.instance fetch-originals --list raw/new.txt` and `originals put-new raw/new.txt` to record it and keep it in R2, from where every build gets it. Until then a check or deploy stops and says so |

**Adding a baseline later.** Add its `[[baseline]]` table and its topic map in a pull request (and, for an RBI Direction already amended, its published versions in `versions.toml` with their entries). A baseline or version that `originals.sha256` does not list yet is fetched once by the action: the pull request's check and the deploy fetch it for their build only, and the next nightly run fetches it, records its hash in `originals.sha256`, keeps it in R2 and commits. `python -m regex_job.instance fetch-originals` does the same by hand.

**When FIU-IND's rules change.** FIU-IND replaces its PDF of the rules in place, and the amendment behind it is a gazette notification its site may never list. When the paragraphs differ from the version loaded, the run alerts once with their ids and keeps the new file as `raw/fiu-ind/<name>-<date>.pdf`, in `originals.sha256` and R2. Read the amendment in the gazette, write its entry in `entries/fiu-ind/` with those ids as its `[[paragraphs]]`, and add the file to `versions.toml`:

```toml
[[version]]
source = "fiu-ind"                # default: rbi
file = "fiu-ind/<name>-<date>.pdf"
label = "October 01, 2031"        # the date the amendment took effect
url = "https://fiuindia.gov.in/..."
entries = ["<the entry's file name>.toml"]
```

If the change is a correction with no amendment behind it, leave it: the alert is not repeated for the same text. FIU-IND's circulars often print no number; a draft with none fails, and after three nights the run asks you to enter it by hand.

With one baseline from a regulator, an entry or a rule summary can name it by its source (`baseline = "rbi"`). Once a regulator has two, the build refuses that and asks for the baseline's number.

The parsers are built for the baselines named in the roadmap. Another document from the same regulator may be laid out differently; the parser's checks fail loudly rather than load it wrong.

### `[reader]`, the nightly reader

Each source table present is read every night; leave one out to skip that regulator.

| Key | Default | Meaning |
|---|---|---|
| `examples` | none | Per source, file names in `entries/<source>/` shown to the model as examples of your style: `{ rbi = ["x.toml"], npci = [], sebi = [] }` |
| `user_agent` | `regex-reader/0.1 (regulator explorer; private, one low-volume read a night)` | Sent with every request. Keep it honest. Some sites refuse a user agent with a URL in it |
| `[reader.rbi] title_words` | none | A notification whose title has none of these words is recorded as not relevant without a fetch. Without it, every notification is fetched and the model decides |
| `[reader.rbi] amendments` | false | Also read RBI's list of amendment Directions each night (one more request) and alert, once each, on an amendment to a loaded RBI baseline that no entry describes, matched on the words in brackets in its title. It catches an amendment issued before the baseline was loaded that takes effect after the version loaded, which the notifications index no longer shows. Each is recorded under `amendments` in `seen.json`: `entered`, `alerted`, or `in baseline`, which you set when the loaded version already carries it |
| `[reader.rbi] baseline_page` | none | Before several baselines were allowed: the `page` of the one RBI baseline. Still read while there is only one; prefer `page` on the `[[baseline]]` |
| `[reader.npci]` | | Every UPI circular in this year's list is fetched; the model drops the ones that are not about UPI. In the first week of January, last year's list is read too |
| `[reader.npci] inbox` | none | An R2 prefix such as `"inbox/npci/"`. NPCI refuses GitHub's runners and asks automated clients not to crawl it, so with this set its site is never asked: you download each new NPCI circular in a browser and upload it, under the file name NPCI gave it, to that prefix of your bucket (the Cloudflare dashboard takes a drag and drop). The reader lists the prefix each night, drafts each PDF it has not seen and keeps it with the originals; the entry links to `https://www.npci.org.in/uploads/<file name>`. The entry's number is the one the circular prints, so circulars from earlier years can be added too; a file not named the way NPCI's `/uploads/` names them (ending in ten hex digits) links to NPCI's list instead. Files are never deleted; remove them yourself once entered if you like |
| `products_without_rules` | none | Products from the map with no baseline yet, such as `["third-party products"]`: a circular about one is drafted as a standalone entry naming it, and a product with entries shows as covered |
| `[reader.sebi] title_words` | none | As for RBI, over SEBI's circulars and master circulars listings |
| `[reader.sebi] baseline_title`, `baseline_listed` | none | Before several baselines were allowed: `reissue_title` and `listed` of the one SEBI baseline. Still read while there is only one |
| `[reader.fiu-ind] title_words` | none | As for RBI, over FIU-IND's What's New and Downloads pages, which also list tenders and hiring notices. With `[reader.fiu-ind]` present, each FIU-IND baseline's PDF is read again each night too |
| `[reader.limits] drafts_per_night` | 6 | More waits for the next night |
| `[reader.limits] provisional_per_night` | 6 | RBI amendments whose old and new text is read a night; more wait |
| `[reader.limits] summaries_per_night` | 8 | Rule summary topics drafted or redrafted a night; more wait |
| `[reader.limits] summaries_at_once` | 30 | Topics the `summaries` mode drafts in one run; run it again for the rest |
| `[reader.limits] attempts` | 3 | A circular that fails to draft this many times is left for you |
| `[reader.limits] delay_seconds` | 6 | Between requests to one site |

### `[site]`, your private site

| Key | Required | Meaning |
|---|---|---|
| `domain` | yes | The site's address, on a domain in your Cloudflare account. The only route: no `workers.dev` address and no preview URLs |
| `access_team_domain` | yes | Your Zero Trust team domain, `yourteam.cloudflareaccess.com` |
| `access_aud` | yes | The Access application's Audience (AUD) tag. The Worker checks every request's Access token against it |
| `d1_database_id` | yes | The D1 database's id |
| `d1_database_name` | no, `regex` | The D1 database's name |
| `worker_name` | no, `regex` | The Worker's name |
| `r2_bucket` | no, `regex-raw` | The private bucket that holds the originals |
| `corrections_url` | no | Where "Report a correction" on an entry goes; `{slug}` and `{title}` are filled in. Without it, no link is shown |
| `requests_email_from`, `requests_email_to` | no | Set both, and each access request at `/request-access` is emailed from the first address to the second, Reply-To the visitor, through a Cloudflare `send_email` binding. `from` must be on a domain with Cloudflare Email Routing turned on, and `to` a verified destination address of that account (the free plan sends only to those) |
| `requests_repo` | no | `owner/name`: each access request opens an issue there, with the `REQUESTS_GITHUB_TOKEN` secret. Use a token of another account than yours: GitHub emails nobody about an issue they opened themselves. Without this or the email settings, requests are only stored |
| `access_admins` | no | Emails that may read access requests at `/access-requests`. With `visits_kv`, their own page views are counted as "own", apart from everyone else's |
| `visits_kv` | no | A Workers KV namespace id. When set, the Worker counts page views into it: page kind, referring site, country, day, kind of visitor and network, with no cookie, IP or email (technical design, "Page-view counter"). Without it, nothing is counted |
| `visits_site` | no, `regex` | The site's name in each counter's key, so the namespace can be shared with your other sites |
| `owner_name` | no | Your name, shown as "By <name>" in the footer of the public request page, so a visitor who cannot sign in can see whose site it is. Without it, no line is shown |
| `owner_url` | no | An `https://` address shown as a link beside `owner_name`, such as your own site. Needs `owner_name` |
| `disclaimer` | no | Your own words on whose views the site gives, such as "personal views, not my employer's". Shown in the footer of every page, the public request page included, and at the top of About. Plain text, at most 600 characters. Without it, nothing is shown |

## The GitHub Action

`uses: khubli/regex@v1`, after `actions/checkout`.

| Input | Default | Meaning |
|---|---|---|
| `command` | required | `setup` (once: fetch the baselines, keep them in R2, seed the reader), `nightly`, `deploy` or `build` (check the database builds; for pull requests) |
| `mode` | `nightly` | For `nightly`: `nightly`, `seed` (record everything listed now as seen), `no-draft` (list, fetch and keep, but call no model), `try` (draft one circular into the log only) or `summaries` (draft the rule summaries that are missing or out of date, up to `summaries_at_once`, and read no circulars) |
| `try-source`, `try-url` | | For `try`: `rbi`, `npci`, `sebi` or `fiu-ind`, and the circular's page (RBI, SEBI) or PDF (NPCI, FIU-IND) |
| `dir` | `.` | The folder holding `regex.toml`, if not the repository's root |
| `cloudflare-api-token`, `cloudflare-account-id` | required | For R2, D1 and the Worker |
| `llm-provider` | `claude_cli` | `claude_cli` (a Claude subscription), `anthropic` (the Claude API) or `openrouter` |
| `llm-model` | the provider's default | `sonnet` for `claude_cli`; a Claude model id for `anthropic`; required for `openrouter` |
| `requests-github-token` | | For `deploy`, optional: set as the Worker's secret so each access request opens an issue in `requests_repo` |
| `cloudflare-access-token` | | For `deploy`, optional: set as the Worker's secret `ACCESS_API_TOKEN` (with the account id as `ACCESS_ACCOUNT_ID`), so approving an access request adds the email to the Access policy |
| `claude-code-oauth-token`, `anthropic-api-key`, `openrouter-api-key` | | The key for the provider you chose. An Anthropic key is passed only to the `anthropic` provider, since the claude command line would bill it in preference to your subscription |

Output: `changed` is `true` when a nightly run committed something the site shows, so the starter's nightly workflow deploys only then. That run also keeps the database it built in your repository's Actions cache (it holds regulator text, one more reason the repository is private), and the deploy uses it instead of building again when nothing has changed since.

The `nightly` and `setup` commands commit to the branch they run on, so they need `permissions: contents: write`.

## Secrets and variables

In your repository: Settings → Secrets and variables → Actions.

| Name | Kind | Used for |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | secret | Workers, D1 and R2. Template "Edit Cloudflare Workers" plus D1 Edit |
| `CLOUDFLARE_ACCOUNT_ID` | secret | Your Cloudflare account |
| `CLAUDE_CODE_OAUTH_TOKEN` | secret | `claude_cli`: from `claude setup-token`, valid about a year |
| `ANTHROPIC_API_KEY` | secret | `anthropic` |
| `OPENROUTER_API_KEY` | secret | `openrouter` |
| `REQUESTS_GITHUB_TOKEN` | secret | Optional: fine-grained, Issues read and write on `requests_repo` only |
| `CLOUDFLARE_ACCESS_TOKEN` | secret | Optional: a Cloudflare API token with Account, Access: Apps and Policies, Edit. Approving an access request then adds the email to the Access policy |
| `REGEX_LLM_PROVIDER` | variable | The provider, if not `claude_cli` |
| `REGEX_LLM_MODEL` | variable | The model, if not the provider's default |

## Environment variables

For running the engine on your own computer.

| Name | Meaning |
|---|---|
| `REGEX_LLM_PROVIDER`, `REGEX_LLM_MODEL` | As above |
| `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` | As above |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | For `originals get` and `put`, or sign in with `npx wrangler login` instead |
| `REGEX_R2_BUCKET` | Overrides `[site] r2_bucket` |
| `WRANGLER` | The wrangler command to use; default `npx --yes wrangler@4` |

## The Worker

Set by the deploy from `[site]`; for reference when running the app yourself.

| Variable | Meaning |
|---|---|
| `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD` | With both set, every request must carry a valid Access token for that application. With only one set, the Worker refuses everything. With neither (local runs), it is open |
| `CORRECTIONS_URL` | "Report a correction" link, with `{slug}` and `{title}` |
| `REQUESTS_EMAIL` (binding), `REQUESTS_EMAIL_FROM`, `REQUESTS_EMAIL_TO`, `REQUESTS_REPO`, `REQUESTS_GITHUB_TOKEN`, `ACCESS_ADMINS` | Access requests: how the owner is told of each (an email, an issue, or both), and who may read them (`app/src/requests.ts`) |
| `ACCESS_API_TOKEN`, `ACCESS_ACCOUNT_ID` | With both set (and `ACCESS_AUD`), approving a request adds its email to the Access application's Allow policy and declining takes it off (`app/src/grant.ts`) |
| `DEMO_TODAY` | Fixes "today" for local runs of the invented samples, which are dated 2031 |
