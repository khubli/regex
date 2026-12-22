// Requests to read a private deployment. The site sits behind Cloudflare Access; a visitor whose
// email is not on its allow list lands on /request-access (a path the deployment leaves outside
// Access), says who they are, and the owner approves or declines at /access-requests. With a Cloudflare
// token set (grant.ts), approving adds the email to the Access policy; without one the owner adds it by hand.
// The request page is the only thing the Worker serves without a sign-in. It shows no Regex content: only what
// is covered (regulators, product names, a count of entries) and a sample entry from the public demo, which is invented.
import { type Db, products } from "./db.ts";
import { Html, html, raw } from "./html.ts";
import { productName } from "./model.ts";
import { disclaimerLine, layout, regulator, type Ctx } from "./views.ts";
import { canGrant, setAccess, type GrantEnv } from "./grant.ts";

// How the owner hears of a new request (either, both or neither; with neither, requests are only stored):
// - REQUESTS_EMAIL (a Cloudflare send_email binding), REQUESTS_EMAIL_FROM and REQUESTS_EMAIL_TO: the Worker emails
//   the owner, Reply-To the visitor. On Cloudflare's free plan the "to" address must be a verified destination address
//   of the account's Email Routing, and the "from" address on a domain that has Email Routing.
// - REQUESTS_REPO ("owner/name") and REQUESTS_GITHUB_TOKEN (a secret with Issues write on that repo): each new request
//   opens an issue there. GitHub does not email anyone about an issue they opened themselves, so a token of the owner's
//   own account opens issues the owner is never emailed about.
// ACCESS_ADMINS: comma-separated emails that may read the requests at /access-requests.
// ACCESS_ACCOUNT_ID, ACCESS_API_TOKEN: see grant.ts.
// OWNER_NAME and OWNER_URL (optional): a "By <name> · <site>" line in the request page's footer, so a visitor
// who cannot sign in can see whose Regex this is. OWNER_URL is shown only with OWNER_NAME, and only if it is https.
// DISCLAIMER (optional): shown under the by-line, as in every other page's footer.
export type RequestEnv = GrantEnv & { DB: Db; ASSETS?: { fetch(r: Request): Promise<Response> };
  REQUESTS_REPO?: string; REQUESTS_GITHUB_TOKEN?: string;
  REQUESTS_EMAIL?: SendEmail; REQUESTS_EMAIL_FROM?: string; REQUESTS_EMAIL_TO?: string; ACCESS_ADMINS?: string; OWNER_NAME?: string; OWNER_URL?: string; DISCLAIMER?: string };
type Wait = { waitUntil(p: Promise<unknown>): void };
/** The part of Cloudflare's send_email binding used here: the structured send() of Email Service. */
export type Mail = { from: { email: string; name: string }; to: string; replyTo: string; subject: string; text: string };
export type SendEmail = { send(message: Mail): Promise<unknown> };

export const PUBLIC_PATH = "/request-access";
const ASSET_PREFIX = PUBLIC_PATH + "/assets";
// The public page cannot load /styles.css or /fonts, which sit behind Access, so it gets them here.
const ASSETS = new Set(["/styles.css", "/icon.svg", "/fonts/funnel-display.woff2", "/fonts/funnel-sans.woff2",
  "/fonts/dm-mono-400.woff2", "/fonts/dm-mono-500.woff2"]);
const DAILY_LIMIT = 50;        // requests a day from everyone together; past it the form says try tomorrow
const REPEAT_DAYS = 30;        // a second request from the same email while one is open is not stored again
const LIMITS = { name: 100, email: 200, organisation: 150, role: 100, reason: 1500 };
const DEMO_URL = "https://khubli.github.io/regex/";   // the engine's public demo: invented regulators, circulars and banks

const HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "no-store",
  "content-security-policy": "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
  "x-content-type-options": "nosniff",
  "referrer-policy": "no-referrer",
};
const page = (body: string, status = 200) => new Response(body, { status, headers: HEADERS });

export const isPublic = (path: string) => path === PUBLIC_PATH || path.startsWith(PUBLIC_PATH + "/");

