// The screens, as HTML. Regulator text and Regex's interpretation are always shown apart.
import { Html, esc, html, raw } from "./html.ts";
import type * as Q from "./db.ts";
import { type Deadline, type Status, productName, productSlug, showDate } from "./model.ts";
import { type Piece, wordDiff } from "./textdiff.ts";

export type Ctx = { on: string; today: string };

/** A link that keeps the "as on" date when one was chosen. */
export function href(ctx: Ctx, path: string): string {
  return ctx.on === ctx.today ? path : `${path}?on=${ctx.on}`;
}

const REGULATOR: Record<string, string> = { rbi: "RBI", npci: "NPCI" };
const regulator = (s: string) => REGULATOR[s] ?? s.toUpperCase();
const REVIEW: Record<string, string> = { hand_written: "Hand-written entry", ai_drafted: "AI-drafted entry", corrected: "Corrected entry" };
const VERIFY: Record<string, string> = {
  provisional: "Provisional: read from the circular, not yet checked against the regulator's updated version",
  awaiting: "Awaiting the regulator's updated version",
  mismatch: "Differs from the regulator's updated version; being redrafted",
  verified: "Text from the regulator's own published version",
};

export function layout(ctx: Ctx, title: string, body: Html): string {
  const banner = ctx.on !== ctx.today
    ? html`<p class="asof">Showing the rules as on ${showDate(ctx.on)}. <a href="?">Show today</a></p>` : "";
  return "<!doctype html>" + html`<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title} · Regex</title>
<link rel="stylesheet" href="/styles.css"><link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg" type="image/svg+xml"><meta name="theme-color" content="#1f3a5f">
<script src="/app.js" defer></script></head>
<body><header class="top"><a class="brand" href="${href(ctx, "/")}">Regex</a><span class="tag">regulator explorer</span>
<nav><a href="${href(ctx, "/products/deposits")}">Deposits</a><a href="${href(ctx, "/products/upi")}">UPI</a></nav></header>
${banner}<main>${body}</main>
<footer>Regex summarises circulars and links every statement to the regulator's paragraph. The regulator's own text is the authority.
Anything marked <span class="interp-word">interpretation</span> is Regex's reading, not the regulator's.</footer>
</body></html>`.value;
}

// ---- pieces

const statusBadge = (s: Status) => html`<span class="status status-${s.replace(" ", "-")}">${s}</span>`;
const chip = (s: string, cls = "") => html`<span class="chip ${cls}">${s}</span>`;

function text(t: string | null): Html {
  return t ? html`<div class="text">${t}</div>` : html``;
}

function tables(json: string | null): Html {
  const ts: string[][][] = json ? JSON.parse(json) : [];
  return html`${ts.map((rows) => html`<div class="table-wrap"><table>${rows.map((r) => html`<tr>${r.map((c) => html`<td>${c}</td>`)}</tr>`)}</table></div>`)}`;
}

function footnotes(json: string | null): Html {
  const fs: { mark: string; text: string }[] = json ? JSON.parse(json) : [];
  if (!fs.length) return html``;
  return html`<ul class="notes">${fs.map((f) => html`<li><sup>${f.mark}</sup> ${f.text}</li>`)}</ul>`;
}

function verifyNote(state: string | null): Html {
  if (!state || state === "verified") return html``;
  return html`<p class="verify verify-${state}">${VERIFY[state] ?? state}</p>`;
}

function tagChips(tags: Q.Tag[]): Html {
  return html`${tags.map((t) => chip(t.topic ? `${t.product} · ${t.topic}` : t.product, "product"))}`;
}

export type Card = { kind: "change"; row: Q.ChangeRow; status: Status; tags: Q.Tag[]; roles: string[] }
  | { kind: "restricted"; row: Q.RestrictedRow };

