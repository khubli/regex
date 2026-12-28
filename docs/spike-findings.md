# Spike findings

Spikes run in the private `regex-data` repo because they touch real regulator documents. Record only the findings here: the answer, what it means for the design, and any numbers. No regulator text.

| # | Question | Answer | Effect on design |
| --- | --- | --- | --- |
| 1 | Can a GitHub Actions runner fetch the RBI and NPCI list pages and documents reliably? | Yes for RBI. Yes for NPCI, but its list endpoint failed on 2 of 3 runs. Details below. | Stay on hosted runners. NPCI adapter reads a JSON endpoint, not the HTML page, and needs one delayed retry. |
| 2 | Can the NPCI UPI Consolidated Circular PDF be split into numbered paragraphs with a Python PDF library? | Yes for the numbered clauses: 322 units, numbering unbroken, same result from two Python libraries. Tables (a fifth of the text) and the one footnote need geometry, not plain text. Details below. | Use pdfplumber. Clause ids are dotted numbers. Tables and footnotes are handled from layout data. A paragraph version must be able to hold a table. |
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

## Spike 2: NPCI PDF to paragraphs

Run on 2026-11-15 against the UPI Consolidated Circular v1.0: four requests (three list pages and the PDF), five seconds apart. The PDF is 54 pages, text-based (exported from a word processor, not scanned), tagged, unencrypted.

**The numbering scheme**

| Level | Form | Count |
| --- | --- | --- |
| Part | PART I to PART VII | 7 |
| Section | 1 to 35, numbered through the whole document, not restarted per part | 33 with a heading; 34 and 35 have clauses but no heading line of their own |
| Clause | 12.8 | 232 |
| Sub-clause | 12.9.1 | 43 |
| Annexure | A to G | 7 |

Below sub-clause level there are a few lettered and roman items, with and without brackets; they were left inside their clause. Five sections have no numbered clauses at all, only plain paragraphs, and are kept as one unit each; the largest is about 2,600 characters. Several parts and sections open with unnumbered introductory paragraphs, which attach to the part or section. In the last part each clause is a title line followed by unnumbered body paragraphs.

**Libraries**

| Extraction | Units found | Numbering | Notes |
| --- | --- | --- | --- |
| pdfplumber (plain and layout modes) | 322 | Complete, in order | Also gives character sizes and table positions |
| pypdf (plain and layout modes) | 322 | Complete, in order | Text differs from pdfplumber only in 5 or 6 units, all containing tables. About 2.5 times faster |
| pdftotext (command-line tool, for reference) | 322 | Complete, in order | Differs in 1 unit, a table |
| pdfminer, default settings | 236 | Broken: 51 clause numbers out of sequence | Separates clause numbers from their text and reorders annexures. Not usable as is |

**How well it splits**

- **Structure: complete.** All 33 section headings match the document's own contents pages on title and page number. Clauses are numbered consecutively within every section and sub-clauses within every clause, with no gaps and no duplicates. Page headers and footers were removed from all 54 pages.
- **The splitter trusts sequence, not pattern.** A line is taken as a clause start only if its number is the next one expected. With that rule there were no false starts in five of the six extractions, even though table rows and wrapped lines often begin with something that looks like a number.
- **By eye: 24 of 25 correct.** Four pages were rendered as images and compared with the parsed units: 25 units covering a part heading, sections with introductory text, clauses, sub-clauses, a page break inside a clause, title-plus-body clauses and two tables. One unit was wrong: the last clause on a page had the page's footnote appended to it. One more was right at its boundaries but had the footnote marker stuck to the preceding word. The annexures were checked against the extracted text and table data only, not against images.
- **Tables are the weak spot.** 29 table fragments on 24 pages hold 20% of the document's characters, concentrated in about ten units: one long clause and the seven annexures above all. In plain text extraction the cells of a row interleave, so the words are all present but the reading order inside a table is wrong. pdfplumber's table finder locates every table and returns the right rows, but with empty filler columns that have to be dropped, and a table running over several pages comes back as one piece per page that must be joined.
- **Footnotes: one in the whole document.** It can be told from body text by character size (the marker and the note are smaller), which needs layout data.

So: about 97% of units (everything without a table, less the one footnote case) split correctly from plain text alone; the remaining units need the table and footnote handling described above.