type Form = { name: string; email: string; organisation: string; role: string; reason: string };
type Errors = Partial<Record<keyof Form, string>>;
const EMAIL = /^[^\s@<>"]+@[^\s@<>"]+\.[^\s@<>"]{2,}$/;

export function validate(f: Form): Errors {
  const e: Errors = {};
  if (!f.name) e.name = "Your name, please.";
  if (!f.email) e.email = "The email you will sign in with.";
  else if (!EMAIL.test(f.email)) e.email = "That does not look like an email address.";
  if (!f.reason) e.reason = "A line or two on what you would use Regex for.";
  for (const k of Object.keys(LIMITS) as (keyof Form)[]) {
    if (f[k].length > LIMITS[k]) e[k] = `Please keep this under ${LIMITS[k]} characters.`;
  }
  return e;
}

const clean = (v: unknown) => (typeof v === "string" ? v : "").replace(/\r\n?/g, "\n").replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, "").trim();

/** The page, its form, its own copy of the stylesheet and fonts. No sign-in needed. */
export async function requestAccess(request: Request, env: RequestEnv, wait: Wait, now = new Date()): Promise<Response> {
  const url = new URL(request.url);
  if (url.pathname.startsWith(ASSET_PREFIX + "/")) {
    const path = url.pathname.slice(ASSET_PREFIX.length);
    if (request.method !== "GET" || !ASSETS.has(path) || !env.ASSETS) return new Response("Not found", { status: 404 });
    const res = await env.ASSETS.fetch(new Request(new URL(path, url.origin)));
    const out = new Response(res.body, res);
    out.headers.set("cache-control", "public, max-age=86400");
    return out;
  }
  const by = html`${byline(env)}${disclaimerLine(env.DISCLAIMER)}`;
  if (url.pathname !== PUBLIC_PATH) return page(shell("Not found", html`<h1>Not found</h1><p class="lead"><a href="${PUBLIC_PATH}">Request access</a>.</p>`, by), 404);
  if (request.method === "GET" || request.method === "HEAD") {
    return page(url.searchParams.get("sent") === "1" ? sentPage(by) : formPage(empty(), {}, undefined, by, await coverage(env.DB)));
  }
  if (request.method !== "POST") return new Response("Method not allowed", { status: 405 });
  if (!sameOrigin(request, url)) return new Response("Forbidden", { status: 403 });

  const data = await request.formData().catch(() => null);
  if (!data) return page(formPage(empty(), { reason: "The form did not arrive. Please try again." }, undefined, by, await coverage(env.DB)), 400);
  const f: Form = { name: clean(data.get("name")), email: clean(data.get("email")).toLowerCase(), organisation: clean(data.get("organisation")),
    role: clean(data.get("role")), reason: clean(data.get("reason")) };
  if (clean(data.get("website"))) return sent(url);                     // the hidden field: a bot filled it in
  const errors = validate(f);
  if (Object.keys(errors).length) return page(formPage(f, errors, undefined, by, await coverage(env.DB)), 400);

  try {
    return await store(env, wait, url, f, now, by);
  } catch (err) {
    // D1 can refuse writes for a while (the free plan's daily write limit, say). Keep what they typed and say so.
    console.error("access request not stored", err instanceof Error ? `${err.name}: ${err.message.slice(0, 200)}` : "error");
    return page(formPage(f, {}, "We could not save your request just now. Please try again in a few hours.", by), 503);
  }
}

async function store(env: RequestEnv, wait: Wait, url: URL, f: Form, now: Date, by: Html): Promise<Response> {
  const at = now.toISOString();
  const dayAgo = new Date(now.getTime() - 86_400_000).toISOString();
  const today = await env.DB.prepare("SELECT count(*) AS n FROM access_request WHERE created_at >= ?1").bind(dayAgo).first<{ n: number }>();
  if ((today?.n ?? 0) >= DAILY_LIMIT) return page(formPage(f, {}, "Too many requests have come in today. Please try again tomorrow.", by), 429);
  const since = new Date(now.getTime() - REPEAT_DAYS * 86_400_000).toISOString();
  const open = await env.DB.prepare("SELECT id FROM access_request WHERE email = ?1 AND state = 'new' AND created_at >= ?2").bind(f.email, since).first();
  if (open) return sent(url);                                           // already waiting: say the same thing, store nothing new

  const row = await env.DB.prepare(`INSERT INTO access_request (created_at, name, email, organisation, role, reason)
    VALUES (?1, ?2, ?3, ?4, ?5, ?6) RETURNING id`).bind(at, f.name, f.email, f.organisation, f.role || null, f.reason).first<{ id: number }>();
  console.log("access request stored", row?.id);
  if (row && canMail(env)) wait.waitUntil(mail(env, row.id, f, url.origin));
  if (row && env.REQUESTS_REPO && env.REQUESTS_GITHUB_TOKEN) wait.waitUntil(notify(env, row.id, f, url.origin));
  return sent(url);
}

