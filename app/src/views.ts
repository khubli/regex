// The screens, as HTML. Regulator text and Regex's interpretation are always shown apart.
import { Html, esc, html, raw } from "./html.ts";
import type * as Q from "./db.ts";
import { type Deadline, type Product, type Status, isHousekeeping, productName, productSlug, roleKey, roleName, showDate, topicSlug } from "./model.ts";
import { type Piece, wordDiff } from "./textdiff.ts";
import { type Block, markdown, parse, render } from "./structure.ts";
import { type Term, defineTerms, termNotes } from "./glossary.ts";

// disclaimer: the instance's own words on whose views these are ([site] disclaimer), shown in every footer and on About.
export type Ctx = { today: string; corrections?: string; origin?: string; disclaimer?: string };

/** The instance's disclaimer as a footer line; nothing when it has none. */
export const disclaimerLine = (text?: string) =>
  text?.trim() ? html`<p class="footer__disclaimer">${text.trim()}</p>` : html``;

const REGULATOR: Record<string, string> = { rbi: "RBI", npci: "NPCI", sebi: "SEBI", "fiu-ind": "FIU-IND" };
export const regulator = (s: string) => REGULATOR[s] ?? s.toUpperCase();
export const REVIEW: Record<string, string> = { hand_written: "Hand-written entry", ai_drafted: "AI-drafted entry", corrected: "Corrected entry" };
export const VERIFY: Record<string, string> = {
  provisional: "Provisional: read from the circular, not yet checked against the regulator's updated version",
  awaiting: "Awaiting the regulator's updated version",
  mismatch: "Differs from the regulator's updated version; being redrafted",
  verified: "Text from the regulator's own published version",
};

// Small inline icons; inline SVG needs nothing from the CSP.
const ICON: Record<string, string> = {
  chevron: '<path d="m9 6 6 6-6 6"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
};
export const icon = (name: string) =>
  raw(`<svg class="i" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON[name]}</svg>`);

/** Days from today to another date, said the way people say it. */
export function fromNow(ctx: Ctx, iso: string): string {
  const days = Math.round((Date.parse(iso) - Date.parse(ctx.today)) / 86_400_000);
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days === -1) return "yesterday";
  return days > 0 ? `in ${days} days` : `${-days} days ago`;
}

/** The header's two sections. They stay two however many products there are. */
export type Section = "circulars" | "products" | null;

