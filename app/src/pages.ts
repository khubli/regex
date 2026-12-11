// Gathers what each screen needs from the database. Kept apart from the Worker so tests can call it directly.
import * as Q from "./db.ts";
import { type Product, addDays, deadlines, isIsoDate, productName, productSlug, resolveTopics, roleKey, status, stillComing, topicSlug } from "./model.ts";
import * as V from "./views.ts";
import { aboutPage, freshLine } from "./about.ts";

type Ctx = V.Ctx;

function byChange<T extends { change_id: number }>(rows: T[]): Map<number, T[]> {
  const out = new Map<number, T[]>();
  for (const r of rows) out.set(r.change_id, [...(out.get(r.change_id) ?? []), r]);
  return out;
}

/** The circulars feed: what is due soon, then every change entry, newest first. The page filters it in the browser. */
export async function circulars(db: Q.Db, ctx: Ctx): Promise<string> {
  const [products, changes, tags, restricted, roles, fresh] = await Promise.all([Q.products(db), Q.changes(db), Q.tags(db), Q.restricted(db),
    Q.roles(db), Q.freshness(db)]);
  const tagsOf = byChange(tags);
  const rolesOf = byChange(roles);
  const who = (id: number) => (rolesOf.get(id) ?? []).map((r) => r.role);
  const byName = new Map(products.map((p) => [p.name, p]));
  const facets = (id: number): V.Facets => {
    const names = [...new Set((tagsOf.get(id) ?? []).map((t) => t.product).filter((n) => byName.has(n)))];
    return { products: names, sectors: [...new Set(names.map((n) => byName.get(n)!.sector))] };
  };
  const info = new Map(changes.map((c) => [c.slug, c]));
  const due = deadlines(changes.map((c) => ({ slug: c.slug, timeline: c })), ctx.today).map((x) => {
    const c = info.get(x.slug)!;
    return { ...x, title: c.title, number: c.circular_number, source: c.source, roles: [...new Set(who(c.id).map(roleKey))],
      status: status(c, ctx.today).replace(" ", "-"), ...facets(c.id) };
  });
  const rows: (V.Card & { date: string })[] = [
    ...changes.map((c) => ({ kind: "change" as const, row: c, status: status(c, ctx.today), roles: who(c.id), ...facets(c.id), date: c.issued ?? "" })),
    ...restricted.map((r) => ({ kind: "restricted" as const, row: r, date: r.issued_date ?? "" }))];
  rows.sort((a, b) => b.date.localeCompare(a.date));
  const covered = products.filter((p) => p.covered);
  const regulators = [...new Set([...changes.map((c) => c.source), ...restricted.map((r) => r.source)])].sort();
  return V.circularsPage(ctx, { deadlines: due, until: addDays(ctx.today, 90), rows, regulators,
    sectors: [...new Set(covered.map((p) => p.sector))], products: covered.map((p) => p.name),
    roles: [...new Set(roles.map((r) => roleKey(r.role)))].sort(),
    recent: rows.filter((r) => r.date && r.date >= addDays(ctx.today, -30) && r.date <= ctx.today).length, fresh: freshLine(fresh) });
}

/** About and coverage: the sources and how fresh they are, the rulebooks covered, feeds, calendar and the MCP server. */
export async function about(db: Q.Db, ctx: Ctx): Promise<string> {
  const [fresh, baselines, products] = await Promise.all([Q.freshness(db), Q.mappedBaselines(db), Q.products(db)]);
  return aboutPage(ctx, { fresh, baselines, covered: products.filter((p) => p.covered).map((p) => p.name), origin: ctx.origin ?? "" });
}

