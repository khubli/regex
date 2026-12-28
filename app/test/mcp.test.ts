import assert from "node:assert/strict";
import { before, test } from "node:test";
import type { Db } from "../src/db.ts";
import { handle } from "../src/index.ts";
import { demoDb } from "./sqlite-d1.ts";

let db: Db;
before(() => { db = demoDb(); });

const TODAY = "2031-08-01";
let next = 1;
async function post(body: unknown, today = TODAY) {
  const res = await handle(new Request("https://regex.test/mcp", { method: "POST", body: JSON.stringify(body),
    headers: { "content-type": "application/json", accept: "application/json, text/event-stream" } }), db, today);
  return { status: res.status, json: res.status === 202 ? null : await res.json() as any, headers: res.headers };
}
async function call(name: string, args: Record<string, unknown> = {}, today = TODAY) {
  const { json } = await post({ jsonrpc: "2.0", id: next++, method: "tools/call", params: { name, arguments: args } }, today);
  assert.ok(json.result, JSON.stringify(json));
  return json.result as { content: { type: string; text: string }[]; structuredContent?: any; isError?: boolean };
}
const data = async (name: string, args: Record<string, unknown> = {}) => {
  const r = await call(name, args);
  assert.ok(!r.isError, r.content[0].text);
  assert.deepEqual(JSON.parse(r.content[0].text), r.structuredContent);
  return r.structuredContent;
};

test("initialize agrees a protocol version and offers tools only", async () => {
  const { json, headers } = await post({ jsonrpc: "2.0", id: 1, method: "initialize",
    params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "test", version: "1" } } });
  assert.equal(headers.get("content-type"), "application/json");
  assert.equal(json.result.protocolVersion, "2025-06-18");
  assert.deepEqual(json.result.capabilities, { tools: { listChanged: false } });
  assert.match(json.result.instructions, /regex_interpretation/);
  const later = await post({ jsonrpc: "2.0", id: 2, method: "initialize", params: { protocolVersion: "2099-01-01" } });
  assert.equal(later.json.result.protocolVersion, "2025-11-25");
});

test("notifications get 202 and no body; GET is refused; bad JSON is a parse error", async () => {
  assert.equal((await post({ jsonrpc: "2.0", method: "notifications/initialized" })).status, 202);
  const get = await handle(new Request("https://regex.test/mcp"), db, TODAY);
  assert.equal(get.status, 405);
  assert.equal(get.headers.get("allow"), "POST");
  const bad = await handle(new Request("https://regex.test/mcp", { method: "POST", body: "{" }), db, TODAY);
  assert.equal(bad.status, 400);
  assert.equal((await bad.json() as any).error.code, -32700);
  const unknown = await post({ jsonrpc: "2.0", id: 9, method: "resources/list" });
  assert.equal(unknown.json.error.code, -32601);
});

test("the other routes still refuse POST", async () => {
  const res = await handle(new Request("https://regex.test/", { method: "POST" }), db, TODAY);
  assert.equal(res.status, 405);
});

test("tools/list: every tool is read-only and has an object schema", async () => {
  const { json } = await post({ jsonrpc: "2.0", id: 3, method: "tools/list" });
  const names = json.result.tools.map((t: any) => t.name);
  assert.deepEqual(names, ["list_products", "search", "get_rules", "get_paragraph", "list_changes", "get_change", "upcoming_deadlines"]);
  for (const t of json.result.tools) {
    assert.equal(t.inputSchema.type, "object");
    assert.equal(t.annotations.readOnlyHint, true);
  }
});

test("list_products names the products with their baselines and links", async () => {
  const r = await data("list_products");
  const term = r.products.find((p: any) => p.product === "term deposits");
  assert.equal(term.sector, "banking");
  assert.equal(term.suite, "deposits");
  assert.ok(term.baselines.length >= 1);
  assert.ok(term.change_entries >= 3);
  assert.equal(term.url, "https://regex.test/products/term-deposits");
  assert.equal(r.products.find((p: any) => p.product === "casa").suite, "casa");
  assert.equal(r.products.find((p: any) => p.product === "deposits"), undefined);      // retired: products are peers
  assert.deepEqual(r.not_covered_yet.find((p: any) => p.product === "loans"), { product: "loans", sector: "banking", suite: "loans" });
});

test("search finds paragraphs in force, filtered by product, and links each one", async () => {
  const r = await data("search", { query: "interest" });
  assert.ok(r.paragraphs.length > 0);
  for (const p of r.paragraphs) {
    assert.match(p.url, /^https:\/\/regex\.test\/paragraphs\/\d+$/);
    assert.match(p.regulator_text_excerpt.toLowerCase(), /interest/);
  }
  const upi = await data("search", { query: "interest", product: "upi" });
  assert.ok(upi.paragraphs.every((p: any) => p.products.includes("upi")));
  assert.ok(upi.paragraphs.length < r.paragraphs.length);
  const none = await data("search", { query: "zzzz-not-a-word" });
  assert.deepEqual([none.paragraphs, none.changes], [[], []]);
});

test("search treats % and _ as plain characters", async () => {
  const r = await data("search", { query: "%" });
  for (const p of r.paragraphs) assert.match(p.regulator_text_excerpt, /%/);
});

test("bad arguments come back as a tool error, not a protocol error", async () => {
  const r = await call("search", { query: "   " });
  assert.equal(r.isError, true);
  assert.match((await call("get_rules", { product: "mortgages" })).content[0].text, /unknown product/);
  assert.match((await call("get_change", { slug: "nope" })).content[0].text, /no change/);
  assert.match((await call("list_changes", { issued_since: "1 Aug" })).content[0].text, /YYYY-MM-DD/);
  const { json } = await post({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "drop_tables" } });
  assert.equal(json.error.code, -32602);
});