const sent = (url: URL) => new Response(null, { status: 303, headers: { location: new URL(PUBLIC_PATH + "?sent=1", url.origin).toString(), "cache-control": "no-store" } });
const empty = (): Form => ({ name: "", email: "", organisation: "", role: "", reason: "" });

// A form posted from another site is refused. Browsers send Origin on every POST.
// Sec-Fetch-Site is the reliable signal: under this site's no-referrer policy a browser sends
// "Origin: null" even for its own form, so Origin alone would refuse every real post.
function sameOrigin(request: Request, url: URL): boolean {
  const site = request.headers.get("sec-fetch-site");
  if (site) return site === "same-origin";
  const origin = request.headers.get("origin");
  return !origin || origin === url.origin;
}

const canMail = (env: RequestEnv) => !!(env.REQUESTS_EMAIL && env.REQUESTS_EMAIL_FROM && env.REQUESTS_EMAIL_TO);
const oneLine = (s: string) => s.replace(/\s+/g, " ").trim();

/** Emails the owner, Reply-To the visitor, so answering the email writes to them. Plain text only: nothing the visitor wrote is markup. */
export async function mail(env: RequestEnv, id: number, f: Form, origin: string): Promise<void> {
  if (!canMail(env)) return;
  const text = [
    `Someone asked to read ${origin}.`, "",
    `Name: ${oneLine(f.name)}`, `Email: ${f.email}`,
    ...(f.organisation ? [`Organisation: ${oneLine(f.organisation)}`] : []), ...(f.role ? [`Role: ${oneLine(f.role)}`] : []),
    "", "What they would use it for:", f.reason, "",
    ...(canGrant(env)
      ? [`To let them in, approve it at ${origin}/access-requests (that adds the email to Access).`]
      : ["To let them in: Cloudflare Zero Trust, Access, Applications, the site's application, its Allow policy, add the email above.",
        `Then mark it approved at ${origin}/access-requests.`]),
    "Reply to this email to write to them.", "", `Request ${id}.`,
  ].join("\n");
  try {
    await env.REQUESTS_EMAIL!.send({ from: { email: env.REQUESTS_EMAIL_FROM!, name: "Regex" }, to: env.REQUESTS_EMAIL_TO!,
      replyTo: f.email, subject: `Regex access request ${id}: ${oneLine(f.name).slice(0, 60)}`, text });
    await env.DB.prepare("UPDATE access_request SET notified = 1 WHERE id = ?1").bind(id).run();
    console.log("access request emailed", id);
  } catch (err) {
    // Email Service errors carry a code (E_RECIPIENT_NOT_ALLOWED, E_SENDER_DOMAIN_NOT_AVAILABLE, ...): log that, never the text.
    const code = err && typeof err === "object" && "code" in err ? String((err as { code: unknown }).code) : err instanceof Error ? err.name : "error";
    console.error("access request email failed", id, code);
  }
}

/** Opens an issue in the owner's repo, which GitHub emails to them unless the token is their own. What the visitor wrote goes in a fenced block, so it cannot mention anyone. */
export async function notify(env: RequestEnv, id: number, f: Form, origin: string, fetcher: typeof fetch = fetch): Promise<void> {
  const fence = (s: string) => "~~~text\n" + s.replace(/~{3,}/g, "~~") + "\n~~~";
  const body = [
    `Someone asked to read ${origin}.`, "",
    "**Name**", fence(f.name), "**Email**", fence(f.email),
    ...(f.organisation ? ["**Organisation**", fence(f.organisation)] : []), ...(f.role ? ["**Role**", fence(f.role)] : []), "**What they would use it for**", fence(f.reason), "",
    ...(canGrant(env)
      ? [`To let them in, approve it at ${origin}/access-requests (that adds the email to Access), then close this issue.`]
      : ["To let them in: Cloudflare Zero Trust, Access, Applications, the site's application, its Allow policy, add the email above.",
        `Then mark it approved at ${origin}/access-requests and close this issue.`]),
    "", `Request ${id}.`,
  ].join("\n");
  try {
    const res = await fetcher(`https://api.github.com/repos/${env.REQUESTS_REPO}/issues`, {
      method: "POST",
      headers: { authorization: `Bearer ${env.REQUESTS_GITHUB_TOKEN}`, accept: "application/vnd.github+json",
        "content-type": "application/json", "user-agent": "regex-worker", "x-github-api-version": "2022-11-28" },
      body: JSON.stringify({ title: `Access request ${id}: ${f.name.slice(0, 60)}`.replace(/@/g, "(at)"), body }),
    });
    if (!res.ok) { console.error("access request notify failed", id, res.status); return; }
    await env.DB.prepare("UPDATE access_request SET notified = 1 WHERE id = ?1").bind(id).run();
  } catch (err) {
    console.error("access request notify failed", id, err instanceof Error ? err.name : "error");
  }
}

