import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { mail, notify, type Mail } from "../src/requests.ts";
import { signedIn } from "../src/index.ts";
import worker, { type Env } from "../src/index.ts";
import { demoDb, requestsDb } from "./sqlite-d1.ts";

let db: ReturnType<typeof requestsDb>;
let waits: Promise<unknown>[];
beforeEach(() => { db = requestsDb(); waits = []; });

const ctx = { waitUntil: (p: Promise<unknown>) => { waits.push(p); } };
// A deployment behind Access: everything but the request page needs a sign-in.
const guarded = (extra: Partial<Env> = {}): Env => ({ DB: db, ACCESS_TEAM_DOMAIN: "sample-team.cloudflareaccess.com", ACCESS_AUD: "sample-aud", ...extra });
const ORIGIN = "https://regex.test";
const good = { name: "Asha Rao", email: "Asha@Example.test", organisation: "Sample Bank", role: "Architect", reason: "Tracking deposit rule changes for our core banking team." };

function post(fields: Record<string, string>, headers: Record<string, string> = { origin: ORIGIN }) {
  return new Request(ORIGIN + "/request-access", { method: "POST", headers, body: new URLSearchParams(fields) });
}
const rows = () => db.raw.prepare("SELECT * FROM access_request ORDER BY id").all() as Record<string, unknown>[];

test("request page: served without a sign-in, with its own stylesheet, while the rest of the site still needs one", async () => {
  const res = await worker.fetch(new Request(ORIGIN + "/request-access"), guarded(), ctx);
  assert.equal(res.status, 200);
  const body = await res.text();
  assert.match(body, /<h1 id="ask-h">What RBI, NPCI, SEBI and FIU-IND changed, paragraph by paragraph.<\/h1>/);
  assert.match(body, /href="\/request-access\/assets\/styles.css"/);
  assert.doesNotMatch(body, /href="\/styles.css"|\/app.js/, "nothing that sits behind Access");
  assert.match(res.headers.get("content-security-policy")!, /form-action 'self'/);
  for (const p of ["/", "/products/deposits", "/access-requests", "/request-accessx"]) {
    const r = await worker.fetch(new Request(ORIGIN + p), guarded(), ctx);
    assert.equal(r.status, 302, p + " without a sign-in goes to the request page, never shows content");
    assert.equal(r.headers.get("location"), "/request-access");
  }
  assert.equal((await worker.fetch(new Request(ORIGIN + "/", { method: "POST" }), guarded(), ctx)).status, 403);
  const mcp = new Request(ORIGIN + "/mcp", { method: "POST", body: "{}" });
  assert.equal((await worker.fetch(mcp, guarded(), ctx)).status, 403, "the MCP server is refused, not redirected");
  assert.equal((await worker.fetch(new Request(ORIGIN + "/mcp"), guarded(), ctx)).status, 403);
  assert.equal((await worker.fetch(new Request(ORIGIN + "/signin"), guarded(), ctx)).status, 403, "no loop when /signin is reached without Access");
  assert.match(body, /href="\/signin"/);
});

test("request page: the form comes before the detail, which shows a demo entry, live coverage, what happens next and the MCP server", async () => {
  const body = await (await worker.fetch(new Request(ORIGIN + "/request-access"), guarded({ DB: demoDb() }), ctx)).text();
  const at = (s: string) => { const i = body.indexOf(s); assert.ok(i >= 0, s); return i; };
  assert.ok(at('id="ask-h"') < at('<form class="window ask__form"') && at("</form>") < at('class="ask__detail"'),
    "on a phone the request form follows the pitch directly");
  assert.ok(at("</form>") > at('href="/signin">Sign in</a>'), "signing in is offered inside the form, after the request button");
  assert.doesNotMatch(body.split("<form")[0], /I have access/, "no sign-in button ahead of the form");
  const detail = body.split('class="ask__detail"')[1];
  assert.match(detail, /href="https:\/\/khubli.github.io\/regex\/">public demo<\/a>/);
  assert.match(detail, /<del>.<\/del><ins>/, "the sample entry shows old and new text");
  // From the database, not written into the page: the demo covers RBI and NPCI baselines and three products.
  assert.match(detail, /<b>RBI and NPCI<\/b> rulebooks/);
  assert.match(detail, /<b>3 products<\/b>: <span class="ask__products">CASA, term deposits and UPI<\/span>/);
  assert.match(detail, /<b>\d+ change entries<\/b> so far/);
  assert.doesNotMatch(body, /Deposits, UPI, stock broking/);
  assert.match(detail, /What happens next[^]*by hand[^]*MCP client at <span class="mono">\/mcp<\/span>/);
});

