// The private site sits behind Cloudflare Access. Access signs in the reader at the edge and
// passes a signed token in Cf-Access-Jwt-Assertion; the Worker checks that token itself too,
// so a route left outside Access by mistake refuses requests instead of showing content.
// See https://developers.cloudflare.com/cloudflare-one/identity/authorization-cookie/validating-json/

export type AccessConfig = { teamDomain: string; aud: string };
type Jwk = JsonWebKey & { kid?: string };
export type FetchCerts = (url: string) => Promise<{ keys: Jwk[] }>;

const CERTS_TTL_MS = 60 * 60 * 1000;
let cached: { url: string; at: number; keys: Jwk[] } | null = null;

const defaultFetchCerts: FetchCerts = async (url) => {
  const res = await fetch(url);
  if (!res.ok) throw new Error("access certs: HTTP " + res.status);
  return res.json();
};

function b64url(s: string): Uint8Array {
  const b64 = s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4);
  return Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
}
const json = (s: string) => JSON.parse(new TextDecoder().decode(b64url(s)));

async function keyFor(kid: string, url: string, fetchCerts: FetchCerts, now: number): Promise<Jwk | undefined> {
  const fresh = cached && cached.url === url && now - cached.at < CERTS_TTL_MS;
  let key = fresh ? cached!.keys.find((k) => k.kid === kid) : undefined;
  if (!key) {                                   // unknown kid: Access may have rotated its keys
    cached = { url, at: now, keys: (await fetchCerts(url)).keys };
    key = cached.keys.find((k) => k.kid === kid);
  }
  return key;
}

// Access sends the header on every request it lets through; the cookie covers a request that
// reaches the Worker with only the browser's session (the same order as the 100x dashboard).
export function tokenFromRequest(request: Request): string | null {
  const header = request.headers.get("cf-access-jwt-assertion");
  if (header) return header.trim();
  const m = (request.headers.get("cookie") ?? "").match(/(?:^|;\s*)CF_Authorization=([^;]+)/);
  return m ? m[1] : null;
}

// "team.cloudflareaccess.com" or "https://team.cloudflareaccess.com/" both become the bare host.
const bareHost = (v: string) => v.trim().replace(/^https?:\/\//i, "").replace(/\/+$/, "");

/** True only for a token Access signed for this application that has not expired. */
export async function verifyAccess(request: Request, cfg: AccessConfig, fetchCerts = defaultFetchCerts, now = Date.now()): Promise<boolean> {
  return (await accessIdentity(request, cfg, fetchCerts, now)) !== null;
}

/** The signed-in reader's email ("" for a service token), or null when the token does not pass. */
export async function accessIdentity(request: Request, cfg: AccessConfig, fetchCerts = defaultFetchCerts, now = Date.now()): Promise<string | null> {
  const token = tokenFromRequest(request);
  if (!token) return null;
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  try {
    const header = json(parts[0]), payload = json(parts[1]);
    if (header.alg !== "RS256" || typeof header.kid !== "string") return null;
    const issuer = "https://" + bareHost(cfg.teamDomain);
    const aud = Array.isArray(payload.aud) ? payload.aud : [payload.aud];
    const secs = now / 1000;
    if (payload.iss !== issuer || !aud.includes(cfg.aud)) return null;
    if (typeof payload.exp !== "number" || payload.exp <= secs) return null;
    if (typeof payload.nbf === "number" && payload.nbf > secs + 60) return null;
    const jwk = await keyFor(header.kid, issuer + "/cdn-cgi/access/certs", fetchCerts, now);
    if (!jwk) return null;
    const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    const signed = new TextEncoder().encode(parts[0] + "." + parts[1]);
    if (!(await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64url(parts[2]), signed))) return null;
    return typeof payload.email === "string" ? payload.email.toLowerCase() : "";
  } catch (err) {
    console.error("access check failed", err instanceof Error ? err.name : "error");
    return null;
  }
}

/** For tests: forget the cached signing keys. */
export function clearAccessCache() { cached = null; }