// ---- the owner's list, behind Access

type Row = Form & { id: number; created_at: string; state: string; decided_at: string | null; notified: number; role: string | null };

/** /access-requests: the owner reads requests and marks each one approved or declined. */
export async function adminRequests(request: Request, env: RequestEnv, ctx: Ctx, email: string | null, open: boolean, now = new Date()): Promise<Response> {
  const admins = (env.ACCESS_ADMINS ?? "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
  const allowed = open || (email !== null && email !== "" && admins.includes(email));
  if (!allowed) return page(layout(ctx, "Not found", html`<div class="page-head"><h1>Not found</h1><p>There is no page here. <a href="/">Back to the start</a>.</p></div>`), 404);
  const url = new URL(request.url);
  const m = url.pathname.match(/^\/access-requests\/(\d+)$/);
  if (request.method === "POST" && m) {
    if (!sameOrigin(request, url)) return new Response("Forbidden", { status: 403 });
    const state = clean((await request.formData()).get("state"));
    if (!["approved", "declined", "new"].includes(state)) return new Response("Bad request", { status: 400 });
    const id = Number(m[1]);
    const row = await env.DB.prepare("SELECT email, state FROM access_request WHERE id = ?1").bind(id).first<{ email: string; state: string }>();
    if (!row) return new Response("Not found", { status: 404 });
    // Approving adds the email to Access; moving an approved request away removes it. If Cloudflare refuses,
    // the request keeps its state, so the list never says someone is in (or out) when they are not.
    let note = "";
    const grant = state === "approved" && row.state !== "approved";
    const revoke = state !== "approved" && row.state === "approved";
    if (canGrant(env) && (grant || revoke)) {
      const r = await setAccess(env, row.email, grant);
      if (!r.ok) {
        console.error("access policy not changed", id, r.why);
        return back(id, grant ? "grant-failed" : "revoke-failed");
      }
      console.log("access policy", grant ? "granted" : "revoked", id, r.changed ? "changed" : "already so");
      note = grant ? "granted" : r.kept ? "kept" : "revoked";
    }
    await env.DB.prepare("UPDATE access_request SET state = ?1, decided_at = ?2 WHERE id = ?3")
      .bind(state, state === "new" ? null : now.toISOString(), id).run();
    return back(id, note);
  }
  if (url.pathname !== "/access-requests") return page(layout(ctx, "Not found", html`<div class="page-head"><h1>Not found</h1></div>`), 404);
  if (request.method !== "GET" && request.method !== "HEAD") return new Response("Method not allowed", { status: 405 });
  const rows = (await env.DB.prepare("SELECT * FROM access_request ORDER BY state = 'new' DESC, created_at DESC LIMIT 500").all<Row>()).results;
  const done = url.searchParams.get("done") ?? "";
  const which = Number(url.searchParams.get("id"));
  const subject = rows.find((r) => r.id === which)?.email ?? "the email";
  const notice = Object.hasOwn(DONE, done) ? { ok: !done.endsWith("-failed"), text: DONE[done](subject) } : undefined;
  return page(adminPage(ctx, rows, canGrant(env), notice));
}

const back = (id: number, done: string) => new Response(null, { status: 303,
  headers: { location: done ? `/access-requests?done=${done}&id=${id}` : "/access-requests", "cache-control": "no-store" } });

// What the owner is told after a decision. Fixed sentences: nothing from the query string is shown.
const DONE: Record<string, (email: string) => string> = {
  granted: (e) => `Approved. ${e} is on the Access allow list and can sign in now.`,
  kept: (e) => `${e} is an admin, so it stays on the Access allow list.`,
  revoked: (e) => `${e} is off the Access allow list. A session already open lasts until it expires.`,
  "grant-failed": (e) => `Cloudflare did not add ${e}, so the request is unchanged. Try again, or add it in Zero Trust by hand; the Worker's log says why.`,
  "revoke-failed": (e) => `Cloudflare did not remove ${e}, so the request is still approved. Try again, or remove it in Zero Trust by hand; the Worker's log says why.`,
};

const STATE: Record<string, string> = { new: "Waiting", approved: "Approved", declined: "Declined" };

function adminPage(ctx: Ctx, rows: Row[], auto: boolean, notice?: { ok: boolean; text: string }): string {
  const waiting = rows.filter((r) => r.state === "new").length;
  const button = (r: Row, state: string, label: string, cls: string) => html`<form method="post" action="${`/access-requests/${r.id}`}">
<input type="hidden" name="state" value="${state}"><button class="btn ${cls} btn--small" type="submit">${label}</button></form>`;
  const body = html`<div class="page-head"><p class="crumbs">Owner only</p><h1>Access requests</h1>
<p class="meta">${waiting} waiting. ${auto
    ? "Approving adds the email to the Access allow list; declining or reopening an approved request takes it off."
    : "Marking a request approved does not change Access: add the email to the Allow policy of the Access application first."}</p>
${notice ? html`<p class="${notice.ok ? "ask__banner ask__banner--ok" : "ask__banner"}" role="status">${notice.text}</p>` : ""}</div>
${rows.length ? html`<ul class="rows requests">${rows.map((r) => html`<li class="row request request-${r.state}">
<div class="row-top"><span class="status status-${r.state === "new" ? "upcoming" : r.state === "approved" ? "in-force" : "expired"}">${STATE[r.state] ?? r.state}</span>
<span class="meta">${r.created_at.slice(0, 16).replace("T", " ")} UTC${r.notified ? "" : " · owner not notified"}</span></div>
<h3>${r.name} <span class="meta">${[r.organisation, r.role].filter(Boolean).join(" · ")}</span></h3>
<p class="mono request-email">${r.email}</p>
<p class="text">${r.reason}</p>
<div class="btn-row">${r.state !== "approved" ? button(r, "approved", auto ? "Approve and let in" : "Mark approved", "btn--primary") : ""}${r.state !== "declined" ? button(r, "declined", "Decline", "btn--secondary") : ""}${r.state !== "new" ? button(r, "new", "Back to waiting", "btn--secondary") : ""}</div>
</li>`)}</ul>` : html`<p class="empty">No requests yet. The request page is at <a href="${PUBLIC_PATH}">${PUBLIC_PATH}</a>.</p>`}`;
  return layout(ctx, "Access requests", body);
}

// ---- the public page

/** "By <name> · <site>" for the footer, from OWNER_NAME and OWNER_URL; empty when OWNER_NAME is unset. */
export function byline(env: Pick<RequestEnv, "OWNER_NAME" | "OWNER_URL">): Html {
  const name = (env.OWNER_NAME ?? "").trim();
  if (!name) return html``;
  let link: Html | string = "";
  try {
    const u = new URL((env.OWNER_URL ?? "").trim());
    if (u.protocol === "https:") link = html` · <a href="${u.href}">${u.host + (u.pathname === "/" ? "" : u.pathname)}</a>`;
  } catch { /* no URL, or not one: the name alone */ }
  return html`<p class="footer__by">By ${name}${link}</p>`;
}

function shell(title: string, main: Html, by: Html = html``): string {
  const a = ASSET_PREFIX;
  return "<!doctype html>" + html`<html lang="en" data-radius="sharp" data-buttons="tonal"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>${title} · Regex</title><meta name="robots" content="noindex">
<link rel="preload" href="${a}/fonts/funnel-sans.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="${a}/fonts/funnel-display.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="${a}/styles.css"><link rel="icon" href="${a}/icon.svg" type="image/svg+xml"><meta name="theme-color" content="#eef0f3"></head>
<body><header class="nav"><div class="wrap nav__bar nav__bar--ask"><a class="nav__logo" href="/"><span class="mark" aria-hidden="true"></span>Regex</a>
<a class="nav__signin" href="/signin">Sign in</a></div></header>
<main id="top"><section class="hero ask" data-enter><div class="wrap">${main}</div></section></main>
<footer class="footer closing"><div class="wrap footer__in"><p class="footer__name">Regex</p>
${by}<p class="footer__legal">Regex, regulator explorer. RBI, NPCI, SEBI and FIU-IND rule changes for bank and broker tech teams.</p></div></footer>
</body></html>`.value;
}

function field(f: Form, e: Errors, k: keyof Form, label: string, opts: { type?: string; hint?: string; optional?: boolean; area?: boolean; auto?: string } = {}): Html {
  const id = "f-" + k, err = e[k];
  const describe = [opts.hint ? id + "-hint" : "", err ? id + "-err" : ""].filter(Boolean).join(" ");
  const common = raw(`id="${id}" name="${k}" maxlength="${LIMITS[k]}"${opts.optional ? "" : " required"}${describe ? ` aria-describedby="${describe}"` : ""}${err ? ' aria-invalid="true"' : ""}${opts.auto ? ` autocomplete="${opts.auto}"` : ""}`);
  return html`<div class="ask__field${err ? " has-error" : ""}"><label for="${id}">${label}${opts.optional ? html` <span class="optional">optional</span>` : ""}</label>
${opts.hint ? html`<p class="ask__hint" id="${id}-hint">${opts.hint}</p>` : ""}
${opts.area ? html`<textarea ${common} rows="4">${f[k]}</textarea>` : html`<input type="${opts.type ?? "text"}" ${common} value="${f[k]}">`}
${err ? html`<p class="ask__error" id="${id}-err">${err}</p>` : ""}</div>`;
}

/** What the site covers, read from its own tables: regulators, covered products and how many change entries.
 * Null when the tables cannot be read, and the page then says only what holds for any Regex. */
export type Coverage = { regulators: string[]; products: string[]; entries: number };
export async function coverage(db: Db): Promise<Coverage | null> {
  try {
    const [all, regs, n] = await Promise.all([
      products(db),
      db.prepare(`SELECT DISTINCT s.name FROM document d JOIN source s ON s.id = d.source_id WHERE d.type = 'baseline' ORDER BY s.id`).all<{ name: string }>(),
      db.prepare("SELECT count(*) AS n FROM change").first<{ n: number }>(),
    ]);
    return { regulators: regs.results.map((r) => regulator(r.name)), products: all.filter((p) => p.covered).map((p) => listName(p.name)),
      entries: n?.n ?? 0 };
  } catch {
    return null;
  }
}

// Mid-sentence a product keeps its acronym (UPI, CASA) and is otherwise lower case: "CASA, term deposits and UPI".
const listName = (name: string) => { const shown = productName(name); return shown === name.charAt(0).toUpperCase() + name.slice(1) ? name : shown; };
const list = (xs: string[]) => xs.length < 2 ? xs.join("") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1];
const plural = (n: number, one: string, many = one + "s") => `${n.toLocaleString("en-IN")} ${n === 1 ? one : many}`;

