import assert from "node:assert/strict";
import { before, test } from "node:test";
import type { Db } from "../src/db.ts";
import { handle } from "../src/index.ts";
import { demoDb } from "./sqlite-d1.ts";

let db: Db;
before(() => { db = demoDb(); });
const TODAY = "2031-08-01";
const get = async (path: string) => {
  const res = await handle(new Request("https://regex.test" + path), db, TODAY);
  return { status: res.status, body: await res.text(), type: res.headers.get("content-type") ?? "", headers: res.headers };
};

test("circulars orient the reader and say how fresh each source is", async () => {
  const { body } = await get("/");
  assert.match(body, /<p class="orient">\d+ new circulars? in the last 30 days · \d+ dates? to act on by 30 Oct 2031<span data-new-count hidden><\/span><\/p>/);
  assert.match(body, /<p class="fresh">.*NPCI added by hand, newest [^·]+ · <span>RBI read nightly, newest 14 Aug 2031<\/span> · <a href="\/about">About and coverage<\/a><\/p>/);
  assert.match(body, /data-key="meridia-jars-second-amendment-2031"/);
  assert.match(body, /<a href="\/about#mcp">Ask an AI assistant<\/a>/);
});

test("About and coverage lists sources, rulebooks, feeds, the calendar and the MCP address", async () => {
  const { status, body } = await get("/about");
  assert.equal(status, 200);
  assert.match(body, /<td>RBI<\/td><td>read nightly<\/td><td>14 Aug 2031<\/td>/);
  assert.match(body, /Rulebooks covered[^]*<a href="https:\/\/example.invalid\/cbm\/41" rel="noopener">/);
  assert.match(body, /<a href="\/feeds\/all.xml">Every product<\/a>/);
  assert.match(body, /<a href="\/calendar\/term-deposits.ics">Term deposits<\/a>/);
  assert.match(body, /<code class="mono">https:\/\/regex.test\/mcp<\/code>/);
});

test("About cites every rulebook at its public address and says only public documents are used", async () => {
  const { body } = await get("/about");
  assert.match(body, /<h2 id="cite-h">Sources and citations<\/h2>/);
  assert.match(body, /publish openly on their own websites/);
  assert.match(body, /<ol class="refs"><li>[^<]+<cite>[^<]+<\/cite> \([^)]+\)[^<]*\. <a href="https:\/\/example.invalid\/cbm\/41" rel="noopener">https:\/\/example.invalid\/cbm\/41<\/a><\/li>/);
  assert.doesNotMatch(body, /Regulators' websites|rbi\.org\.in/);   // the demo's documents are not on RBI's site, so none is claimed
  assert.doesNotMatch(body, /Disclaimer|footer__disclaimer/);         // none set
});

test("a disclaimer, when the instance sets one, is in every footer and on About", async () => {
  const text = "Personal views, not my employer's.";
  for (const path of ["/", "/about", "/products"]) {
    const body = await (await handle(new Request("https://regex.test" + path), db, TODAY, undefined, text)).text();
    assert.match(body, /<p class="footer__disclaimer">Personal views, not my employer(&#39;|&#x27;|')s.<\/p>/, path);
  }
  const about = await (await handle(new Request("https://regex.test/about"), db, TODAY, undefined, text)).text();
  assert.match(about, /<h2 id="disclaimer-h">Disclaimer<\/h2>\n<p class="disclaimer">Personal views/);
});

test("an Atom feed per product, newest first, with Regex's summary labelled", async () => {
  const { status, body, type } = await get("/feeds/term-deposits.xml");
  assert.equal(status, 200);
  assert.match(type, /application\/atom\+xml/);
  assert.match(body, /^<\?xml version="1.0" encoding="utf-8"\?>\n<feed xmlns="http:\/\/www.w3.org\/2005\/Atom"><title>Regex: Term deposits<\/title>/);
  assert.match(body, /<entry><title>Jar rates must be on the first screen of the website<\/title><id>https:\/\/regex.test\/changes\/meridia-jars-fourth-amendment-2031<\/id>/);
  assert.match(body, /Regex&#39;s summary \(not the regulator&#39;s words\)|Regex's summary \(not the regulator's words\)/);
  assert.doesNotMatch(body, /Mask payer handles/);                  // a UPI change is not in the term deposits feed
  assert.match((await get("/feeds/all.xml")).body, /Mask payer handles/);
  assert.equal((await get("/feeds/loans.xml")).status, 404);         // not covered
});

test("a calendar of the dates to act on, valid iCalendar", async () => {
  const { status, body, type, headers } = await get("/calendar/all.ics");
  assert.equal(status, 200);
  assert.match(type, /text\/calendar/);
  assert.match(headers.get("content-disposition") ?? "", /regex-all.ics/);
  assert.ok(body.startsWith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n") && body.endsWith("END:VCALENDAR\r\n"));
  assert.match(body, /BEGIN:VEVENT\r\nUID:meridia-jars-second-amendment-2031-comply_by@regex.test\r\n/);
  assert.match(body, /DTSTART;VALUE=DATE:20310901\r\nDTEND;VALUE=DATE:20310902\r\nSUMMARY:Comply by: Published rates bind every branch\; bulk/);
  for (const line of body.split("\r\n")) assert.ok(new TextEncoder().encode(line).length <= 75, line);
});
