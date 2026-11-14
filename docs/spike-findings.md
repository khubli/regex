# Spike findings

Spikes run in the private `regex-data` repo because they touch real regulator documents. Record only the findings here: the answer, what it means for the design, and any numbers. No regulator text.

| # | Question | Answer | Effect on design |
| --- | --- | --- | --- |
| 1 | Can a GitHub Actions runner fetch the RBI and NPCI list pages and documents reliably? | Yes for RBI. Yes for NPCI, but its list endpoint failed on 2 of 3 runs. Details below. | Stay on hosted runners. NPCI adapter reads a JSON endpoint, not the HTML page, and needs one delayed retry. |
| 2 | Can the NPCI UPI Consolidated Circular PDF be split into numbered paragraphs with a Python PDF library? | Not run yet | |
| 3 | Does the RBI Master Direction HTML split cleanly into paragraphs, including nested ones and footnotes? | Yes. All six paragraphs the 2026 amendments name, and the two they insert, resolve to exactly one parsed paragraph. Details below. | HTML is the parse source for RBI. RBI's own previous versions can seed the baseline and feed the verify step. A few parser rules are needed that the design did not list. |
| 4 | Can the LLM turn the three 2026 deposit amendments into correct operations? | Mostly. Targets, operation types and effective dates were right in 27 of 27 runs. Applied text matched RBI's own next version for 7 of 8 paragraphs; the eighth cannot match, because the amendment as issued differs from RBI's consolidated text. Only one provider was tested. Details below. | Extraction is good enough to publish provisionally at issue. It confirms that RBI's version diff, not the extraction, must be the final text. The operation schema needs three scopes and a clearer expiry field. |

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

## Spike 3: RBI paragraph parse

Run on 2026-11-14 against the deposits Master Direction page and the three earlier versions RBI keeps of it: five requests in all, five seconds apart. The parser is about 150 lines of Python on BeautifulSoup with lxml.

