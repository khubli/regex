// Gathers what each screen needs from the database. Kept apart from the Worker so tests can call it directly.
import * as Q from "./db.ts";
import { type Product, addDays, deadlines, productSlug, resolveTopics, roleKey, status, topicSlug } from "./model.ts";
import * as V from "./views.ts";

type Ctx = V.Ctx;

function byChange<T extends { change_id: number }>(rows: T[]): Map<number, T[]> {
  const out = new Map<number, T[]>();
  for (const r of rows) out.set(r.change_id, [...(out.get(r.change_id) ?? []), r]);
  return out;
}

/** The circulars feed: what is due soon, then every change entry, newest first. The page filters it in the browser. */
export async function circulars(db: Q.Db, ctx: Ctx): Promise<string> {
  const [products, changes, tags, restricted, roles] = await Promise.all([Q.products(db), Q.changes(db), Q.tags(db), Q.restricted(db), Q.roles(db)]);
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
    roles: [...new Set(roles.map((r) => roleKey(r.role)))].sort() });
}

/** The map of sectors, suites and products; products nothing covers yet are greyed out. */
export async function productsPage(db: Q.Db, ctx: Ctx): Promise<string> {
  const [products, tags] = await Promise.all([Q.products(db), Q.tags(db)]);
  const count = (id: number) => new Set(tags.filter((t) => t.product_id === id).map((t) => t.change_id)).size;
  const sectors: V.SectorTree[] = [];
  for (const p of products) {
    let sector = sectors.find((s) => s.name === p.sector);
    if (!sector) sectors.push(sector = { name: p.sector, suites: [] });
    let suite = sector.suites.find((s) => s.name === p.suite);
    if (!suite) sector.suites.push(suite = { name: p.suite, products: [] });
    suite.products.push({ name: p.name, covered: !!p.covered, changes: count(p.id) });
  }
  return V.productsPage(ctx, sectors);
}

/** A product's rules in force, grouped by topic, from every baseline whose map names the product, with Regex's summary of each topic. */
async function rulesFor(db: Q.Db, ctx: Ctx, me: Product): Promise<V.BaselineRules[]> {
  const name = me.name;
  const out: V.BaselineRules[] = [];
  const summary = await Q.ruleSummary(db, me.id, ctx.today);
  for (const doc of (await Q.mappedBaselines(db)).filter((d) => d.products.includes(name))) {
    const [paras, rules, coming] = await Promise.all([
      Q.paragraphsOn(db, doc.id, ctx.today), Q.topicRules(db, doc.id), Q.comingChanges(db, doc.id, ctx.today)]);
    const resolved = resolveTopics(paras, rules);
    const groups = new Map<string, V.Group>();
    for (const row of paras) {
      const { products, topic } = resolved.get(row.id)!;
      if (!products.includes(name)) continue;
      const next = coming.filter((c) => c.paragraph_id === row.id);
      if (row.version_id === null && !next.length) continue;               // not in force and nothing on the way
      if (row.version_id !== null && !row.text && row.tables === "[]" && !next.length) continue;   // an empty heading unit
      const group = topic ?? row.heading ?? "Other paragraphs";
      if (!groups.has(group)) groups.set(group, { name: group, slug: topicSlug(group), fromMap: topic !== null, items: [] });
      groups.get(group)!.items.push({ row, coming: next });
    }
    for (const g of groups.values()) {
      const lines = g.fromMap ? summary.filter((l) => l.topic === g.name && l.document_id === doc.id) : [];
      if (lines.length) g.summary = lines;
    }
    if (groups.size) out.push({ doc, groups: [...groups.values()] });
  }
  return out;
}

async function placed(db: Q.Db, slug: string) {
  const me = (await Q.products(db)).find((p) => productSlug(p.name) === slug);
  return me && me.covered ? me : null;
}

export async function product(db: Q.Db, ctx: Ctx, slug: string): Promise<string | null> {
  const me = await placed(db, slug);
  if (!me) return null;
  const [baselines, changes, tags] = await Promise.all([rulesFor(db, ctx, me), Q.changes(db), Q.tags(db)]);
  const tagsOf = byChange(tags);
  const mine = changes.filter((c) => (tagsOf.get(c.id) ?? []).some((t) => t.product_id === me.id))
    .map((row) => ({ row, status: status(row, ctx.today) }));
  // The page is where the rules stand today; the history is in Circulars. It only counts what is still to come.
  const coming = mine.filter((h) => h.status === "draft" || h.status === "upcoming").length;
  return V.productPage(ctx, { product: me, baselines, coming, total: mine.length });
}

export async function topic(db: Q.Db, ctx: Ctx, slug: string, topicKey: string): Promise<string | null> {
  const me = await placed(db, slug);
  if (!me) return null;
  const baselines = await rulesFor(db, ctx, me);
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
