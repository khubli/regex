import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { setAccess } from "../src/grant.ts";
import { adminRequests } from "../src/requests.ts";
import worker, { type Env } from "../src/index.ts";
import { requestsDb } from "./sqlite-d1.ts";

// A stand-in for Cloudflare's API: one Access application, its Allow policy and a service-token policy.
type Call = { method: string; path: string; body?: Record<string, unknown> };
function cloudflare(opts: { legacy?: boolean; appCount?: number; allows?: number; refusePut?: boolean; shared?: boolean } = {}) {
  const calls: Call[] = [];
  const make = (id: string, name: string, appCount: number, owner: string) => ({
    id, name, decision: "allow", include: [{ email: { email: owner } }],
    exclude: [], require: [], session_duration: "24h", app_count: appCount, reusable: !opts.legacy,
    created_at: "2026-11-17T00:00:00Z", updated_at: "2026-11-17T00:00:00Z",
  }) as Record<string, unknown>;
  const store: Record<string, Record<string, unknown>> = { "pol-1": make("pol-1", "regex owner", opts.appCount ?? 1, "owner@example.test") };
  if (opts.shared) store["pol-suite"] = make("pol-suite", "whole suite", 7, "friend@example.test");
  for (let i = 1; i < (opts.allows ?? 1); i++) store[`pol-${i + 1}`] = make(`pol-${i + 1}`, "another", 1, "owner@example.test");
  const policy = store["pol-1"];
  const policies = [...Object.keys(store).map((id) => ({ id, decision: "allow" })), { id: "svc-1", decision: "non_identity" }];
  const app = { id: "app-1", aud: "sample-aud", policies };
  const json = (status: number, result: unknown, success = status < 400) =>
    new Response(JSON.stringify({ success, result, errors: success ? [] : [{ code: 10000, message: "no" }] }), { status });
  const fetcher = (async (input: string | URL | Request, init: RequestInit = {}) => {
    const url = new URL(String(input));
    const method = init.method ?? "GET";
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path: url.pathname, body });
    assert.equal(new Headers(init.headers).get("authorization"), "Bearer cf-token");
    if (url.pathname === "/client/v4/accounts/acct/access/apps") return json(200, url.searchParams.get("aud") === "sample-aud" ? [app] : []);
    const m = url.pathname.match(opts.legacy ? /^\/client\/v4\/accounts\/acct\/access\/apps\/app-1\/policies\/([^/]+)$/ : /^\/client\/v4\/accounts\/acct\/access\/policies\/([^/]+)$/);
    const found = m && store[m[1]];
    if (!found) return json(404, null);
    if (method === "GET") return json(200, found);
    if (opts.refusePut) return json(403, null);
    Object.assign(found, body);
    return json(200, found);
  }) as typeof fetch;
  return { calls, policy, store, fetcher };
}

const env = { ACCESS_AUD: "sample-aud", ACCESS_ACCOUNT_ID: "acct", ACCESS_API_TOKEN: "cf-token", ACCESS_ADMINS: "owner@example.test" };
const emails = (p: Record<string, unknown>) => (p.include as { email?: { email: string } }[]).map((r) => r.email?.email);

test("granting adds the email to the one Allow policy, keeping the rest of the policy as it was", async () => {
  const cf = cloudflare();
  assert.deepEqual(await setAccess(env, "Asha@Example.test", true, cf.fetcher), { ok: true, changed: true });
  assert.deepEqual(emails(cf.policy), ["owner@example.test", "asha@example.test"]);
  const put = cf.calls.find((c) => c.method === "PUT")!;
  assert.equal(put.path, "/client/v4/accounts/acct/access/policies/pol-1");
  assert.equal(put.body!.session_duration, "24h");
  assert.equal(put.body!.name, "regex owner");
  for (const k of ["id", "app_count", "created_at", "updated_at", "reusable"]) assert.ok(!(k in put.body!), k + " is not sent back");
  // Again: already there, nothing written.
  assert.deepEqual(await setAccess(env, "asha@example.test", true, cf.fetcher), { ok: true, changed: false });
  assert.equal(cf.calls.filter((c) => c.method === "PUT").length, 1);
});

