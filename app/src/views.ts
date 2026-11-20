// The screens, as HTML. Regulator text and Regex's interpretation are always shown apart.
import { Html, esc, html, raw } from "./html.ts";
import type * as Q from "./db.ts";
import { type Deadline, type Status, productName, productSlug, showDate } from "./model.ts";
import { type Piece, wordDiff } from "./textdiff.ts";

export type Ctx = { on: string; today: string; corrections?: string };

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

// Small inline icons; inline SVG needs nothing from the CSP.
const ICON: Record<string, string> = {
  chevron: '<path d="m9 6 6 6-6 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
};
export const icon = (name: string) =>
  raw(`<svg class="i" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON[name]}</svg>`);

/** Days from the "as on" date to another date, said the way people say it. */
export function fromNow(ctx: Ctx, iso: string): string {
  const days = Math.round((Date.parse(iso) - Date.parse(ctx.on)) / 86_400_000);
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days === -1) return "yesterday";
  return days > 0 ? `in ${days} days` : `${-days} days ago`;
}

export type Section = "home" | "deposits" | "upi" | null;

export function layout(ctx: Ctx, title: string, body: Html, active: Section = null, bare = false): string {
  const banner = ctx.on !== ctx.today
    ? html`<p class="asof">${icon("clock")}<span>Showing the rules as on ${showDate(ctx.on)}.</span> <a href="?">Show today</a></p>` : "";
  const nav = (key: Section, path: string, label: string) =>
    html`<a class="nav__link" href="${href(ctx, path)}"${key === active ? raw(' aria-current="page"') : ""}>${label}</a>`;
  const link = (path: string, label: string) => html`<li><a href="${href(ctx, path)}">${label}</a></li>`;
  return "<!doctype html>" + html`<html lang="en" data-radius="sharp" data-buttons="tonal"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>${title} · Regex</title>
<meta name="description" content="RBI and NPCI rule changes for bank tech teams: what each circular amends, who must act and by when.">
<link rel="preload" href="/fonts/funnel-sans.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/fonts/funnel-display.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/styles.css"><link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg" type="image/svg+xml"><meta name="theme-color" content="#eef0f3">
<script src="/app.js" defer></script></head>
<body><header class="nav"><div class="wrap nav__bar"><a class="skip-link" href="#top">Skip to content</a>
<a class="nav__logo" href="${href(ctx, "/")}"><span class="mark" aria-hidden="true"></span>Regex</a>
<nav class="nav__links" aria-label="Sections">${nav("home", "/", "Overview")}${nav("deposits", "/products/deposits", "Deposits")}${nav("upi", "/products/upi", "UPI")}</nav>
<form class="asof-form nav__actions" method="get"><label for="asof">Rules as on</label>
<input type="date" id="asof" name="on" value="${ctx.on}" required><button class="btn btn--secondary" type="submit">Show</button></form>
</div></header>
${banner}<main id="top">${bare ? body : html`<div class="wrap page">${body}</div>`}</main>
<footer class="footer closing"><div class="wrap footer__in">
<p class="footer__name">Regex</p>
<div class="footer__cols"><div><h3>Products</h3><ul>${link("/products/deposits", "Deposits")}${link("/products/casa", "CASA")}${link("/products/term-deposits", "Term deposits")}${link("/products/upi", "UPI")}</ul></div>
<div class="footer__note"><h3>How to read it</h3><p>Regex summarises circulars and links every statement to the regulator's paragraph. The regulator's own text is the authority.
Anything marked <span class="interp-word">interpretation</span> is Regex's reading, not the regulator's.</p></div></div>
<p class="footer__legal">Regex, regulator explorer · ${ctx.today.slice(0, 4)}</p>
</div></footer>
</body></html>`.value;
}

// ---- pieces

const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const statusBadge = (s: Status) => html`<span class="status status-${s.replace(" ", "-")}">${sentence(s)}</span>`;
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

