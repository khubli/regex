// Optional page-view counter. A deployment that binds a KV namespace as VISITS gets one counter per
// site, page kind, referring site, country, day, kind of visitor and network, so it can see whether
// anyone reads the site and where they came from. Unbound (the default, and every local run), nothing
// is counted.
//
// No cookie, IP address, email or other identifier is stored. The referrer is cut to its host name,
// the page to its kind ("product", never which product), and the network is the company or ISP that
// Cloudflare names from the IP. An access admin's own views (ACCESS_ADMINS) are counted as "own",
// apart from everyone else's; the email is compared, never written.
//
// Key: visit:<site>:<page>:<referrer host>:<country>:<YYYY-MM-DD>:<visitor|own|preview|bot>:<network>
// The site is VISITS_SITE (default "regex"), so several sites can share one namespace and one stats page.

export type VisitStore = {
  get(key: string): Promise<string | null>;
  put(key: string, value: string, options: { metadata: { n: number }; expirationTtl: number }): Promise<unknown>;
};
export type VisitEnv = { VISITS?: VisitStore; VISITS_SITE?: string; ACCESS_ADMINS?: string };

/** Link-preview fetchers, then crawlers and scripted clients, by user agent. */
const PREVIEW_UA = /linkedinbot|whatsapp|facebookexternalhit|facebookcatalog|meta-externalagent|twitterbot|slackbot|slack-imgproxy|telegrambot|discordbot|skypeuripreview|microsoft office|googleimageproxy|google-pagerenderer|applebot|iframely|embedly|pinterest|redditbot|snapchat|viber|preview/i;
const BOT_UA = /bot|crawl|spider|slurp|scan|curl|wget|python|go-http|node-fetch|axios|okhttp|java\/|libwww|httpclient|headless|lighthouse|phantom|puppeteer|playwright|zgrab|masscan|nmap|nuclei/i;

/** The kind of page a path is, or null when it is not a page that counts. */
export function visitPage(path: string): string | null {
  if (path === "/") return "circulars";
  if (path === "/request-access") return "request-access";
  const parts = path.split("/").filter(Boolean);
  if (parts[0] === "products") return ["products", "product", "topic"][parts.length - 1] ?? null;
  if (parts.length === 2 && parts[0] === "changes") return "change";
  if (parts.length === 2 && parts[0] === "paragraphs") return "paragraph";
  return null;
}

/** The counter key for a page view, or null when the request is not one. */
export function visitKey(request: Request, response: Response, email: string | null, env: VisitEnv, now = new Date()): string | null {
  if (request.method !== "GET" || response.status !== 200) return null;
  if (!(response.headers.get("content-type") ?? "").startsWith("text/html")) return null;
  // The installable app's offline copy fetches pages in the background; only a browser opening one counts.
  const dest = request.headers.get("sec-fetch-dest");
  if (dest && dest !== "document") return null;
  const url = new URL(request.url);
  const page = visitPage(url.pathname);
  if (!page) return null;

  let host = "direct";
  try { host = new URL(request.headers.get("referer") ?? "").hostname.toLowerCase() || "direct"; } catch { /* no referrer */ }
  const cf = ((request as unknown as { cf?: { asOrganization?: string; botManagement?: { verifiedBot?: boolean } } }).cf) ?? {};
  const ua = request.headers.get("user-agent") ?? "";
  const admins = (env.ACCESS_ADMINS ?? "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
  const kind = (email && admins.includes(email)) || url.searchParams.get("mine") === "1" ? "own"
    : !ua ? "bot"
    : PREVIEW_UA.test(ua) ? "preview"
    : BOT_UA.test(ua) || cf.botManagement?.verifiedBot ? "bot" : "visitor";
  const site = (env.VISITS_SITE ?? "regex").toLowerCase().replace(/[^a-z0-9-]/g, "") || "regex";
  const country = (request.headers.get("cf-ipcountry") ?? "XX").replace(/:/g, "");
  const org = String(cf.asOrganization ?? "-").replace(/:/g, " ").trim().slice(0, 80) || "-";
  return `visit:${site}:${page}:${host.replace(/:/g, "")}:${country}:${now.toISOString().slice(0, 10)}:${kind}:${org}`;
}

// Views are buffered and written after the response, one read and write per key. KV allows one write
// per key a second, so two views in the same second fold into one write rather than losing one.
const pending = new Map<string, number>();

async function flush(store: VisitStore): Promise<void> {
  const batch = new Map(pending);
  pending.clear();
  for (const [key, delta] of batch) {
    try {
      const n = (Number(await store.get(key)) || 0) + delta;
      await store.put(key, String(n), { metadata: { n }, expirationTtl: 120 * 86400 });
    } catch {
      pending.set(key, (pending.get(key) ?? 0) + delta);   // the next view's flush tries again
    }
  }
}

/** Count the view, if it is one. Never throws: counting must not take a page down. */
export function countVisit(request: Request, response: Response, email: string | null, env: VisitEnv, ctx: { waitUntil(p: Promise<unknown>): void }): void {
  if (!env.VISITS) return;
  try {
    const key = visitKey(request, response, email, env);
    if (!key) return;
    pending.set(key, (pending.get(key) ?? 0) + 1);
    ctx.waitUntil(flush(env.VISITS));
  } catch {
    // ignored on purpose
  }
}
