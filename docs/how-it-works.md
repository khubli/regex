# How Regex works

Two runs in your own private repository's GitHub Actions: a nightly read, and a deploy whenever something changed.

```mermaid
flowchart LR
  subgraph you["Your private repository"]
    cfg["regex.toml<br/>baselines · reader · site"]
    ent[("entries/<br/>change entries")]
    maps["topics/<br/>topic maps"]
    sums[("summaries/<br/>rule summaries")]
    seen[("seen.json<br/>what the reader has seen")]
  end
  regs[["Regulators' sites<br/>RBI · NPCI · SEBI · FIU-IND"]]
  model[["Your model<br/>Claude · OpenRouter"]]
  r2[("Your R2 bucket<br/>originals, private")]
  subgraph night["Every night: GitHub Actions running khubli/regex"]
    list["1 List<br/>new circulars"] --> fetch["2 Fetch<br/>and keep"] --> draft["3 Draft and check<br/>AI writes · code checks"] --> apply["4 Apply<br/>the regulator's own<br/>updated version"]
  end
  cfg --> list
  seen <--> list
  regs --> list
  regs --> fetch
  fetch --> r2
  model <--> draft
  draft --> ent
  draft --> sums
  apply --> ent
  subgraph deploy["Deploy"]
    build["5 Build<br/>paragraphs · versions · entries"] --> d1[("Cloudflare D1")]
  end
  r2 --> build
  ent --> build
  maps --> build
  sums --> build
  d1 --> site["6 Your site and MCP server<br/>behind Cloudflare Access"]
  site --> people["You, in a browser<br/>or from Claude, ChatGPT, Cursor"]
```

## The model underneath

A **baseline** is a regulator's consolidated document: for the MVP, RBI's Interest Rate on Deposits Directions, 2025, NPCI's UPI Consolidated Circular v1.0 and SEBI's Master Circular for Stock Brokers. It is split into its own numbered **paragraphs** (RBI: 7(3), 27(3)(iv); NPCI and SEBI: 12.8, 12.9.1). A paragraph has **versions** with the dates they were in force; a version holds the paragraph's text, its tables and its footnotes together.

