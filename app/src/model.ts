// Pure logic the screens share: status, deadlines, products, topics. No database here.

export type Timeline = {
  draft: string | null; comments_until: string | null; issued: string | null; effective: string | null;
  comply_by: string | null; expires: string | null;
};

export type Status = "draft" | "upcoming" | "in force" | "expired";

/** Derived from the dates, never stored. Mirrors regex_job.entry.status. */
export function status(t: Timeline, today: string): Status {
  if (!t.issued) return "draft";
  if (t.expires && today > t.expires) return "expired";
  const start = t.effective ?? t.issued;
  return today < start ? "upcoming" : "in force";
}

export function addDays(iso: string, days: number): string {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** Today in India, where the regulators and most readers are. */
export function todayInIndia(now = Date.now()): string {
  return new Date(now + 330 * 60_000).toISOString().slice(0, 10);
}

export const isIsoDate = (s: string | null): s is string => !!s && /^\d{4}-\d{2}-\d{2}$/.test(s) && !isNaN(Date.parse(s));

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export function showDate(iso: string | null): string {
  if (!iso) return "";
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

export const DEADLINE_KINDS = [["comply_by", "Comply by"], ["effective", "Takes effect"], ["expires", "Expires"]] as const;

export type Deadline = { date: string; kind: string; slug: string };

/** Dates in [today, today + days] that someone has to act on, soonest first. */
export function deadlines(changes: { slug: string; timeline: Timeline }[], today: string, days = 90): Deadline[] {
  const until = addDays(today, days);
  const out: Deadline[] = [];
  for (const c of changes) {
    const seen = new Set<string>();
    for (const [field, kind] of DEADLINE_KINDS) {
      const date = c.timeline[field];
      // effective and comply-by are often the same day: show it once, as the comply-by date
      if (!date || date < today || date > until || seen.has(date)) continue;
      seen.add(date);
      out.push({ date, kind, slug: c.slug });
    }
  }
  return out.sort((a, b) => a.date.localeCompare(b.date) || a.slug.localeCompare(b.slug));
}

/** A product in the taxonomy: its sector and suite, and whether any topic map or entry covers it yet. */
export type Product = { id: number; name: string; suite: string; sector: string; covered: number };

const NAMES: Record<string, string> = { upi: "UPI", casa: "CASA", neft: "NEFT", rtgs: "RTGS", imps: "IMPS", nach: "NACH",
  bbps: "BBPS", fx: "FX", "kyc and aml": "KYC and AML", "cyber and it": "Cyber and IT",
  "ai and model risk": "AI and model risk" };
/** How a product, suite or sector is named on screen. */
export const productName = (name: string) => NAMES[name] ?? name.charAt(0).toUpperCase() + name.slice(1);

export const productSlug = (name: string) => name.replace(/ /g, "-");

/** A topic's place in an address: "who may open an account" is who-may-open-an-account. */
export const topicSlug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

export type MapRule = { para_id: string; products: string[]; topic: string | null };
export type ParaNode = { id: number; para_id: string; parent_id: number | null };
export type Resolved = { products: string[]; topic: string | null };

/**
 * Each paragraph's products and topic from the hand-written map. The deepest rule above a
 * paragraph gives its products; the deepest rule with a topic gives its topic. '*' covers all.
 */
export function resolveTopics(paras: ParaNode[], rules: MapRule[]): Map<number, Resolved> {
  const rule = new Map(rules.map((r) => [r.para_id, r]));
  const byId = new Map(paras.map((p) => [p.id, p]));
  const all = rule.get("*");
  const out = new Map<number, Resolved>();
  for (const p of paras) {
    let products: string[] | null = null, topic: string | null = null;
    for (let q: ParaNode | undefined = p; q && (products === null || topic === null); q = q.parent_id != null ? byId.get(q.parent_id) : undefined) {
      const r = rule.get(q.para_id);
      if (!r) continue;
      products ??= r.products;
      topic ??= r.topic;
    }
    out.set(p.id, { products: products ?? all?.products ?? [], topic: topic ?? all?.topic ?? null });
  }
  return out;
}

// Short forms that stay in capitals in a role ("psp banks" is "PSP banks"); a plural keeps its small s ("PSPs").
const ACRONYMS = new Set(["psp", "upi", "kra", "amc", "npci", "rbi", "sebi", "kyc", "nbfc", "tpap", "pa", "pso", "bbps", "neft", "rtgs",
  "imps", "ppi", "dp", "rta", "mf", "aif", "fpi", "nri", "aml", "ckycrr", "mii", "rrb", "ucb", "sfb", "lsp", "dla", "re"]);

/** How a role reads on screen: sentence case, short forms in capitals, one spelling of "recognised". */
export function roleName(role: string): string {
  const words = role.trim().replace(/\brecogni[sz]ed\b/gi, "recognised").split(/\s+/).map((w) => {
    const low = w.toLowerCase();
    if (ACRONYMS.has(low)) return low.toUpperCase();
    if (low.endsWith("s") && ACRONYMS.has(low.slice(0, -1))) return low.slice(0, -1).toUpperCase() + "s";
    return w;
  });
  const out = words.join(" ");
  return out.charAt(0).toUpperCase() + out.slice(1);
}

/** The key a role is filtered by: one spelling, lower case. */
export const roleKey = (role: string) => role.trim().toLowerCase().replace(/\brecognized\b/g, "recognised");

/** Still to come for a reader: not yet issued or in effect, or a comply-by date not yet passed. */
export function stillComing(t: Timeline, today: string): boolean {
  const s = status(t, today);
  return s === "draft" || s === "upcoming" || (s === "in force" && !!t.comply_by && t.comply_by >= today);
}

/**
 * Topics about the document rather than the product: scope, definitions, repeal, exemptions. A product
 * page puts them last. "ombudsman scheme: scope and definitions" counts by the part after the colon.
 */
export function isHousekeeping(topic: string): boolean {
  const last = topic.toLowerCase().split(": ").pop()!;
  return /^(scope|definitions|repeal|exemptions|rescinded|miscellaneous|interpretation)\b/.test(last);
}