function card(ctx: Ctx, c: Card): Html {
  if (c.kind === "restricted") {
    return html`<li class="card restricted"><div class="card-top">${chip(regulator(c.row.source), "reg")}<span class="status status-restricted">not public</span></div>
<h3>${c.row.title}</h3><p class="meta">${c.row.circular_number}${c.row.issued_date ? html` · issued ${showDate(c.row.issued_date)}` : ""}</p>
<p class="small">Listed so you know it exists. The regulator has not made it public, so Regex holds no content for it.</p></li>`;
  }
  const r = c.row;
  return html`<li class="card"><div class="card-top">${chip(regulator(r.source), "reg")}${statusBadge(c.status)}</div>
<h3><a href="${href(ctx, `/changes/${r.slug}`)}">${r.title}</a></h3>
<p class="meta">${r.circular_number}${r.issued ? html` · issued ${showDate(r.issued)}` : ""}</p>
<p>${tagChips(c.tags)}${c.roles.map((x) => chip(x, "role"))}</p></li>`;
}

// ---- landing

export type ProductTile = { name: string; children: string[]; changes: number; upcoming: number };

export function landing(ctx: Ctx, d: { products: ProductTile[]; deadlines: (Deadline & { title: string; number: string })[];
  until: string; latest: Card[] }): string {
  const body = html`<h1>What changed, who must act, by when</h1>
<p class="lead">Change entries for RBI deposit rules and NPCI UPI rules, each linked to the paragraph it changes.</p>
<section><h2>Products</h2><ul class="tiles">${d.products.map((p) => html`<li class="tile">
<a class="tile-name" href="${href(ctx, `/products/${productSlug(p.name)}`)}">${productName(p.name)}</a>
${p.children.length ? html`<p class="sub">${p.children.map((c, i) => html`${i ? " · " : ""}<a href="${href(ctx, `/products/${productSlug(c)}`)}">${productName(c)}</a>`)}</p>` : ""}
<p class="small">${p.changes} ${p.changes === 1 ? "change" : "changes"}${p.upcoming ? html`, ${p.upcoming} not yet in force` : ""}</p></li>`)}</ul></section>
<section><h2>Due in the next 90 days</h2>
${d.deadlines.length ? html`<table class="deadlines"><thead><tr><th>Date</th><th>What</th><th>Change</th></tr></thead><tbody>
${d.deadlines.map((x) => html`<tr><td class="date">${showDate(x.date)}</td><td>${x.kind}</td>
<td><a href="${href(ctx, `/changes/${x.slug}`)}">${x.title}</a> <span class="meta">${x.number}</span></td></tr>`)}</tbody></table>`
    : html`<p class="empty">Nothing falls due between ${showDate(ctx.on)} and ${showDate(d.until)}.</p>`}</section>
<section><h2>Latest changes</h2><ul class="cards">${d.latest.map((c) => card(ctx, c))}</ul></section>`;
  return layout(ctx, "Regulator explorer", body);
}

// ---- product page

export type RuleItem = { row: Q.ParaRow; product: string | null; coming: Q.ComingRow[] };
export type Group = { name: string; fromMap: boolean; items: RuleItem[] };
export type BaselineRules = { doc: Q.DocRow; groups: Group[] };
export type HistoryRow = { row: Q.ChangeRow; status: Status; tags: Q.Tag[] };

const anchor = (s: string) => "t-" + s.toLowerCase().replace(/[^a-z0-9]+/g, "-");

function rule(ctx: Ctx, page: string, it: RuleItem, baseLevel: number): Html {
  const r = it.row;
  const depth = Math.max(0, Math.min(4, r.level - baseLevel));
  return html`<article class="para d${depth}" id="p-${r.id}">
<a class="pid" href="${href(ctx, `/paragraphs/${r.id}`)}" title="This paragraph and its history">${r.para_id}</a>
<div class="body">${text(r.text)}${tables(r.tables)}${footnotes(r.footnotes)}
<p class="para-meta">${it.product && it.product !== page ? chip(it.product, "product") : ""}
${r.changed_by_slug ? html`<span>Changed by <a href="${href(ctx, `/changes/${r.changed_by_slug}`)}">${r.changed_by_title}</a> from ${showDate(r.valid_from)}.</span>` : ""}
${it.coming.map((c) => html`<span class="coming">${({ delete: "Removed", insert: "Added" } as Record<string, string>)[c.operation] ?? "Changes"} on ${showDate(c.date)}: <a href="${href(ctx, `/changes/${c.slug}`)}">${c.title}</a>.</span>`)}</p>
${verifyNote(r.verify_state)}</div></article>`;
}

