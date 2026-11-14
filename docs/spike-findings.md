# Spike findings

Spikes run in the private `regex-data` repo because they touch real regulator documents. Record only the findings here: the answer, what it means for the design, and any numbers. No regulator text.

| # | Question | Answer | Effect on design |
| --- | --- | --- | --- |
| 1 | Can a GitHub Actions runner fetch the RBI and NPCI list pages and documents reliably? | Yes for RBI. Yes for NPCI, but its list endpoint failed on 2 of 3 runs. Details below. | Stay on hosted runners. NPCI adapter reads a JSON endpoint, not the HTML page, and needs one delayed retry. |
| 2 | Can the NPCI UPI Consolidated Circular PDF be split into numbered paragraphs with a Python PDF library? | Not run yet | |
| 3 | Does the RBI Master Direction HTML split cleanly into paragraphs, including nested ones and footnotes? | Not run yet | |
| 4 | Can the LLM turn the three 2026 deposit amendments into correct operations? | Not run yet | |

## Spike 1: fetch from the runner

Run on 2026-11-14. One script, standard library only, one attempt per URL, five seconds between requests, a user agent that names the project. Run once from a cloud dev container and three times from GitHub-hosted `ubuntu-latest` runners (three different runner addresses).

| Fetch | Dev container | Hosted runner | Size | Real content? |
| --- | --- | --- | --- | --- |
| RBI notifications index | 200 | 200 on 3 of 3 | about 123 KB | Yes: 13 notification links in the HTML |
| One RBI notification page | 200 | 200 on 3 of 3 | about 114 KB | Yes: carries the circular number and body |
| NPCI UPI circulars page (HTML) | 200 | 200 on 3 of 3 | about 7 KB | Real, but empty: a JavaScript app shell with no circulars in it |
| NPCI UPI circulars list (JSON endpoint) | 200 | 200 on 1 of 3, 503 on 2 of 3 | about 3 KB per page of 10 | Yes when it answers |
| One NPCI circular PDF | 200 | 200 on 1 of 1 (not reached on the two failed runs) | about 1.4 MB | Yes: a valid PDF |

What we learned:

- **No address blocking seen.** Neither site served a block page, captcha or 403 to a hosted runner. RBI answered in just over a second every time.
- **The NPCI list is not in the page.** The public UPI circulars URL returns a small script-rendered shell. The list comes from a JSON endpoint on the same host that the page calls, which takes a product slug, a year and a sort order and returns ten items a page with a total count. Each item has an id, a title that carries the OC number, a financial-year label and the path of the PDF. No headless browser is needed.
- **The NPCI list endpoint is flaky, not blocked.** Two runner runs that started within seconds of each other both got a 503 with a tiny error page after 15 to 20 seconds. The same request succeeded from the dev container a minute later and from a third runner four minutes later. The first request from the dev container had also been slow (11 seconds, then 1 second on repeat), so this looks like a slow uncached response timing out at the site's edge rather than a block on runner addresses. Three runs is a small sample; treat the rate as unknown.
- **Year and sort must be passed.** Without them the endpoint returns older circulars first, so "newest ten" needs the current year and descending order. 2026 held 29 UPI items on the run date; the whole UPI list held 294.
- **Some list items have no document.** A few entries come back with a title but no PDF path. This matches the "listed without a document" case in the design, and the adapter must not treat it as an error.
- **RBI pages are not byte-stable.** The same notification page differed by a few bytes between fetches minutes apart. Change detection must compare extracted paragraphs, not a hash of the raw page.

Effect on the design:

1. The nightly job stays on GitHub-hosted runners. The self-hosted fallback is not needed now.
2. The NPCI adapter lists circulars from the JSON endpoint. It depends on an undocumented endpoint, so the "site changes its layout" risk applies fully: validate the response shape and fail loudly.
3. For NPCI, allow one retry after a long fixed delay (a minute or more) on a 5xx or timeout, then fail the run without writing anything. This is the only place a retry is justified so far.
4. Use a request timeout of at least 60 seconds for NPCI.

Not answered: whether the 503s recur night after night, and whether either site treats a runner differently after weeks of nightly fetches. The first weeks of the real job will show this; the job should log status and timing for every request.