export function layout(ctx: Ctx, title: string, body: Html, active: Section = null, bare = false): string {
  const nav = (key: Section, path: string, label: string) =>
    html`<a class="nav__link" href="${path}"${key === active ? raw(' aria-current="page"') : ""}>${label}</a>`;
  const link = (path: string, label: string) => html`<li><a href="${path}">${label}</a></li>`;
  return "<!doctype html>" + html`<html lang="en" data-radius="sharp" data-buttons="tonal"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>${title} · Regex</title>
<meta name="description" content="RBI, NPCI, SEBI and FIU-IND rule changes for bank and broker tech teams: what each circular amends, who must act and by when.">
<link rel="preload" href="/fonts/funnel-sans.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/fonts/funnel-display.woff2" as="font" type="font/woff2" crossorigin>
<script src="/theme.js"></script><link rel="stylesheet" href="/styles.css"><link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg" type="image/svg+xml"><meta name="theme-color" content="#eef0f3">
<script src="/app.js" defer></script></head>
<body><header class="nav"><div class="wrap nav__bar"><a class="skip-link" href="#top">Skip to content</a>
<a class="nav__logo" href="/"><span class="mark" aria-hidden="true"></span>Regex</a>
<nav class="nav__links" aria-label="Sections">${nav("circulars", "/", "Circulars")}${nav("products", "/products", "Products")}</nav>
<div class="nav__end"><form class="nav__search" action="/search" role="search"><label class="visually-hidden" for="nav-q">Search circulars and rules</label>
<input id="nav-q" type="search" name="q" placeholder="Search" autocomplete="off" enterkeyhint="search"><button type="submit" aria-label="Search" title="Search circulars and rules">${icon("search")}</button></form>
<button class="theme-toggle" type="button" data-theme-toggle hidden aria-label="Switch to dark mode" title="Switch to dark mode"><span class="theme-toggle__dark">${icon("moon")}</span><span class="theme-toggle__light">${icon("sun")}</span></button></div>
</div></header>
<main id="top">${bare ? body : html`<div class="wrap page">${body}</div>`}</main>
<footer class="footer closing"><div class="wrap footer__in">
<p class="footer__name">Regex</p>
<div class="footer__cols"><div><h3>Sections</h3><ul>${link("/", "Circulars")}${link("/products", "Products")}${link("/about", "About and coverage")}${link("/about#mcp", "Ask an AI assistant")}</ul></div>
<div class="footer__note"><h3>How to read it</h3><p>Regex summarises circulars and links every statement to the regulator's paragraph. The regulator's own text is the authority.
Anything marked <span class="interp-word">interpretation</span> is Regex's reading, not the regulator's.</p></div></div>
${disclaimerLine(ctx.disclaimer)}<p class="footer__legal">Regex, regulator explorer · ${ctx.today.slice(0, 4)} · Not legal or compliance advice: the regulator's text is the authority.</p>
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

/** Which products and sectors a row belongs to, for the feed's filters. */
export type Facets = { products: string[]; sectors: string[] };

export type Card = ({ kind: "change"; row: Q.ChangeRow; status: Status; roles: string[] } & Facets) | { kind: "restricted"; row: Q.RestrictedRow };

/** Who must act, as a short list for a row: the first three, then how many more. */
function whoLine(roles: string[]): string {
  const names = [...new Set(roles.map(roleName))];
  return names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", ");
}

const list = (xs: string[]) => xs.map(productName).join(", ");

/** One change as one line: regulator, status, title, then number, products and date. The whole row opens the change. */
function changeRow(ctx: Ctx, c: Card): Html {
  if (c.kind === "restricted") {
    return html`<li class="row line restricted" data-key="${`r${c.row.id}`}" data-regulator="${c.row.source}" data-products="" data-sectors="" data-status="restricted" data-roles=""><p class="row-top">${chip(regulator(c.row.source), "reg")}<span class="status status-restricted">Not public</span></p>
<h3>${icon("lock")} ${c.row.title}</h3><p class="meta">${c.row.circular_number}${c.row.issued_date ? html` · ${showDate(c.row.issued_date)}` : ""} · listed so you know it exists; the regulator has not made it public</p></li>`;
  }
  const r = c.row;
  const due = r.comply_by && r.comply_by >= ctx.today ? r.comply_by : null;
  return html`<li class="row line" data-key="${r.slug}" data-regulator="${r.source}" data-products="${c.products.join("|")}" data-sectors="${c.sectors.join("|")}" data-status="${c.status.replace(" ", "-")}" data-roles="${[...new Set(c.roles.map(roleKey))].join("|")}">
<p class="row-top">${chip(regulator(r.source), "reg")}${statusBadge(c.status)}</p>
<h3><a class="stretch" href="${`/changes/${r.slug}`}">${r.title}</a></h3>
<p class="meta">${r.circular_number}${c.products.length ? ` · ${list(c.products)}` : ""}${r.issued ? html` · Issued ${showDate(r.issued)}` : ""}${
    due ? html` · <span class="due-by">Comply by ${showDate(due)}</span>` : ""}</p>
${c.roles.length ? html`<p class="meta who">Who must act: ${whoLine(c.roles)}</p>` : ""}
<span class="go">${icon("chevron")}</span></li>`;
}

// ---- circulars (the landing)

type DueItem = Deadline & { title: string; number: string; source: string; roles: string[]; status: string } & Facets;

function dueStrip(ctx: Ctx, items: DueItem[], until: string): Html {
  const day = (iso: string) => iso.slice(8, 10).replace(/^0/, "");
  return html`<section class="due-strip" aria-labelledby="due-h"><h2 id="due-h">Due by ${showDate(until)}</h2>
${items.length ? html`<ol class="due">${items.map((x) => html`<li class="card" data-regulator="${x.source}" data-products="${x.products.join("|")}" data-sectors="${x.sectors.join("|")}" data-status="${x.status}" data-roles="${x.roles.join("|")}"><time class="cal" datetime="${x.date}" title="${showDate(x.date)}"><b>${day(x.date)}</b>${showDate(x.date).split(" ")[1]}</time>
<div><p class="due-kind"><span class="kind kind-${x.kind.toLowerCase().replace(/ /g, "-")}">${x.kind}</span> <span class="rel">${fromNow(ctx, x.date)}</span></p>
<a class="stretch" href="${`/changes/${x.slug}`}">${x.title}</a>
<p class="due-of">${regulator(x.source)}${x.products.length ? ` · ${list(x.products)}` : ""}</p></div></li>`)}</ol>` : ""}
<p class="empty"${items.length ? raw(" hidden") : ""} data-none>Nothing falls due between ${showDate(ctx.today)} and ${showDate(until)}.</p></section>`;
}

export function circularsPage(ctx: Ctx, d: { deadlines: DueItem[]; until: string; rows: Card[]; regulators: string[];
  sectors: string[]; products: string[]; roles: string[]; recent: number; fresh: Html }): string {
  const due = d.deadlines.length;
  const select = (name: string, label: string, all: string, opts: [string, string][]) =>
    html`<label class="pick"><span>${label}</span><select name="${name}"><option value="">${all}</option>${opts.map(([v, t]) => html`<option value="${v}">${t}</option>`)}</select></label>`;
  const body = html`<div class="page-head"><h1>Circulars</h1>
<p class="page-lead">What RBI, NPCI, SEBI and FIU-IND published, newest first: what each circular changes, who must act and by when.</p>
<p class="orient">${d.recent} new ${d.recent === 1 ? "circular" : "circulars"} in the last 30 days · ${due} ${due === 1 ? "date" : "dates"} to act on by ${showDate(d.until)}<span data-new-count hidden></span></p>
${d.fresh}</div>
<details class="filter-box" data-filter-box open hidden><summary class="btn btn--secondary btn--small">Filter</summary>
<form class="filters" data-filters aria-label="Filter the circulars">
${select("regulator", "Regulator", "All regulators", d.regulators.map((r) => [r, regulator(r)]))}
${select("sector", "Sector", "All sectors", d.sectors.map((x) => [x, productName(x)]))}
${select("product", "Product", "All products", d.products.map((x) => [productSlug(x), productName(x)]))}
${select("status", "Status", "Any status", [["upcoming", "Upcoming"], ["in-force", "In force"], ["draft", "Draft"], ["expired", "Expired"]])}
${select("role", "Who must act", "Anyone", d.roles.map((x) => [x, roleName(x)]))}
</form></details>
${dueStrip(ctx, d.deadlines, d.until)}
<section aria-labelledby="latest-h"><h2 id="latest-h" class="visually-hidden">Latest circulars</h2>
<ul class="rows lines" data-filtered>${d.rows.map((c) => changeRow(ctx, c))}</ul>
<p class="empty" hidden data-none>No circulars match these filters.</p></section>`;
  return layout(ctx, "Circulars", body, "circulars");
}

// ---- products

export type ProductLeaf = { name: string; covered: boolean; coming: number };
export type SectorTree = { name: string; suites: { name: string; products: ProductLeaf[] }[] };

/** A product's line on the map, with how many of its changes are still to come. `suite` is set when it is the suite's only product, so finding the suite finds it. */
function leaf(p: ProductLeaf, suite?: string): Html {
  const find = [...new Set([suite ?? p.name, p.name])].map((n) => productName(n).toLowerCase()).join(" / ");
  return p.covered
    ? html`<li class="leaf" data-name="${find}"><a href="${`/products/${productSlug(p.name)}`}">${productName(p.name)}</a>${p.coming ? html`<span class="leaf-coming">${p.coming} coming</span>` : ""}</li>`
    : html`<li class="leaf off" data-name="${find}" title="Not covered yet"><span>${productName(p.name)}</span></li>`;
}

export function productsPage(ctx: Ctx, sectors: SectorTree[]): string {
  const body = html`<div class="page-head"><h1>Products</h1>
<p class="page-lead">The rules that apply to each product, gathered from every regulator. Products in grey are on the map but not covered yet; amber counts changes still to come.</p>
<label class="find" data-find hidden><span class="visually-hidden">Find a product</span><input type="search" placeholder="Find a product" autocomplete="off"></label></div>
${sectors.map((s) => html`<section class="sector" data-sector><h2>${productName(s.name)}</h2><ul class="suites">${s.suites.map((su) => {
    // A suite with one product is one card, named by its product (Term deposits, not Deposits > Term deposits).
    const alone = su.products.length === 1;
    return html`<li class="card suite${su.products.some((x) => x.covered) ? "" : " off"}" data-suite data-name="${productName(su.name).toLowerCase()}">${alone ? "" : html`<h3>${productName(su.name)}</h3>`}<ul class="leaves">${su.products.map((p) => leaf(p, alone ? su.name : undefined))}</ul></li>`;
  })}</ul></section>`)}
<p class="empty" hidden data-none>No product matches.</p>`;
  return layout(ctx, "Products", body, "products");
}

// ---- product and topic pages

export type RuleItem = { row: Q.ParaRow; coming: Q.ComingRow[] };
/** `soon`: a change still to come is tagged with this topic, whether or not it names a paragraph. */
export type Group = { name: string; slug: string; fromMap: boolean; items: RuleItem[]; summary?: Q.SummaryLine[]; soon?: boolean };
export type BaselineRules = { doc: Q.DocRow; groups: Group[] };
/** One of a product's change entries: its topics for this product, who must act, whether it is still to come, and whether
 * it is tagged with the product (the Circulars filter shows only those) or only changes a paragraph the product shares. */
export type Shift = { row: Q.ChangeRow; status: Status; coming: boolean; topics: string[]; roles: string[]; tagged: boolean };

const OPS: Record<string, string> = { delete: "Removed", insert: "Added" };
/** Paragraphs in force today; one only announced (inserted later) is not counted. */
const inForce = (g: Group) => g.items.filter((i) => i.row.version_id !== null).length;
const groupFlag = (g: Group) => g.soon || g.items.some((i) => i.coming.length) ? "coming" : g.items.some((i) => i.row.changed_by_slug) ? "changed" : "";
const FLAG: Record<string, string> = { coming: "Change on the way", changed: "Changed since issue" };
/** The topics in the order a reader wants them: the product's own first, scope, definitions and repeal last. */
const ordered = (gs: Group[]) => [...gs.filter((g) => !isHousekeeping(g.name)), ...gs.filter((g) => isHousekeeping(g.name))];

/** A paragraph's note on a change still to come, or announced with its new text not yet published. */
function comingNote(ctx: Ctx, c: Q.ComingRow): Html {
  const link = html`<a href="${`/changes/${c.slug}`}">${c.title}</a>`;
  if (!c.awaiting) return html`<span class="note note-coming"><span>${OPS[c.operation] ?? "Changes"} on ${showDate(c.date)}: ${link}.${
    c.provisional && c.operation !== "delete" ? " The new text there is provisional." : ""}</span></span>`;
  return c.date > ctx.today
    ? html`<span class="note note-coming"><span>${OPS[c.operation] ?? "Changes"} on ${showDate(c.date)}: ${link}. The regulator has not published the new text yet.</span></span>`
    : html`<span class="note note-coming"><span>${OPS[c.operation] ?? "Changed"} from ${showDate(c.date)} by ${link}. The text here is the old one until the regulator publishes its updated version.</span></span>`;
}

/** A topic's paragraphs in order. A run of three or more that one change will add, with no text in force yet, is one
 * line naming them, not a row each. */
function ruleList(ctx: Ctx, items: RuleItem[], baseLevel: number): Html {
  const adds = (i: RuleItem) => i.row.version_id === null && i.coming.length === 1 ? `${i.coming[0].slug} ${i.coming[0].date}` : null;
  const runs: RuleItem[][] = [];
  for (const i of items) {
    const last = runs[runs.length - 1];
    if (last && adds(i) !== null && adds(last[0]) === adds(i)) last.push(i); else runs.push([i]);
  }
  return html`${runs.map((run) => run.length < 3 ? run.map((i) => rule(ctx, i, baseLevel)) : html`<article class="para d0 coming">
<span class="pid">${run[0].row.para_id} to ${run[run.length - 1].row.para_id}</span>
<div class="body"><p class="para-meta">${comingNote(ctx, run[0].coming[0])}</p>
<p class="small">${run.length} new paragraphs: ${run.map((i, n) => html`${n ? ", " : ""}<a id="${`p-${i.row.id}`}" href="${`/paragraphs/${i.row.id}`}">${i.row.para_id}</a>`)}</p></div></article>`)}`;
}

function rule(ctx: Ctx, it: RuleItem, baseLevel: number): Html {
  const r = it.row;
  const depth = Math.max(0, Math.min(4, r.level - baseLevel));
  const mark = it.coming.length ? " coming" : r.changed_by_slug ? " changed" : "";
  return html`<article class="para d${depth}${mark}" id="p-${r.id}">
<a class="pid" href="${`/paragraphs/${r.id}`}" title="This paragraph and its history">${r.para_id}</a>
<div class="body">${text(r.text)}${tables(r.tables)}${footnotes(r.footnotes)}
${r.changed_by_slug || it.coming.length ? html`<p class="para-meta">
${r.changed_by_slug ? html`<span class="note note-changed"><span>Changed by <a href="${`/changes/${r.changed_by_slug}`}">${r.changed_by_title}</a> from ${showDate(r.valid_from)}.</span></span>` : ""}
${it.coming.map((c) => comingNote(ctx, c))}</p>` : ""}
${verifyNote(r.verify_state)}</div></article>`;
}

const productCrumbs = (p: Product) => html`<p class="crumbs"><a href="/products">Products</a> <span>/</span> ${productName(p.sector)}${
  p.suite !== p.name ? html` <span>/</span> ${productName(p.suite)}` : ""}</p>`;

const sourceLine = (doc: Q.DocRow) => html`${regulator(doc.source)}: ${doc.title} (${doc.circular_number})${
  doc.source_url ? html`, <a href="${doc.source_url}" rel="noopener">regulator's original</a>` : ""}`;

/** Who wrote a topic's summary, said plainly. */
export const SUMMARY_REVIEW: Record<string, string> = {
  hand_written: "Written by a person",
  ai_drafted: "AI-drafted from these paragraphs and checked by code, not yet by a person",
  corrected: "AI-drafted, then corrected by a person",
};

const summaryLine = (l: Q.SummaryLine) => html`<li${l.out_of_date ? raw(' class="stale"') : ""}><span>${l.text}</span>
<span class="brief-cites">${l.cites.map((c) => html`<a class="pid" href="${`/paragraphs/${c.paragraph_id}`}" title="The regulator's paragraph">${c.para_id}</a>`)}</span>${
    l.out_of_date ? html`<span class="note note-coming">Out of date: a paragraph it cites has changed since it was written. Read the paragraph.</span>` : ""}</li>`;

/**
 * Regex's summary of one topic: its lines, each citing the paragraphs it rests on, then who wrote it. On a
 * product page (`short`) only the first line shows until opened, and "AI-drafted" is left to the page's own
 * notice at the top; any other review state is still said on the card.
 */
function brief(lines: Q.SummaryLine[], short = false): Html {
  const states = [...new Set(lines.map((l) => l.review_state))];
  const by = short && states.every((x) => x === "ai_drafted") ? html``
    : html`<p class="brief-by">${lines[0].review_state === "ai_drafted" ? icon("spark") : ""}${states.map((x) => SUMMARY_REVIEW[x] ?? x).join("; ")}.</p>`;
  if (!short || lines.length === 1) return html`<ul class="brief-lines">${lines.map(summaryLine)}</ul>${by}`;
  const more = lines.length - 1, stale = lines.slice(1).filter((l) => l.out_of_date).length;
  return html`<ul class="brief-lines">${summaryLine(lines[0])}</ul>
<details class="brief-more"><summary>${more} more ${more === 1 ? "line" : "lines"}${stale ? html` <span class="note note-coming">${stale} out of date</span>` : ""}</summary><ul class="brief-lines">${lines.slice(1).map(summaryLine)}</ul></details>${by}`;
}

/** The page's one notice on who wrote its summaries, while any are AI-drafted and unreviewed. */
function aiNotice(groups: Group[]): Html {
  const told = groups.filter((g) => g.summary);
  const ai = told.filter((g) => g.summary!.every((l) => l.review_state === "ai_drafted")).length;
  if (!ai) return html``;
  return html`<p class="ai-notice">${icon("spark")}<span>${ai === told.length ? "Every topic summary on this page is" : `${ai} of ${told.length} topic summaries on this page ${ai === 1 ? "is" : "are"}`} AI-drafted from the regulator's paragraphs and checked by code, not yet by a person. The regulator's text is on each topic page.</span></p>`;
}

/** When a change bites: comply-by, else takes effect, else issued; with how far off it is. */
function when(ctx: Ctx, x: Shift): Html {
  const t = x.row;
  const pick = x.coming
    ? (t.comply_by && t.comply_by >= ctx.today ? ["Comply by", t.comply_by] : t.effective && t.effective > ctx.today ? ["Takes effect", t.effective]
      : t.comments_until && t.comments_until >= ctx.today ? ["Comments until", t.comments_until] : null)
    : t.effective && t.effective !== t.issued ? [t.effective > ctx.today ? "Takes effect" : "Took effect", t.effective] : null;
  const issued = t.issued ? html`Issued ${showDate(t.issued)}` : html`Draft`;
  if (!pick) return issued;
  return html`<b>${pick[0]} ${showDate(pick[1])}</b>${x.coming ? html` <span class="rel">${fromNow(ctx, pick[1]!)}</span>` : ""} · ${issued}`;
}

function shiftItem(ctx: Ctx, x: Shift, topicHref: (t: string) => string | null): Html {
  const r = x.row;
  return html`<li class="shift">
<p class="shift-when">${statusBadge(x.status)}<span>${when(ctx, x)}</span></p>
<h3><a href="${`/changes/${r.slug}`}">${r.title}</a></h3>
<p class="meta">${regulator(r.source)} ${r.circular_number}${x.roles.length ? html` · Who must act: ${x.roles.map(roleName).join(", ")}` : ""}</p>
${x.topics.length ? html`<p class="shift-topics">${x.topics.map((t) => topicHref(t) ? html`<a class="topic-link" href="${topicHref(t)!}">${sentence(t)}</a>` : html`<span class="topic-link">${sentence(t)}</span>`)}</p>` : ""}</li>`;
}

/** What is changing for the product: changes still to come, soonest first, then those issued since a date, newest first. */
function changing(ctx: Ctx, p: Product, shifts: Shift[], since: string, topicHref: (t: string) => string | null): Html {
  const name = productName(p.name);
  const due = (x: Shift) => x.row.comply_by && x.row.comply_by >= ctx.today ? x.row.comply_by : x.row.effective ?? x.row.issued ?? "9999";
  const coming = shifts.filter((x) => x.coming).sort((a, b) => due(a).localeCompare(due(b)));
  const recent = shifts.filter((x) => !x.coming && (x.row.issued ?? "") >= since)
    .sort((a, b) => (b.row.issued ?? "").localeCompare(a.row.issued ?? ""));
  const all = `/?product=${productSlug(p.name)}`, tagged = shifts.filter((x) => x.tagged).length;
  return html`<section class="changing" aria-labelledby="changing-h"><h2 id="changing-h">What's changing</h2>
${!shifts.length ? html`<p class="empty">No circular has changed ${name}'s rules since they were loaded.</p>` : html`
<h3 class="changing-h">Still to come</h3>
${coming.length ? html`<ul class="shifts">${coming.map((x) => shiftItem(ctx, x, topicHref))}</ul>` : html`<p class="empty">Nothing still to come for ${name}.</p>`}
<div class="changing-since"><h3 class="changing-h">Changed since ${showDate(since)}</h3>
<form class="since"><label><span class="visually-hidden">Changed since</span><input type="date" name="since" value="${since}" max="${ctx.today}"></label><button class="btn btn--secondary btn--small" type="submit">Show</button></form></div>
${recent.length ? html`<ul class="shifts">${recent.map((x) => shiftItem(ctx, x, topicHref))}</ul>` : html`<p class="empty">${coming.length ? "Nothing else" : `No change to ${name}`} issued since ${showDate(since)}.</p>`}
${tagged ? html`<p class="changing-all"><a href="${all}">All ${tagged} ${tagged === 1 ? "circular" : "circulars"} for ${name}</a></p>` : ""}`}</section>`;
}

/** A product with no rulebook loaded (its regulator has published none): its rules are its circulars, so the older ones are listed too. */
function byCircular(ctx: Ctx, p: Product, shifts: Shift[], since: string): Html {
  const name = productName(p.name);
  const earlier = shifts.filter((x) => !x.coming && x.status !== "expired" && (x.row.issued ?? "") < since)
    .sort((a, b) => (b.row.issued ?? "").localeCompare(a.row.issued ?? ""));
  return html`<section aria-labelledby="circulars-h"><h2 id="circulars-h">Earlier circulars</h2>
<p class="label">Regex has no consolidated rulebook for ${name}, so there are no rules by topic here: only the circulars entered, which are not every rule in force.</p>
${earlier.length ? html`<ul class="shifts">${earlier.map((x) => shiftItem(ctx, x, () => null))}</ul>` : html`<p class="empty">No circular for ${name} issued before ${showDate(since)} is entered.</p>`}</section>`;
}

export function productPage(ctx: Ctx, d: { product: Product; baselines: BaselineRules[]; shifts: Shift[]; since: string }): string {
  const p = d.product;
  const groups = d.baselines.flatMap((b) => b.groups);
  const main = groups.filter((g) => !isHousekeeping(g.name)), house = groups.filter((g) => isHousekeeping(g.name));
  const told = main.filter((g) => g.summary), rest = main.filter((g) => !g.summary);
  const href = (g: Group) => `/products/${productSlug(p.name)}/${g.slug}`;
  const topicHref = (t: string) => { const g = groups.find((x) => x.name === t); return g ? href(g) : null; };
  const count = (g: Group) => html`${inForce(g)} ${inForce(g) === 1 ? "paragraph" : "paragraphs"}`;
  const flag = (g: Group) => groupFlag(g) ? html`<span class="note note-${groupFlag(g)}">${FLAG[groupFlag(g)]}</span>` : "";
  const cards = (gs: Group[]) => html`<ul class="topics">${gs.map((g) => html`<li class="card topic-card" id="${`t-${g.slug}`}">
<a class="stretch" href="${href(g)}">${sentence(g.name)}</a>
<span class="small">${count(g)}${g.fromMap ? "" : " · chapter, not yet mapped"}</span>
${flag(g)}</li>`)}</ul>`;
  // The jump list follows the page: summarised topics, the rest, then scope, definitions and repeal
  const jump = told.length + rest.length + house.length > 1 ? html`<nav class="jump" aria-label="Topics on this page">${[...told, ...rest, ...house].map((g) =>
    html`<a href="${`#t-${g.slug}`}"${groupFlag(g) ? html` class="${groupFlag(g)}"` : ""}>${sentence(g.name)}</a>`)}</nav>` : "";
  const body = html`<div class="page-head">${productCrumbs(p)}<h1>${productName(p.name)}</h1>
${d.baselines.length ? html`<p class="meta">Rules from ${d.baselines.map((b, i) => html`${i ? "; " : ""}${sourceLine(b.doc)}`)}, with every change since applied.</p>` : ""}
${aiNotice(groups)}</div>

${changing(ctx, p, d.shifts, d.since, topicHref)}

${!d.baselines.length ? byCircular(ctx, p, d.shifts, d.since) : html`<section aria-labelledby="topics-h"><h2 id="topics-h">Rules by topic</h2>
${jump}
${told.length ? html`<p class="label">The rules in force today, in Regex's words: a summary, not the regulator's text. Each line links to the paragraphs it rests on; open a topic for the regulator's text.</p>
<div class="briefs">${told.map((g) => html`<article class="card brief" id="${`t-${g.slug}`}">
<header><h3><a href="${href(g)}">${sentence(g.name)}</a></h3><span class="small">${count(g)}</span>${flag(g)}</header>
${brief(g.summary!, true)}</article>`)}</div>
${rest.length ? html`<h3 class="more-h">More topics</h3><p class="label">No summary yet: open a topic for the regulator's text.</p>${cards(rest)}` : ""}`
    : html`<p class="label">The regulator's text in force today, grouped in Regex's own map. A topic named after a chapter has not been mapped yet.</p>
${cards(rest)}`}
${house.length ? html`<h3 class="more-h">Scope, definitions and repeal</h3><p class="label">About the regulator's document itself: who it covers, the terms it defines, what it replaced.</p>${cards(house)}` : ""}</section>`}`;
  return layout(ctx, productName(p.name), body, "products");
}

export function topicPage(ctx: Ctx, d: { product: Product; baseline: BaselineRules; group: Group; others: Group[] }): string {
  const p = d.product, g = d.group;
  const base = Math.min(...g.items.map((i) => i.row.level));
  const body = html`<div class="page-head"><p class="crumbs"><a href="/products">Products</a> <span>/</span> <a href="${`/products/${productSlug(p.name)}`}">${productName(p.name)}</a></p>
<h1>${sentence(g.name)}</h1>
<p class="meta">${sourceLine(d.baseline.doc)}. The regulator's text in force on ${showDate(ctx.today)}, with every change since issue applied.</p></div>
<div class="with-side">
<aside class="side"><nav class="toc" aria-label="Topics"><p class="toc-h">${productName(p.name)} topics</p>${ordered(d.others).map((o) => html`<a href="${`/products/${productSlug(p.name)}/${o.slug}`}" class="${groupFlag(o)}"${o.slug === g.slug ? raw(' aria-current="page"') : ""}><span>${sentence(o.name)}</span><span class="n">${inForce(o)}</span></a>`)}</nav></aside>
<section class="rules"><h2 class="visually-hidden">Paragraphs</h2>
${g.fromMap ? "" : html`<p class="label">Grouped under the regulator's chapter heading: Regex's map does not give these paragraphs a topic yet.</p>`}
${g.summary ? html`<div class="card brief in-brief"><h3>In brief, in Regex's words</h3>${brief(g.summary)}</div>` : ""}
<p class="legend"><span class="note note-changed">changed since issue</span><span class="note note-coming">change on the way</span></p>
${ruleList(ctx, g.items, base)}</section></div>`;
  return layout(ctx, `${sentence(g.name)} · ${productName(p.name)}`, body, "products");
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
${col(p.after_from ? `After, from ${showDate(p.after_from)}` : "After", p.after_id !== null, p.before_to ? `Removed by this change from ${showDate(p.before_to)}.` : "Removed by this change.", newText, newNotes, p.after_tables)}</div>`;
}

const OPEN_PARAS = 10;

/** The paragraphs a change touched, before and after. Text read from the circular at issue is said to be so once, above
 * them; a long list shows its first paragraphs and folds the rest away. */
function oldAndNew(paras: Q.ChangedParagraph[], source: string): Html {
  if (!paras.length) return html``;
  const provisional = paras.filter((p) => p.provisional).length;
  const all = provisional === paras.length;
  const one = (p: Q.ChangedParagraph) => html`<div class="change-para"><h3><a class="cite" href="${`/paragraphs/${p.paragraph_id}`}">${p.para_id}</a> <span class="small">${opText(p)}</span></h3>
${sideBySide(p)}${all ? "" : p.provisional ? verifyNote("provisional") : verifyNote(p.after_verify)}</div>`;
  const shown = paras.length > OPEN_PARAS + 2 ? OPEN_PARAS : paras.length;
  const rest = paras.slice(shown);
  return html`<section><h2>Old and new text</h2><p class="label">The regulator's text, before and after. Removed words are struck through, added words are marked.</p>
${all ? html`<p class="verify verify-provisional"><strong>Provisional.</strong> The new text is copied from the circular. ${regulator(source)} has not published its updated version of the rulebook yet; once it does, its text replaces this.</p>` : ""}
${paras.slice(0, shown).map(one)}
${rest.length ? html`<details class="more-paras"><summary>Show the other ${rest.length} paragraphs, ${rest[0].para_id} to ${rest[rest.length - 1].para_id}</summary>${rest.map(one)}</details>` : ""}</section>`;
}

/** Dates written the ISO way in an entry's text ("2027-02-25") read the way the site writes them ("25 Feb 2027"). */
export const wordDates = (s: string) => s.replace(/\b(\d{4})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b/g, (m) => showDate(m));

/** Paragraph numbers the entry cites become links to those paragraphs. */
export function citeLinks(ctx: Ctx, s: string, paras: { para_id: string; paragraph_id: number }[]): Html {
  const safe = esc(wordDates(s));
  if (!paras.length) return raw(safe);
  const ids = new Map(paras.map((p) => [esc(p.para_id), p.paragraph_id]));
  const alt = [...ids.keys()].sort((a, b) => b.length - a.length).map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  // A number with "%", "per cent", "Rs" or "₹" is an amount, not a paragraph: "85% of the net loss" links nothing.
  return raw(safe.replace(new RegExp(`(?<![\\w).₹]|Rs\\.?\\s|INR\\s)(${alt})(?![\\w(%]|\\s?per\\s?cent)`, "g"),
    (m) => `<a class="cite" href="${esc(`/paragraphs/${ids.get(m)}`)}">${m}</a>`));
}

const DATES = [["draft", "Draft"], ["comments_until", "Comments until"], ["issued", "Issued"], ["effective", "Takes effect"],
  ["comply_by", "Comply by"], ["expires", "Expires"]] as const;

/** The dates as steps along a line, with a marker for the day being viewed. */
export function timeline(ctx: Ctx, c: Q.ChangeDetail): Html {
  // Dates that fall on the same day are one step: "Takes effect and comply by".
  const steps: { keys: string[]; label: string; date: string }[] = [];
  for (const [k, label] of DATES) {
    const date = c[k];
    if (!date) continue;
    const last = steps[steps.length - 1];
    if (last && last.date === date) { last.keys.push(k); last.label += ` and ${label.toLowerCase()}`; }
    else steps.push({ keys: [k], label, date });
  }
  const at = steps.findIndex((s) => s.date > ctx.today);
  const now = html`<div class="step now"><dt>Today</dt><dd>${showDate(ctx.today)}</dd></div>`;
  return html`<dl class="timeline">${steps.map((s, i) => html`${i === at ? now : ""}<div class="step ${s.date <= ctx.today ? "past" : "future"}${
    s.keys.includes("comply_by") ? " key" : ""}"><dt>${s.label}</dt><dd>${showDate(s.date)}${
    s.keys.includes("expires") && c.expires_moved_by_slug ? html` <span class="small">(moved by <a href="${`/changes/${c.expires_moved_by_slug}`}">${c.expires_moved_by_title}</a>)</span>` : ""}${
    s.date > ctx.today ? html`<span class="rel">${fromNow(ctx, s.date)}</span>` : ""}</dd></div>`)}${at === -1 ? now : ""}</dl>`;
}