/** The map of sectors, suites and products; products nothing covers yet are greyed out. Each says how many of its changes are still to come. */
export async function productsPage(db: Q.Db, ctx: Ctx): Promise<string> {
  const [products, tags, changes] = await Promise.all([Q.products(db), Q.tags(db), Q.changes(db)]);
  const ahead = new Set(changes.filter((c) => stillComing(c, ctx.today)).map((c) => c.id));
  const coming = (id: number) => new Set(tags.filter((t) => t.product_id === id && ahead.has(t.change_id)).map((t) => t.change_id)).size;
  const sectors: V.SectorTree[] = [];
  for (const p of products) {
    let sector = sectors.find((s) => s.name === p.sector);
    if (!sector) sectors.push(sector = { name: p.sector, suites: [] });
    let suite = sector.suites.find((s) => s.name === p.suite);
    if (!suite) sector.suites.push(suite = { name: p.suite, products: [] });
    suite.products.push({ name: p.name, covered: !!p.covered, coming: coming(p.id) });
  }
  return V.productsPage(ctx, sectors);
}

/**
 * A product's change entries with what the product page says of each: its topics for this product and who must act.
 * An entry counts when it is tagged with the product, or when it changes one of the product's paragraphs (`touched`,
 * slug to topics): a paragraph two products share can be changed by an entry tagged with only one of them.
 */
async function changesFor(db: Q.Db, ctx: Ctx, me: Product, touched = new Map<string, Set<string>>()): Promise<V.Shift[]> {
  const [changes, tags, roles] = await Promise.all([Q.changes(db), Q.tags(db), Q.roles(db)]);
  const tagsOf = byChange(tags), rolesOf = byChange(roles);
  return changes.filter((c) => touched.has(c.slug) || (tagsOf.get(c.id) ?? []).some((t) => t.product_id === me.id)).map((row) => ({
    row, status: status(row, ctx.today), coming: stillComing(row, ctx.today),
    tagged: (tagsOf.get(row.id) ?? []).some((t) => t.product_id === me.id),
    topics: [...new Set([...(tagsOf.get(row.id) ?? []).filter((t) => t.product_id === me.id && t.topic).map((t) => t.topic!),
      ...(touched.get(row.slug) ?? [])])],
    roles: (rolesOf.get(row.id) ?? []).map((r) => r.role) }));
}

/** Which entries change the paragraphs on a product's topics, and in which topics: those changed since issue, and those to come. */
function touchedBy(baselines: V.BaselineRules[]): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>();
  const add = (slug: string, topic: string) => out.set(slug, (out.get(slug) ?? new Set()).add(topic));
  for (const g of baselines.flatMap((b) => b.groups)) {
    if (!g.fromMap) continue;
    for (const it of g.items) {
      if (it.row.changed_by_slug) add(it.row.changed_by_slug, g.name);
      for (const c of it.coming) add(c.slug, g.name);
    }
  }
  return out;
}

/**
 * A product's rules in force, grouped by topic, from every baseline whose map names the product, with Regex's
 * summary of each topic. A paragraph carries the changes still to come to it, and the ones an amendment has
 * announced whose new text the regulator has not published yet. A topic a coming change is tagged with is
 * flagged too, for changes (NPCI, SEBI) that name no paragraph.
 */