export function productPage(ctx: Ctx, d: { name: string; parent: string | null; children: string[]; baselines: BaselineRules[];
  history: HistoryRow[] }): string {
  const groups = d.baselines.flatMap((b) => b.groups);
  const body = html`<p class="crumbs"><a href="${href(ctx, "/")}">Home</a>${d.parent ? html` › <a href="${href(ctx, `/products/${productSlug(d.parent)}`)}">${productName(d.parent)}</a>` : ""}</p>
<h1>${productName(d.name)}</h1>
${d.children.length ? html`<p class="sub">Narrow to ${d.children.map((c, i) => html`${i ? " or " : ""}<a href="${href(ctx, `/products/${productSlug(c)}`)}">${productName(c)}</a>`)}.</p>` : ""}
<nav class="toc"><a href="#history">Change history (${d.history.length})</a>${groups.map((g) => html`<a href="#${anchor(g.name)}">${g.name}</a>`)}</nav>
<section><h2>Rules in force on ${showDate(ctx.on)}</h2>
${d.baselines.length ? "" : html`<p class="empty">No baseline is mapped to this product yet.</p>`}
${d.baselines.map((b) => html`<div class="baseline"><p class="small">From <strong>${b.doc.title}</strong> (${b.doc.circular_number}${b.doc.version_label ? `, ${b.doc.version_label}` : ""})${b.doc.source_url ? html`, <a href="${b.doc.source_url}" rel="noopener">regulator's original</a>` : ""}, with every change since applied.
Grouped by topic in Regex's own map of the document; a group named after a chapter has not been mapped yet.</p>
${b.groups.map((g) => {
    const base = Math.min(...g.items.map((i) => i.row.level));
    return html`<section class="group" id="${anchor(g.name)}"><h3 class="cap">${g.name}${g.fromMap ? "" : html` <span class="small">(chapter, not yet mapped)</span>`}</h3>
${g.items.map((i) => rule(ctx, d.name, i, base))}</section>`;
  })}</div>`)}</section>
<section id="history"><h2>Change history</h2>
${d.history.length ? html`<table class="history"><thead><tr><th>Issued</th><th>Status</th><th>Change</th><th>Topics</th></tr></thead><tbody>
${d.history.map((h) => html`<tr><td class="date">${showDate(h.row.issued)}</td><td>${statusBadge(h.status)}</td>
<td><a href="${href(ctx, `/changes/${h.row.slug}`)}">${h.row.title}</a><br><span class="meta">${regulator(h.row.source)} ${h.row.circular_number}</span></td>
<td>${tagChips(h.tags)}</td></tr>`)}</tbody></table>` : html`<p class="empty">No changes entered for this product.</p>`}</section>`;
  return layout(ctx, productName(d.name), body);
}

// ---- change detail

function pieces(ps: Piece[]): Html {
  return html`${ps.map((p) => p.kind === "same" ? p.text : p.kind === "gone" ? html`<del>${p.text}</del>` : html`<ins>${p.text}</ins>`)}`;
}

const noteText = (json: string | null) =>
  (json ? (JSON.parse(json) as { mark: string; text: string }[]) : []).map((f) => `${f.mark} ${f.text}`).join("\n");