function intro(): Html {
  return html`<div class="ask__head"><p class="notice">Private preview</p>
<h1 id="ask-h">What RBI, NPCI, SEBI and FIU-IND changed, paragraph by paragraph.</h1>
<p class="hero__lead">For the people who build bank and broker systems. Each circular becomes a change entry: the paragraphs it amends, the old and new text side by side, who must act and the date to comply by.</p>
<p class="ask__more">Regex is open to a few readers while it is built. Ask for access with the form, and once your email is added you can sign in with it.</p></div>`;
}

function facts(c: Coverage | null): Html {
  const regs = c?.regulators.length ? c.regulators : ["RBI", "NPCI", "SEBI"];
  return html`<section class="ask__cover" aria-labelledby="ask-cover"><h2 id="ask-cover">What it covers</h2><ul class="ask__facts">
<li><b>${list(regs)}</b> rulebooks, read paragraph by paragraph</li>
${c?.products.length ? html`<li><b>${plural(c.products.length, "product")}</b>: <span class="ask__products">${list(c.products)}</span></li>` : ""}
${c?.entries ? html`<li><b>${plural(c.entries, "change entry", "change entries")}</b> so far, each with who must act and by when</li>` : ""}
<li><b>Every line</b> linked to the regulator's paragraph, and Regex's reading labelled apart from the regulator's words</li></ul></section>`;
}