test("revoking removes the email, but never an admin's", async () => {
  const cf = cloudflare();
  await setAccess(env, "asha@example.test", true, cf.fetcher);
  assert.deepEqual(await setAccess(env, "asha@example.test", false, cf.fetcher), { ok: true, changed: true });
  assert.deepEqual(emails(cf.policy), ["owner@example.test"]);
  const before = cf.calls.length;
  assert.deepEqual(await setAccess(env, "Owner@example.test", false, cf.fetcher), { ok: true, changed: false, kept: true });
  assert.equal(cf.calls.length, before, "an admin is not even looked up");
  assert.deepEqual(emails(cf.policy), ["owner@example.test"]);
});

test("beside a policy shared with other applications, the site's own Allow policy is the one changed", async () => {
  const cf = cloudflare({ shared: true });
  assert.deepEqual(await setAccess(env, "asha@example.test", true, cf.fetcher), { ok: true, changed: true });
  assert.deepEqual(emails(cf.store["pol-1"]), ["owner@example.test", "asha@example.test"]);
  assert.deepEqual(emails(cf.store["pol-suite"]), ["friend@example.test"], "the shared policy is never touched");
  assert.deepEqual(cf.calls.filter((c) => c.method === "PUT").map((c) => c.path), ["/client/v4/accounts/acct/access/policies/pol-1"]);
  // Only shared policies: refused.
  const only = cloudflare({ shared: true, appCount: 3 });
  const r = await setAccess(env, "asha@example.test", true, only.fetcher);
  assert.match((r as { why: string }).why, /policies are shared with other applications/);
  assert.ok(!only.calls.some((c) => c.method === "PUT"));
});

test("a policy that belongs to the application (an older, app-scoped one) is found at its own path", async () => {
  const cf = cloudflare({ legacy: true });
  assert.deepEqual(await setAccess(env, "asha@example.test", true, cf.fetcher), { ok: true, changed: true });
  assert.equal(cf.calls.find((c) => c.method === "PUT")!.path, "/client/v4/accounts/acct/access/apps/app-1/policies/pol-1");
});

test("refused: a policy shared with another application, two Allow policies, no matching application, Cloudflare saying no", async () => {
  let cf = cloudflare({ appCount: 2 });
  let r = await setAccess(env, "asha@example.test", true, cf.fetcher);
  assert.equal(r.ok, false);
  assert.match((r as { why: string }).why, /shared with other applications; give this site an Allow policy of its own/);
  assert.ok(!cf.calls.some((c) => c.method === "PUT"));
  cf = cloudflare({ allows: 2 });
  r = await setAccess(env, "asha@example.test", true, cf.fetcher);
  assert.match((r as { why: string }).why, /2 Allow policies of its own/);
  cf = cloudflare();
  r = await setAccess({ ...env, ACCESS_AUD: "other-aud" }, "asha@example.test", true, cf.fetcher);
  assert.match((r as { why: string }).why, /no Access application/);
  cf = cloudflare({ refusePut: true });
  r = await setAccess(env, "asha@example.test", true, cf.fetcher);
  assert.match((r as { why: string }).why, /updating the Allow policy: HTTP 403 \(code 10000\)/);
  r = await setAccess(env, "asha@example.test", true, (async () => { throw new TypeError("network"); }) as typeof fetch);
  assert.match((r as { why: string }).why, /did not answer \(TypeError\)/);
  r = await setAccess({ ACCESS_AUD: "sample-aud" }, "asha@example.test", true, cf.fetcher);
  assert.equal(r.ok, false);
});

// ---- through the owner's list

