// Approving an access request lets the person in: their email goes into the Allow policy of the
// site's Cloudflare Access application, and leaves it again when the owner declines or reopens the request.
// This needs ACCESS_ACCOUNT_ID and ACCESS_API_TOKEN (a Cloudflare API token with Access: Apps and Policies
// Edit), both set by the deploy. Unset, approving only records the decision and the owner edits Access by hand.
//
// The application is the one whose Audience tag is ACCESS_AUD. The policy changed is its one Allow policy
// that no other application uses: a reusable policy shared with other applications would let the person into
// those too, so it is never changed. An application can keep a shared policy (the owner's own people) beside it.

export type GrantEnv = { ACCESS_AUD?: string; ACCESS_ACCOUNT_ID?: string; ACCESS_API_TOKEN?: string; ACCESS_ADMINS?: string };
export type GrantResult = { ok: true; changed: boolean; kept?: boolean } | { ok: false; why: string };

const API = "https://api.cloudflare.com/client/v4";
// Fields a policy carries that the update does not take back.
const READ_ONLY = ["id", "uid", "account_id", "app_count", "created_at", "updated_at", "reusable", "policy_resolution_account_id"];

export const canGrant = (env: GrantEnv) => Boolean(env.ACCESS_AUD && env.ACCESS_ACCOUNT_ID && env.ACCESS_API_TOKEN);

type Rule = Record<string, unknown>;
type Policy = Record<string, unknown> & { id?: string; decision?: string; include?: Rule[]; app_count?: number; reusable?: boolean };

const ruleEmail = (r: Rule) => {
  const e = r.email as { email?: unknown } | undefined;
  return typeof e?.email === "string" ? e.email.toLowerCase() : null;
};

/** Adds (grant true) or removes (grant false) one email in the site's Allow policy. Never removes an admin. */
export async function setAccess(env: GrantEnv, email: string, grant: boolean, fetcher: typeof fetch = fetch): Promise<GrantResult> {
  if (!canGrant(env)) return { ok: false, why: "Cloudflare is not set up for this (ACCESS_API_TOKEN)" };
  email = email.trim().toLowerCase();
  const admins = (env.ACCESS_ADMINS ?? "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
  if (!grant && admins.includes(email)) return { ok: true, changed: false, kept: true };

  const call = async (path: string, init: RequestInit = {}) => {
    const res = await fetcher(API + path, { ...init, headers: { authorization: `Bearer ${env.ACCESS_API_TOKEN}`, "content-type": "application/json" } });
    const body = await res.json().catch(() => null) as { success?: boolean; result?: unknown; errors?: { code?: number; message?: string }[] } | null;
    return { status: res.status, ok: res.ok && body?.success !== false, result: body?.result, error: body?.errors?.[0] };
  };
  const failed = (what: string, r: { status: number; error?: { code?: number; message?: string } }) =>
    ({ ok: false as const, why: `${what}: HTTP ${r.status}${r.error?.code ? ` (code ${r.error.code})` : ""}` });

  try {
    const acct = `/accounts/${encodeURIComponent(env.ACCESS_ACCOUNT_ID!)}`;
    const apps = await call(`${acct}/access/apps?aud=${encodeURIComponent(env.ACCESS_AUD!)}`);
    if (!apps.ok) return failed("reading the Access applications", apps);
    const app = (Array.isArray(apps.result) ? apps.result : []).find((a: { aud?: string }) => a?.aud === env.ACCESS_AUD) as
      { id?: string; policies?: Policy[] } | undefined;
    if (!app?.id) return { ok: false, why: "no Access application has this site's Audience tag" };
    const allow = (app.policies ?? []).filter((p) => p.decision === "allow" && p.id);
    if (!allow.length) return { ok: false, why: "the Access application has no Allow policy" };

    // A policy made in today's dashboard is reusable (account-level); an older one belongs to the application.
    // Of the Allow policies, the one this site has to itself is the one changed: a policy shared with other
    // applications (people let into the whole suite, say) is left alone.
    const own: { path: string; policy: Policy & { include: Rule[] } }[] = [];
    let shared = 0;
    for (const p of allow) {
      let path = `${acct}/access/policies/${encodeURIComponent(p.id!)}`;
      let got = await call(path);
      if (got.status === 404) {
        path = `${acct}/access/apps/${encodeURIComponent(app.id)}/policies/${encodeURIComponent(p.id!)}`;
        got = await call(path);
      }
      if (!got.ok) return failed("reading an Allow policy", got);
      const policy = got.result as Policy;
      if (policy?.decision !== "allow" || !Array.isArray(policy.include)) return { ok: false, why: "a policy read back is not an Allow policy" };
      if ((policy.app_count ?? 1) > 1) shared++;
      else own.push({ path, policy: policy as Policy & { include: Rule[] } });
    }
    if (own.length !== 1) {
      return { ok: false, why: own.length
        ? `the Access application has ${own.length} Allow policies of its own; this needs exactly one`
        : `its Allow ${shared > 1 ? "policies are" : "policy is"} shared with other applications; give this site an Allow policy of its own` };
    }
    const { path, policy } = own[0];
    const has = policy.include.some((r) => ruleEmail(r) === email);
    if (has === grant) return { ok: true, changed: false };
    const include = grant ? [...policy.include, { email: { email } }] : policy.include.filter((r) => ruleEmail(r) !== email);
    if (!include.length) return { ok: false, why: "removing it would leave the Allow policy empty" };
    const body: Record<string, unknown> = { ...policy, include };
    for (const k of READ_ONLY) delete body[k];
    const put = await call(path, { method: "PUT", body: JSON.stringify(body) });
    if (!put.ok) return failed("updating the Allow policy", put);
    return { ok: true, changed: true };
  } catch (err) {
    return { ok: false, why: `Cloudflare did not answer (${err instanceof Error ? err.name : "error"})` };
  }
}