// One entry from the public demo, drawn small: invented regulator, bank and dates, so nothing real is shown before sign-in.
function sample(): Html {
  return html`<section class="ask__sample" aria-labelledby="ask-sample"><h2 id="ask-sample">What an entry looks like</h2>
<div class="window ask__entry"><p class="row-top"><span class="chip reg">RBI</span><span class="status status-upcoming">Upcoming</span></p>
<p class="ask__entry-title">Published rates bind every branch; bulk jars may be priced by run-off weight</p>
<dl class="ask__entry-facts"><div><dt>Comply by</dt><dd>1 Sep 2031</dd></div><div><dt>Who must act</dt><dd>Lantern banks</dd></div><div><dt>Amends</dt><dd class="mono">4(2), 5(2)(iii)</dd></div></dl>
<p class="ask__entry-label">Old and new text · <span class="mono">4(2)</span></p>
<p class="ask__entry-diff">The rates on offer shall be the same at every branch<del>.</del><ins> and shall be shown on the bank’s website before a jar is opened.</ins></p>
<div class="ask__entry-interp"><p class="ask__entry-label">System impact · Regex's interpretation</p><p>Jar opening validates the rate against the published schedule.</p></div></div>
<p class="small ask__demo">An invented regulator and bank, from the <a href="${DEMO_URL}">public demo</a>, which you can open now without signing in.</p></section>`;
}