const OP_WORD: Record<string, string> = { substitute: "replaced", insert: "added", delete: "removed" };
const SCOPE_WORD: Record<string, string> = { footnote: "Footnote", phrase: "Words" };
/** What an operation did, in words: "Replaced by clause 4(9) of this circular", "Footnote added". */
export function opText(o: { operation: string; scope: string; source_clause: string | null }): string {
  const word = OP_WORD[o.operation] ?? o.operation;
  const what = o.scope === "paragraph" ? sentence(word) : `${SCOPE_WORD[o.scope] ?? sentence(o.scope)} ${word}`;
  return `${what}${o.source_clause ? ` by clause ${o.source_clause} of this circular` : ""}`;
}

type AmendLine = { para_id: string; paragraph_id: number | null; label: string };

/** Paragraph numbers in a run ("64 to 76"); the ends link when the paragraph exists. */
const paraLink = (a: AmendLine) => a.paragraph_id !== null
  ? html`<a class="cite" href="${`/paragraphs/${a.paragraph_id}`}">${a.para_id}</a>` : html`<span class="cite">${a.para_id}</span>`;

/** The Amends list. A long one is shown as runs of paragraphs that had the same thing done to them, with the full list behind "Show all". */
export function amendsList(lines: AmendLine[]): Html {
  const full = html`<ul class="plain amends">${lines.map((a) => html`<li>${paraLink(a)} ${a.label}</li>`)}</ul>`;
  if (lines.length <= 10) return full;
  const runs: AmendLine[][] = [];
  for (const a of lines) {
    const last = runs[runs.length - 1];
    if (last && last[0].label === a.label) last.push(a); else runs.push([a]);
  }
  return html`<ul class="plain amends">${runs.map((r) => r.length === 1 ? html`<li>${paraLink(r[0])} ${r[0].label}</li>`
    : html`<li>${paraLink(r[0])} to ${paraLink(r[r.length - 1])} ${r[0].label} <span class="n">(${r.length} paragraphs)</span></li>`)}</ul>
<details class="amends-all"><summary>Show all ${lines.length} paragraphs</summary>${full}</details>`;
}