function sideBySide(p: Q.ChangedParagraph): Html {
  const [oldText, newText] = wordDiff(p.before_text ?? "", p.after_text ?? "");
  const [oldNotes, newNotes] = wordDiff(noteText(p.before_footnotes), noteText(p.after_footnotes));
  const hasNotes = !!(p.before_footnotes && p.before_footnotes !== "[]") || !!(p.after_footnotes && p.after_footnotes !== "[]");
  const tablesChanged = (p.before_tables ?? "[]") !== (p.after_tables ?? "[]");
  const col = (label: string, present: boolean, missing: string, main: Piece[], notes: Piece[], tbl: string | null) =>
    html`<div class="col"><h4>${label}</h4>${present ? html`<div class="text">${pieces(main)}</div>
${tablesChanged ? tables(tbl) : ""}${hasNotes ? html`<div class="notes-diff"><span class="small">Footnotes</span><div class="text">${pieces(notes)}</div></div>` : ""}`
      : html`<p class="empty">${missing}</p>`}</div>`;
  return html`<div class="sbs">${col("Before", p.before_id !== null, "Not in the document before this change.", oldText, oldNotes, p.before_tables)}
${col(p.after_from ? `After, from ${showDate(p.after_from)}` : "After", p.after_id !== null, "Removed by this change.", newText, newNotes, p.after_tables)}</div>`;
}

/** Paragraph numbers the entry cites become links to those paragraphs. */
export function citeLinks(ctx: Ctx, s: string, paras: { para_id: string; paragraph_id: number }[]): Html {
  const safe = esc(s);
  if (!paras.length) return raw(safe);
  const ids = new Map(paras.map((p) => [esc(p.para_id), p.paragraph_id]));
  const alt = [...ids.keys()].sort((a, b) => b.length - a.length).map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  return raw(safe.replace(new RegExp(`(?<![\\w).])(${alt})(?![\\w(])`, "g"),
    (m) => `<a class="cite" href="${esc(href(ctx, `/paragraphs/${ids.get(m)}`))}">${m}</a>`));
}

const DATES = [["draft", "Draft"], ["comments_until", "Comments until"], ["issued", "Issued"], ["effective", "Takes effect"],
  ["comply_by", "Comply by"], ["expires", "Expires"]] as const;

