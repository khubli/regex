// Gathers what each screen needs from the database. Kept apart from the Worker so tests can call it directly.
import * as Q from "./db.ts";
import { addDays, deadlines, family, productSlug, resolveTopics, status } from "./model.ts";
import * as V from "./views.ts";

type Ctx = V.Ctx;

function byChange<T extends { change_id: number }>(rows: T[]): Map<number, T[]> {
  const out = new Map<number, T[]>();
  for (const r of rows) out.set(r.change_id, [...(out.get(r.change_id) ?? []), r]);
  return out;
}

export async function landing(db: Q.Db, ctx: Ctx): Promise<string> {
  const [products, changes, tags, roles, restricted] = await Promise.all([
    Q.products(db), Q.changes(db), Q.tags(db), Q.roles(db), Q.restricted(db)]);
  const tagsOf = byChange(tags), rolesOf = byChange(roles);
  const tiles = products.filter((p) => p.parent_id === null).map((top) => {
    const ids = family(products, top.id);
    const mine = changes.filter((c) => (tagsOf.get(c.id) ?? []).some((t) => ids.has(t.product_id)));
    return { name: top.name, children: products.filter((p) => p.parent_id === top.id).map((p) => p.name),
      changes: mine.length, upcoming: mine.filter((c) => ["draft", "upcoming"].includes(status(c, ctx.today))).length };
  });
  const info = new Map(changes.map((c) => [c.slug, c]));
  const due = deadlines(changes.map((c) => ({ slug: c.slug, timeline: c })), ctx.today)
    .map((x) => ({ ...x, title: info.get(x.slug)!.title, number: info.get(x.slug)!.circular_number }));
  const cards: (V.Card & { date: string })[] = [
    ...changes.map((c) => ({ kind: "change" as const, row: c, status: status(c, ctx.today), tags: tagsOf.get(c.id) ?? [],
      roles: (rolesOf.get(c.id) ?? []).map((r) => r.role), date: c.issued ?? "" })),
    ...restricted.map((r) => ({ kind: "restricted" as const, row: r, date: r.issued_date ?? "" }))];
  cards.sort((a, b) => b.date.localeCompare(a.date));
  const states = changes.map((c) => status(c, ctx.today));
  const stats = { inForce: states.filter((s) => s === "in force").length, upcoming: states.filter((s) => s === "upcoming").length, due: due.length };
  // The hero shows one real entry: the next one due that changes a paragraph, else the newest that does
  let preview: V.Preview | null = null;
  for (const slug of [...due.map((x) => x.slug), ...changes.map((c) => c.slug)]) {
    const c = await Q.change(db, slug);
    if (!c) continue;
    // a paragraph whose words change, so the picture shows a real before and after
    const paras = (await Q.changedParagraphs(db, c.id)).filter((p) => (p.before_text ?? "") !== (p.after_text ?? ""));
    if (!paras.length) continue;
    preview = { c, status: status(c, ctx.today), roles: (rolesOf.get(c.id) ?? []).map((r) => r.role),
      para: paras.find((p) => p.before_id !== null && p.after_id !== null) ?? paras[0], next: due.find((x) => x.slug === slug) ?? null };
    break;
  }
  return V.landing(ctx, { products: tiles, deadlines: due, until: addDays(ctx.today, 90), latest: cards.slice(0, 12), stats, preview });
}

export async function product(db: Q.Db, ctx: Ctx, slug: string): Promise<string | null> {
  const products = await Q.products(db);
  const me = products.find((p) => productSlug(p.name) === slug);
  if (!me) return null;
  const ids = family(products, me.id);
  const names = new Set(products.filter((p) => ids.has(p.id)).map((p) => p.name));

  const baselines: V.BaselineRules[] = [];
  for (const doc of await Q.mappedBaselines(db)) {
    const [paras, rules, coming] = await Promise.all([
      Q.paragraphsOn(db, doc.id, ctx.today), Q.topicRules(db, doc.id), Q.comingChanges(db, doc.id, ctx.today)]);
    const resolved = resolveTopics(paras, rules);
    const groups = new Map<string, V.Group>();
    for (const row of paras) {
      const { product, topic } = resolved.get(row.id)!;
      if (!product || !names.has(product)) continue;
      const next = coming.filter((c) => c.paragraph_id === row.id);
      if (row.version_id === null && !next.length) continue;               // not in force and nothing on the way
      if (row.version_id !== null && !row.text && row.tables === "[]" && !next.length) continue;   // an empty heading unit
      const name = topic ?? row.heading ?? "Other paragraphs";
      if (!groups.has(name)) groups.set(name, { name, fromMap: topic !== null, items: [] });
      groups.get(name)!.items.push({ row, product, coming: next });
    }
    if (groups.size) baselines.push({ doc, groups: [...groups.values()] });
  }

  const [changes, tags] = await Promise.all([Q.changes(db), Q.tags(db)]);
  const tagsOf = byChange(tags);
  const history = changes.filter((c) => (tagsOf.get(c.id) ?? []).some((t) => ids.has(t.product_id)))
    .map((row) => ({ row, status: status(row, ctx.today), tags: tagsOf.get(row.id) ?? [] }));
  const parent = products.find((p) => p.id === me.parent_id)?.name ?? null;
  // Tabs: the top product and its children, so a reader can narrow or widen without leaving the page
  const top = products.find((p) => p.id === (me.parent_id ?? me.id))!;
  const kids = products.filter((p) => p.parent_id === top.id);
  const tabs = kids.length ? [top, ...kids].map((p) => ({ name: p.name, active: p.id === me.id })) : [];
  return V.productPage(ctx, { name: me.name, parent, tabs, baselines, history });
}

export async function change(db: Q.Db, ctx: Ctx, slug: string): Promise<string | null> {
  const c = await Q.change(db, slug);
  if (!c) return null;
  const [tags, roles, paras, links, awaiting] = await Promise.all([Q.tags(db), Q.roles(db), Q.changedParagraphs(db, c.id),
    Q.links(db, c.document_id), Q.awaiting(db, c.id)]);
  return V.changePage(ctx, { c, status: status(c, ctx.today), tags: tags.filter((t) => t.change_id === c.id),
    roles: roles.filter((r) => r.change_id === c.id).map((r) => r.role), paras, links, awaiting });
}

export async function paragraph(db: Q.Db, ctx: Ctx, id: number): Promise<string | null> {
  const p = await Q.paragraph(db, id);
  if (!p) return null;
  return V.paragraphPage(ctx, p, await Q.versions(db, id));
}
