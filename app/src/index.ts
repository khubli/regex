// The Worker: routes, today's date, headers. Static files in public/ are served before this runs.
import { accessIdentity } from "./access.ts";
import { calendar, feed } from "./follow.ts";
import { handleMcp } from "./mcp.ts";
import type { Db } from "./db.ts";
import { isIsoDate, todayInIndia } from "./model.ts";
import * as P from "./pages.ts";
import { PUBLIC_PATH, adminRequests, isPublic, requestAccess, type RequestEnv } from "./requests.ts";
import { notFound, type Ctx } from "./views.ts";
import { countVisit, type VisitEnv } from "./visits.ts";

// ACCESS_TEAM_DOMAIN and ACCESS_AUD are set by a deployment behind Cloudflare Access; local runs leave both unset.
// DEMO_TODAY (YYYY-MM-DD) fixes "today" for local runs of the demo data, which is dated 2031; deployments leave it unset.
// CORRECTIONS_URL is where "report a correction" goes, with {slug} and {title} filled in; unset, no link is shown.
// DISCLAIMER (optional) is the instance's own words on whose views these are, such as "personal views, not my
// employer's"; every page's footer and the About page show it, and the public request page's footer too.
// Signed-out visitors: a deployment puts Access in front of /signin and /mcp only. Every other path reaches the
// Worker, which checks the Access token itself and sends a browser without one to /request-access, the public
// page where they can sign in (/signin, which Access guards, then back here) or ask to be let in.
// REQUESTS_REPO, REQUESTS_GITHUB_TOKEN and ACCESS_ADMINS are described in requests.ts; VISITS and VISITS_SITE
// (the optional page-view counter) in visits.ts.
export type Env = RequestEnv & VisitEnv & { DB: Db; ACCESS_TEAM_DOMAIN?: string; ACCESS_AUD?: string; CORRECTIONS_URL?: string; DISCLAIMER?: string; DEMO_TODAY?: string };

/** Product slugs that no longer exist. */
const RETIRED = ["deposits"];

const TEXT = { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" };

const HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "private, max-age=60",
  "content-security-policy": "default-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'",
  "x-content-type-options": "nosniff",
  "referrer-policy": "no-referrer",
};

export async function handle(request: Request, db: Db, today = todayInIndia(), corrections?: string, disclaimer?: string): Promise<Response> {
  const url = new URL(request.url);
  if (url.pathname === "/mcp") return handleMcp(request, db, today);
  if (request.method !== "GET" && request.method !== "HEAD") return new Response("Method not allowed", { status: 405 });
  const ctx: Ctx = { today, corrections, origin: url.origin, disclaimer };
  const parts = url.pathname.split("/").filter(Boolean).map(decodeURIComponent);
  // Feeds and calendars: every product (all) or one, by its slug
  const file = parts.length === 2 ? parts[1].match(/^([a-z0-9-]+)\.(xml|ics)$/) : null;
  if (file && ((parts[0] === "feeds" && file[2] === "xml") || (parts[0] === "calendar" && file[2] === "ics"))) {
    const slug = file[1] === "all" ? null : file[1];
    const out = file[2] === "xml" ? await feed(db, today, url.origin, slug) : await calendar(db, today, url.origin, slug);
    if (out === null) return new Response(notFound(ctx, "page"), { status: 404, headers: HEADERS });
    return new Response(out, { headers: { ...HEADERS, "content-type": file[2] === "xml" ? "application/atom+xml; charset=utf-8" : "text/calendar; charset=utf-8",
      ...(file[2] === "ics" ? { "content-disposition": `attachment; filename="regex-${file[1]}.ics"` } : {}) } });
  }
  let page: string | null = null, what = "page";
  if (parts.length === 0) page = await P.circulars(db, ctx);
  else if (parts.length === 1 && parts[0] === "products") page = await P.productsPage(db, ctx);
  else if (parts.length === 1 && parts[0] === "search") page = await P.search(db, ctx, url.searchParams.get("q") ?? "");
  else if (parts.length === 1 && parts[0] === "about") page = await P.about(db, ctx);
  else if (parts.length >= 2 && parts[0] === "products" && RETIRED.includes(parts[1])) {
    // Product addresses from before products were peers (28 Nov 2026) go to the map
    return new Response(null, { status: 301, headers: { location: "/products", "cache-control": "no-store" } });
  }
  else if (parts.length === 2 && parts[0] === "products") { what = "product"; page = await P.product(db, ctx, parts[1], url.searchParams.get("since")); }
  else if (parts.length === 3 && parts[0] === "products") { what = "topic"; page = await P.topic(db, ctx, parts[1], parts[2]); }
  else if (parts.length === 2 && parts[0] === "changes") { what = "change"; page = await P.change(db, ctx, parts[1]); }
  else if (parts.length === 2 && parts[0] === "paragraphs" && /^\d+$/.test(parts[1])) {
    what = "paragraph"; page = await P.paragraph(db, ctx, Number(parts[1]));
  }
  return page === null
    ? new Response(notFound(ctx, what), { status: 404, headers: HEADERS })
    : new Response(page, { headers: HEADERS });
}

