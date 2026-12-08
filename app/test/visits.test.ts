import assert from "node:assert/strict";
import { test } from "node:test";
import worker, { type Env } from "../src/index.ts";
import { visitKey, visitPage, type VisitStore } from "../src/visits.ts";
import { requestsDb } from "./sqlite-d1.ts";

const ORIGIN = "https://regex.test";
const BROWSER = { "user-agent": "Mozilla/5.0 Chrome/130", "sec-fetch-dest": "document" };
const NOW = new Date("2031-08-01T10:00:00Z");
const page = new Response("<h1>x</h1>", { headers: { "content-type": "text/html; charset=utf-8" } });
const req = (path: string, headers: Record<string, string> = BROWSER, cf?: object) => {
  const r = new Request(ORIGIN + path, { headers });
  if (cf) Object.defineProperty(r, "cf", { value: cf });
  return r;
};
const kindOf = (key: string | null) => key?.split(":")[6];

test("visits: page kinds, never the path itself", () => {
  assert.deepEqual(
    ["/", "/products", "/products/casa", "/products/casa/interest", "/changes/rbi-x", "/paragraphs/12", "/request-access",
      "/request-access/assets/styles.css", "/mcp", "/access-requests", "/signin", "/styles.css", "/products/a/b/c"].map(visitPage),
    ["circulars", "products", "product", "topic", "change", "paragraph", "request-access", null, null, null, null, null, null]);
});

test("visits: the key's shape, and who counts as what", () => {
  const env = { ACCESS_ADMINS: "owner@example.test", VISITS_SITE: "Regex" };
  const k = visitKey(req("/products/casa", { ...BROWSER, referer: "https://sample.test/a?b=c", "cf-ipcountry": "IN" }, { asOrganization: "Sample: Telecom" }),
    page, "reader@example.test", env, NOW);
  assert.equal(k, "visit:regex:product:sample.test:IN:2031-08-01:visitor:Sample  Telecom", "referrer cut to its host; no email anywhere");
  assert.equal(kindOf(visitKey(req("/"), page, "owner@example.test", env, NOW)), "own", "an access admin's view is their own");
  assert.equal(kindOf(visitKey(req("/request-access", { "user-agent": "LinkedInBot/1.0" }), page, null, env, NOW)), "preview");
  assert.equal(kindOf(visitKey(req("/", { "user-agent": "curl/8.5" }), page, null, env, NOW)), "bot");
  assert.equal(kindOf(visitKey(req("/", {}), page, null, env, NOW)), "bot", "no user agent");
  assert.equal(visitKey(req("/"), page, null, {}, NOW)?.split(":")[1], "regex", "site defaults to regex");
});

test("visits: only a browser opening a page that was served", () => {
  const env = {};
  assert.equal(visitKey(req("/", { ...BROWSER, "sec-fetch-dest": "empty" }), page, null, env, NOW), null, "the offline copy's fetch");
  assert.equal(visitKey(req("/"), new Response("x", { status: 404, headers: { "content-type": "text/html" } }), null, env, NOW), null);
  assert.equal(visitKey(req("/"), new Response(null, { status: 302 }), null, env, NOW), null);
  assert.equal(visitKey(new Request(ORIGIN + "/request-access", { method: "POST" }), page, null, env, NOW), null);
});

test("visits: the Worker counts into VISITS when bound, never breaks a page, and still serves unbound", async () => {
  const store = new Map<string, { v: string; n: number }>();
  const kv: VisitStore = { get: async (k) => store.get(k)?.v ?? null, put: async (k, v, o) => { store.set(k, { v, n: o.metadata.n }); } };
  const waits: Promise<unknown>[] = [];
  const ctx = { waitUntil: (p: Promise<unknown>) => { waits.push(p); } };
  const env: Env = { DB: requestsDb(), VISITS: kv, ACCESS_TEAM_DOMAIN: "sample-team.cloudflareaccess.com", ACCESS_AUD: "sample-aud" };
  for (let i = 0; i < 2; i++) assert.equal((await worker.fetch(req("/request-access"), env, ctx)).status, 200);
  assert.equal((await worker.fetch(req("/"), env, ctx)).status, 302, "signed out: sent to the request page, not counted");
  await Promise.all(waits);
  assert.deepEqual([...store.entries()].map(([k, { v, n }]) => [k.split(":").slice(0, 3).join(":"), v, n]), [["visit:regex:request-access", "2", 2]]);

  const broken: VisitStore = { get: async () => { throw new Error("down"); }, put: async () => undefined };
  assert.equal((await worker.fetch(req("/request-access"), { ...env, VISITS: broken }, ctx)).status, 200);
  assert.equal((await worker.fetch(req("/request-access"), { DB: requestsDb() }, ctx)).status, 200, "unbound: served, nothing to count into");
});