/** One change as a row in a list: the whole row opens the change. */
function changeRow(ctx: Ctx, c: Card): Html {
  if (c.kind === "restricted") {
    return html`<li class="row restricted"><div class="row-top">${chip(regulator(c.row.source), "reg")}<span class="status status-restricted">Not public</span></div>
<h3>${icon("lock")} ${c.row.title}</h3><p class="meta">${c.row.circular_number}${c.row.issued_date ? html` · issued ${showDate(c.row.issued_date)}` : ""}</p>
<p class="small">Listed so you know it exists. The regulator has not made it public, so Regex holds no content for it.</p></li>`;
  }
  const r = c.row;
  return html`<li class="row"><div class="row-top">${chip(regulator(r.source), "reg")}${statusBadge(c.status)}</div>
<h3><a class="stretch" href="${href(ctx, `/changes/${r.slug}`)}">${r.title}</a></h3>
<p class="meta">${r.circular_number}${r.issued ? html` · issued ${showDate(r.issued)}` : ""}</p>
${c.tags.length || c.roles.length ? html`<p class="chips">${tagChips(c.tags)}${c.roles.map((x) => chip(x, "role"))}</p>` : ""}
<span class="go">${icon("chevron")}</span></li>`;
}

// ---- landing

export type ProductTile = { name: string; children: string[]; changes: number; upcoming: number };
export type Stats = { inForce: number; upcoming: number; due: number };
export type Preview = { c: Q.ChangeDetail; status: Status; roles: string[]; para: Q.ChangedParagraph | null; next: Deadline | null };

/** The hero's picture: one real change entry, drawn the way the change page draws it. */
function previewFrame(ctx: Ctx, p: Preview): Html {
  const c = p.c;
  const diff = p.para ? wordDiff(p.para.before_text ?? "", p.para.after_text ?? "") : null;
  return html`<div class="window" role="img" aria-label="A change entry in Regex: ${c.title}">
<div class="window__bar"><span></span><span></span><span></span><p>/changes/${c.slug}</p></div>
<div class="window__body"><div class="row-top">${chip(regulator(c.source), "reg")}${statusBadge(p.status)}</div>
<p class="window__title">${c.title}</p>
${p.next ? html`<p class="window__due"><b>${p.next.kind} ${showDate(p.next.date)}</b> <span>${fromNow(ctx, p.next.date)}</span></p>` : ""}
${p.para && diff ? html`<div class="window__diff"><p class="window__para"><span class="cite">${p.para.para_id}</span> ${p.para.operation}</p>
<div class="sbs"><div class="col"><h4>Before</h4>${p.para.before_id !== null ? html`<div class="text">${pieces(diff[0])}</div>` : html`<p class="empty">Not in the document before this change.</p>`}</div>
<div class="col"><h4>After</h4><div class="text">${pieces(diff[1])}</div></div></div></div>` : ""}
${p.roles.length ? html`<p class="window__who">Who must act ${p.roles.map((r) => chip(r, "role"))}</p>` : ""}
</div></div>`;
}

