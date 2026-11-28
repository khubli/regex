import assert from "node:assert/strict";
import { before, beforeEach, test } from "node:test";
import { accessIdentity, clearAccessCache, verifyAccess, type FetchCerts } from "../src/access.ts";
import { adminRequests } from "../src/requests.ts";
import worker from "../src/index.ts";
import { demoDb, requestsDb } from "./sqlite-d1.ts";

const CFG = { teamDomain: "sample-team.cloudflareaccess.com", aud: "sample-aud" };
const NOW = Date.UTC(2031, 7, 1);
let keys: CryptoKeyPair, other: CryptoKeyPair, certs: FetchCerts, fetched: number;

const enc = (o: unknown) => Buffer.from(JSON.stringify(o)).toString("base64url");
async function token(claims: Record<string, unknown> = {}, { key = keys.privateKey, kid = "k1", alg = "RS256" } = {}) {
  const head = enc({ alg, kid, typ: "JWT" });
  const body = enc({ iss: "https://" + CFG.teamDomain, aud: [CFG.aud], exp: NOW / 1000 + 600, iat: NOW / 1000, email: "reader@example.test", ...claims });
  const sig = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, new TextEncoder().encode(head + "." + body));
  return head + "." + body + "." + Buffer.from(sig).toString("base64url");
}
const req = (t?: string) => new Request("https://regex.test/", t ? { headers: { "cf-access-jwt-assertion": t } } : {});
const check = (t?: string) => verifyAccess(req(t), CFG, certs, NOW);

before(async () => {
  const alg = { name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" };
  keys = await crypto.subtle.generateKey(alg, true, ["sign", "verify"]) as CryptoKeyPair;
  other = await crypto.subtle.generateKey(alg, true, ["sign", "verify"]) as CryptoKeyPair;
  const jwk = { ...(await crypto.subtle.exportKey("jwk", keys.publicKey) as JsonWebKey), kid: "k1" };
  certs = async (url) => {
    fetched++;
    assert.equal(url, "https://sample-team.cloudflareaccess.com/cdn-cgi/access/certs");
    return { keys: [jwk] };
  };
});
beforeEach(() => { clearAccessCache(); fetched = 0; });

test("access: a token Access signed for this application passes", async () => {
  assert.equal(await check(await token()), true);
  assert.equal(await check(await token({ aud: CFG.aud })), true, "aud may be a single string");
  assert.equal(await check(await token()), true);
  assert.equal(fetched, 1, "signing keys are cached");
  const cookie = new Request("https://regex.test/", { headers: { cookie: "a=b; CF_Authorization=" + await token() } });
  assert.equal(await verifyAccess(cookie, CFG, certs, NOW), true, "the Access cookie works too");
  assert.equal(await verifyAccess(req(await token()), { ...CFG, teamDomain: "https://" + CFG.teamDomain + "/" }, certs, NOW), true);
});

test("access: anything else is refused", async () => {
  assert.equal(await check(), false, "no token");
  assert.equal(await check("not-a-token"), false);
  assert.equal(await check(await token({ aud: ["another-app"] })), false, "another application");
  assert.equal(await check(await token({ iss: "https://elsewhere.cloudflareaccess.com" })), false, "another team");
  assert.equal(await check(await token({ exp: NOW / 1000 - 1 })), false, "expired");
  assert.equal(await check(await token({}, { key: other.privateKey })), false, "signed by another key");
  assert.equal(await check(await token({}, { kid: "unknown" })), false, "unknown key id");
  assert.equal(await check(await token({}, { alg: "none" })), false, "unsigned");
  const t = await token();
  const forged = t.split(".");
  forged[1] = enc({ iss: "https://" + CFG.teamDomain, aud: [CFG.aud], exp: NOW / 1000 + 6000 });
  assert.equal(await check(forged.join(".")), false, "payload changed after signing");
});

test("access: a failure to fetch the signing keys refuses the request", async () => {
  const failing: FetchCerts = async () => { throw new Error("down"); };
  assert.equal(await verifyAccess(req(await token()), CFG, failing, NOW), false);
});

test("worker: with Access configured, a page without a token goes to the request page, anything else gets 403; half a configuration gets 500", async () => {
  const DB = demoDb();
  const sent = await worker.fetch(req(), { DB, ACCESS_TEAM_DOMAIN: CFG.teamDomain, ACCESS_AUD: CFG.aud });
  assert.equal(sent.status, 302);
  assert.equal(sent.headers.get("location"), "/request-access");
  assert.doesNotMatch(await sent.text(), /<html/i);
  const refused = await worker.fetch(new Request("https://regex.test/", { method: "POST" }), { DB, ACCESS_TEAM_DOMAIN: CFG.teamDomain, ACCESS_AUD: CFG.aud });
  assert.equal(refused.status, 403);
  const half = await worker.fetch(req(), { DB, ACCESS_AUD: CFG.aud });
  assert.equal(half.status, 500);
  const local = await worker.fetch(req(), { DB });
  assert.equal(local.status, 200, "local runs set neither and are open");
});

test("access: the signed-in email decides who reads the access requests", async () => {
  assert.equal(await accessIdentity(req(await token({ email: "Owner@Example.test" })), CFG, certs, NOW), "owner@example.test");
  assert.equal(await accessIdentity(req(await token({ email: undefined })), CFG, certs, NOW), "", "a service token has no email");
  assert.equal(await accessIdentity(req(), CFG, certs, NOW), null);
  const env = { DB: requestsDb(), ACCESS_ADMINS: "owner@example.test, second@example.test" };
  const list = new Request("https://regex.test/access-requests");
  const ctx = { today: "2031-08-01" };
  assert.equal((await adminRequests(list, env, ctx, "owner@example.test", false)).status, 200);
  assert.equal((await adminRequests(list, env, ctx, "second@example.test", false)).status, 200);
  assert.equal((await adminRequests(list, env, ctx, "reader@example.test", false)).status, 404, "another reader on the allow list");
  assert.equal((await adminRequests(list, env, ctx, "", false)).status, 404, "a service token");
  assert.equal((await adminRequests(list, { DB: env.DB }, ctx, "owner@example.test", false)).status, 404, "no admins set");
});