**Other things learned**

- The Consolidated Circular has its own document number and a version history table (v1.0 only so far). Later versions are therefore likely. That would give NPCI the same "diff two published versions" check as RBI, if earlier versions stay available.
- The file's creation date is about four weeks after the issue date printed on it, with the version still 1.0. A file can be replaced without a version change, so the content hash is needed to notice.
- The list endpoint is messier than spike 1 showed: "newest first" is only approximately in order, at least one circular appears twice under different ids, the Consolidated Circular's title carries no circular number, and an item from another product sits in the UPI list. The adapter should key on its own parsed circular number plus the file path, not on list position or the list's ids.
- A reference entry's open question was settled: the requirement from OC 234 is present as a clause, but OC 234 is not in the annexure of withdrawn circulars, whose highest entry is OC 187.

**Effect on the design**

1. Use pdfplumber for NPCI. It matches pypdf on text and adds the layout data that tables and footnotes need.
2. NPCI paragraph ids are dotted: 12, 12.8, 12.9.1, with a letter for annexures. Lettered items below that stay inside the clause for now.
3. The splitter accepts a marker only when it is next in sequence, checks section headings against the contents pages, and fails the run on a gap. These are the NPCI counterpart of the RBI parser checks.
4. A `paragraph_version` must be able to hold a table as rows and cells, for both sources. An annexure is one unit holding one table; whether annexure rows need their own ids (to say "row 44 added") is open.
5. Detect footnotes and headers by character size and position, and strip them before hashing.
6. Sections that are plain paragraphs with no clause numbers are single units. An amendment that changes one sentence in them will show as a change to the whole section.

Not answered: how NPCI words an amendment to the Consolidated Circular (none has been issued against it yet; the operating circulars issued after it, read in build step 2, cite only earlier operating circulars, never its clauses); whether a later version renumbers clauses; how operating circulars issued as standalone PDFs are laid out. This is one document.

## Spike 5: the listings, for the nightly reader

Run on 2026-11-20 from GitHub-hosted runners, a dozen requests in all, five or more seconds apart.

- **RBI notifications index**: 200 every time, about 120 KB, 13 notifications covering the last four weeks. One table: a header row with the date, then a row per notification with a link to its page by `Id` and a link to its PDF. No circular numbers on the index. The RSS feed lists the last ten with the same links and dates.
- **RBI Master Direction page**: carries "Updated as on" with the date of the version it shows, and a link to the previous versions. Reading it nightly is enough to see a new version.
- **NPCI list**: the JSON endpoint takes `size`, so one request returns the whole year (29 items for 2026). Each item has an id, a title, a year label and `media`, a JSON string holding the file path, or null for a circular listed without a document. Titles write the number in at least six ways (`OC 242`, `OC No. 186A`, `OC 141 E`, `OC-229A_`, with or without a financial year, which then comes from the year label). One circular was listed twice under two ids, and non-circular items (a portal notice, the Consolidated Circular itself) are mixed in.
- **NPCI refused a user agent**: the first run's agent string got 403 "Access Denied" from NPCI's edge in under a second, for every request. The spike 1 agent and a plainer new one both got 200 minutes later. Which part of the string it disliked is not known; the reader uses the plainer one, and a 403 fails the run without a retry.
- Effect: the reader lists from these two sources as above, checks their shape every night, and keys RBI on `Id` and NPCI on number plus file path.

## Spike 6: SEBI, for the stock brokers master circular

Run on 2026-11-20 from GitHub-hosted runners: the listings and one circular page, a handful of requests five or more seconds apart, then the master circular PDF fetched once and kept in the private Actions cache and in R2.

