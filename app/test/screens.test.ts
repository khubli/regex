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
const section = (body: string, heading: string) => body.split(`<h2>${heading}`)[1]?.split("<h2>")[0] ?? "";

test("landing: products, deadlines in the next 90 days, latest changes and restricted circulars", async () => {
  const { status, body, headers } = await get("/");
  assert.equal(status, 200);
  assert.match(headers.get("content-security-policy")!, /default-src 'self'/);
  assert.match(body, /href="\/products\/deposits"/);
  assert.match(body, /href="\/products\/term-deposits"/);
  assert.match(body, /href="\/products\/upi"/);
  assert.doesNotMatch(body, /id="asof"|Rules as on/);   // always today's rules: no date picker
  assert.match(body, /<a class="nav__link" href="\/" aria-current="page">Overview/);
  const due = section(body, "Dates due in the next 90 days");
  assert.match(due, /datetime="2031-08-15"[^]*?>Expires</);        // the moved expiry, not the original 30 Sep
  assert.match(due, /datetime="2031-09-01"[^]*?>Comply by</);
  assert.doesNotMatch(due, /30 Sep 2031|2031-09-30/);
  const latest = section(body, "Latest change entries");
  assert.ok(latest.indexOf("Third Amendment") < latest.indexOf("Mask payer handles"), "newest first");
  assert.match(latest, /Not public<\/span><\/div>\n<h3>.*Operating circular 13/);
});

test("landing with nothing due says so", async () => {
  const { body } = await get("/", "2040-01-01");
  assert.match(body, /Nothing falls due between 1 Jan 2040 and 31 Mar 2040/);
});

test("product page: rules in force grouped by topic, each linked to its paragraph, and the change history", async () => {
  const { status, body } = await get("/products/deposits");
  assert.equal(status, 200);
  const rules = section(body, "Rules in force on 1 Aug 2031");
  for (const topic of ["general", "interest rates", "penalties", "disclosures", "who may open an account", "repeal"])
    assert.match(rules, new RegExp(`<h3 class="cap">${topic}`), topic);
  assert.match(rules, /class="pid" href="\/paragraphs\/\d+"[^>]*>5\(3\)<\/a>/);
  assert.match(rules, /Changed by <a href="\/changes\/meridia-jars-third-amendment-2031">/);
  assert.match(rules, /Changes on 1 Sep 2031: <a href="\/changes\/meridia-jars-second-amendment-2031">/);
  const insert = rules.split(">5(2)(iii)</a>")[1].split("</article>")[0];
  assert.doesNotMatch(insert, /class="text"/, "an insert that is not in force yet is only announced");
  assert.match(insert, /Added on 1 Sep 2031/);
  const history = section(body, "Change history");
  assert.equal((history.match(/href="\/changes\//g) ?? []).length, 4);   // three applied amendments and the AI-drafted one awaiting its version
  assert.doesNotMatch(history, /tidepay/);
});

test("a sub-product page keeps its own and the parent's rules, not its sibling's", async () => {
  const { body } = await get("/products/casa");
  assert.match(body, /<h3 class="cap">who may open an account/);
  assert.match(body, /<h3 class="cap">interest rates/);            // 4 and 4(4) are for all deposits
  assert.doesNotMatch(body, />5\(3\)<\/a>/);                        // term deposits only
  assert.match(body, /No changes entered for this product/);
  assert.match(body, /<nav class="tabs"[^>]*><a href="\/products\/deposits">All deposits<\/a><a href="\/products\/casa" aria-current="page">CASA/);
});

test("the UPI page holds the Tidepay circular and its standalone change", async () => {
  const { body } = await get("/products/upi");
  assert.match(body, /<h3 class="cap">settlement/);
  assert.match(body, /href="\/changes\/tidepay-oc-12"/);
  assert.doesNotMatch(body, /meridia/);
});

test("change detail: fields, old and new text side by side, interpretation kept apart, source", async () => {
  const { status, body } = await get("/changes/meridia-jars-second-amendment-2031");
  assert.equal(status, 200);
  assert.match(body, /status-upcoming/);
  assert.match(body, /Hand-written entry/);
  assert.match(body, /<dt>Comments until<\/dt><dd>20 May 2031/);
  assert.match(body, /<dt>Depends on<\/dt><dd>Lantern Banks \(Liquidity\) Directions, 2031/);
  assert.match(body, /chip role">lantern banks/);
  const old = section(body, "Old and new text");
  assert.match(old, /<ins>/);
  assert.match(old, /Not in the document before this change/);    // 5(2)(iii) is an insert
  const what = section(body, "What changed");
  assert.match(what, /<a class="cite" href="\/paragraphs\/\d+">4\(2\)<\/a>/);
  const impact = section(body, "System impact");
  assert.match(impact, /Interpretation: Regex's reading/);
  assert.ok(body.indexOf("<h2>What changed") < body.indexOf("<h2>System impact"));
  assert.doesNotMatch(what, /Interpretation/);
  assert.match(section(body, "Source"), /href="https:\/\/example.invalid\/cbm\/77"/);
});

test("a footnote-only change compares the footnotes, and a moved expiry names who moved it", async () => {
  const { body } = await get("/changes/meridia-jars-amendment-2031");
  assert.match(body, /substitute, footnote only, by clause 2\(i\)/);
  assert.match(body, /<span class="small">Footnotes<\/span>/);
  assert.match(body, /15 Aug 2031 <span class="small">\(moved by <a href="\/changes\/meridia-jars-third-amendment-2031">/);
});

test("a standalone circular has no paragraphs and says the circular is the source", async () => {
  const { body } = await get("/changes/tidepay-oc-12");
  assert.match(body, /A standalone circular: the circular as a whole is the source/);
  assert.match(body, /refers to: Tidepay Consolidated Circular/);
  assert.doesNotMatch(body, /<h2>Old and new text/);
});

test("paragraph page lists every version, the one in force marked", async () => {
  const deposits = (await get("/products/deposits")).body;
  const id = deposits.match(/href="\/paragraphs\/(\d+)"[^>]*>4\(2\)</)![1];
  const { body } = await get(`/paragraphs/${id}`);
  assert.equal((body.match(/<article class="version/g) ?? []).length, 2);
  assert.match(body, /1 Sep 2031 onwards[\s\S]*not yet in force[\s\S]*Introduced by/);
  assert.match(body, /<article class="version current">[\s\S]*As issued in CBM\/DOR\/2031-32\/41/);
});

test("a later today changes what is in force, and an ?on= date is ignored", async () => {
  const { body } = await get("/products/deposits", "2031-09-02");
  assert.match(body, /href="\/changes\/meridia-jars-second-amendment-2031"/);
  assert.match(body, />5\(2\)\(iii\)<\/a>/);
  assert.match(body, /<h2>Rules in force on 2 Sep 2031/);
  const old = (await get("/products/deposits?on=2031-09-02")).body;
  assert.doesNotMatch(old, /Showing the rules as on|\?on=/);
  assert.doesNotMatch(old, /<h2>Rules in force on 2 Sep 2031/);
});

test("unknown pages are 404s", async () => {
  for (const path of ["/products/loans", "/changes/nope", "/paragraphs/99999", "/paragraphs/x", "/elsewhere"])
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
  assert.match(amends, /<a class="cite" href="\/paragraphs\/\d+">4\(2\)<\/a> substitute, by clause 2, from 1 Oct 2031/);
  assert.match(amends, /5\(4\)<\/a> substitute, footnote only, by clause 3/);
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
