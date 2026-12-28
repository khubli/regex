import assert from "node:assert/strict";
import { before, test } from "node:test";
import type { Db } from "../src/db.ts";
import { handle } from "../src/index.ts";
import { UNREAD, demoDb } from "./sqlite-d1.ts";

let db: Db;
let unread: Db;                 // before the fourth amendment's new text was read from its circular
before(() => { db = demoDb(); unread = demoDb(UNREAD); });

const TODAY = "2031-08-01";   // between the samples' amendments
async function get(path: string, today = TODAY, from = db) {
  const res = await handle(new Request("https://regex.test" + path), from, today);
  return { status: res.status, body: await res.text(), headers: res.headers };
}
const section = (body: string, heading: string) => body.split(new RegExp(`<h2[^>]*>${heading}`))[1]?.split("<h2")[0] ?? "";

test("circulars: the header's two sections, dates due in the next 90 days, one line per circular, restricted ones listed", async () => {
  const { status, body, headers } = await get("/");
  assert.equal(status, 200);
  assert.match(headers.get("content-security-policy")!, /default-src 'self'/);
  const nav = body.split('<nav class="nav__links"')[1].split("</nav>")[0];
  assert.deepEqual([...nav.matchAll(/class="nav__link"[^>]*>([^<]+)/g)].map((m) => m[1]), ["Circulars", "Products"]);
  assert.match(nav, /href="\/" aria-current="page">Circulars/);
  const head = body.split("</head>")[0];
  assert.ok(head.indexOf('<script src="/theme.js"></script>') >= 0 && head.indexOf("/theme.js") < head.indexOf("/styles.css"),
    "the saved theme is set before the stylesheet paints");
  assert.match(body, /<button class="theme-toggle" type="button" data-theme-toggle hidden aria-label="Switch to dark mode"/);
  assert.doesNotMatch(body, /class="hero|Products covered|id="asof"/);       // no pitch, no counts, no date picker
  const due = section(body, "Due by 30 Oct 2031");
  assert.match(due, /datetime="2031-08-15"[^]*?>Expires</);        // the moved expiry, not the original 30 Sep
  assert.match(due, /datetime="2031-09-01"[^]*?>Comply by</);
  assert.doesNotMatch(due, /30 Sep 2031|2031-09-30/);
  const latest = section(body, "Latest circulars");
  assert.ok(latest.indexOf("Third Amendment") < latest.indexOf("Mask payer handles"), "newest first");
  assert.match(latest, /data-regulator="npci" data-products="upi" data-sectors="banking"/);
  assert.match(latest, /data-products="term deposits" data-sectors="banking"/);
  assert.match(latest, /· Term deposits · /);                       // products named in the line, not as chips
  assert.doesNotMatch(latest, /chip product|chip role/);
  assert.match(latest, / · Issued \d+ \w+ 2031/);                     // the date says which date it is
  assert.match(latest, /<p class="meta who">Who must act: /);
  assert.match(latest, /data-status="upcoming" data-roles="[^"]+"/);
  assert.match(latest, /Not public<\/span><\/p>\n<h3>.*Operating circular 13/);
  const filters = body.split("<form class=\"filters\"")[1].split("</form>")[0];
  assert.match(body, /<details class="filter-box" data-filter-box open hidden>/);   // shown by the script; without it every row stays
  assert.match(filters, /<select name="status">/);
  assert.match(filters, /<select name="role">[^]*<option value="lantern banks">Lantern banks<\/option>/);
  assert.match(filters, /<option value="sebi">SEBI|<option value="rbi">RBI/);
  assert.match(filters, /<option value="term-deposits">Term deposits<\/option>/);
  assert.doesNotMatch(filters, /value="loans"/);                     // not covered yet
});

test("circulars with nothing due say so", async () => {
  const { body } = await get("/", "2040-01-01");
  assert.match(body, /<p class="empty" data-none>Nothing falls due between 1 Jan 2040 and 31 Mar 2040/);
});

test("products: the map by sector and suite, covered ones linked, the rest greyed out", async () => {
  const { status, body } = await get("/products");
  assert.equal(status, 200);
  assert.match(body, /class="nav__link" href="\/products" aria-current="page"/);
  assert.deepEqual([...body.matchAll(/<section class="sector" data-sector><h2>([^<]+)/g)].map((m) => m[1]),
    ["Banking", "Broking", "Wealth and asset management", "Across all sectors"]);
  for (const p of ["casa", "term-deposits", "upi"]) assert.match(body, new RegExp(`href="/products/${p}"`), p);
  assert.doesNotMatch(body, /href="\/products\/(deposits|loans|stock-broking)"/);   // stock broking has no sample
  assert.match(body, /<li class="leaf off" data-name="loans" title="Not covered yet"><span>Loans<\/span><\/li>/);
  // amber counts the changes still to come; UPI's one circular is long in force, so it shows no count
  assert.match(body, /<h3>Payments<\/h3><ul class="leaves"><li class="leaf"[^>]*><a href="\/products\/upi">UPI<\/a><\/li>/);
  assert.match(body, /<li class="leaf off" data-name="neft" title="Not covered yet">/);
  // a suite with one product is one card, named by its product; finding "deposits" still finds it
  assert.match(body, /data-suite data-name="deposits"><ul class="leaves"><li class="leaf" data-name="deposits \/ term deposits"><a href="\/products\/term-deposits">Term deposits<\/a><span class="leaf-coming">2 coming<\/span>/);
  assert.doesNotMatch(body, /<h3>Deposits<\/h3>/);
  assert.match(body, /data-find hidden/);
});

test("the old deposits address goes to the map", async () => {
  const res = await handle(new Request("https://regex.test/products/deposits"), db, TODAY);
  assert.equal(res.status, 301);
  assert.equal(res.headers.get("location"), "/products");
});

test("product page: what is changing first, then the rules by topic, housekeeping last", async () => {
  const { status, body } = await get("/products/term-deposits");
  assert.equal(status, 200);
  assert.match(body, /<p class="crumbs"><a href="\/products">Products<\/a> <span>\/<\/span> Banking <span>\/<\/span> Deposits<\/p>/);
  assert.match(body, /Rules from RBI: Central Bank of Meridia/);
  assert.ok(body.indexOf("What's changing") < body.indexOf("Rules by topic"), "changes first");
  assert.doesNotMatch(body, /class="product-changes"/);
  const topics = section(body, "Rules by topic");
  for (const t of ["general", "interest-rates", "penalties", "disclosures", "conduct", "repeal"])
    assert.match(topics, new RegExp(`href="/products/term-deposits/${t}"`), t);
  assert.doesNotMatch(topics, /who-may-open-an-account/);           // CASA only
  assert.match(topics, /Interest rates<\/a><\/h3><span class="small">\d+ paragraphs<\/span><span class="note note-coming">Change on the way/);
  assert.match(topics, /Disclosures<\/a>\n<span class="small">2 paragraphs<\/span>\n<span class="note note-coming">Change on the way/);
  assert.doesNotMatch(body, /class="para /);                           // the regulator's text is on the topic pages
  // a jump list in page order; repeal is about the document, so it comes last, under its own heading
  const jump = topics.split('<nav class="jump"')[1].split("</nav>")[0];
  assert.deepEqual([...jump.matchAll(/href="#t-([^"]+)"/g)].map((m) => m[1]),
    ["interest-rates", "penalties", "general", "disclosures", "conduct", "repeal"]);
  assert.match(jump, /href="#t-disclosures" class="coming"/);
  assert.match(topics, /<h3 class="more-h">Scope, definitions and repeal<\/h3>[^]*id="t-repeal"/);
  assert.ok(topics.indexOf('id="t-conduct"') < topics.indexOf('id="t-repeal"'));
});

test("what's changing: still to come soonest first with comply-by and who must act, then changes since a date", async () => {
  const changing = section((await get("/products/term-deposits")).body, "What's changing");
  const [ahead, since] = changing.split('<h3 class="changing-h">Changed since');
  assert.deepEqual([...ahead.matchAll(/href="\/changes\/([^"]+)"/g)].map((m) => m[1]),
    ["meridia-jars-second-amendment-2031", "meridia-jars-fourth-amendment-2031"]);
  assert.match(ahead, /<b>Comply by 1 Sep 2031<\/b> <span class="rel">in 31 days<\/span> · Issued 10 Jul 2031/);
  assert.match(ahead, /RBI CBM\/DOR\/2031-32\/77 · Who must act: Lantern banks/);
  assert.match(ahead, /<a class="topic-link" href="\/products\/term-deposits\/interest-rates">Interest rates<\/a><a class="topic-link" href="\/products\/term-deposits\/disclosures">Disclosures<\/a>/);
  // 90 days back by default, newest first; the date can be changed
  assert.match(since, /^ 3 May 2031<\/h3>/);
  assert.match(since, /<input type="date" name="since" value="2031-05-03" max="2031-08-01">/);
  assert.deepEqual([...since.matchAll(/href="\/changes\/([^"]+)"/g)].map((m) => m[1]),
    ["meridia-jars-third-amendment-2031", "meridia-jars-amendment-2031"]);
  assert.match(since, /<b>Took effect 1 Jun 2031<\/b> · Issued 28 May 2031/);
  assert.match(changing, /<a href="\/\?product=term-deposits">All 4 circulars for Term deposits<\/a>/);

  const later = section((await get("/products/term-deposits?since=2031-07-15")).body, "What's changing").split('<h3 class="changing-h">Changed since')[1];
  assert.deepEqual([...later.matchAll(/href="\/changes\/([^"]+)"/g)].map((m) => m[1]), ["meridia-jars-third-amendment-2031"]);
  for (const bad of ["nonsense", "2040-01-01"])
    assert.match((await get(`/products/term-deposits?since=${bad}`)).body, /Changed since 3 May 2031/, bad);
  const none = section((await get("/products/term-deposits?since=2031-07-25")).body, "What's changing");
  assert.match(none, /<p class="empty">Nothing else issued since 25 Jul 2031\.<\/p>/);
});

test("what's changing on CASA: a change to a paragraph CASA shares counts, though it is tagged with term deposits only", async () => {
  const changing = section((await get("/products/casa")).body, "What's changing");
  assert.match(changing, /href="\/changes\/meridia-jars-second-amendment-2031"/);
  assert.match(changing, /<a class="topic-link" href="\/products\/casa\/disclosures">Disclosures<\/a>/);
  assert.doesNotMatch(changing, /meridia-jars-third-amendment-2031/);   // 5(3) is term deposits only
  assert.doesNotMatch(changing, /\?product=casa/);                       // the Circulars filter would show none
  const upi = section((await get("/products/upi")).body, "What's changing");
  assert.match(upi, /Nothing still to come for UPI\./);
  assert.match(upi, /<a href="\/\?product=upi">All 1 circular for UPI<\/a>/);
});

test("an RBI amendment awaiting RBI's updated text flags its topic and paragraphs before and after it takes effect", async () => {
  const before = (await get("/products/term-deposits/disclosures", TODAY, unread)).body;
  const p42 = before.split(">4(2)</a>")[1].split("</article>")[0];
  assert.match(p42, /Changes on 1 Oct 2031: <a href="\/changes\/meridia-jars-fourth-amendment-2031">[^<]+<\/a>\. The regulator has not published the new text yet\./);
  const after = (await get("/products/term-deposits/disclosures", "2031-10-02", unread)).body;
  assert.match(after.split(">4(2)</a>")[1].split("</article>")[0],
    /Changed from 1 Oct 2031 by <a href="\/changes\/meridia-jars-fourth-amendment-2031">[^<]+<\/a>\. The text here is the old one/);
  assert.match(after, /<a href="\/products\/term-deposits\/disclosures" class="coming" aria-current="page">/);
  // the topic page's own list puts repeal last too
  const toc = before.split('<nav class="toc"')[1].split("</nav>")[0];
  assert.match(toc, /\/repeal"[^>]*><span>Repeal<\/span><span class="n">\d+<\/span><\/a>$/);
});

test("product page opens with Regex's summary: its words, each line citing paragraphs, labelled, out of date when one changed", async () => {
  const page = (await get("/products/term-deposits")).body;
  assert.match(page.split("</div>")[0] + page.split('<div class="page-head">')[1].split("What's changing")[0],
    /<p class="ai-notice">.*<span>Every topic summary on this page is AI-drafted from the regulator's paragraphs and checked by code, not yet by a person\./);
  const term = section(page, "Rules by topic");
  assert.match(term, /in Regex's words: a summary, not the regulator's text/);
  const rates = term.split('id="t-interest-rates"')[1].split("</article>")[0];
  // collapsed to its first line; the rest one tap away, the out-of-date count on the toggle
  assert.match(rates, /<ul class="brief-lines"><li><span>A term jar runs for at least seven days[^<]*<\/span>\n<span class="brief-cites"><a class="pid" href="\/paragraphs\/\d+"[^>]*>5\(1\)<\/a><a class="pid" href="\/paragraphs\/\d+"[^>]*>5\(2\)\(i\)<\/a><\/span><\/li><\/ul>\n<details class="brief-more"><summary>3 more lines <span class="note note-coming">1 out of date<\/span><\/summary>/);
  // written against 5(3) as the June amendment left it; the July amendment has replaced it since
  assert.match(rates, /<li class="stale"><span>Jars held by people living abroad[^]*?5\(3\)<\/a><\/span><span class="note note-coming">Out of date/);
  assert.equal((rates.match(/class="stale"/g) ?? []).length, 1);
  assert.doesNotMatch(rates, /brief-by/);                                  // said once, at the top
  assert.match(term, /<h3 class="more-h">More topics<\/h3>[^]*href="\/products\/term-deposits\/general"/);
  assert.doesNotMatch(term.split("More topics")[0].split("</nav>")[1], /t-general/);   // no summary, so not a block

  const casaPage = (await get("/products/casa")).body;
  assert.match(casaPage, /<span>1 of 3 topic summaries on this page is AI-drafted/);
  const casa = section(casaPage, "Rules by topic");
  assert.match(casa.split('id="t-interest-rates"')[1].split("</article>")[0], /Written by a person\./);
  assert.match(casa.split('id="t-who-may-open-an-account"')[1].split("</article>")[0], /AI-drafted, then corrected by a person\./);
  assert.doesNotMatch(casa, /class="stale"/);
  // 4(2) is replaced on 1 September 2031: the line written against the old text goes out of date that day
  const later = section((await get("/products/casa", "2031-09-02")).body, "Rules by topic");
  assert.match(later.split('id="t-disclosures"')[1].split("</article>")[0], /<li class="stale"><span>Rates on offer must be the same at every branch/);

  const upi = (await get("/products/upi")).body;
  assert.match(upi, /id="t-settlement"/);
});

test("a topic page shows the topic's summary above the regulator's text", async () => {
  const body = (await get("/products/term-deposits/penalties")).body;
  const brief = body.split('class="card brief in-brief"')[1].split("</div>")[0];
  assert.match(brief, /In brief, in Regex's words/);
  assert.match(brief, /closing a term jar early/);
  assert.ok(body.indexOf("in-brief") < body.indexOf('class="para '), "summary first, then the regulator's text");
  assert.doesNotMatch((await get("/products/term-deposits/general")).body, /in-brief/);
});

test("a topic page holds the regulator's text for one topic, with what changed and what is coming", async () => {
  const { status, body } = await get("/products/term-deposits/interest-rates");
  assert.equal(status, 200);
  assert.match(body, /<h1>Interest rates<\/h1>/);
  assert.match(body, /class="pid" href="\/paragraphs\/\d+"[^>]*>5\(3\)<\/a>/);
  assert.match(body, /Changed by <a href="\/changes\/meridia-jars-third-amendment-2031">/);
  const insert = body.split(">5(2)(iii)</a>")[1].split("</article>")[0];
  assert.doesNotMatch(insert, /class="text"/, "an insert that is not in force yet is only announced");
  assert.match(insert, /Added on 1 Sep 2031: <a href="\/changes\/meridia-jars-second-amendment-2031">/);
  assert.match(body, /<a href="\/products\/term-deposits\/interest-rates" class="coming" aria-current="page">/);
  assert.doesNotMatch(body, /chip scope/);
  assert.equal((await get("/products/term-deposits/who-may-open-an-account")).status, 404);
});

test("a paragraph for both deposit products shows on both; one for CASA only, on CASA only", async () => {
  const casa = (await get("/products/casa")).body;
  assert.match(section(casa, "Rules by topic"), /href="\/products\/casa\/who-may-open-an-account"/);
  assert.match(section(casa, "Rules by topic"), /href="\/products\/casa\/interest-rates"/);
  const rates = (await get("/products/casa/interest-rates")).body;
  assert.match(rates, />4\(4\)<\/a>/);                             // for both
  assert.doesNotMatch(rates, />5\(3\)<\/a>/);                       // term deposits only
});

test("the UPI page holds the Tidepay circular and its standalone change", async () => {
  const { body } = await get("/products/upi");
  assert.match(body, /href="\/products\/upi\/settlement"/);
  assert.doesNotMatch(body, /meridia/);
  assert.match(body, /Payments<\/p>/);
});

test("change detail: fields, old and new text side by side, interpretation kept apart, source", async () => {
  const { status, body } = await get("/changes/meridia-jars-second-amendment-2031");
  assert.equal(status, 200);
  assert.match(body, /status-upcoming/);
  assert.match(body, /Hand-written entry/);
  assert.match(body, /<dt>Comments until<\/dt><dd>20 May 2031/);
  assert.match(body, /<dt>Depends on<\/dt><dd>Lantern Banks \(Liquidity\) Directions, 2031/);
  assert.match(body, /chip role">Lantern banks/);
  const old = section(body, "Old and new text");
  assert.match(old, /<ins>/);
  assert.match(old, /Not in the document before this change/);    // 5(2)(iii) is an insert
  const what = section(body, "What changed");
  assert.match(what, /<a class="cite" href="\/paragraphs\/\d+">4\(2\)<\/a>/);
  const impact = section(body, "System impact");
  assert.match(impact, /Interpretation: Regex's reading/);
  assert.ok(body.indexOf("<h2>What changed") < body.indexOf("<h2>System impact"));
  assert.doesNotMatch(what, /Interpretation/);
  assert.match(body, /href="https:\/\/example.invalid\/cbm\/77" rel="noopener">regulator(&#39;|')s original/);
  assert.match(body, /<p class="crumbs"><a href="\/">Circulars<\/a><\/p>/);
  assert.match(section(body, "Products"), /<a class="chip product" href="\/products\/term-deposits\/interest-rates">Term deposits · interest rates<\/a>/);   // the topic it touches
  assert.equal((await get("/products/term-deposits/interest-rates")).status, 200);
});

test("a footnote-only change compares the footnotes, and a moved expiry names who moved it", async () => {
  const { body } = await get("/changes/meridia-jars-amendment-2031");
  assert.match(body, /Footnote replaced by clause 2\(i\) of this circular/);
  assert.match(body, /<span class="small">Footnotes<\/span>/);
  assert.match(body, /15 Aug 2031 <span class="small">\(moved by <a href="\/changes\/meridia-jars-third-amendment-2031">/);
});

test("a standalone circular has no paragraphs and says the circular is the source", async () => {
  const { body } = await get("/changes/tidepay-oc-12");
  assert.match(body, /A standalone circular: the circular as a whole is the source/);
  assert.match(body, /Refers to: Tidepay Consolidated Circular/);
  assert.doesNotMatch(body, /<h2>Old and new text/);
});

test("an entry on a loaded rulebook's own issue says its text is held in full", async () => {
  const own = demoDb("UPDATE change SET document_id = (SELECT id FROM document WHERE type = 'baseline' ORDER BY id LIMIT 1) WHERE slug = 'tidepay-oc-12'");
  const body = await (await handle(new Request("https://regex.test/changes/tidepay-oc-12"), own, TODAY)).text();
  assert.match(body, /No paragraph of another rulebook\. Regex holds these Directions in full/);
  assert.doesNotMatch(body, /A standalone circular/);
});

test("paragraph page lists every version, the one in force marked", async () => {
  const deposits = (await get("/products/term-deposits/disclosures")).body;
  const id = deposits.match(/href="\/paragraphs\/(\d+)"[^>]*>4\(2\)</)![1];
  const { body } = await get(`/paragraphs/${id}`);
  assert.equal((body.match(/<article class="version/g) ?? []).length, 3);
  assert.match(body, /1 Sep 2031 to 1 Oct 2031[\s\S]*not yet in force[\s\S]*Introduced by/);
  // the newest was read from its circular, and says so
  assert.match(body, /1 Oct 2031 onwards[\s\S]*verify-provisional">Provisional: read from the circular[\s\S]*1 Sep 2031 to/);
  assert.match(body, /<article class="version current">[\s\S]*As issued in CBM\/DOR\/2031-32\/41/);
  // the way back: the product and topic the map puts it under
  assert.match(body, /<p class="crumbs"><a href="\/products">Products<\/a> <span>\/<\/span> <a href="\/products\/casa">CASA<\/a> <span>\/<\/span> <a href="\/products\/casa\/disclosures#p-\d+">Disclosures<\/a><\/p>/);
  assert.match(body, /In Regex's map under <a href="\/products\/casa\/disclosures#p-\d+">CASA · disclosures<\/a>, <a href="\/products\/term-deposits\/disclosures#p-\d+">Term deposits · disclosures<\/a>/);
});

test("a later today changes what is in force, and an ?on= date is ignored", async () => {
  const { body } = await get("/products/term-deposits/interest-rates", "2031-09-02");
  assert.match(body, /href="\/changes\/meridia-jars-second-amendment-2031"/);
  assert.match(body, />5\(2\)\(iii\)<\/a>\n<div class="body"><div class="text">/);
  assert.match(body, /in force on 2 Sep 2031/);
  const old = (await get("/products/term-deposits/interest-rates?on=2031-09-02")).body;
  assert.doesNotMatch(old, /Showing the rules as on|\?on=/);
  assert.doesNotMatch(old, /in force on 2 Sep 2031/);
});

test("unknown pages are 404s", async () => {
  for (const path of ["/products/loans", "/products/nope", "/products/upi/nope", "/changes/nope", "/paragraphs/99999", "/paragraphs/x", "/elsewhere"])
    assert.equal((await get(path)).status, 404, path);
  assert.equal((await handle(new Request("https://regex.test/", { method: "POST" }), db, TODAY)).status, 405);
});

test("an AI-drafted amendment says so, lists the paragraphs awaiting the regulator's version, and links a correction", async () => {
  const res = await handle(new Request("https://regex.test/changes/meridia-jars-fourth-amendment-2031"), unread, TODAY,
    "https://example.invalid/report?title=Correction:+{slug}");
  const body = await res.text();
  assert.equal(res.status, 200);
  assert.match(body, /AI-drafted entry/);
  assert.match(body, /class="provenance ai"[^]*?AI-drafted\.<\/strong>[^]*?fake-1, prompt draft-entry-v1/);
  assert.match(body, /href="https:\/\/example.invalid\/report\?title=Correction:\+meridia-jars-fourth-amendment-2031"/);
  const amends = section(body, "Amends");
  assert.match(amends, /<a class="cite" href="\/paragraphs\/\d+">4\(2\)<\/a> Replaced by clause 2 of this circular, from 1 Oct 2031/);
  assert.match(amends, /5\(4\)<\/a> Footnote replaced by clause 3 of this circular/);
  assert.match(amends, /updated text is not published yet/);
  assert.doesNotMatch(body, /<h2>Old and new text/);
  assert.match(section(body, "What changed"), /<a class="cite" href="\/paragraphs\/\d+">4\(2\)<\/a>/);
});

test("an amendment read at issue shows old and new text, marked provisional once, until the regulator publishes its version", async () => {
  const { body } = await get("/changes/meridia-jars-fourth-amendment-2031");
  const both = section(body, "Old and new text");
  assert.equal((both.match(/verify-provisional/g) ?? []).length, 1);
  assert.match(both, /<strong>Provisional\.<\/strong> The new text is copied from the circular\. RBI has not published its updated version/);
  assert.match(both, />4\(2\)<\/a>[^]*Before[^]*After, from 1 Oct 2031[^]*<ins>[^]*first screen/);
  assert.match(both, />5\(4\)<\/a>[^]*Footnotes[^]*<ins>/);
  const amends = section(body, "Amends");
  assert.match(amends, /4\(2\)<\/a> Replaced by clause 2 of this circular, from 1 Oct 2031/);
  assert.doesNotMatch(amends, /not published yet/);
  // the topic page: the change to come says its text is provisional; once in force, the paragraph does
  const p42 = (b: string) => b.split(">4(2)</a>")[1].split("</article>")[0];
  assert.match(p42((await get("/products/term-deposits/disclosures")).body),
    /Changes on 1 Oct 2031: <a href="\/changes\/meridia-jars-fourth-amendment-2031">[^<]+<\/a>\. The new text there is provisional\./);
  const after = p42((await get("/products/term-deposits/disclosures", "2031-10-02")).body);
  assert.match(after, /first screen[^]*Changed by <a href="\/changes\/meridia-jars-fourth[^]*verify-provisional/);
  assert.doesNotMatch(after, /The text here is the old one/);
});

test("a paragraph an amendment removes ahead of the regulator's version says from when; one left unread is named", async () => {
  const own = demoDb(`UPDATE paragraph_version SET valid_to = '2031-10-01' WHERE id = (SELECT version_before FROM change_paragraph
      WHERE version_after = (SELECT MAX(id) FROM paragraph_version WHERE verify_state = 'provisional'));
    CREATE TEMP TABLE gone AS SELECT MAX(id) AS id FROM paragraph_version WHERE verify_state = 'provisional';
    UPDATE change_paragraph SET operation = 'delete', scope = 'paragraph', version_after = NULL WHERE version_after = (SELECT id FROM gone);
    DELETE FROM paragraph_version WHERE id = (SELECT id FROM gone)`);
  const { body } = await get("/changes/meridia-jars-fourth-amendment-2031", TODAY, own);
  const both = section(body, "Old and new text");
  assert.match(both, /Removed by this change from 1 Oct 2031\./);
  assert.equal((both.match(/verify-provisional/g) ?? []).length, 1);
  const id = both.match(/href="\/paragraphs\/(\d+)">5\(4\)</)![1];
  assert.match((await get(`/paragraphs/${id}`, TODAY, own)).body, /To be removed by <a href="\/changes\/meridia-jars-fourth-amendment-2031">/);
  const part = demoDb(`CREATE TEMP TABLE x AS SELECT version_after AS a, version_before AS b FROM change_paragraph
      WHERE version_after = (SELECT MAX(id) FROM paragraph_version WHERE verify_state = 'provisional');
    DELETE FROM change_paragraph WHERE version_after = (SELECT a FROM x); DELETE FROM paragraph_version WHERE id = (SELECT a FROM x);
    UPDATE paragraph_version SET valid_to = NULL WHERE id = (SELECT b FROM x)`);
  const half = (await get("/changes/meridia-jars-fourth-amendment-2031", TODAY, part)).body;
  assert.match(section(half, "Amends"), /verify-awaiting">5\(4\): the new text could not be read from the circular with certainty/);
});

test("paragraphs a change will add are one line on the topic page until they are in force", async () => {
  const own = demoDb(`INSERT INTO paragraph (document_id, para_id, parent_id, level, position, heading, marker_source)
      SELECT p.document_id, '4(2' || x.n || ')', p.parent_id, p.level, 1000 + x.k, p.heading, 'printed' FROM paragraph p,
        (SELECT 'A' AS n, 1 AS k UNION ALL SELECT 'B', 2 UNION ALL SELECT 'C', 3) x
      WHERE p.para_id = '4(2)' AND p.document_id = (SELECT id FROM document WHERE circular_number = 'CBM/DOR/2031-32/41');
    INSERT INTO topic_map SELECT m.document_id, p.para_id, m.product_id, m.topic_id FROM topic_map m JOIN paragraph p
      ON p.document_id = m.document_id AND p.position > 1000 WHERE m.para_id = '4(2)';
    INSERT INTO paragraph_version (paragraph_id, text, tables, footnotes, content_hash, valid_from, introduced_by, origin, verify_state)
      SELECT p.id, 'New jar rule.', '[]', '[]', 'x' || p.id, '2031-10-01', p.document_id, 'extracted', 'provisional' FROM paragraph p WHERE p.position > 1000;
    INSERT INTO change_paragraph (change_id, paragraph_id, version_before, version_after, operation, scope)
      SELECT (SELECT id FROM change WHERE slug = 'meridia-jars-fourth-amendment-2031'), v.paragraph_id, NULL, v.id, 'insert', 'paragraph'
      FROM paragraph_version v WHERE v.text = 'New jar rule.'`);
  const early = (await get("/products/casa/disclosures", TODAY, own)).body;
  assert.match(early, /<span class="pid">4\(2A\) to 4\(2C\)<\/span>[^]*Added on 1 Oct 2031: <a[^]*3 new paragraphs: <a id="p-\d+" href="\/paragraphs\/\d+">4\(2A\)<\/a>, /);
  const later = (await get("/products/casa/disclosures", "2031-10-02", own)).body;
  assert.doesNotMatch(later, /new paragraphs:/);
  assert.equal((later.match(/New jar rule\./g) ?? []).length, 3);
});

test("a long list of changed paragraphs folds all but the first ten away", async () => {
  const own = demoDb(`INSERT INTO change_paragraph (change_id, paragraph_id, version_before, version_after, operation, scope)
    SELECT (SELECT id FROM change WHERE slug = 'meridia-jars-fourth-amendment-2031'), p.id, NULL, v.id, 'insert', 'paragraph'
    FROM paragraph p JOIN paragraph_version v ON v.paragraph_id = p.id AND v.valid_to IS NULL AND v.text <> ''
    WHERE v.verify_state <> 'provisional' ORDER BY p.id LIMIT 12`);
  const both = section((await get("/changes/meridia-jars-fourth-amendment-2031", TODAY, own)).body, "Old and new text");
  const [open, folded] = both.split('<details class="more-paras">');
  assert.equal((open.match(/class="change-para"/g) ?? []).length, 10);
  assert.equal((folded.match(/class="change-para"/g) ?? []).length, 4);
  assert.match(folded, /<summary>Show the other 4 paragraphs, /);
  assert.ok((both.match(/verify-provisional/g) ?? []).length >= 2, "mixed: each provisional paragraph says so itself");
});

test("without a corrections address no correction link is shown", async () => {
  const { body } = await get("/changes/meridia-jars-fourth-amendment-2031");
  assert.doesNotMatch(body, /Report a correction/);
  const hand = await handle(new Request("https://regex.test/changes/tidepay-oc-12"), db, TODAY, "https://example.invalid/r/{slug}");
  assert.match(await hand.text(), /Hand-written entry\. <a href="https:\/\/example.invalid\/r\/tidepay-oc-12"/);
});

test("the footer says it is not legal advice", async () => {
  assert.match((await get("/")).body, /Not legal or compliance advice/);
});

test("every page's header has a search box that opens /search", async () => {
  for (const path of ["/", "/products", "/changes/tidepay-oc-12"]) {
    const { body } = await get(path);
    const form = body.split('<form class="nav__search"')[1]?.split("</form>")[0] ?? "";
    assert.match(form, /action="\/search" role="search"/, path);
    assert.match(form, /<input id="nav-q" type="search" name="q"/, path);
    assert.match(form, /<button type="submit" aria-label="Search"/, path);
  }
});

test("search with no words shows the box, focused, and no results", async () => {
  for (const path of ["/search", "/search?q=", "/search?q=%20%20"]) {
    const { status, body } = await get(path);
    assert.equal(status, 200);
    assert.match(body, /<title>Search · Regex<\/title>/);
    assert.match(body, /<input id="q" type="search" name="q" value="" [^>]*autofocus>/);
    assert.doesNotMatch(body, /id="changes-h"|id="rules-h"|class="empty"/);
  }
});

test("search finds change entries and the paragraphs in force today, with the words marked", async () => {
  const { status, body } = await get("/search?q=Website");
  assert.equal(status, 200);
  assert.match(body, /<title>Website · Search · Regex<\/title>/);
  assert.match(body, /value="Website"/);
  assert.match(body, /2 change entries · 1 paragraph for "Website"/);
  const changes = section(body, "Change entries");
  assert.ok(changes.indexOf("fourth-amendment") < changes.indexOf("second-amendment"), "newest first");
  assert.match(changes, /first screen of the <mark>website<\/mark><\/a>/);
  assert.match(changes, /<p class="hit-text">Rates must be shown on the bank&#39;s <mark>website<\/mark>/);
  const rules = section(body, "Rules in force today");
  assert.match(rules, /CBM\/DOR\/2031-32\/41/);
  assert.match(rules, /<a class="pid" href="\/paragraphs\/\d+"[^>]*>2<\/a>/);
  assert.match(rules, /href="\/products\/casa\/general#p-\d+">CASA · General</);
  assert.doesNotMatch(rules, />4\(2\)</);                        // its website wording starts 1 Sep 2031, not in force yet
  const later = await get("/search?q=website", "2031-09-02");
  assert.match(section(later.body, "Rules in force today"), />4\(2\)</);
});

test("search matches every word, a circular's number, and product and topic names", async () => {
  const both = section((await get("/search?q=branch%20rate")).body, "Change entries");
  assert.match(both, /second-amendment/);
  assert.doesNotMatch(both, /fourth-amendment/);                 // has "rate" but not "branch"
  const number = (await get("/search?q=CBM%2FDOR%2F2031-32%2F77")).body;
  assert.match(number, /1 change entry for/);
  assert.match(number, /<mark>CBM\/DOR\/2031-32\/77<\/mark>/);
  const places = section((await get("/search?q=interest%20rates")).body, "Products and topics");
  assert.match(places, /href="\/products\/casa\/interest-rates">CASA <span>·<\/span> <mark>Interest<\/mark> <mark>rates<\/mark>/);
  assert.match(places, /href="\/products\/term-deposits\/interest-rates"/);
  const upi = section((await get("/search?q=upi")).body, "Products and topics");
  assert.match(upi, /href="\/products\/upi"><mark>UPI<\/mark><\/a>/);
});

test("search with no match says so, and the words are escaped", async () => {
  const { body } = await get("/search?q=%3Cscript%3Ezzz");
  assert.match(body, /<p class="empty">Nothing holds every word of "&lt;script&gt;zzz"/);
  assert.doesNotMatch(body, /<script>zzz/);
});

test("search never quotes a restricted circular", async () => {
  const { body } = await get("/search?q=Operating%20circular%2013");
  assert.doesNotMatch(body, /Operating circular 13<\/a>|OC-13/);
});

test("a product with no rulebook loaded lists its circulars instead of rules by topic", async () => {
  const own = demoDb(`INSERT INTO change_product (change_id, product_id) SELECT c.id, p.id FROM change c, product p
    WHERE c.slug = 'tidepay-oc-12' AND p.name = 'imps'`);
  const page = async (path: string) => (await handle(new Request("https://regex.test" + path), own, TODAY)).text();
  const old = await page("/products/imps?since=2031-08-01");
  assert.match(section(old, "Earlier circulars"), /href="\/changes\/tidepay-oc-12"/);
  assert.match(section(old, "Earlier circulars"), /no consolidated rulebook for IMPS/);
  assert.doesNotMatch(old, /Rules by topic/);
  const recent = await page("/products/imps?since=2026-01-01");
  assert.match(section(recent, "What's changing"), /tidepay-oc-12/);
  assert.doesNotMatch(section(recent, "Earlier circulars"), /tidepay-oc-12/);   // listed once
  assert.match((await get("/products/upi")).body, /Rules by topic/);
});