export function landing(ctx: Ctx, d: { products: ProductTile[]; deadlines: (Deadline & { title: string; number: string })[];
  until: string; latest: Card[]; stats: Stats; preview: Preview | null }): string {
  const day = (iso: string) => iso.slice(8, 10).replace(/^0/, "");
  const body = html`<section class="hero" data-enter aria-labelledby="hero-h"><div class="wrap hero__grid">
<div class="hero__text"><p class="notice">${d.stats.due} ${d.stats.due === 1 ? "date" : "dates"} due by ${showDate(d.until)}</p>
<h1 id="hero-h">RBI and NPCI rule changes for bank tech teams</h1>
<p class="hero__lead">Each circular becomes a change entry: the paragraph it amends, the old and new text side by side, who must act and the date to comply by.</p>
<div class="btn-row"><a class="btn btn--primary" href="#due">See dates due</a><a class="btn btn--secondary" href="${href(ctx, "/products/deposits")}">Read deposit rules</a></div></div>
${d.preview ? html`<a class="hero__window" href="${href(ctx, `/changes/${d.preview.c.slug}`)}">${previewFrame(ctx, d.preview)}</a>` : ""}
<ul class="hero__facts"><li><b>${d.stats.due}</b> due in 90 days</li><li><b>${d.stats.upcoming}</b> not yet in force</li><li><b>${d.stats.inForce}</b> in force</li></ul></div></section>

<section id="due" class="band"><div class="wrap"><h2>Dates due in the next 90 days</h2>
${d.deadlines.length ? html`<ol class="due">${d.deadlines.map((x) => html`<li class="card"><time class="cal" datetime="${x.date}" title="${showDate(x.date)}"><b>${day(x.date)}</b>${showDate(x.date).split(" ")[1]}</time>
<div><p class="due-kind"><span class="kind kind-${x.kind.toLowerCase().replace(/ /g, "-")}">${x.kind}</span> <span class="rel">${fromNow(ctx, x.date)}</span></p>
<a class="stretch" href="${href(ctx, `/changes/${x.slug}`)}">${x.title}</a> <span class="meta">${x.number}</span></div></li>`)}</ol>`
    : html`<p class="empty">Nothing falls due between ${showDate(ctx.on)} and ${showDate(d.until)}.</p>`}</div></section>

<section class="band"><div class="wrap"><h2>Products covered</h2><ul class="tiles">${d.products.map((p) => html`<li class="card tile">
<a class="tile-name stretch" href="${href(ctx, `/products/${productSlug(p.name)}`)}">${productName(p.name)}</a>
<p class="small">${p.changes} ${p.changes === 1 ? "change" : "changes"}${p.upcoming ? html`, ${p.upcoming} not yet in force` : ""}</p>
${p.children.length ? html`<p class="sub">${p.children.map((c) => html`<a href="${href(ctx, `/products/${productSlug(c)}`)}">${productName(c)}</a>`)}</p>` : ""}
<span class="go">${icon("chevron")}</span></li>`)}</ul></div></section>

<section class="band"><div class="wrap"><h2>Latest change entries</h2><ul class="rows">${d.latest.map((c) => changeRow(ctx, c))}</ul>
<div class="btn-row closing-row"><a class="btn btn--secondary" href="${href(ctx, "/products/upi")}">Read UPI rules</a></div></div></section>`;
  return layout(ctx, "RBI and NPCI rule changes", body, "home", true);
}

// ---- product page

export type RuleItem = { row: Q.ParaRow; product: string | null; coming: Q.ComingRow[] };
export type Group = { name: string; fromMap: boolean; items: RuleItem[] };
export type BaselineRules = { doc: Q.DocRow; groups: Group[] };
export type HistoryRow = { row: Q.ChangeRow; status: Status; tags: Q.Tag[] };

const anchor = (s: string) => "t-" + s.toLowerCase().replace(/[^a-z0-9]+/g, "-");
const OPS: Record<string, string> = { delete: "Removed", insert: "Added" };

function rule(ctx: Ctx, page: string, it: RuleItem, baseLevel: number): Html {
  const r = it.row;
  const depth = Math.max(0, Math.min(4, r.level - baseLevel));
  const mark = it.coming.length ? " coming" : r.changed_by_slug ? " changed" : "";
  return html`<article class="para d${depth}${mark}" id="p-${r.id}">
<a class="pid" href="${href(ctx, `/paragraphs/${r.id}`)}" title="This paragraph and its history">${r.para_id}</a>
<div class="body">${text(r.text)}${tables(r.tables)}${footnotes(r.footnotes)}
${it.product && it.product !== page || r.changed_by_slug || it.coming.length ? html`<p class="para-meta">${it.product && it.product !== page ? chip(it.product, "scope") : ""}
${r.changed_by_slug ? html`<span class="note note-changed">Changed by <a href="${href(ctx, `/changes/${r.changed_by_slug}`)}">${r.changed_by_title}</a> from ${showDate(r.valid_from)}.</span>` : ""}
${it.coming.map((c) => html`<span class="note note-coming">${OPS[c.operation] ?? "Changes"} on ${showDate(c.date)}: <a href="${href(ctx, `/changes/${c.slug}`)}">${c.title}</a>.</span>`)}</p>` : ""}
${verifyNote(r.verify_state)}</div></article>`;
}

export type Tab = { name: string; active: boolean };