- **Reaching the site**: the runner gets 200 from www.sebi.gov.in with the reader's user agent. robots.txt disallows only scripts and styles. The RSS feed is empty, so the reader uses the HTML listings.
- **Listings**: one listing for circulars and one for master circulars, 25 rows a page, newest first. A row is a date ("Nov 17, 2026"), a title and a link to the circular's page, whose name ends in a numeric id. Paging is an ajax form; the first page of each is enough for a nightly run. The reader keys a SEBI item on that id.
- **Circular page**: shows the PDF through an embedded viewer. The direct link to the PDF is also on the page; the reader takes that one, never the viewer's URL.
- **The baseline**: a 399-page PDF with a text layer. A covering letter with roman paragraphs, a table of contents laid out as a table, ten Parts with roman numerals and upper-case titles, 98 sections numbered through the document, dotted paragraphs to four levels printed with a trailing dot (15.3.2.1.), 44 annexures and an appendix of rescinded circulars that sits between two annexures. Footnotes are small-print "Reference: Circular ..." lines; their markers are raised digits of one to three characters, sometimes overlapping by a fraction of a point.
- **Ruled boxes are not tables**: most body text is drawn inside ruled boxes. pdfplumber reports each box as a table of one cell per row. The parser keeps a table only when at least a third of its rows have two or more filled cells; the rest is running text. With that, 82 real tables remain.
- **The body starts where Part I is followed by section 1 and then 1.1**, because the table of contents carries the same headings. Section numbers are checked against the table of contents (all 98 found, none beyond).
- **Cross-references wrap**: a line can start with "2.1.3 below" in the middle of a sentence. A number with no trailing dot followed by a lower-case word is not a paragraph, and a paragraph number is accepted only when it is the next in sequence.
- **Inner lists**: one section carries a numbered list of its own (1.1 to 2.5) that is not the circular's numbering; out-of-sequence numbers stay in the text of the paragraph they sit in, with a note.
- **Later circulars**: the one sampled (October 2026) cites no paragraph of the master circular. Many SEBI circulars stand alone until SEBI reissues the master circular, which renumbers sections.
- Effect: SEBI paragraph ids are "PART I", "15", "15.3.2.1", "Annexure-1" and "Appendix". An amendment that names paragraphs is entered as awaiting, as for RBI; a reissue of the master circular raises an alert and is loaded as a new baseline by hand, because its numbering is not the old one's.

## Spike 7: the next products' RBI Directions

Run on 2026-11-29 from GitHub-hosted runners, a handful of requests six seconds apart, with the engine's RBI parser as it stood and with a change under test.

- **Interest Rates on Advances and Credit Cards and Debit Cards** parse as the deposits Directions do and are loaded (loans and cards).
- **Credit Facilities** (875 units) does not pass the checks yet: several paragraphs restart their sub-numbering part-way (a second run of (1), (2) or (i), (ii) under the same paragraph), one list starts at (ii), the top level skips two numbers, and the text count is a few characters over. Parked until the payments Directions are in.
- **Payments Directions come in a second layout.** BBPS, e-mandate and authentication number their sections in heading lines ("4. Definitions"), with the content below as plain lines, lettered lines ("a." or "(a)", sometimes as heading lines themselves), roman lines ("i."), upper roman lines ("I.") and lists, and end with annexures. The old parser found no paragraphs in two of them and the wrong ones in the third. "i." is a letter in one list (after "h.") and a roman numeral in another, so it is read by what came before it.
- **Covering letters.** Two pages (BBPS, Domestic Money Transfer) open with the covering letter, whose own numbered paragraphs ("2.", "3.") collided with the Directions' numbering. The letter ends with a rule and the Directions' title printed again; everything before that second title is left out, after its number and date are read.
- **Domestic Money Transfer** is in the usual layout, apart from its repeal: one paragraph printed "I." under the last chapter heading. It is kept as a paragraph with that id.
- **Footnotes at the foot.** The headed Directions print their numbered footnotes after a rule at the end of the page, not under the paragraph; they are kept with the paragraph that carries the marker.
- Effect: with the second layout read only where the first numbered paragraph is a heading line, all four payments Directions pass the checks (23, 61, 32 and 34 units), and the deposits (both versions), advances, cards and Credit Facilities parses are identical to before, ids and text.
- **Credit Facilities, 2 Dec 2026.** Its restarts were the amendments printed in place. An updated version marks each amendment with a numbered superscript and square brackets round the new text, sometimes on lines of their own; the old parser took the numbered marker for one of the regulator's footnotes and so missed the marker after the bracket. Inserted paragraphs carry a letter suffix (5A, 60A-60M, 219A-219ZE) and inserted items one too ((ia), (iva)); the first definition was renumbered (ib), so no (i) is left. Besides: a paragraph number alone on its line ("4."), a numbered paragraph printed as a heading line, "(1)" heading lines that are sub-paragraphs in one chapter and section headings over numbered paragraphs in another, explanations whose lines restart at (1) or (i), bare romans under lettered lines, a section heading run into the next paragraph with a line break, and the amendment endnotes numbered rather than roman. With all of these read, it passes (963 units), and every other RBI parse keeps its ids and text; the cards Directions' endnotes, numbered too, are now tied to their paragraphs.
- **KYC, 2 Dec 2026.** Its current version (27 Nov 2026) is a web page like the others, so no PDF parser is needed; only the as-issued version is PDF-only. Three small differences: the title is a heading span inside a plain line, a lettered list runs past (h) to (i), and a paragraph inserted whole prints its amendment marker straight after its number, whose first digit matched the marker. With those read it passes (486 units).
- **SEBI mutual funds and depositories, 2 Dec 2026.** Neither master circular has parts: mutual funds (20 Mar 2026, 748 pages) is in 22 chapters, depositories (3 Dec 2024, 309 pages) in 4 sections, each with dotted paragraphs (to five levels in depositories), a few part headings inside chapters, annexures numbered with letters and roman sub-numbers (mutual funds) or two to one heading (depositories), the appendix before the annexures (mutual funds) or a "Schedule A" at the end (depositories). Depositories prints footnotes a point smaller than its body; mutual funds prints two running footers, one on the chapters and one on the annexures, neither on most pages. Mutual funds carries SEBI's 2026 numbering. With those read: 1,159 and 1,296 units, both pass; the stock brokers circular parses as before apart from six five-level paragraphs now split out.
- **Cyber and IT and Outsourcing, 5 Dec 2026.** RBI's Department of Supervision issued a set of Directions for commercial banks on 31 Jul 2026; two of them (Cybersecurity, Technology: Risk, Resilience and Assurance Framework, 413 units; Digital Payment Security Controls, 204 units) parse and pass as they stand, in the usual layout. The Managing Risks in Outsourcing Directions (28 Nov 2025) printed two things on one line: a paragraph's number and its first sub-paragraph ("45. (1) ..."), and a sub-paragraph's short lead-in and its first item ("(1) Example - 1: (i) ..."). Both are now split; it passes (315 units), and the other nine RBI parses keep their ids and text.

