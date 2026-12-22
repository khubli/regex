// Ways to keep up without opening the site: an Atom feed of changes and a calendar of the dates to act on,
// for every product or one. Behind the same sign-in as the pages, so a reader that cannot sign in cannot fetch them.
import * as Q from "./db.ts";
import { DEADLINE_KINDS, addDays, productName, productSlug, roleName, showDate, status } from "./model.ts";

const REGULATOR: Record<string, string> = { rbi: "RBI", npci: "NPCI", sebi: "SEBI", "fiu-ind": "FIU-IND" };
const reg = (s: string) => REGULATOR[s] ?? s.toUpperCase();

const xml = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

type Scope = { product: Q.Tag["product"] | null; ids: Set<number> | null };

/** The product a feed or calendar is for, or every product; null when the slug names no covered product. */
async function scope(db: Q.Db, slug: string | null): Promise<(Scope & { tags: Awaited<ReturnType<typeof Q.tags>>; roles: Awaited<ReturnType<typeof Q.roles>> }) | null> {
  const [tags, roles] = await Promise.all([Q.tags(db), Q.roles(db)]);
  if (slug === null) return { product: null, ids: null, tags, roles };
  const me = (await Q.products(db)).find((p) => productSlug(p.name) === slug && p.covered);
  if (!me) return null;
  return { product: me.name, ids: new Set(tags.filter((t) => t.product_id === me.id).map((t) => t.change_id)), tags, roles };
}

/** An Atom feed of change entries, newest first: title, the circular, who must act, the comply-by date and Regex's summary. */
export async function feed(db: Q.Db, today: string, origin: string, slug: string | null): Promise<string | null> {
  const sc = await scope(db, slug);
  if (!sc) return null;
  const rows = (await Q.feedChanges(db)).filter((c) => !sc.ids || sc.ids.has(c.id)).slice(0, 50);
  const name = sc.product ? productName(sc.product) : "All products";
  const self = `${origin}/feeds/${slug ?? "all"}.xml`;
  const updated = (rows[0]?.issued ?? today) + "T00:00:00Z";
  const entries = rows.map((c) => {
    const who = [...new Set(sc.roles.filter((r) => r.change_id === c.id).map((r) => roleName(r.role)))];
    const products = [...new Set(sc.tags.filter((t) => t.change_id === c.id).map((t) => productName(t.product)))];
    const meta = [`${reg(c.source)} ${c.circular_number}`, status(c, today), products.join(", "),
      c.comply_by ? `Comply by ${showDate(c.comply_by)}` : "", who.length ? `Who must act: ${who.join(", ")}` : ""].filter(Boolean).join(" · ");
    const text = `${meta}\n\nRegex's summary (not the regulator's words): ${c.what_changed.trim()}`;
    return `<entry><title>${xml(c.title)}</title><id>${xml(`${origin}/changes/${c.slug}`)}</id>`
      + `<link href="${xml(`${origin}/changes/${c.slug}`)}"/><updated>${c.issued ?? today}T00:00:00Z</updated>`
      + `<summary type="text">${xml(text)}</summary></entry>`;
  });
  return `<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">`
    + `<title>${xml(`Regex: ${name}`)}</title><subtitle>Regulator circulars and what they change, from Regex</subtitle>`
    + `<id>${xml(self)}</id><link rel="self" href="${xml(self)}"/><link href="${xml(origin + (sc.product ? `/products/${slug}` : "/"))}"/>`
    + `<updated>${updated}</updated>${entries.join("")}</feed>\n`;
}

// iCalendar text: commas, semicolons and backslashes escaped; lines folded at 75 octets.
const icsText = (s: string) => s.replace(/\\/g, "\\\\").replace(/;/g, "\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
function fold(line: string): string {
  const enc = new TextEncoder();
  const out: string[] = [];
  let cur = "", size = 0;
  for (const ch of line) {
    const n = enc.encode(ch).length;
    if (size + n > (out.length ? 74 : 75)) { out.push(cur); cur = ""; size = 0; }
    cur += ch; size += n;
  }
  out.push(cur);
  return out.join("\r\n ");
}

/** A calendar of the dates to act on (comply by, takes effect, expires), from six months back to two years ahead. */
export async function calendar(db: Q.Db, today: string, origin: string, slug: string | null, now = new Date()): Promise<string | null> {
  const sc = await scope(db, slug);
  if (!sc) return null;
  const from = addDays(today, -183), until = addDays(today, 730);
  const host = new URL(origin).host;
  const stamp = now.toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
  const events: string[] = [];
  for (const c of (await Q.changes(db)).filter((c) => !sc.ids || sc.ids.has(c.id))) {
    const seen = new Set<string>();
    for (const [field, kind] of DEADLINE_KINDS) {
      const date = c[field];
      if (!date || date < from || date > until || seen.has(date)) continue;
      seen.add(date);
      const who = [...new Set(sc.roles.filter((r) => r.change_id === c.id).map((r) => roleName(r.role)))];
      const url = `${origin}/changes/${c.slug}`;
      const next = addDays(date, 1);
      events.push(["BEGIN:VEVENT", `UID:${c.slug}-${field}@${host}`, `DTSTAMP:${stamp}`,
        `DTSTART;VALUE=DATE:${date.replace(/-/g, "")}`, `DTEND;VALUE=DATE:${next.replace(/-/g, "")}`,
        `SUMMARY:${icsText(`${kind}: ${c.title}`)}`,
        `DESCRIPTION:${icsText(`${reg(c.source)} ${c.circular_number}${who.length ? `\nWho must act: ${who.join(", ")}` : ""}\n${url}`)}`,
        `URL:${url}`, "TRANSP:TRANSPARENT", "END:VEVENT"].map(fold).join("\r\n"));
    }
  }
  const name = sc.product ? `Regex: ${productName(sc.product)} dates` : "Regex: dates to act on";
  return ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Regex//regulator explorer//EN", "CALSCALE:GREGORIAN",
    fold(`X-WR-CALNAME:${icsText(name)}`), ...events, "END:VCALENDAR"].join("\r\n") + "\r\n";
}
