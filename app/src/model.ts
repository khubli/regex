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

export type Product = { id: number; name: string; parent_id: number | null };

const NAMES: Record<string, string> = { upi: "UPI", casa: "CASA" };
/** How a product is named on screen. */
export const productName = (name: string) => NAMES[name] ?? name.charAt(0).toUpperCase() + name.slice(1);

export const productSlug = (name: string) => name.replace(/ /g, "-");

/** The product, the products above it and the products below it: what a product page covers. */
export function family(products: Product[], id: number): Set<number> {
  const byId = new Map(products.map((p) => [p.id, p]));
  const chain = (from: number) => {
    const ids: number[] = [];
    for (let p = byId.get(from); p; p = p.parent_id != null ? byId.get(p.parent_id) : undefined) ids.push(p.id);
    return ids;
  };
  const out = new Set(chain(id));
  for (const p of products) if (chain(p.id).includes(id)) out.add(p.id);
  return out;
}

export type MapRule = { para_id: string; product: string; topic: string | null };
export type ParaNode = { id: number; para_id: string; parent_id: number | null };

/**
 * Each paragraph's product and topic from the hand-written map. The deepest rule above a
 * paragraph gives its product; the deepest rule with a topic gives its topic. '*' covers all.
 */
export function resolveTopics(paras: ParaNode[], rules: MapRule[]): Map<number, { product: string | null; topic: string | null }> {
  const rule = new Map(rules.map((r) => [r.para_id, r]));
  const byId = new Map(paras.map((p) => [p.id, p]));
  const all = rule.get("*");
  const out = new Map<number, { product: string | null; topic: string | null }>();
  for (const p of paras) {
    let product: string | null = null, topic: string | null = null;
    for (let q: ParaNode | undefined = p; q && (product === null || topic === null); q = q.parent_id != null ? byId.get(q.parent_id) : undefined) {
      const r = rule.get(q.para_id);
      if (!r) continue;
      product ??= r.product;
      topic ??= r.topic;
    }
    out.set(p.id, { product: product ?? all?.product ?? null, topic: topic ?? all?.topic ?? null });
  }
  return out;
}