/** /signin sits behind Access, so reaching the Worker means the reader is signed in: back to where they were going. */
export function signedIn(url: URL): Response {
  const next = url.searchParams.get("next") ?? "/";
  const safe = next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") ? next : "/";
  return new Response(null, { status: 302, headers: { location: safe, "cache-control": "no-store" } });
}

type WaitCtx = { waitUntil(p: Promise<unknown>): void };

export default {
  async fetch(request: Request, env: Env, ctx: WaitCtx = { waitUntil() {} }): Promise<Response> {
    const who = { email: null as string | null };
    const res = await respond(request, env, ctx, who);
    countVisit(request, res, who.email, env, ctx);
    return res;
  },
};

async function respond(request: Request, env: Env, ctx: WaitCtx, who: { email: string | null }): Promise<Response> {
  try {
    const path = new URL(request.url).pathname;
    if (isPublic(path)) return await requestAccess(request, env, ctx);
    const guarded = Boolean(env.ACCESS_TEAM_DOMAIN || env.ACCESS_AUD);
    let email: string | null = null;
    if (guarded) {
      if (!env.ACCESS_TEAM_DOMAIN || !env.ACCESS_AUD) {
        console.error("access is half configured");
        return new Response("This site is not configured correctly.", { status: 500, headers: TEXT });
      }
      email = await accessIdentity(request, { teamDomain: env.ACCESS_TEAM_DOMAIN, aud: env.ACCESS_AUD });
      who.email = email;
      if (email === null) {
        // A browser asking for a page goes to the request page; anything else (the MCP server, a POST) is refused.
        if (path !== "/mcp" && path !== "/signin" && (request.method === "GET" || request.method === "HEAD")) {
          return new Response(null, { status: 302, headers: { location: PUBLIC_PATH, "cache-control": "no-store" } });
        }
        return new Response("Sign in to see this page.", { status: 403, headers: TEXT });
      }
    }
    if (path === "/signin") return signedIn(new URL(request.url));
    const today = isIsoDate(env.DEMO_TODAY ?? null) ? env.DEMO_TODAY! : todayInIndia();
    if (path === "/access-requests" || path.startsWith("/access-requests/")) {
      return await adminRequests(request, env, { today, corrections: env.CORRECTIONS_URL, disclaimer: env.DISCLAIMER }, email, !guarded);
    }
    return await handle(request, env.DB, today, env.CORRECTIONS_URL, env.DISCLAIMER);
  } catch (err) {
    // The message says what broke (a D1 error, say); it carries no document text. Cut short all the same.
    console.error("request failed", new URL(request.url).pathname, err instanceof Error ? `${err.name}: ${err.message.slice(0, 200)}` : "error");
    return new Response("Something went wrong. Please try again later.", { status: 500, headers: TEXT });
  }
}