### Customer service and grievances (8 Dec 2026)

- **Three documents.** RBI's Responsible Business Conduct Directions for commercial banks (28 Nov 2025, as updated on 1 Oct 2026) gather the customer service rules: committees, branch service, display of information, customer liability in unauthorised electronic transactions, service charges, inclusion, drafts and cheques, deposit account conduct, lockers, nomination, deceased customers' claims, and conduct in lending (fair practices, key facts, penal charges, gold loans, microfinance, recovery agents). The Consumer Education and Protection Department issued its own Internal Ombudsman Directions for commercial banks on 14 Jan 2026, and the Integrated Ombudsman Scheme, 2026 on 16 Jan 2026 (in force 1 Jul 2026), the latter as a PDF only.
- **RBI refused the runner.** On 8 Dec 2026 RBI answered a GitHub runner with 418 for both Directions pages, by two different paths, three times over 25 minutes, though the nightly read its notifications index the day before. The owner saved the pages in a browser and they are kept as `by_hand` originals.
- **Parsing.** The Responsible Business Conduct Directions print fifteen paragraph numbers with no space after them ("13.The bank"); `rbi_html` takes such a number when it is the next one expected (835 units). The Internal Ombudsman Directions parse as they are (111). The Scheme needed a third PDF layout (150 units). All three pass the checks and keep every letter and digit.

## Spike 8: NEFT and RTGS, and NPCI's refusal

Run on 2026-12-05: a list-page read through a web fetcher, then one request per document and one per `robots.txt` from a GitHub-hosted runner, six seconds apart.