const NEXT = html`<ol class="ask__steps">
<li><b>The owner reads each request by hand</b>, usually within a few days.</li>
<li><b>Once your email is added</b>, sign in at this address with it. Nothing else needs doing on your side.</li>
<li><b>Read it here, or ask your assistant.</b> The same rules answer Claude, ChatGPT or any MCP client at <span class="mono">/mcp</span>, with a citation for every rule.</li></ol>`;

function next(): Html {
  return html`<section class="ask__next" aria-labelledby="ask-next"><h2 id="ask-next">What happens next</h2>${NEXT}</section>`;
}

export function formPage(f: Form, e: Errors, banner?: string, by: Html = html``, cover: Coverage | null = null): string {
  const failed = Object.keys(e).length > 0;
  // Source order is the phone order: the pitch, the form, then the detail. On wide screens the form sits on the right.
  return shell("Request access", html`<div class="ask__grid" aria-labelledby="ask-h">${intro()}
<form class="window ask__form" method="post" action="${PUBLIC_PATH}" novalidate aria-labelledby="ask-form">
<h2 id="ask-form">Request access</h2>
${banner ? html`<p class="ask__banner" role="alert">${banner}</p>` : failed ? html`<p class="ask__banner" role="alert">Please check the fields marked below.</p>` : ""}
${field(f, e, "name", "Name", { auto: "name" })}
${field(f, e, "email", "Email", { type: "email", auto: "email", hint: "The one you will sign in with. If you already tried to sign in, use that same address." })}
${field(f, e, "organisation", "Organisation", { optional: true, auto: "organization" })}
${field(f, e, "role", "Role", { optional: true, auto: "organization-title" })}
${field(f, e, "reason", "What would you use Regex for?", { area: true })}
<div class="ask__trap" aria-hidden="true"><label for="f-website">Website</label><input id="f-website" name="website" tabindex="-1" autocomplete="off"></div>
<button class="btn btn--primary ask__send" type="submit">Request access</button>
<p class="small">Your details are read by the owner of Regex only, to decide on this request.</p>
<p class="small ask__have">Already have access? <a href="/signin">Sign in</a></p>
</form>
<div class="ask__detail">${sample()}${facts(cover)}${next()}</div></div>`, by);
}

function sentPage(by: Html): string {
  return shell("Request sent", html`<div class="ask__done" aria-labelledby="ask-h"><p class="notice">Request sent</p>
<h1 id="ask-h">Thanks. Your request is in.</h1>
<h2 class="ask__then">What happens next</h2>${NEXT}
<div class="btn-row"><a class="btn btn--secondary" href="/signin">Try signing in</a><a class="btn btn--secondary" href="${DEMO_URL}">Open the public demo</a></div></div>`, by);
}