export function productPage(ctx: Ctx, d: { name: string; parent: string | null; tabs: Tab[]; baselines: BaselineRules[];
  history: HistoryRow[] }): string {
  const groups = d.baselines.flatMap((b) => b.groups);
  const flagged = (g: Group) => g.items.some((i) => i.coming.length) ? "coming" : g.items.some((i) => i.row.changed_by_slug) ? "changed" : "";
  const top = d.parent ?? d.name;
  const body = html`<div class="page-head"><p class="crumbs"><a href="${href(ctx, "/")}">Overview</a>${d.parent ? html` <span>/</span> <a href="${href(ctx, `/products/${productSlug(d.parent)}`)}">${productName(d.parent)}</a>` : ""}</p>
<h1>${productName(d.name)}</h1>
${d.tabs.length ? html`<nav class="tabs" aria-label="Narrow the product">${d.tabs.map((t) => html`<a href="${href(ctx, `/products/${productSlug(t.name)}`)}"${t.active ? raw(' aria-current="page"') : ""}>${t.name === top ? `All ${productName(top).toLowerCase()}` : productName(t.name)}</a>`)}</nav>` : ""}</div>
<section id="history"><h2>Change history</h2>
${d.history.length ? html`<ul class="rows">${d.history.map((h) => changeRow(ctx, { kind: "change", row: h.row, status: h.status, tags: h.tags, roles: [] }))}</ul>`
    : html`<p class="empty">No changes entered for this product.</p>`}</section>
<div class="with-side">
<aside class="side"><nav class="toc" aria-label="Topics"><p class="toc-h">Topics</p>${groups.map((g) => html`<a href="#${anchor(g.name)}" class="${flagged(g)}"><span>${g.name}</span><span class="n">${g.items.length}</span></a>`)}</nav></aside>
<section class="rules"><h2>Rules in force on ${showDate(ctx.on)}</h2>
${d.baselines.length ? "" : html`<p class="empty">No baseline is mapped to this product yet.</p>`}
${d.baselines.map((b) => html`<div class="baseline"><p class="source-card">From <strong>${b.doc.title}</strong> (${b.doc.circular_number}${b.doc.version_label ? `, ${b.doc.version_label}` : ""})${b.doc.source_url ? html`, <a href="${b.doc.source_url}" rel="noopener">regulator's original</a>` : ""}, with every change since applied.
Grouped by topic in Regex's own map of the document; a group named after a chapter has not been mapped yet.</p>
<p class="legend"><span class="note note-changed">changed since issue</span><span class="note note-coming">change on the way</span></p>
${b.groups.map((g) => {
    const base = Math.min(...g.items.map((i) => i.row.level));
    return html`<section class="group" id="${anchor(g.name)}"><h3 class="cap">${g.name}${g.fromMap ? "" : html` <span class="small">(chapter, not yet mapped)</span>`}</h3>
${g.items.map((i) => rule(ctx, d.name, i, base))}</section>`;
  })}</div>`)}</section></div>`;
  return layout(ctx, productName(d.name), body, productSlug(top) === "upi" ? "upi" : top === "deposits" ? "deposits" : null);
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

/** The dates as steps along a line, with a marker for the day being viewed. */
function timeline(ctx: Ctx, c: Q.ChangeDetail): Html {
  const steps = DATES.filter(([k]) => c[k]);
  const at = steps.findIndex(([k]) => c[k]! > ctx.on);
  const now = html`<div class="step now"><dt>${ctx.on === ctx.today ? "Today" : "Viewing"}</dt><dd>${showDate(ctx.on)}</dd></div>`;
  return html`<dl class="timeline">${steps.map(([k, label], i) => html`${i === at ? now : ""}<div class="step ${c[k]! <= ctx.on ? "past" : "future"}${
    k === "comply_by" ? " key" : ""}"><dt>${label}</dt><dd>${showDate(c[k])}${
    k === "expires" && c.expires_moved_by_slug ? html` <span class="small">(moved by <a href="${href(ctx, `/changes/${c.expires_moved_by_slug}`)}">${c.expires_moved_by_title}</a>)</span>` : ""}${
    c[k]! > ctx.on ? html`<span class="rel">${fromNow(ctx, c[k]!)}</span>` : ""}</dd></div>`)}${at === -1 ? now : ""}</dl>`;
}

/** Where "report a correction" goes for one entry, or null when the deployment sets none. */
export function correctionUrl(ctx: Ctx, c: { slug: string; title: string }): string | null {
  if (!ctx.corrections) return null;
  return ctx.corrections.replaceAll("{slug}", encodeURIComponent(c.slug)).replaceAll("{title}", encodeURIComponent(c.title));
}