| Version (RBI's "updated as on" date) | Parsed paragraphs | Target paragraphs found | Structure checks |
| --- | --- | --- | --- |
| 28 Nov 2025 (as issued) | 185 | 6 of 6 named; the 2 later insertions correctly absent | All pass |
| 17 Jun 2026 | 185 | Same | All pass |
| 25 Aug 2026 | 185 | Same | All pass |
| Current (October 2026) | 187 | 8 of 8: 7(2), 7(3), 10(3), 10(4), 27(3)(iii), 27(3)(iv), 27(4), 32(7), each exactly once | All pass |

The structure checks, run on every version: paragraphs 1 to 48 with no gaps; children under every parent numbered consecutively from 1, i or a; no duplicate ids; every roman endnote referenced from a paragraph and every reference backed by an endnote; captured text equal to the source text to within 0.05% by character count. The 187 ids break down as 48 paragraphs, 10 schedule items, 94 sub-paragraphs, 30 third-level items and 5 fourth-level items. By eye, 24 ids picked across the levels and the schedule were in the right place.

Diffing the parsed versions against each other by paragraph id gave exactly the changes the three amendments describe, and nothing else: the June version changed 27(4) and 32(7) (the first amendment); the August version changed the same two by a couple of characters, a date (the third amendment); the October version changed 7(2) and 7(3) and added 10(4) and 27(3)(iv) (the second amendment, issued in July with effect from October). This is the apply and verify steps working in reverse on real data.

How the page is built:

- **Flat, not nested.** The body is one table cell holding a flat run of `p` elements, with headings marked by a class. Hierarchy has to be rebuilt from the leading marker of each paragraph: a number and a dot, a number in brackets, a roman numeral in brackets.
- **Some third-level items carry no marker in the text.** Nine lists use HTML ordered lists (roman or lettered), where the number exists only as list position. 26 of the 187 ids come from list position. The same level is written with literal bracketed romans elsewhere in the same document, so the parser must handle both.
- **Bare roman markers.** One paragraph near the end and the schedule use a roman numeral and a dot with no brackets.
- **Unnumbered continuation paragraphs.** 20 paragraphs have one or more following paragraphs with no marker: provisos, notes, explanations, or the body of a sub-paragraph whose numbered line is only a title (12 of these). They belong to the nearest numbered paragraph above. A continuation that follows a list belongs to the list's parent, not its last item.
- **Two kinds of footnote.** Numbered footnotes are the regulator's own text and are printed as a paragraph directly under the paragraph they belong to, in the body. Roman-numbered endnotes sit after a rule at the foot of the page and record amendment history: which amendment substituted or inserted the text and from when. Both are marked with superscripts.
- **One table**, inside a paragraph (32(7)), plus the table of contents, which is skipped.
- **Definitions** are ordinary numbered sub-paragraphs of one paragraph (6(1) to 6(21)); no special handling is needed.

Things that would trip a naive parser:

- **Endnote numbers are not stable.** RBI renumbers the roman endnotes in each new version, in document order, so the same note has a different number from one version to the next. The link targets behind the superscripts are also inconsistent. Endnotes must be matched by the paragraph they hang from, never by their number.
- **Endnotes and superscripts must be stripped before comparing text**, or every amended paragraph differs from the rebuilt text by its marker.
- **An amendment can live entirely in a footnote.** The first 2026 amendment added a footnote to two paragraphs and left their main text alone; the next one edited that footnote. A footnote is therefore part of the paragraph's version, and a footnote-only change is a real change.
- **The signature line** at the end is an unmarked paragraph and gets attached to the last paragraph unless it is excluded.
- **A lettered list that reaches (i)** would be ambiguous with a roman (i). It did not occur here; the list type attribute resolves it where the list is an HTML list.

Findings beyond the question:

- **RBI publishes every earlier version of the Master Direction**, each at its own address, linked from a "Previous Versions" page. The as-issued November 2025 text is there, so the baseline can be loaded from RBI directly, and each later version is available for the verify step.
- **The updated version appears when a change takes effect, not when the amendment is issued.** The amendment issued on 30 July 2026 with effect from 1 October shows up only in the October version; there is no version dated 30 July. Verify therefore cannot run until the effective date, and an entry stays "unverified" between issue and effect.
- The endnotes give RBI's own statement of operation, target and effective date for each amended paragraph. That is a second, independent check on the operations the model extracts in spike 4.

Effect on the design:

1. Parse RBI from HTML; the PDF stays a backup only.
2. Paragraph ids use the form 7(3), 27(3)(iv), 32(2)(i)(a), with a prefix for schedule items. Record whether an id came from a printed marker or a list position.
3. A `paragraph_version` holds the main text, its continuations, tables and footnotes together; the content hash covers all of them, with superscripts and endnotes removed.
4. Add an "awaiting RBI's updated version" state to verify, and run verify on each new entry in the previous-versions list.
5. The parser's own checks (no gaps, consecutive children, no duplicates, text conserved) run on every parse and fail the run when they do not hold.

Not answered: whether other RBI Master Directions follow the same layout. This is one document in four versions; annexes, forms and nested lists did not occur in it.

## Spike 4: operation extraction

Run on 2026-11-14. Each of the three 2026 deposit amendments was given to a model with: the list of existing paragraph ids, the current text of the paragraphs the amendment names, and the amendment itself. The model returned operations as JSON. Plain code validated them against a schema, applied them to the parsed version before the amendment, and compared the result, paragraph by paragraph, with RBI's own next published version (the version diffs from spike 3). Text was compared on letters and digits only, ignoring spacing and punctuation.

**Provider coverage is incomplete.** The spike asks for two providers. Only `claude -p` was reachable from the spike environment, so this is one provider with three models (small, medium, large), three runs each: 27 calls. OpenRouter and the Claude API were not tried.

| Amendment | Ground truth from RBI's versions | Runs that matched fully | What went wrong |
| --- | --- | --- | --- |
| June (adds a temporary relaxation by footnote to 27(4) and 32(7)) | 2 paragraphs changed | 0 of 9 | 27(4) exact in 9 of 9. 32(7) never exact: 91% or 96% similar |
| July (replaces 7(2) and 7(3), inserts 10(4) and 27(3)(iv)) | 2 changed, 2 added | 9 of 9 | Nothing |
| August (changes the end date of the June relaxation) | 2 paragraphs changed | 9 of 9 on text | One model left the expiry date empty in 3 of 3 runs |

Across all 27 runs:

- Valid against the schema: 27 of 27. One response wrapped the JSON in other text and had to be dug out.
- Set of paragraphs changed equal to RBI's diff: 27 of 27. No invented paragraph ids, no operation rejected by the apply step.
- Operation type and insert position correct: 27 of 27, matching the hand-written reference entry.
- Effective date correct: 27 of 27, including "with effect from 1 October" and "with immediate effect".
- The three models differed very little on the result. They differed in how they expressed it: for the same amendment one chose "replace the paragraph", another "add a footnote", another a mix of phrase replacements. Cost per amendment ran from about a tenth of a US cent on the small model to between one and seven cents on the large one; time from 5 to 22 seconds.

Why one paragraph never matched: it is not a model error. The June amendment says paragraph 32(7) "shall be amended as under" and then prints only the table, without the paragraph's opening sentence, and spells out in full a term that the Master Direction abbreviates. RBI's own updated version keeps the opening sentence and the abbreviation, and changes only the footnote. A model that follows the amendment literally produces a paragraph that RBI never published. Runs that dropped the opening sentence scored 91%; runs that kept it scored 96%.

Cases the spike was asked to watch:

- **Footnotes.** Handled, but only because the schema had a way to say "this changes the footnote, not the paragraph". Without it the model must restate the whole paragraph, and the case above shows where that leads.
- **Temporary windows.** The end date of the June relaxation was found in every run, but models disagreed on which operation to attach it to: 4 of 9 June runs left it off one of the two operations.
- **An amendment changing another amendment's date.** All runs produced the right phrase replacement and the right text. The meaning of "expiry" was ambiguous here: two models gave the new end date, one gave nothing in all three runs.

What this means:

1. **Extraction is reliable on what changed, where and from when.** That is what a provisional entry needs at issue.
2. **Extracted text is not safe as the final text.** One paragraph in eight differed from RBI's version through no fault of the model. This is direct evidence for the design decision that RBI's version diff replaces the extracted text once it is published.
3. **The operation schema needs three scopes:** whole paragraph, footnote only, and a phrase replacement inside a paragraph or footnote. The design currently lists only substitute, insert and delete.
4. **Prefer the narrowest scope.** The prompt should tell the model to compare the restated paragraph with the current text and, where only a footnote or a phrase differs, say so rather than replace the paragraph.
5. **Expiry needs a tighter definition:** the date a temporary provision stops applying, set on every operation the window covers, and updated (not blanked) by an amendment that moves the date. It is a property of the provision, so it may belong on the change rather than on each operation.
6. **Compare text after normalising.** Almost no paragraph matched character for character, because spacing around footnote markers and punctuation differs between the amendment page and the Master Direction page. Letters-and-digits comparison removed all of that noise. The content hash should use the same normalisation.
7. **Give the model the current text of the named paragraphs.** The August amendment only makes sense against the text it edits. Code can find the ids the amendment cites and attach their current text.
8. **Do not rely on bare JSON.** Extract the object from the response before validating.

Not answered: a second provider; amendments worded loosely with no paragraph numbers; deletions (none of the three deletes anything); amendments to documents other than this one. The sample is three short amendments by one author.