test("request page: when the coverage cannot be read the page still serves, saying only what holds for any Regex", async () => {
  const body = await (await worker.fetch(new Request(ORIGIN + "/request-access"), guarded(), ctx)).text();
  assert.match(body, /<b>RBI, NPCI and SEBI<\/b> rulebooks/);
  assert.doesNotMatch(body, /ask__products|change entries/);
  const sent = await (await worker.fetch(new Request(ORIGIN + "/request-access?sent=1"), guarded(), ctx)).text();
  assert.match(sent, /What happens next[^]*\/mcp/);
});

test("request page: DISCLAIMER goes in the footer, under the by-line", async () => {
  const page = async (extra: Partial<Env>) => (await worker.fetch(new Request(ORIGIN + "/request-access"), guarded(extra), ctx)).text();
  assert.doesNotMatch(await page({}), /footer__disclaimer/);
  assert.match(await page({ OWNER_NAME: "Asha Rao", DISCLAIMER: "My own views." }),
    /<p class="footer__by">By Asha Rao<\/p><p class="footer__disclaimer">My own views.<\/p>/);
});

test("request page: OWNER_NAME and OWNER_URL put a by-line with a link in the footer; unset, there is none", async () => {
  const page = async (extra: Partial<Env>, path = "/request-access") => (await worker.fetch(new Request(ORIGIN + path), guarded(extra), ctx)).text();
  const by = /<p class="footer__by">.*?<\/p>/;
  assert.doesNotMatch(await page({}), by, "nothing set, no by-line");
  assert.doesNotMatch(await page({ OWNER_URL: "https://example.test" }), by, "a URL alone shows nothing");
  assert.match(await page({ OWNER_NAME: "Asha Rao", OWNER_URL: "https://example.test" }),
    /<p class="footer__by">By Asha Rao · <a href="https:\/\/example.test\/">example.test<\/a><\/p>/);
  assert.match(await page({ OWNER_NAME: "Asha Rao", OWNER_URL: "https://example.test" }, "/request-access?sent=1"), /footer__by/, "the thanks page too");
  assert.match(await page({ OWNER_NAME: "Asha Rao", OWNER_URL: "https://example.test/about" }), /href="https:\/\/example.test\/about">example.test\/about<\/a>/);
  for (const bad of ["javascript:alert(1)", "http://example.test", "not a url"]) {
    assert.match(await page({ OWNER_NAME: "Asha Rao", OWNER_URL: bad }), /<p class="footer__by">By Asha Rao<\/p>/, bad + ": the name alone");
  }
  assert.match(await page({ OWNER_NAME: "<b>Asha</b>" }), /By &lt;b&gt;Asha&lt;\/b&gt;/, "escaped");
});

test("request page assets come from the static files, and only the listed ones", async () => {
  const seen: string[] = [];
  const ASSETS = { fetch: async (r: Request) => { seen.push(new URL(r.url).pathname); return new Response("body{}", { headers: { "content-type": "text/css" } }); } };
  const css = await worker.fetch(new Request(ORIGIN + "/request-access/assets/styles.css"), guarded({ ASSETS }), ctx);
  assert.equal(css.status, 200);
  assert.equal(await css.text(), "body{}");
  const font = await worker.fetch(new Request(ORIGIN + "/request-access/assets/fonts/funnel-sans.woff2"), guarded({ ASSETS }), ctx);
  assert.equal(font.status, 200);
  assert.deepEqual(seen, ["/styles.css", "/fonts/funnel-sans.woff2"]);
  assert.equal((await worker.fetch(new Request(ORIGIN + "/request-access/assets/app.js"), guarded({ ASSETS }), ctx)).status, 404);
  assert.equal((await worker.fetch(new Request(ORIGIN + "/request-access/assets/../sw.js"), guarded({ ASSETS }), ctx)).status, 404);
});

test("a request is stored, the visitor is sent to the thanks page, and the owner gets an issue", async () => {
  const calls: { url: string; body: { title: string; body: string } }[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    return new Response("{}", { status: 201 });
  }) as typeof fetch;
  try {
    const res = await worker.fetch(post(good), guarded({ REQUESTS_REPO: "owner/private-data", REQUESTS_GITHUB_TOKEN: "t" }), ctx);
    assert.equal(res.status, 303);
    assert.equal(res.headers.get("location"), ORIGIN + "/request-access?sent=1");
    await Promise.all(waits);
  } finally { globalThis.fetch = realFetch; }
  const [r] = rows();
  assert.equal(r.email, "asha@example.test", "stored lower-case");
  assert.equal(r.organisation, "Sample Bank");
  assert.equal(r.state, "new");
  assert.equal(r.notified, 1);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "https://api.github.com/repos/owner/private-data/issues");
  assert.match(calls[0].body.body, /~~~text\nTracking deposit rule changes/);
  const thanks = await (await worker.fetch(new Request(ORIGIN + "/request-access?sent=1"), guarded(), ctx)).text();
  assert.match(thanks, /Your request is in/);
});