A **change entry** describes one circular: what it amends, what changed, who must act (by role), its timeline (draft, issued, comply by, expires, depends on), what it means for a system (Regex's interpretation, labelled as such), the products it touches and a link to the source. An amendment links the paragraph's version before to its version after. A change's status (upcoming, in force, expired) is worked out from its dates every time, never stored.

The full data model is in [technical-design.md](technical-design.md).

## 0. Setup: the baselines

The **setup** workflow fetches each baseline named in `regex.toml` once, three requests a few seconds apart, and keeps the files in your R2 bucket with their hashes in `originals.sha256`. The parsers split each into paragraphs and run their own checks (paragraphs numbered in sequence, no text lost, every section the contents list found) before anything is written. A document that fails a check is not loaded.

## 1. List

Each night the reader reads the lists the regulators publish: RBI's notifications index, NPCI's UPI circulars for the year (from the JSON its own page loads), the first page of SEBI's circulars and master circulars, and FIU-IND's What's New and Downloads pages. A circular already in `seen.json` is skipped. An RBI, SEBI or FIU-IND circular whose title has none of your configured words is recorded as not relevant without being fetched. A list that comes back in a shape the reader doesn't recognise raises an alert: it is never read as "nothing new". A site that doesn't answer (a timeout, an error, a block page) is not asked again that night and is noted in `seen.json` with the day it went down. The first day shows in the run summary only, since regulators' sites have outages of a night; if it is still down the next day the run alerts once, and not again until it answers. What it published meanwhile is read when it answers, as long as it is still on its list.

## 2. Fetch

A few new circulars a night, a fixed delay apart. RBI circulars are read from their HTML pages, NPCI, SEBI and FIU-IND circulars from their PDFs. Each original is kept under `raw/circulars/` and copied to your R2 bucket. A circular NPCI lists without a document (a restricted one) is entered as "exists, restricted", with no content.

## 3. Draft and check

Your model is given the circular, the paragraph ids in force today of each of that regulator's baselines, what each baseline covers (its products, and a scope line you can set), the known topics and roles, and a few of your own entries as examples. It answers in JSON: whether the circular is relevant, and if so the entry. Regex's own code then checks the answer:

- it must match the schema, whichever provider produced it (a bad answer is asked for once more, then the circular waits for the next night);
- the baseline it says it amends must be one you loaded for that regulator, and every paragraph it names must exist in it, with an operation (substitute, insert, delete) and a scope (the paragraph, a footnote or a phrase);
- every date must be a real ISO date, and every product one your topic maps cover.

The entry is written to `entries/<source>/` labelled `ai_drafted`, with the provider, model and prompt version, and a header saying where the original is kept. An RBI amendment's paragraphs are written as **awaiting**: the text an amendment prints is not always what the regulator's consolidated version later says (see [spike-findings.md](spike-findings.md), spike 4), so Regex never shows it as RBI's own version.

The same night the reader reads the amendment again for its **old and new text** (`regex_job.provisional`). The model is asked only where the new text of each awaiting paragraph is: which lines of the circular, which footnote, or which words change. It writes none of it. Code copies those lines, checks them (the paragraph is one the entry names, an inserted one starts with its own number and has a place to go, no line is used twice, words to replace are in the current text, no line between two paragraphs is dropped) and writes `provisional/rbi/<entry>.toml`. The site then shows the paragraph before and after, marked **provisional**. A paragraph that fails the checks twice stays awaiting, and the page names it.

## 4. Apply the regulator's own version

RBI publishes an updated version of the Direction when an amendment takes effect. Each night the reader reads each RBI baseline's page; when its content has changed, it diffs the new version against the one before, paragraph by paragraph, after normalising the text (lower-case letters and digits only). The paragraphs that changed must be exactly the ones the awaiting entries named. If they are, the version is added to `versions.toml`, the original to R2, and the entries' paragraphs become applied: each gets a new version, dated, linked to its entry. RBI's text takes the place of any provisional text, whose file is deleted; if RBI worded a paragraph differently, a comment at the top of the entry names it so you can check what the entry says. If not, nothing is written for that version and the run alerts with the paragraphs that differ.

A baseline you load from a recent version doesn't carry an amendment issued earlier that takes effect later, and RBI's notifications index has long moved past it. With `[reader.rbi] amendments = true` the reader also reads RBI's list of amendment Directions each night and alerts, once each, on any amendment to a loaded baseline that no entry describes. You enter it by hand with its paragraphs awaiting, or mark it `in baseline` in `seen.json` if the version you loaded already carries it.

NPCI and SEBI circulars that don't name a paragraph of the baseline are entered as standalone changes, linked to the circular they build on. SEBI reissues its master circular about once a year; the reader alerts when it does, and the new one is loaded as the next baseline. Some it updates in place instead, with a new PDF on the same page; with the baseline's `page` set, the reader alerts on that too.

FIU-IND keeps the anti-money-laundering rules as one PDF it replaces in place. The reader reads it again each night, compares it paragraph by paragraph with the version loaded, and alerts once with the paragraphs that differ; you enter the gazette amendment behind the change ([configuration](configuration.md)).

The run then rebuilds the database to check everything still loads, commits `seen.json`, the entries and any new version to your repository, and deploys. A run that needs a person still commits what worked, so the next night doesn't repeat it, and then fails, so GitHub emails you.

## 5. Build and deploy

After a nightly run, the deploy takes the database that run just built, if it was built from exactly the files being deployed. Otherwise it builds its own.

The deploy fetches nothing from a regulator. To build, it takes the originals from R2 (each checked against `originals.sha256`), loads the baselines, applies RBI's published versions in order with their entries, enters every other entry, writes the topic maps, checks and loads the rule summaries and exports the whole database as one SQL file. It applies the schema to D1 as migrations, compares D1's data with the build and writes only the rows that differ, deploys the Worker, then requests the site and `/mcp` without signing in and fails unless both are refused.

## 6. Read it

The Worker renders the screens from D1 as plain HTML, with no frontend framework. The header has two sections, Circulars and Products, however many products there are:

- **Circulars:** dates due in the next 90 days, then every change entry one line each, filtered by regulator, sector or product.
- **Products:** the map of sectors, suites and products; the ones not covered yet in grey.
- **Product page:** where a product's rules stand today. It opens with Regex's rule summary, topic by topic: a few lines in Regex's words, each citing the paragraphs it rests on, labelled with who wrote it, and marked out of date when a cited paragraph has changed since. Then a count of the changes still to come, linking to its circulars, and each topic as a page of the regulator's text in force today, with what changed and what is on the way.
- **Change detail:** the entry, its timeline, each paragraph before and after with the changed words marked, and the interpretation, labelled. A long summary opens with a lead line, then points by theme and a table of key numbers before and now; the interpretation is a checklist; abbreviations open a definition when tapped; "Copy as Markdown" copies the entry for a ticket.
- **Search**, in the header: change entries, products, topics and the paragraphs in force today that hold every word you type, with the words marked.

Each paragraph has its own page with every version. The site installs as an app on a phone and keeps pages you have read for offline use.

The **MCP server** at `/mcp` reads the same queries: `search`, `get_rules`, `get_paragraph`, `list_changes`, `get_change`, `upcoming_deadlines`, `list_products`. Every answer keeps `regulator_text`, `regex_summary` (with its review state), `regex_rule_summary` (a product's rules in Regex's words, per topic) and `regex_interpretation` apart, and carries each paragraph's link on your site.

## Privacy

- **The regulators' documents stay in your accounts.** Originals are in your private R2 bucket and in `raw/`, which git ignores. The database is in your D1. This repository holds only code and invented samples.
- **The site requires a sign-in.** It runs only on your domain, behind your Cloudflare Access application, with the `workers.dev` address and preview URLs off. The Worker also checks every request's Access token itself (signature, audience, issuer, expiry), and refuses everything if only half of the Access settings are present. Every deploy requests the site and the MCP server as a stranger and fails unless both are refused.
- **What leaves your accounts:** each new relevant circular's text or PDF goes to the model provider you chose, with the baseline's paragraph ids and your example entries. Nothing else is sent anywhere.
- **Logs carry ids and counts,** never document text, so a run's log is safe to read anywhere.