- **No Master Direction for NEFT or RTGS.** Neither RBI list of Master Directions (commercial banks, payment and settlement systems) has one. The rules are two rulebooks of RBI's payments department: the NEFT Procedural Guidelines (version 1.2, 26 Oct 2026) and the RTGS System Regulations (version 1.1, 13 May 2026). Each is revised in place, carries a version table instead of a circular number, and is published as a PDF only (the RTGS one also as a Word file). The Domestic Money Transfer Directions mention NEFT only as the channel for walk-in cash remittances.
- **RBI's PDF host shows programs a captcha.** Both PDFs came back from a runner as a 200 with an HTML verification page instead of the file, and the same to a web fetcher. So they are downloaded once by a person and kept in R2 (`by_hand`). The old beta site's copies now redirect to the home page.
- **Two layouts.** RTGS is in chapters ("Chapter - 4" on its own line, then 4.1, 4.1.1), with one clause number printed with a trailing dot and one run into the end of the previous sentence by the layout. NEFT is in sections ("6. Membership") with roman items and lettered items below them (6(ii)(a)), double letters below that, definitions lettered (a) to (z) with (i) among them as a letter and a roman list nested in one definition, and annexures whose heading line starts with a form code. Both parse with `regex_job.rbi_pdf`, pass the checks and keep every letter and digit: RTGS 183 units, NEFT 207.
- **NPCI refuses runners outright.** Since 29 Nov 2026 NPCI answers GitHub's runners 403 for every path, `robots.txt` included, and tells the web fetcher its pages are disallowed. NPCI also has no consolidated IMPS circular in public: only operating circulars. Decided the same day: NPCI's circulars are downloaded by the owner and drafted from an R2 inbox, and IMPS circulars are entered as standalone changes. (Out of date since 22 Dec 2026: NPCI issued Consolidated Circulars for IMPS on 31 Oct 2026 and for NACH on 1 Dec 2026, and both are loaded.)

## Spike 10: RBI's December 2026 AI papers

Run on 2026-12-17: one request per page from a GitHub-hosted runner, a few seconds apart, then a comparison of the parser before and after over every RBI original in R2, with no further request to RBI.