test("the issue fences what the visitor wrote, so it cannot mention anyone", async () => {
  let sent = { title: "", body: "" };
  const fetcher = (async (_u: string, init: RequestInit) => { sent = JSON.parse(String(init.body)); return new Response("{}", { status: 201 }); }) as typeof fetch;
  await notify({ DB: db, REQUESTS_REPO: "o/r", REQUESTS_GITHUB_TOKEN: "t" }, 7, { ...good, name: "@someone", reason: "hi ~~~\n@everyone" }, ORIGIN, fetcher);
  assert.doesNotMatch(sent.title, /@/);
  assert.equal(sent.body.match(/^~~~/gm)!.length % 2, 0, "fences stay balanced");
  assert.match(sent.body, /~~~text\nhi ~~\n@everyone\n~~~/);
});

test("a browser's own form post is accepted: Origin null under no-referrer, Sec-Fetch-Site same-origin", async () => {
  const res = await worker.fetch(post(good, { origin: "null", "sec-fetch-site": "same-origin" }), guarded(), ctx);
  assert.equal(res.status, 303);
  assert.equal(rows().length, 1);
});

test("missing or bad fields come back with the form and what the visitor typed", async () => {
  const res = await worker.fetch(post({ ...good, email: "not-an-email", reason: "" }), guarded(), ctx);
  assert.equal(res.status, 400);
  const body = await res.text();
  assert.match(body, /That does not look like an email address/);
  assert.match(body, /A line or two on what you would use Regex for/);
  assert.match(body, /value="Sample Bank"/);
  assert.equal(rows().length, 0);
  const long = await worker.fetch(post({ ...good, reason: "x".repeat(2000) }), guarded(), ctx);
  assert.equal(long.status, 400);
});

test("organisation and role are optional: the form says so, and a request without them is stored and sent", async () => {
  const form = await (await worker.fetch(new Request(ORIGIN + "/request-access"), guarded(), ctx)).text();
  assert.match(form, /<label for="[^"]*organisation">Organisation <span class="optional">optional<\/span><\/label>/);
  assert.doesNotMatch(form, /name="organisation"[^>]*required/);
  const res = await worker.fetch(post({ ...good, organisation: "", role: "" }), guarded(), ctx);
  assert.equal(res.status, 303);
  assert.equal(rows()[0].organisation, "");
  let sent = { title: "", body: "" };
  const fetcher = (async (_u: string, init: RequestInit) => { sent = JSON.parse(String(init.body)); return new Response("{}", { status: 201 }); }) as typeof fetch;
  await notify({ DB: db, REQUESTS_REPO: "o/r", REQUESTS_GITHUB_TOKEN: "t" }, 8, { ...good, organisation: "", role: "" }, ORIGIN, fetcher);
  assert.doesNotMatch(sent.body, /Organisation|Role/);
});

test("with an email binding, each new request emails the owner, Reply-To the visitor, and is marked notified", async () => {
  const sent: Mail[] = [];
  const REQUESTS_EMAIL = { send: async (m: Mail) => { sent.push(m); return { messageId: "m1" }; } };
  const env = guarded({ REQUESTS_EMAIL, REQUESTS_EMAIL_FROM: "regex@example.test", REQUESTS_EMAIL_TO: "owner@example.test" });
  const res = await worker.fetch(post({ ...good, name: "Asha\nBcc: x@evil.test Rao" }), env, ctx);
  assert.equal(res.status, 303);
  await Promise.all(waits);
  assert.equal(sent.length, 1);
  const [m] = sent;
  assert.deepEqual(m.from, { email: "regex@example.test", name: "Regex" });
  assert.equal(m.to, "owner@example.test");
  assert.equal(m.replyTo, "asha@example.test");
  assert.equal(m.subject, "Regex access request 1: Asha Bcc: x@evil.test Rao", "the visitor's text stays on one line in the subject");
  assert.match(m.text, /Name: Asha Bcc: x@evil.test Rao\nEmail: asha@example.test\nOrganisation: Sample Bank\nRole: Architect\n/);
  assert.match(m.text, /What they would use it for:\nTracking deposit rule changes/);
  assert.match(m.text, /https:\/\/regex.test\/access-requests/);
  assert.equal(rows()[0].notified, 1);
});