export function changePage(ctx: Ctx, d: { c: Q.ChangeDetail; status: Status; tags: Q.Tag[]; roles: string[];
  paras: Q.ChangedParagraph[]; links: Q.LinkRow[] }): string {
  const c = d.c;
  const baseline = d.paras[0];
  const op = (p: Q.ChangedParagraph) => `${p.operation}${p.scope !== "paragraph" ? `, ${p.scope} only` : ""}${p.source_clause ? `, by clause ${p.source_clause}` : ""}`;
  const body = html`<p class="crumbs"><a href="${href(ctx, "/")}">Home</a>${d.tags[0] ? html` › <a href="${href(ctx, `/products/${productSlug(d.tags[0].product)}`)}">${productName(d.tags[0].product)}</a>` : ""}</p>
<div class="card-top">${chip(regulator(c.source), "reg")}${statusBadge(d.status)}<span class="review">${REVIEW[c.review_state] ?? c.review_state}</span></div>
<h1>${c.title}</h1>
<p class="meta">${c.circular_number} · ${c.doc_title}${c.source_url ? html` · <a href="${c.source_url}" rel="noopener">regulator's original</a>` : ""}</p>

<div class="fields">
<section class="field"><h2>Amends</h2>${baseline
    ? html`<p>${baseline.baseline_title} (${baseline.baseline_number})${baseline.baseline_url ? html`, <a href="${baseline.baseline_url}" rel="noopener">original</a>` : ""}</p>
<ul class="plain">${d.paras.map((p) => html`<li><a class="cite" href="${href(ctx, `/paragraphs/${p.paragraph_id}`)}">${p.para_id}</a> ${op(p)}</li>`)}</ul>`
    : html`<p>No paragraph of a baseline. ${c.doc_type === "standalone" ? "A standalone circular: the circular as a whole is the source." : ""}</p>`}</section>
<section class="field"><h2>Who must act</h2><p>${d.roles.length ? d.roles.map((r) => chip(r, "role")) : html`<span class="empty">Not stated</span>`}</p></section>
<section class="field"><h2>Timeline</h2><dl class="timeline">${DATES.filter(([k]) => c[k]).map(([k, label]) => html`<dt>${label}</dt><dd>${showDate(c[k])}${
    k === "expires" && c.expires_moved_by_slug ? html` <span class="small">(moved by <a href="${href(ctx, `/changes/${c.expires_moved_by_slug}`)}">${c.expires_moved_by_title}</a>)</span>` : ""}</dd>`)}
${c.depends_number ? html`<dt>Depends on</dt><dd>${c.depends_title ?? c.depends_number} (${c.depends_number})${c.depends_url ? html`, <a href="${c.depends_url}" rel="noopener">original</a>` : ""}</dd>` : ""}</dl></section>
<section class="field"><h2>Products</h2><p>${tagChips(d.tags)}</p></section>
</div>

<section class="regulator"><h2>What changed</h2><p class="label">Regex's summary of the regulator's text</p>
<div class="text">${citeLinks(ctx, c.what_changed, d.paras)}</div></section>

${d.paras.length ? html`<section><h2>Old and new text</h2><p class="label">The regulator's text, before and after. Removed words are struck through, added words are marked.</p>
${d.paras.map((p) => html`<div class="change-para"><h3><a class="cite" href="${href(ctx, `/paragraphs/${p.paragraph_id}`)}">${p.para_id}</a> <span class="small">${op(p)}</span></h3>
${sideBySide(p)}${verifyNote(p.after_verify)}</div>`)}</section>` : ""}

${c.system_impact ? html`<section class="interp"><h2>System impact</h2><p class="label">Interpretation: Regex's reading of what a system must do. Not the regulator's words.</p>
<div class="text">${c.system_impact}</div></section>` : ""}

${d.links.length ? html`<section><h2>Related circulars</h2><ul class="plain">${d.links.map((l) => html`<li>${l.kind}: ${l.slug
    ? html`<a href="${href(ctx, `/changes/${l.slug}`)}">${l.title}</a>` : l.title} (${l.circular_number})${l.source_url ? html`, <a href="${l.source_url}" rel="noopener">original</a>` : ""}</li>`)}</ul></section>` : ""}

<section><h2>Source</h2><p>${regulator(c.source)} ${c.circular_number}, ${c.doc_title}${c.issued ? `, issued ${showDate(c.issued)}` : ""}.
${c.source_url ? html`<a href="${c.source_url}" rel="noopener">Read the regulator's original</a>.` : html`<span class="empty">No public link.</span>`}</p></section>`;
  return layout(ctx, c.title, body);
}

// ---- paragraph page

export function paragraphPage(ctx: Ctx, p: Q.ParagraphInfo, vs: Q.VersionRow[]): string {
  const inForce = (v: Q.VersionRow) => v.valid_from <= ctx.on && (!v.valid_to || v.valid_to > ctx.on);
  const body = html`<p class="crumbs"><a href="${href(ctx, "/")}">Home</a></p>
<h1>Paragraph ${p.para_id}</h1>
<p class="meta">${p.doc_title} (${p.circular_number})${p.heading ? ` · ${p.heading}` : ""}${p.source_url ? html` · <a href="${p.source_url}" rel="noopener">regulator's original</a>` : ""}</p>
<section><h2>Versions</h2><p class="label">The regulator's text, newest first. A version runs up to, but not including, the day the next one starts.</p>
${vs.map((v) => html`<article class="version${inForce(v) ? " current" : ""}"><p class="para-meta">
<strong>${showDate(v.valid_from)}${v.valid_to ? ` to ${showDate(v.valid_to)}` : " onwards"}</strong>
${inForce(v) ? chip("in force", "in-force") : v.valid_from > ctx.on ? chip("not yet in force", "upcoming") : ""}
<span>${v.slug ? html`Introduced by <a href="${href(ctx, `/changes/${v.slug}`)}">${v.title}</a>` : `As issued in ${v.introduced_number}`}</span></p>
${text(v.text)}${tables(v.tables)}${footnotes(v.footnotes)}${verifyNote(v.verify_state)}</article>`)}</section>`;
  return layout(ctx, `Paragraph ${p.para_id}`, body);
}

export function notFound(ctx: Ctx, what: string): string {
  return layout(ctx, "Not found", html`<h1>Not found</h1><p>There is no ${what} here. <a href="${href(ctx, "/")}">Back to the start</a>.</p>`);
}