function provenance(ctx: Ctx, c: Q.ChangeDetail): Html {
  const report = correctionUrl(ctx, c);
  const link = report ? html` <a href="${report}" rel="noopener">Report a correction</a>.` : "";
  if (c.review_state === "ai_drafted") {
    return html`<p class="provenance ai">${icon("spark")}<span><strong>AI-drafted.</strong> Written by a model from the regulator's circular${
      c.model ? ` (${c.model}${c.prompt_version ? `, prompt ${c.prompt_version}` : ""})` : ""} and checked by code, not yet by a person. Read the original before relying on it.${link}</span></p>`;
  }
  return report ? html`<p class="provenance">${REVIEW[c.review_state] ?? c.review_state}.${link}</p>` : html``;
}

export function changePage(ctx: Ctx, d: { c: Q.ChangeDetail; status: Status; tags: Q.Tag[]; roles: string[];
  paras: Q.ChangedParagraph[]; links: Q.LinkRow[]; awaiting?: Q.AwaitingRow[] }): string {
  const c = d.c;
  const awaiting = d.awaiting ?? [];
  const baseline = d.paras[0] ?? awaiting[0];
  const pending = (a: Q.AwaitingRow) => `${a.operation}${a.scope !== "paragraph" ? `, ${a.scope} only` : ""}${a.source_clause ? `, by clause ${a.source_clause}` : ""}, from ${showDate(a.effective)}`;
  const op = (p: Q.ChangedParagraph) => `${p.operation}${p.scope !== "paragraph" ? `, ${p.scope} only` : ""}${p.source_clause ? `, by clause ${p.source_clause}` : ""}`;
  const product = d.tags[0]?.product;
  const body = html`<div class="page-head"><p class="crumbs"><a href="${href(ctx, "/")}">Overview</a>${product ? html` <span>/</span> <a href="${href(ctx, `/products/${productSlug(product)}`)}">${productName(product)}</a>` : ""}</p>
<div class="row-top">${chip(regulator(c.source), "reg")}${statusBadge(d.status)}<span class="review">${REVIEW[c.review_state] ?? c.review_state}</span></div>
<h1>${c.title}</h1>
<p class="meta">${c.circular_number} · ${c.doc_title}${c.source_url ? html` · <a href="${c.source_url}" rel="noopener">regulator's original ${icon("external")}</a>` : ""}</p>
${provenance(ctx, c)}</div>

${timeline(ctx, c)}

<div class="with-side detail">
<div class="main">
<section class="regulator"><h2>What changed</h2><p class="label">Regex's summary of the regulator's text</p>
<div class="text">${citeLinks(ctx, c.what_changed, [...d.paras, ...awaiting.filter((a) => a.paragraph_id !== null) as { para_id: string; paragraph_id: number }[]])}</div></section>

${c.system_impact ? html`<section class="interp"><h2>System impact</h2><p class="label">Interpretation: Regex's reading of what a system must do. Not the regulator's words.</p>
<div class="text">${c.system_impact}</div></section>` : ""}

${d.paras.length ? html`<section><h2>Old and new text</h2><p class="label">The regulator's text, before and after. Removed words are struck through, added words are marked.</p>
${d.paras.map((p) => html`<div class="change-para"><h3><a class="cite" href="${href(ctx, `/paragraphs/${p.paragraph_id}`)}">${p.para_id}</a> <span class="small">${op(p)}</span></h3>
${sideBySide(p)}${verifyNote(p.after_verify)}</div>`)}</section>` : ""}

${d.links.length ? html`<section><h2>Related circulars</h2><ul class="plain">${d.links.map((l) => html`<li>${l.kind}: ${l.slug
    ? html`<a href="${href(ctx, `/changes/${l.slug}`)}">${l.title}</a>` : l.title} (${l.circular_number})${l.source_url ? html`, <a href="${l.source_url}" rel="noopener">original</a>` : ""}</li>`)}</ul></section>` : ""}

<section><h2>Source</h2><p>${regulator(c.source)} ${c.circular_number}, ${c.doc_title}${c.issued ? `, issued ${showDate(c.issued)}` : ""}.
${c.source_url ? html`<a href="${c.source_url}" rel="noopener">Read the regulator's original</a>.` : html`<span class="empty">No public link.</span>`}</p></section>
</div>

<aside class="side facts">
<section class="field"><h2>Who must act</h2><p>${d.roles.length ? d.roles.map((r) => chip(r, "role")) : html`<span class="empty">Not stated</span>`}</p></section>
<section class="field"><h2>Amends</h2>${baseline
    ? html`<p>${baseline.baseline_title} (${baseline.baseline_number})${baseline.baseline_url ? html`, <a href="${baseline.baseline_url}" rel="noopener">original</a>` : ""}</p>
<ul class="plain amends">${d.paras.map((p) => html`<li><a class="cite" href="${href(ctx, `/paragraphs/${p.paragraph_id}`)}">${p.para_id}</a> ${op(p)}</li>`)}${
    awaiting.map((a) => html`<li>${a.paragraph_id !== null ? html`<a class="cite" href="${href(ctx, `/paragraphs/${a.paragraph_id}`)}">${a.para_id}</a>` : html`<span class="cite">${a.para_id}</span>`} ${pending(a)}</li>`)}</ul>
${awaiting.length ? html`<p class="verify verify-awaiting">Named by the circular. The regulator's updated text is not published yet; old and new text appear here once it is, checked against this entry.</p>` : ""}`
    : html`<p>No paragraph of a baseline. ${c.doc_type === "standalone" ? "A standalone circular: the circular as a whole is the source." : ""}</p>`}</section>
<section class="field"><h2>Products</h2><p>${tagChips(d.tags)}</p></section>
${c.depends_number ? html`<section class="field"><h2>Depends on</h2><dl class="plain"><dt>Depends on</dt><dd>${c.depends_title ?? c.depends_number} (${c.depends_number})${c.depends_url ? html`, <a href="${c.depends_url}" rel="noopener">original</a>` : ""}</dd></dl></section>` : ""}
</aside>
</div>`;
  return layout(ctx, c.title, body, product === "upi" ? "upi" : product ? "deposits" : null);
}

// ---- paragraph page

export function paragraphPage(ctx: Ctx, p: Q.ParagraphInfo, vs: Q.VersionRow[]): string {
  const inForce = (v: Q.VersionRow) => v.valid_from <= ctx.on && (!v.valid_to || v.valid_to > ctx.on);
  const body = html`<div class="page-head"><p class="crumbs"><a href="${href(ctx, "/")}">Overview</a></p>
<h1>Paragraph <span class="mono">${p.para_id}</span></h1>
<p class="meta">${p.doc_title} (${p.circular_number})${p.heading ? ` · ${p.heading}` : ""}${p.source_url ? html` · <a href="${p.source_url}" rel="noopener">regulator's original ${icon("external")}</a>` : ""}</p></div>
<section class="narrow"><h2>Versions</h2><p class="label">The regulator's text, newest first. A version runs up to, but not including, the day the next one starts.</p>
<div class="versions">${vs.map((v) => html`<article class="version${inForce(v) ? " current" : v.valid_from > ctx.on ? " later" : ""}"><p class="para-meta">
<strong>${showDate(v.valid_from)}${v.valid_to ? ` to ${showDate(v.valid_to)}` : " onwards"}</strong>
${inForce(v) ? chip("in force", "in-force") : v.valid_from > ctx.on ? chip("not yet in force", "upcoming") : ""}
<span>${v.slug ? html`Introduced by <a href="${href(ctx, `/changes/${v.slug}`)}">${v.title}</a>` : `As issued in ${v.introduced_number}`}</span></p>
${text(v.text)}${tables(v.tables)}${footnotes(v.footnotes)}${verifyNote(v.verify_state)}</article>`)}</div></section>`;
  return layout(ctx, `Paragraph ${p.para_id}`, body);
}

export function notFound(ctx: Ctx, what: string): string {
  return layout(ctx, "Not found", html`<div class="page-head"><h1>Not found</h1><p>There is no ${what} here. <a href="${href(ctx, "/")}">Back to the start</a>.</p></div>`);
}