/** Where a source link goes: the document itself, or only the regulator's list of circulars when that is all there is. */
const originalLabel = (source: string, list: number | null) => list ? `${regulator(source)}'s list of circulars` : "regulator's original";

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

/** An entry as Markdown, for a ticket or a document: the page's Copy as Markdown button copies it, with the page's link. */
export function entryMarkdown(c: Q.ChangeDetail, status: Status, roles: string[], wc: Block[], si: Block[]): string {
  const due = c.comply_by ?? c.effective;
  return [
    `## ${c.title}`,
    [`${regulator(c.source)} ${c.circular_number}, ${c.doc_title}.`, `Status: ${sentence(status)}.`,
      due ? `${c.comply_by ? "Comply by" : "Takes effect"} ${showDate(due)}.` : "",
      roles.length ? `Who must act: ${roles.join(", ")}.` : ""].filter(Boolean).join(" "),
    c.source_url ? `Regulator's original: ${c.source_url}` : "",
    "### What changed", "_Regex's summary of the regulator's text._", markdown(wc, { level: 4 }),
    si.length ? "### System impact" : "", si.length ? "_Interpretation: Regex's reading of what a system must do. Not the regulator's words._" : "",
    si.length ? markdown(si, { checklist: true, level: 4 }) : "",
    c.review_state === "ai_drafted" ? "_AI-drafted by Regex and checked by code, not yet by a person._" : "",
  ].filter(Boolean).join("\n\n");
}