test("get_rules lists topics with excerpts, and full regulator text for one topic", async () => {
  const r = await data("get_rules", { product: "term deposits" });
  const topics = r.baselines.flatMap((b: any) => b.topics.map((t: any) => t.topic));
  assert.ok(topics.includes("interest rates"), topics.join(", "));
  const one = await data("get_rules", { product: "term deposits", topic: "interest rates" });
  const paras = one.baselines.flatMap((b: any) => b.topics.flatMap((t: any) => t.paragraphs));
  assert.ok(paras.length > 0);
  for (const p of paras) { assert.equal(typeof p.regulator_text.text, "string"); assert.ok(Array.isArray(p.regulator_text.footnotes)); }
  assert.ok(paras.some((p: any) => p.changes_coming?.length || p.last_changed_by), "carries change links");
});

test("get_rules carries Regex's rule summary apart from the regulator's text, cited and marked when out of date", async () => {
  const r = await data("get_rules", { product: "term deposits" });
  const rates = r.baselines.flatMap((b: any) => b.topics).find((t: any) => t.topic === "interest rates");
  const s = rates.regex_rule_summary;
  assert.match(s.review_state, /AI-drafted/);
  assert.equal(s.lines.length, 4);
  for (const l of s.lines) for (const c of l.cites) assert.match(c.url, /\/paragraphs\/\d+$/);
  assert.deepEqual(s.lines.filter((l: any) => l.out_of_date).map((l: any) => l.cites.map((c: any) => c.para)), [["5(3)"]]);
  const general = r.baselines.flatMap((b: any) => b.topics).find((t: any) => t.topic === "general");
  assert.equal(general.regex_rule_summary, undefined);
});

test("get_change keeps regulator text, Regex's summary and its interpretation apart", async () => {
  const c = await data("get_change", { slug: "meridia-jars-third-amendment-2031" });
  assert.equal(c.url, "https://regex.test/changes/meridia-jars-third-amendment-2031");
  assert.ok(c.regulator_text.paragraphs.length > 0);
  for (const p of c.regulator_text.paragraphs) assert.match(p.url, /\/paragraphs\/\d+$/);
  assert.equal(typeof c.regex_summary.what_changed, "string");
  assert.equal(c.regex_summary.review_state, "Hand-written entry");
  if (c.regex_interpretation) assert.match(c.regex_interpretation.note, /Not the regulator's words/);
  assert.ok(!("system_impact" in c.regulator_text));
});

test("text read from a circular at issue is marked provisional", async () => {
  const c = await data("get_change", { slug: "meridia-jars-fourth-amendment-2031" });
  const [p42, p54] = c.regulator_text.paragraphs;
  assert.deepEqual([p42.para, p42.provisional, p54.para, p54.provisional], ["4(2)", true, "5(4)", true]);
  assert.equal(p42.after.verify_state, "provisional");
  assert.match(p42.after.verify_note, /read from the circular/);
  assert.deepEqual(c.regulator_text.awaiting_updated_version, []);
  const own = await data("get_change", { slug: "meridia-jars-third-amendment-2031" });
  assert.ok(own.regulator_text.paragraphs.every((p: any) => !("provisional" in p)));
});

test("an AI-drafted entry says who drafted it", async () => {
  const list = await data("list_changes", { limit: 100 });
  const ai = list.changes.find((c: any) => c.review_state === "AI-drafted entry");
  assert.ok(ai, "the demo has an AI-drafted entry");
  const c = await data("get_change", { slug: ai.slug });
  assert.match(c.regex_summary.note, /AI/);
  assert.ok(c.regex_summary.drafted_by.model);
});

test("get_paragraph returns every version with its dates and change", async () => {
  const c = await data("get_change", { slug: "meridia-jars-third-amendment-2031" });
  const id = c.regulator_text.paragraphs[0].paragraph_id;
  const p = await data("get_paragraph", { paragraph_id: id });
  assert.ok(p.versions.length >= 2);
  assert.equal(p.versions.filter((v: any) => v.in_force_today).length <= 1, true);
  assert.ok(p.versions.some((v: any) => v.change === "meridia-jars-third-amendment-2031"));
});

test("list_changes filters by product, regulator and status, and lists restricted circulars without content", async () => {
  const all = await data("list_changes");
  assert.ok(all.restricted.length >= 1);
  assert.match(all.restricted[0].note, /not public/);
  const npci = await data("list_changes", { regulator: "npci" });
  assert.ok(npci.changes.every((c: any) => c.regulator === "NPCI"));
  const deposits = await data("list_changes", { product: "term deposits" });
  assert.equal(deposits.changes.length, 4);
  assert.deepEqual(deposits.restricted, []);
  const inForce = await data("list_changes", { status: "in force" });
  assert.ok(inForce.changes.every((c: any) => c.status === "in force"));
});

test("upcoming_deadlines matches the landing page's dates", async () => {
  const r = await data("upcoming_deadlines");
  assert.equal(r.until, "2031-10-30");
  const dates = r.deadlines.map((d: any) => `${d.date} ${d.kind}`);
  assert.ok(dates.includes("2031-08-15 Expires"), dates.join(", "));
  assert.ok(dates.includes("2031-09-01 Comply by"));
  assert.ok(!dates.some((d: string) => d.startsWith("2031-09-30")));
});