- **Guidance, not Directions.** RBI issued its Guidance on Regulatory Principles for Model Risk Management, 2026 on 3 Dec (a final version of a June draft; numbered only with a department reference) and its Guidance on Responsible Adoption of Artificial Intelligence in the Financial Sector, 2026 on 10 Dec (an RBI/2026-27 circular that calls itself voluntary). Both are web pages with the full text, so no PDF is needed, and RBI answered the runner for both that day.
- **The as-issued layout, with more shapes.** A glossary before paragraph 1, ten "Guidance" headings each over a one-cell summary box, part headings above them, "( 1)" with a space, first items on the paragraph number's own line, an annex after a rule below the signature, and numbered footnotes at the foot that are the regulator's text rather than amendment history. The parser takes each of these (khubli/regex#66); every Direction already loaded parses exactly as before.
- **No published updates to watch.** Neither paper has a Master Direction page with versions, so the baselines carry no `page`; a change would come as a new circular or guidance, which the reader lists.

## FIU-IND's site and its copy of the rules

Run on 2026-12-22 from a cloud container whose network allows the site: a handful of requests, six seconds apart, with the reader's own user agent, all answered except `robots.txt`, which returns a block page. A GitHub runner fetched the PDF the same day.

- **The rules, twice.** FIU-IND publishes the Prevention of Money-laundering (Maintenance of Records) Rules, 2005 as a web page and as a PDF. The web page is typed by hand, with misspellings and a rule missing; the PDF (25 pages, a text layer) is complete and carries the July 2024 amendment, the latest one found. It prints no version or date of its own.
- **Printed order is not number order.** One definition is printed after the next sub-rule, inserted sub-rules are numbered both (1-A) and (1A), and cross-references wrap to the start of a line looking like clauses. Position on the page settles each: 218 units, every letter and digit kept. An editor's note left in one clause is the file's own and stays.
- **Lists.** What's New and Downloads are plain HTML, with 44 documents between them; a document can be on one and not the other. Most are tenders, hiring notices, user guides and orders; the circulars for reporting entities are a few a year, mostly scans without a text layer, and often with no number.
- **Not covered.** The guidelines FIU-IND publishes itself are for virtual asset service providers and other non-bank entities. Neither list carries red-flag indicators for banks.

## RBI's regulatory reporting and foreign exchange documents

Run on 2026-12-22 from a cloud container whose network allows RBI's site: one request per page, about six seconds apart, all answered.

- **Two reporting Directions need nothing new.** Supervisory Returns (31 Jul 2026, 37 units) and Credit Information Reporting (as updated 1 Jul 2026, 149 units) for commercial banks are in the usual layout and pass as they stand.
- **Foreign exchange is a different family.** RBI's Master Directions under FEMA date from 2016 and are updated in place. Their numbering restarts in each Part and section, paragraph levels are dotted, lettered and roman in no fixed order, amendments are marked by numbered notes at the foot that mix history with explanation, and removed paragraphs keep their number. The usual parser found the wrong paragraphs or none, so they have a parser of their own (`regex_job.rbi_fema`), chosen by the FEMA number at the top of the page. It places a marker only when it is the next one expected; anything else stays as text.
- **What passes:** Liberalised Remittance Scheme (57 units), Other Remittance Facilities (76), Deposits and Accounts (245), Risk Management and Inter-Bank Dealings (294), Money Changing Activities (111), Money Transfer Service Scheme (78) and the Export and Import Regulations (88), each with every letter and digit kept. External Commercial Borrowings does not yet (a table comes before its first paragraph).
- **The list of Master Directions is not a list of what is in force.** RBI still lists its Master Directions on Export and on Import, but a circular of 16 Jan 2026 says both are superseded from 1 Oct 2026 by the Foreign Exchange Management (Export and Import of Goods and Services) Regulations, 2026. The Regulations are published as a notification, not on the Master Directions list, so they are the baseline and there is no versions page to watch.
- **Reporting under FEMA is a PDF only,** on the host that shows programs a captcha page, so it waits for a download by hand.
- **In force from.** These Master Directions carry their first issue date (2015 to 2017), not the date of the text shown, so the baseline's `valid_from` is the date of the last update.

## RBI's consolidated payments Directions

Run on 2026-12-27 from a cloud container whose network allows RBI's site: one request per page, at least six seconds apart, until RBI answered 418 to a request for one of the repealed circulars; nothing was asked after that.

- **A consolidation in progress.** Between 27 Nov and 24 Dec 2026 RBI's payments department issued Directions that repeal 61 of its circulars between the five read here: operational governance, customer protection, miscellaneous, card transactions, and cash at ATMs and point of sale terminals. None of them repeals a loaded baseline. The three of 24 Dec say a reference to a repealed circular now means the new Directions; the two of 27 Nov do not say so.
- **Two new layouts.** Three number paragraphs 5, 5.8, (a), (i), (A); the parser failed two of them on duplicate ids. One has sections lettered A to Q, in which the parser found no paragraph at all, and passed no check. The fifth passed with its lettered items buried in their section. With `rbi_payments` all five pass every check: 215, 49, 101, 110 and 45 units. The four payments baselines loaded before parse as they did.
- **Mostly not new rules.** Eight repealed circulars were compared, and their limits, deadlines and compensation carried over. RBI's site then answered 418, so the rest were not. An entry on a consolidation must say so: "none" in a Key numbers table's Before column was wrong.
- **RBI's own slips.** One paragraph refers to an 8.3 that does not exist; another gives the customer protection Directions a different title. Both are kept as published.
- **How two were missed.** The reader skips a notification whose title has none of an instance's configured words, and does not look again when words are added later. Two of the five were skipped that way.

## Reading an amendment's new text at issue

Run on 2026-12-28 from a GitHub-hosted runner: RBI's three 2026 deposit amendments, whose results are known, and the five amendments then waiting for RBI's updated versions. One request per page, six seconds apart, all answered. Spike 4 asked the model for the new text; this asked it only for the lines of the circular that hold it (`regex_job.provisional`), with code copying them.

- **Eight of eight.** Every changed paragraph of the three deposit amendments matched RBI's own next version, on the first ask. Spike 4 got seven of eight: the eighth restates a paragraph incompletely, and answering "a footnote is added" instead of "the paragraph is replaced" settles it.
- **All 172 paragraphs of the five waiting amendments placed,** none left over, no line dropped, no second ask. The model was Claude Sonnet through the command line; an answer took 3 to 19 seconds, since it holds numbers and not four pages of text.
- **RBI's own slip.** One amendment inserts definitions after a sub-paragraph the rulebook does not have. The model put them after the nearest one it does have, which is the only sensible place, and the ids and text are unaffected.
- **What it does not cover.** Annexes an amendment adds are not paragraphs of the baseline and stay out, as they do when RBI publishes. RBI publishes the versions these five wait for from 1 January 2027; the nightly run will say how each compares.