export function changePage(ctx: Ctx, d: { c: Q.ChangeDetail; status: Status; tags: (Q.Tag & { href?: string })[]; roles: string[];
  paras: Q.ChangedParagraph[]; links: Q.LinkRow[]; awaiting?: Q.AwaitingRow[] }): string {
  const c = d.c;
  const awaiting = d.awaiting ?? [];
  const baseline = d.paras[0] ?? awaiting[0];
  const pending = (a: Q.AwaitingRow) => `${opText(a)}, from ${showDate(a.effective)}`;
  const op = (p: Q.ChangedParagraph) => p.provisional ? `${opText(p)}, from ${showDate(p.after_from ?? p.before_to)}` : opText(p);
  // What changed and System impact: the plain-text shape (structure.ts), cited paragraphs linked, terms defined once.
  const seen = new Set<Term>();
  const citable = [...d.paras, ...awaiting.filter((a) => a.paragraph_id !== null) as { para_id: string; paragraph_id: number }[]];
  const cited = (t: string) => raw(defineTerms(citeLinks(ctx, t, citable).value, seen));
  const plain = (t: string) => raw(defineTerms(esc(t), seen));         // dates already in words (below)
  const wc = parse(wordDates(c.what_changed)), si = parse(c.system_impact ? wordDates(c.system_impact) : null);
  const copyButton = html`<button type="button" class="copy-md" data-copy="entry-md" hidden>Copy as Markdown</button>`;
  const body = html`<div class="page-head"><p class="crumbs"><a href="/">Circulars</a></p>
<div class="row-top">${chip(regulator(c.source), "reg")}${statusBadge(d.status)}<span class="review">${REVIEW[c.review_state] ?? c.review_state}</span></div>
<h1>${c.title}</h1>
<p class="meta">${c.circular_number} · ${c.doc_title}${c.source_url ? html` · <a href="${c.source_url}" rel="noopener">${originalLabel(c.source, c.url_is_list)} ${icon("external")}</a>` : ""}</p>
${provenance(ctx, c)}</div>

${timeline(ctx, c)}

<div class="with-side detail">
<div class="main">
<section class="regulator"><div class="section-head"><h2>What changed</h2>${copyButton}</div><p class="label">Regex's summary of the regulator's text</p>
<div class="text summary">${render(wc, cited)}</div></section>

${c.system_impact ? html`<section class="interp"><h2>System impact</h2><p class="label">Interpretation: Regex's reading of what a system must do. Not the regulator's words.</p>
<div class="text summary">${render(si, plain, { checklist: true })}</div></section>` : ""}
${raw(termNotes(seen))}<template id="entry-md">${entryMarkdown(c, d.status, d.roles, wc, si)}</template>

${oldAndNew(d.paras, c.source)}

${d.links.length ? html`<section><h2>Related circulars</h2><ul class="plain">${d.links.map((l) => {
    // A circular known only by its number is named once, not "OC-237 (OC-237)".
    const name = l.title && l.title !== l.circular_number ? l.title : null;
    return html`<li>${sentence(l.kind)}: ${l.slug ? html`<a href="${`/changes/${l.slug}`}">${name ?? l.circular_number}</a>` : name ?? l.circular_number}${
      name ? ` (${l.circular_number})` : ""}${l.source_url ? html`, <a href="${l.source_url}" rel="noopener">${l.url_is_list ? originalLabel(l.source, 1) : "original"}</a>` : ""}</li>`;
  })}</ul></section>` : ""}

</div>

<aside class="side facts">
<section class="field"><h2>Who must act</h2><p>${d.roles.length ? [...new Set(d.roles.map(roleName))].map((r) => chip(r, "role")) : html`<span class="empty">Not stated</span>`}</p></section>
<section class="field"><h2>Amends</h2>${baseline
    ? html`<p>${baseline.baseline_title} (${baseline.baseline_number})${baseline.baseline_url ? html`, <a href="${baseline.baseline_url}" rel="noopener">original</a>` : ""}</p>
${amendsList([...d.paras.map((p) => ({ para_id: p.para_id, paragraph_id: p.paragraph_id, label: op(p) })),
      ...awaiting.map((a) => ({ para_id: a.para_id, paragraph_id: a.paragraph_id, label: pending(a) }))])}
${awaiting.length ? html`<p class="verify verify-awaiting">${d.paras.length
      ? `${awaiting.map((a) => a.para_id).join(", ")}: the new text could not be read from the circular with certainty. It appears here once the regulator publishes its updated version.`
      : "Named by the circular. The regulator's updated text is not published yet; old and new text appear here once it is, checked against this entry."}</p>` : ""}`
    : c.doc_type === "baseline" ? html`<p>No paragraph of another rulebook. Regex holds these Directions in full, by paragraph, under the products below.</p>`
    : html`<p>No paragraph of a baseline. ${c.doc_type === "standalone" ? "A standalone circular: the circular as a whole is the source." : ""}</p>`}</section>
<section class="field"><h2>Products</h2><p>${d.tags.map((t) => html`<a class="chip product" href="${t.href ?? `/products/${productSlug(t.product)}`}">${productName(t.product)}${t.topic ? ` · ${t.topic}` : ""}</a>`)}</p></section>
${c.depends_number ? html`<section class="field"><h2>Depends on</h2><dl class="plain"><dt>Depends on</dt><dd>${c.depends_title ?? c.depends_number} (${c.depends_number})${c.depends_url ? html`, <a href="${c.depends_url}" rel="noopener">original</a>` : ""}</dd></dl></section>` : ""}
</aside>
</div>`;
  return layout(ctx, c.title, body, "circulars");
}