async function rulesFor(db: Q.Db, ctx: Ctx, me: Product, shifts: V.Shift[]): Promise<V.BaselineRules[]> {
  const name = me.name;
  const out: V.BaselineRules[] = [];
  const summary = await Q.ruleSummary(db, me.id, ctx.today);
  const soon = new Set(shifts.filter((x) => x.coming).flatMap((x) => x.topics));
  for (const doc of (await Q.mappedBaselines(db)).filter((d) => d.products.includes(name))) {
    const [paras, rules, coming, awaiting] = await Promise.all([
      Q.paragraphsOn(db, doc.id, ctx.today), Q.topicRules(db, doc.id), Q.comingChanges(db, doc.id, ctx.today), Q.awaitingParas(db, doc.id)]);
    const resolved = resolveTopics(paras, rules);
    const byParaId = new Map(paras.map((r) => [r.para_id, r.id]));
    // A paragraph an insert will add does not exist yet: its note goes on the nearest one above it, 27(3)(iv) on 27(3)
    const place = (id: string): number | undefined => {
      for (let at = id, up = ""; at; at = up) {
        if (byParaId.has(at)) return byParaId.get(at);
        up = at.replace(/\([^()]*\)$/, "");
        if (up === at) break;
      }
      return undefined;
    };
    const announced: Q.ComingRow[] = awaiting.flatMap((a) => {
      const at = place(a.para_id);
      return at === undefined ? [] : [{ paragraph_id: at, operation: a.operation, date: a.date, slug: a.slug, title: a.title, awaiting: true }];
    });
    const groups = new Map<string, V.Group>();
    for (const row of paras) {
      const { products, topic } = resolved.get(row.id)!;
      if (!products.includes(name)) continue;
      const next = [...coming, ...announced].filter((c, i, all) => c.paragraph_id === row.id
        && all.findIndex((o) => o.paragraph_id === row.id && o.slug === c.slug) === i);
      if (row.version_id === null && !next.length) continue;               // not in force and nothing on the way
      if (row.version_id !== null && !row.text && row.tables === "[]" && !next.length) continue;   // an empty heading unit
      const group = topic ?? row.heading ?? "Other paragraphs";
      if (!groups.has(group)) groups.set(group, { name: group, slug: topicSlug(group), fromMap: topic !== null, items: [] });
      groups.get(group)!.items.push({ row, coming: next });
    }
    for (const g of groups.values()) {
      const lines = g.fromMap ? summary.filter((l) => l.topic === g.name && l.document_id === doc.id) : [];
      if (lines.length) g.summary = lines;
      if (soon.has(g.name)) g.soon = true;
    }
    if (groups.size) out.push({ doc, groups: [...groups.values()] });
  }
  return out;
}

async function placed(db: Q.Db, slug: string) {
  const me = (await Q.products(db)).find((p) => productSlug(p.name) === slug);
  return me && me.covered ? me : null;
}

/** A product page: what is changing (still to come, and what changed since a date), then the rules in force by topic. */
export async function product(db: Q.Db, ctx: Ctx, slug: string, since?: string | null): Promise<string | null> {
  const me = await placed(db, slug);
  if (!me) return null;
  const baselines = await rulesFor(db, ctx, me, await changesFor(db, ctx, me));
  const shifts = await changesFor(db, ctx, me, touchedBy(baselines));
  // "Changed since": 90 days back unless the reader picks a date; never after today
  const from = isIsoDate(since ?? null) && since! <= ctx.today ? since! : addDays(ctx.today, -90);
  return V.productPage(ctx, { product: me, baselines, shifts, since: from });
}

export async function topic(db: Q.Db, ctx: Ctx, slug: string, topicKey: string): Promise<string | null> {
  const me = await placed(db, slug);
  if (!me) return null;
  const baselines = await rulesFor(db, ctx, me, await changesFor(db, ctx, me));
  const at = baselines.find((b) => b.groups.some((g) => g.slug === topicKey));
  if (!at) return null;
  return V.topicPage(ctx, { product: me, baseline: at, group: at.groups.find((g) => g.slug === topicKey)!,
    others: baselines.flatMap((b) => b.groups) });
}

export async function change(db: Q.Db, ctx: Ctx, slug: string): Promise<string | null> {
  const c = await Q.change(db, slug);
  if (!c) return null;
  const [tags, roles, paras, links, awaiting, mapped] = await Promise.all([Q.tags(db), Q.roles(db), Q.changedParagraphs(db, c.id),
    Q.links(db, c.document_id), Q.awaiting(db, c.id), Q.mappedTopics(db)]);
  // A product chip opens the topic the change touches when the product's map has that topic, else the product.
  const onMap = new Set(mapped.map((m) => `${m.product}|${m.topic}`));
  const mine = tags.filter((t) => t.change_id === c.id).map((t) => ({ ...t,
    href: t.topic && onMap.has(`${t.product}|${t.topic}`) ? `/products/${productSlug(t.product)}/${topicSlug(t.topic)}` : undefined }));
  return V.changePage(ctx, { c, status: status(c, ctx.today), tags: mine,
    roles: roles.filter((r) => r.change_id === c.id).map((r) => r.role), paras, links, awaiting });
}