let db: ReturnType<typeof requestsDb>;
const realFetch = globalThis.fetch;
beforeEach(() => { db = requestsDb(); });
afterEach(() => { globalThis.fetch = realFetch; });
const ORIGIN = "https://regex.test";
const ctx = { waitUntil() {} };
const rows = () => db.raw.prepare("SELECT * FROM access_request ORDER BY id").all() as Record<string, unknown>[];
const mark = (id: number, state: string) => new Request(`${ORIGIN}/access-requests/${id}`, { method: "POST", headers: { origin: ORIGIN }, body: new URLSearchParams({ state }) });
const seed = () => db.raw.prepare("INSERT INTO access_request (created_at, name, email, organisation, reason) VALUES ('2026-12-01T00:00:00Z', 'Asha', 'asha@example.test', 'Sample Bank', 'r')").run();

test("owner list with a Cloudflare token: approve lets them in, decline takes them out, a refusal leaves the request as it was", async () => {
  seed();
  const cf = cloudflare();
  globalThis.fetch = cf.fetcher;
  // Straight to the list as an open (local) run would reach it, with the Cloudflare settings a deployment has.
  const open: Env = { DB: db, ...env };
  const list = { fetch: (r: Request) => adminRequests(r, open, { today: "2026-12-05" }, null, true) };
  let page = await (await list.fetch(new Request(ORIGIN + "/access-requests"))).text();
  assert.match(page, /Approve and let in/);
  assert.match(page, /Approving adds the email to the Access allow list/);

  let res = await list.fetch(mark(1, "approved"));
  assert.equal(res.status, 303);
  assert.equal(res.headers.get("location"), "/access-requests?done=granted&id=1");
  assert.equal(rows()[0].state, "approved");
  assert.deepEqual(emails(cf.policy), ["owner@example.test", "asha@example.test"]);
  page = await (await list.fetch(new Request(ORIGIN + res.headers.get("location")!))).text();
  assert.match(page, /ask__banner--ok[^>]*>Approved. asha@example.test is on the Access allow list/);

  res = await list.fetch(mark(1, "declined"));
  assert.equal(res.headers.get("location"), "/access-requests?done=revoked&id=1");
  assert.equal(rows()[0].state, "declined");
  assert.deepEqual(emails(cf.policy), ["owner@example.test"]);

  res = await list.fetch(mark(1, "new"));                    // declined to waiting: Access untouched
  assert.equal(res.headers.get("location"), "/access-requests");
  assert.equal(cf.calls.filter((c) => c.method === "PUT").length, 2);

  globalThis.fetch = cloudflare({ refusePut: true }).fetcher;
  res = await list.fetch(mark(1, "approved"));
  assert.equal(res.headers.get("location"), "/access-requests?done=grant-failed&id=1");
  assert.equal(rows()[0].state, "new", "not marked approved when Cloudflare refused");
  page = await (await list.fetch(new Request(ORIGIN + res.headers.get("location")!))).text();
  assert.match(page, /Cloudflare did not add asha@example.test, so the request is unchanged/);
  page = await (await list.fetch(new Request(ORIGIN + "/access-requests?done=constructor&id=1"))).text();
  assert.doesNotMatch(page, /ask__banner/, "only the fixed notices are shown");
  assert.equal((await list.fetch(mark(9, "approved"))).status, 404);
});

test("owner list without a token: approving only records it and says to edit Access by hand", async () => {
  seed();
  let called = false;
  globalThis.fetch = (async () => { called = true; return new Response("{}"); }) as typeof fetch;
  const open: Env = { DB: db };
  const page = await (await worker.fetch(new Request(ORIGIN + "/access-requests"), open, ctx)).text();
  assert.match(page, /Mark approved/);
  assert.match(page, /does not change Access/);
  const res = await worker.fetch(mark(1, "approved"), open, ctx);
  assert.equal(res.headers.get("location"), "/access-requests");
  assert.equal(rows()[0].state, "approved");
  assert.equal(called, false);
});