// ---- paragraph page

export function paragraphPage(ctx: Ctx, p: Q.ParagraphInfo, vs: Q.VersionRow[], uses: { product: string; topic: string }[] = []): string {
  const inForce = (v: Q.VersionRow) => v.valid_from <= ctx.today && (!v.valid_to || v.valid_to > ctx.today);
  const topicHref = (u: { product: string; topic: string }) => `/products/${productSlug(u.product)}/${topicSlug(u.topic)}#p-${p.id}`;
  const first = uses[0];
  const body = html`<div class="page-head"><p class="crumbs"><a href="/products">Products</a>${first ? html` <span>/</span> <a href="${`/products/${productSlug(first.product)}`}">${productName(first.product)}</a> <span>/</span> <a href="${topicHref(first)}">${sentence(first.topic)}</a>` : ""}</p>
<h1>Paragraph <span class="mono">${p.para_id}</span></h1>
<p class="meta">${p.doc_title} (${p.circular_number})${p.heading ? ` · ${p.heading}` : ""}${p.source_url ? html` · <a href="${p.source_url}" rel="noopener">${originalLabel(p.source, p.url_is_list)} ${icon("external")}</a>` : ""}</p>
${uses.length ? html`<p class="meta uses">In Regex's map under ${uses.map((u, i) => html`${i ? ", " : ""}<a href="${topicHref(u)}">${productName(u.product)} · ${u.topic}</a>`)}.</p>` : ""}</div>
<section class="narrow"><h2>Versions</h2><p class="label">The regulator's text, newest first. A version runs up to, but not including, the day the next one starts.</p>
<div class="versions">${vs.map((v) => html`<article class="version${inForce(v) ? " current" : v.valid_from > ctx.today ? " later" : ""}"><p class="para-meta">
<strong>${showDate(v.valid_from)}${v.valid_to ? ` to ${showDate(v.valid_to)}` : " onwards"}</strong>
${inForce(v) ? chip("in force", "in-force") : v.valid_from > ctx.today ? chip("not yet in force", "upcoming") : ""}
<span>${v.slug ? html`Introduced by <a href="${`/changes/${v.slug}`}">${v.title}</a>` : `As issued in ${v.introduced_number}`}</span>
${v.removed_slug ? html`<span>${v.valid_to! > ctx.today ? "To be removed" : "Removed"} by <a href="${`/changes/${v.removed_slug}`}">${v.removed_title}</a></span>` : ""}</p>
${text(v.text)}${tables(v.tables)}${footnotes(v.footnotes)}${verifyNote(v.verify_state)}</article>`)}</div></section>`;
  return layout(ctx, `Paragraph ${p.para_id}`, body);
}

// ---- search

export type ChangeHit = { row: Q.ChangeRow; status: Status; products: string[]; text: string };
export type PlaceHit = { product: string; topic?: string };
export type ParaHit = { row: Q.MatchRow; products: string[]; topic: string | null };

/** The words of the search marked wherever they appear, the rest escaped. */
export function marked(s: string, words: string[]): Html {
  if (!words.length) return html`${s}`;
  const alt = [...words].sort((a, b) => b.length - a.length).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  let out = "", last = 0;
  for (const m of s.matchAll(new RegExp(alt, "gi"))) {
    out += esc(s.slice(last, m.index)) + `<mark>${esc(m[0])}</mark>`;
    last = m.index + m[0].length;
  }
  return raw(out + esc(s.slice(last)));
}

/** A stretch of text around the first word found, about `n` characters, with the words marked. */
export function snippet(t: string, words: string[], n = 240): Html {
  const flat = t.replace(/\s+/g, " ").trim();
  const low = flat.toLowerCase();
  const at = Math.min(...words.map((w) => low.indexOf(w)).filter((i) => i >= 0));
  const start = !isFinite(at) || at < 80 ? 0 : flat.lastIndexOf(" ", at - 60) + 1;
  let cut = flat.slice(start, start + n);
  if (start + n < flat.length) cut = cut.replace(/\s+\S*$/, "") + " …";
  return marked(start > 0 ? "… " + cut : cut, words);
}

const plural = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;

/** What a paragraph says, as one string to quote from: its text, its tables' cells and its footnotes. */
function paraText(r: Q.MatchRow): string {
  const cells = (JSON.parse(r.tables || "[]") as string[][][]).flat(2).join(" · ");
  const notes = (JSON.parse(r.footnotes || "[]") as { text: string }[]).map((f) => f.text).join(" ");
  return [r.text, cells, notes].filter(Boolean).join(" ");
}

export function searchPage(ctx: Ctx, d: { query: string; words: string[]; changes?: ChangeHit[]; places?: PlaceHit[];
  paragraphs?: ParaHit[]; total?: number }): string {
  const changes = d.changes ?? [], places = d.places ?? [], paragraphs = d.paragraphs ?? [], total = d.total ?? 0;
  const searched = d.words.length > 0;
  const form = html`<form class="search-form" action="/search" role="search"><label class="visually-hidden" for="q">Search circulars and rules</label>
<input id="q" type="search" name="q" value="${d.query}" placeholder="A term, a phrase or a circular number" autocomplete="off" enterkeyhint="search"${searched ? "" : raw(" autofocus")}>
<button class="btn btn--primary" type="submit">Search</button></form>`;
  const placeHref = (h: PlaceHit) => `/products/${productSlug(h.product)}${h.topic ? `/${topicSlug(h.topic)}` : ""}`;
  const placeList = html`<ul class="hit-places">${places.map((h) => html`<li><a href="${placeHref(h)}">${
    h.topic ? html`${productName(h.product)} <span>·</span> ${marked(sentence(h.topic), d.words)}` : marked(productName(h.product), d.words)}</a></li>`)}</ul>`;
  const changeList = html`<ul class="rows lines hits-changes">${changes.map((c) => html`<li class="row line">
<p class="row-top">${chip(regulator(c.row.source), "reg")}${statusBadge(c.status)}</p>
<h3><a class="stretch" href="${`/changes/${c.row.slug}`}">${marked(c.row.title, d.words)}</a></h3>
<p class="meta">${marked(c.row.circular_number, d.words)}${c.products.length ? ` · ${list(c.products)}` : ""}${c.row.issued ? html` · Issued ${showDate(c.row.issued)}` : ""}</p>
<p class="hit-text">${snippet(c.text, d.words)}</p></li>`)}</ul>`;
  // Paragraphs come in document order, so each baseline's are together
  const docs: { head: Q.MatchRow; hits: ParaHit[] }[] = [];
  for (const p of paragraphs) {
    const last = docs[docs.length - 1];
    if (last && last.head.document_id === p.row.document_id) last.hits.push(p); else docs.push({ head: p.row, hits: [p] });
  }
  const where = (p: ParaHit) => p.products.map((x) => html`<a href="${`/products/${productSlug(x)}${p.topic ? `/${topicSlug(p.topic)}#p-${p.row.id}` : ""}`}">${productName(x)}${p.topic ? ` · ${sentence(p.topic)}` : ""}</a>`);
  const paraList = html`${docs.map((g) => html`<div class="hit-doc"><h3>${regulator(g.head.source)}: ${g.head.doc_title} <span class="small">(${g.head.circular_number})</span></h3>
<ul class="hits">${g.hits.map((p) => html`<li><a class="pid" href="${`/paragraphs/${p.row.id}`}" title="This paragraph and its history">${p.row.para_id}</a>
<div>${p.products.length || p.row.heading ? html`<p class="hit-where">${p.row.heading ? html`<span>${p.row.heading}</span>` : ""}${where(p)}</p>` : ""}
<p class="hit-text">${snippet(paraText(p.row), d.words)}</p>${verifyNote(p.row.verify_state)}</div></li>`)}</ul></div>`)}`;
  const found = changes.length + places.length + paragraphs.length;
  const counts = [changes.length ? plural(changes.length, "change entry", "change entries") : "",
    places.length ? plural(places.length, "product or topic", "products and topics") : "",
    total ? (total > paragraphs.length ? `${total >= 200 ? "200 or more" : total} paragraphs` : plural(total, "paragraph")) : ""].filter(Boolean);
  const body = html`<div class="page-head"><h1>Search</h1>
<p class="page-lead">Find words in change entries and in the rules in force today. Every word must appear; capitals do not matter.</p>
${form}</div>
${!searched ? html`<p class="label">Try a term such as a product, a process or an acronym, or a circular's number.</p>`
    : !found ? html`<p class="empty">Nothing holds every word of "${d.query}". Try fewer words, or another spelling (recognised, recognized).</p>`
    : html`<p class="meta search-count">${counts.join(" · ")} for "${d.query}"</p>
${places.length ? html`<section aria-labelledby="places-h"><h2 id="places-h">Products and topics</h2>${placeList}</section>` : ""}
${changes.length ? html`<section aria-labelledby="changes-h"><h2 id="changes-h">Change entries</h2><p class="label">Regex's summaries of what each circular changed, newest first.</p>${changeList}</section>` : ""}
${paragraphs.length ? html`<section aria-labelledby="rules-h"><h2 id="rules-h">Rules in force today</h2><p class="label">The regulator's text, as in force on ${showDate(ctx.today)}.</p>${paraList}
${total > paragraphs.length ? html`<p class="label">Showing the first ${paragraphs.length}. Add a word to narrow the search.</p>` : ""}</section>` : ""}`}`;
  return layout(ctx, searched ? `${d.query} · Search` : "Search", body);
}

export function notFound(ctx: Ctx, what: string): string {
  return layout(ctx, "Not found", html`<div class="page-head"><h1>Not found</h1><p>There is no ${what} here. <a href="/">Back to the start</a>.</p></div>`);
}
