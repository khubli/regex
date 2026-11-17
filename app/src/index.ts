// The Worker: routes, the "as on" date, headers. Static files in public/ are served before this runs.
import type { Db } from "./db.ts";
import { isIsoDate, todayInIndia } from "./model.ts";
import * as P from "./pages.ts";
import { notFound, type Ctx } from "./views.ts";

export type Env = { DB: Db };

const HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "private, max-age=60",
  "content-security-policy": "default-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'",
  "x-content-type-options": "nosniff",
  "referrer-policy": "no-referrer",
};

export async function handle(request: Request, db: Db, today = todayInIndia()): Promise<Response> {
  const url = new URL(request.url);
  if (request.method !== "GET" && request.method !== "HEAD") return new Response("Method not allowed", { status: 405 });
  const on = url.searchParams.get("on");
  const ctx: Ctx = { today, on: isIsoDate(on) ? on : today };
  const parts = url.pathname.split("/").filter(Boolean).map(decodeURIComponent);
  let page: string | null = null, what = "page";
  if (parts.length === 0) page = await P.landing(db, ctx);
  else if (parts.length === 2 && parts[0] === "products") { what = "product"; page = await P.product(db, ctx, parts[1]); }
  else if (parts.length === 2 && parts[0] === "changes") { what = "change"; page = await P.change(db, ctx, parts[1]); }
  else if (parts.length === 2 && parts[0] === "paragraphs" && /^\d+$/.test(parts[1])) {
    what = "paragraph"; page = await P.paragraph(db, ctx, Number(parts[1]));
  }
  return page === null
    ? new Response(notFound(ctx, what), { status: 404, headers: HEADERS })
    : new Response(page, { headers: HEADERS });
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    try {
      return await handle(request, env.DB);
    } catch (err) {
      console.error("request failed", new URL(request.url).pathname, err instanceof Error ? err.name : "error");
      return new Response("Something went wrong. Please try again later.", { status: 500, headers: { "content-type": "text/plain" } });
    }
  },
};
