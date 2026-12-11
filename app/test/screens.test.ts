import assert from "node:assert/strict";
import { before, test } from "node:test";
import type { Db } from "../src/db.ts";
import { handle } from "../src/index.ts";
import { demoDb } from "./sqlite-d1.ts";

let db: Db;
before(() => { db = demoDb(); });

const TODAY = "2031-08-01";   // between the samples' amendments
async function get(path: string, today = TODAY) {
  const res = await handle(new Request("https://regex.test" + path), db, today);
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
  assert.match(body, /<h3>Payments<\/h3><ul class="leaves"><li class="leaf"[^>]*><a href="\/products\/upi">UPI<\/a><span class="small">1 change/);
  assert.match(body, /<li class="leaf off" data-name="neft" title="Not covered yet">/);
  // a suite with one product is one card named after the suite, linking to the product
  assert.match(body, /data-suite data-name="deposits"><ul class="leaves"><li class="leaf" data-name="deposits \/ term deposits"><a href="\/products\/term-deposits">Deposits<\/a><span class="small">\d+ changes?<\/span>/);
  assert.doesNotMatch(body, /<h3>Deposits<\/h3>/);
  assert.match(body, /data-find hidden/);
});

test("the old deposits address goes to the map", async () => {
  const res = await handle(new Request("https://regex.test/products/deposits"), db, TODAY);
  assert.equal(res.status, 301);
  assert.equal(res.headers.get("location"), "/products");
});

test("product page: where the rules stand today, a topic per block; the history is under Circulars", async () => {
  const { status, body } = await get("/products/term-deposits");
  assert.equal(status, 200);
  assert.match(body, /<p class="crumbs"><a href="\/products">Products<\/a> <span>\/<\/span> Banking <span>\/<\/span> Deposits<\/p>/);
  assert.match(body, /Rules from RBI: Central Bank of Meridia/);
  assert.doesNotMatch(body, /href="\/changes\//);                     // no list of changes here
  assert.match(body, /<span class="note note-coming">2 changes coming<\/span> · <a href="\/\?product=term-deposits">4 circulars for Term deposits<\/a>/);
  const topics = section(body, "Rules by topic");
  for (const t of ["general", "interest-rates", "penalties", "disclosures", "conduct", "repeal"])
    assert.match(topics, new RegExp(`href="/products/term-deposits/${t}"`), t);
  assert.doesNotMatch(topics, /who-may-open-an-account/);           // CASA only
  assert.match(topics, /Interest rates<\/a><\/h3><span class="small">\d+ paragraphs<\/span><span class="note note-coming">Change on the way/);
  assert.match(topics, /Disclosures<\/a>\n<span class="small">2 paragraphs<\/span>\n<span class="note note-coming">Change on the way/);
  assert.doesNotMatch(body, /class="para /);                           // the regulator's text is on the topic pages
});

test("product page opens with Regex's summary: its words, each line citing paragraphs, labelled, out of date when one changed", async () => {
  const term = section((await get("/products/term-deposits")).body, "Rules by topic");
  assert.match(term, /in Regex's words: a summary, not the regulator's text/);
  const rates = term.split('id="t-interest-rates"')[1].split("</article>")[0];
  assert.match(rates, /<li><span>A term jar runs for at least seven days[^<]*<\/span>\n<span class="brief-cites"><a class="pid" href="\/paragraphs\/\d+"[^>]*>5\(1\)<\/a><a class="pid" href="\/paragraphs\/\d+"[^>]*>5\(2\)\(i\)<\/a>/);
  // written against 5(3) as the June amendment left it; the July amendment has replaced it since
  assert.match(rates, /<li class="stale"><span>Jars held by people living abroad[^]*?5\(3\)<\/a><\/span><span class="note note-coming">Out of date/);
  assert.equal((rates.match(/class="stale"/g) ?? []).length, 1);
  assert.match(rates, /AI-drafted from these paragraphs and checked by code, not yet by a person\./);
  assert.match(term, /<h3 class="more-h">More topics<\/h3>[^]*href="\/products\/term-deposits\/general"/);
  assert.doesNotMatch(term.split("More topics")[0], /t-general/);       // no summary, so not a block

  const casa = section((await get("/products/casa")).body, "Rules by topic");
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
  assert.doesNotMatch(casa, /class="product-changes"/);             // no circular for CASA yet
  const rates = (await get("/products/casa/interest-rates")).body;
  assert.match(rates, />4\(4\)<\/a>/);                             // for both
  assert.doesNotMatch(rates, />5\(3\)<\/a>/);                       // term deposits only
});

test("the UPI page holds the Tidepay circular and its standalone change", async () => {
  const { body } = await get("/products/upi");
  assert.match(body, /href="\/products\/upi\/settlement"/);
  assert.match(body, /<a href="\/\?product=upi">1 circular for UPI<\/a>/);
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

test("paragraph page lists every version, the one in force marked", async () => {
  const deposits = (await get("/products/term-deposits/disclosures")).body;
  const id = deposits.match(/href="\/paragraphs\/(\d+)"[^>]*>4\(2\)</)![1];
  const { body } = await get(`/paragraphs/${id}`);
  assert.equal((body.match(/<article class="version/g) ?? []).length, 2);
  assert.match(body, /1 Sep 2031 onwards[\s\S]*not yet in force[\s\S]*Introduced by/);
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
  const res = await handle(new Request("https://regex.test/changes/meridia-jars-fourth-amendment-2031"), db, TODAY,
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

test("without a corrections address no correction link is shown", async () => {
  const { body } = await get("/changes/meridia-jars-fourth-amendment-2031");
  assert.doesNotMatch(body, /Report a correction/);
  const hand = await handle(new Request("https://regex.test/changes/tidepay-oc-12"), db, TODAY, "https://example.invalid/r/{slug}");
  assert.match(await hand.text(), /Hand-written entry\. <a href="https:\/\/example.invalid\/r\/tidepay-oc-12"/);
});

test("the footer says it is not legal advice", async () => {
  assert.match((await get("/")).body, /Not legal or compliance advice/);
});