test("an email that Cloudflare refuses leaves the request stored and not notified, and logs only the code", async () => {
  const logged: unknown[][] = [];
  const realError = console.error;
  console.error = (...a: unknown[]) => { logged.push(a); };
  try {
    const REQUESTS_EMAIL = { send: async () => { throw Object.assign(new Error("recipient Asha"), { code: "E_RECIPIENT_NOT_ALLOWED" }); } };
    const res = await worker.fetch(post(good), guarded({ REQUESTS_EMAIL, REQUESTS_EMAIL_FROM: "r@example.test", REQUESTS_EMAIL_TO: "o@example.test" }), ctx);
    assert.equal(res.status, 303);
    await Promise.all(waits);
  } finally { console.error = realError; }
  assert.equal(rows().length, 1);
  assert.equal(rows()[0].notified, 0);
  assert.deepEqual(logged, [["access request email failed", 1, "E_RECIPIENT_NOT_ALLOWED"]]);
  // Without a from or to address, the binding alone sends nothing.
  let calls = 0;
  await mail({ DB: db, REQUESTS_EMAIL: { send: async () => { calls++; return {}; } } }, 1, good, ORIGIN).catch(() => {});
  assert.equal(calls, 0);
});

test("bots, other sites and repeats store nothing new", async () => {
  assert.equal((await worker.fetch(post({ ...good, website: "http://spam.test" }), guarded(), ctx)).status, 303, "the hidden field looks sent");
  assert.equal(rows().length, 0);
  assert.equal((await worker.fetch(post(good, { origin: "https://elsewhere.test" }), guarded(), ctx)).status, 403);
  assert.equal((await worker.fetch(post(good, { origin: "null", "sec-fetch-site": "cross-site" }), guarded(), ctx)).status, 403);
  assert.equal((await worker.fetch(post(good, { origin: "null" }), guarded(), ctx)).status, 403, "null origin with no other signal");
  assert.equal(rows().length, 0);
  await worker.fetch(post(good), guarded(), ctx);
  await worker.fetch(post({ ...good, email: "ASHA@example.test" }), guarded(), ctx);
  assert.equal(rows().length, 1, "one open request per email");
  const html = await (await worker.fetch(post({ ...good, name: "<script>x</script>", email: "b@example.test" }), guarded(), ctx)).text();
  assert.equal(html, "");
});

test("past the daily limit the form says to come back tomorrow", async () => {
  const now = new Date().toISOString();
  const ins = db.raw.prepare("INSERT INTO access_request (created_at, name, email, organisation, reason) VALUES (?, 'n', ?, 'o', 'r')");
  for (let i = 0; i < 50; i++) ins.run(now, `p${i}@example.test`);
  const res = await worker.fetch(post(good), guarded(), ctx);
  assert.equal(res.status, 429);
  assert.match(await res.text(), /try again tomorrow/);
});

test("owner list: local runs open it; a deployment shows it only to the listed admins, who can mark requests", async () => {
  await worker.fetch(post({ ...good, name: "<b>Asha</b>" }), guarded(), ctx);
  const open: Env = { DB: db };
  const res = await worker.fetch(new Request(ORIGIN + "/access-requests"), open, ctx);
  assert.equal(res.status, 200);
  const body = await res.text();
  assert.match(body, /1 waiting/);
  assert.match(body, /&lt;b&gt;Asha&lt;\/b&gt;/, "what the visitor wrote is escaped");
  assert.match(body, /asha@example.test/);
  const mark = new Request(ORIGIN + "/access-requests/1", { method: "POST", headers: { origin: ORIGIN }, body: new URLSearchParams({ state: "approved" }) });
  assert.equal((await worker.fetch(mark, open, ctx)).status, 303);
  assert.equal(rows()[0].state, "approved");
  assert.ok(rows()[0].decided_at);
  const bad = new Request(ORIGIN + "/access-requests/1", { method: "POST", headers: { origin: ORIGIN }, body: new URLSearchParams({ state: "deleted" }) });
  assert.equal((await worker.fetch(bad, open, ctx)).status, 400);
  const cross = new Request(ORIGIN + "/access-requests/1", { method: "POST", headers: { origin: "https://elsewhere.test" }, body: new URLSearchParams({ state: "declined" }) });
  assert.equal((await worker.fetch(cross, open, ctx)).status, 403);
  assert.equal(rows()[0].state, "approved");
});

test("/signin sends a signed-in reader back to a path on this site, never elsewhere", () => {
  const go = (q: string) => signedIn(new URL(ORIGIN + "/signin" + q)).headers.get("location");
  assert.equal(go(""), "/");
  assert.equal(go("?next=/products/upi"), "/products/upi");
  assert.equal(go("?next=//evil.test"), "/");
  assert.equal(go("?next=https://evil.test"), "/");
  assert.equal(go("?next=/%5Cevil.test"), "/");
});

test("when D1 refuses the write, the visitor keeps the form and is told to try later", async () => {
  const refusing = { prepare: () => { throw new Error("D1_ERROR: daily row write limit"); } } as unknown as Env["DB"];
  const res = await worker.fetch(post(good), guarded({ DB: refusing }), ctx);
  assert.equal(res.status, 503);
  const body = await res.text();
  assert.match(body, /could not save your request just now/);
  assert.match(body, /value="Sample Bank"/);
});