export async function paragraph(db: Q.Db, ctx: Ctx, id: number): Promise<string | null> {
  const p = await Q.paragraph(db, id);
  if (!p) return null;
  const [versions, nodes, rules, products] = await Promise.all([Q.versions(db, id), Q.paragraphNodes(db, p.document_id),
    Q.topicRules(db, p.document_id), Q.products(db)]);
  // Where Regex's map places this paragraph: each product it belongs to, and its topic there.
  const placed = rules.length ? resolveTopics(nodes, rules).get(p.id) : undefined;
  const live = new Set(products.filter((x) => x.covered).map((x) => x.name));
  const uses = (placed?.products ?? []).filter((n) => live.has(n)).map((n) => ({ product: n, topic: placed!.topic ?? p.heading ?? "Other paragraphs" }));
  return V.paragraphPage(ctx, p, versions, uses);
}

/** The words of a search, as the MCP server's search takes them: lower case, at most eight. */
export const searchWords = (q: string) => q.toLowerCase().split(/\s+/).filter(Boolean).slice(0, 8);

const SEARCH_SHOWN = 50;

/** Search: change entries, products and topics, and the paragraphs in force today that hold every word. */
export async function search(db: Q.Db, ctx: Ctx, q: string): Promise<string> {
  const query = q.trim().slice(0, 200);
  const words = searchWords(query);
  if (!words.length) return V.searchPage(ctx, { query, words });
  const has = (s: string) => words.every((w) => s.toLowerCase().includes(w));
  const [products, changes, tags, ids, texts, topics, rows] = await Promise.all([Q.products(db), Q.changes(db), Q.tags(db),
    Q.searchChanges(db, words), Q.changeTexts(db), Q.mapTopics(db), Q.searchParagraphs(db, words, ctx.today)]);
  const tagsOf = byChange(tags);
  const text = new Map(texts.map((t) => [t.id, t]));
  const covered = products.filter((p) => p.covered);
  const known = new Set(covered.map((p) => p.name));
  const hits: V.ChangeHit[] = changes.filter((c) => ids.has(c.id)).map((c) => ({ row: c, status: status(c, ctx.today),
    products: [...new Set((tagsOf.get(c.id) ?? []).map((t) => t.product).filter((n) => known.has(n)))],
    text: [text.get(c.id)?.what_changed, text.get(c.id)?.system_impact].filter(Boolean).join("\n") }));
  const places: V.PlaceHit[] = [
    ...covered.filter((p) => has(`${productName(p.name)} ${productName(p.suite)}`)).map((p) => ({ product: p.name })),
    ...topics.filter((t) => known.has(t.product) && has(t.topic)).map((t) => ({ product: t.product, topic: t.topic }))];
  // Paragraphs, with the products and topic each falls under in its baseline's map
  const maps = new Map<number, Map<number, { products: string[]; topic: string | null }>>();
  const paragraphs: V.ParaHit[] = [];
  for (const r of rows.slice(0, SEARCH_SHOWN)) {
    if (!maps.has(r.document_id)) {
      const [nodes, rules] = await Promise.all([Q.paragraphNodes(db, r.document_id), Q.topicRules(db, r.document_id)]);
      maps.set(r.document_id, resolveTopics(nodes, rules));
    }
    const at = maps.get(r.document_id)!.get(r.id) ?? { products: [], topic: null };
    paragraphs.push({ row: r, products: at.products.filter((p) => known.has(p)), topic: at.topic });
  }
  return V.searchPage(ctx, { query, words, changes: hits, places, paragraphs, total: rows.length });
}
