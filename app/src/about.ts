// The About and coverage page: the instance's disclaimer, how fresh each regulator's circulars are, what Regex
// covers, its sources and citations (all public), how to keep up, and how to ask an AI assistant. Also the freshness line the Circulars page shows under its title.
import * as Q from "./db.ts";
import { Html, html } from "./html.ts";
import { productName, productSlug, showDate } from "./model.ts";
import { type Ctx, layout, regulator } from "./views.ts";

/** Each regulator's full name and website. Listed under Sources and citations only when one of its documents here
 * links to that website, so an instance (or the demo) with documents from elsewhere does not claim it. */
const SITES: Record<string, { name: string; url: string; host: string }> = {
  rbi: { name: "Reserve Bank of India", url: "https://www.rbi.org.in", host: "rbi.org.in" },
  npci: { name: "National Payments Corporation of India", url: "https://www.npci.org.in", host: "npci.org.in" },
  sebi: { name: "Securities and Exchange Board of India", url: "https://www.sebi.gov.in", host: "sebi.gov.in" },
  "fiu-ind": { name: "Financial Intelligence Unit - India", url: "https://fiuindia.gov.in", host: "fiuindia.gov.in" },
};

/** True when a URL is on the given site or one of its subdomains (rbidocs.rbi.org.in is RBI's). */
function onSite(url: string | null, host: string): boolean {
  try { const h = new URL(url ?? "").hostname; return h === host || h.endsWith("." + host); } catch { return false; }
}

/** "Reserve Bank of India. Title (number), 1 Dec 2025. https://..." for the citations list. */
function citation(b: Q.DocRow): Html {
  const by = SITES[b.source]?.name ?? regulator(b.source);
  return html`<li>${by}. <cite>${b.title}</cite> (${b.circular_number})${b.issued_date ? `, ${showDate(b.issued_date)}` : ""}.${
    b.source_url ? html` <a href="${b.source_url}" rel="noopener">${b.source_url}</a>` : " No public address recorded."}</li>`;
}

/** How one regulator's circulars arrive, in a few words. */
export function howRead(f: Q.FreshRow): string {
  if (f.how === "nightly") return f.down_since ? `read nightly, but its site has not answered since ${showDate(f.down_since)}` : "read nightly";
  if (f.how === "by hand") return "added by hand";
  return "";
}

/** One line for the top of Circulars: "RBI read nightly, newest 9 Dec 2026 · NPCI added by hand, newest 11 Nov 2026". */
export function freshLine(fresh: Q.FreshRow[]): Html {
  const shown = fresh.filter((f) => f.newest || f.how);
  if (!shown.length) return html``;
  return html`<p class="fresh"><span class="visually-hidden">Sources: </span>${shown.map((f, i) => html`${i ? " · " : ""}<span${f.down_since ? html` class="fresh-down"` : ""}>${regulator(f.source)}${
    f.how ? ` ${howRead(f)}` : ""}${f.newest ? `, newest ${showDate(f.newest)}` : ""}</span>`)} · <a href="/about">About and coverage</a></p>`;
}

export function aboutPage(ctx: Ctx, d: { fresh: Q.FreshRow[]; baselines: (Q.DocRow & { products: string[] })[];
  covered: string[]; origin: string }): string {
  const covered = new Set(d.covered);
  const built = d.fresh.find((f) => f.built)?.built;
  const sources = new Set([...d.fresh.map((f) => f.source), ...d.baselines.map((b) => b.source)]);
  const sites = Object.entries(SITES).filter(([key, s]) => sources.has(key) && d.baselines.some((b) => b.source === key && onSite(b.source_url, s.host)));
  const productLinks = (names: string[]) => html`${names.filter((n) => covered.has(n)).map((n, i) => html`${i ? ", " : ""}<a href="${`/products/${productSlug(n)}`}">${productName(n)}</a>`)}`;
  const body = html`<div class="page-head"><h1>About and coverage</h1>
<p class="page-lead">Regex reads what financial regulators publish and turns each circular into a change entry: what it amends, what changed, who must act and by when. The regulator's own text is the authority; Regex links every statement to the paragraph it rests on.</p></div>
<div class="narrow about">
${ctx.disclaimer?.trim() ? html`<section aria-labelledby="disclaimer-h" id="disclaimer"><h2 id="disclaimer-h">Disclaimer</h2>
<p class="disclaimer">${ctx.disclaimer.trim()}</p></section>` : ""}

<section aria-labelledby="sources-h"><h2 id="sources-h">How circulars arrive</h2>
<p class="label">How each regulator's circulars reach Regex${built ? `, as of ${showDate(built)}` : ""}.</p>
<div class="table-wrap"><table><thead><tr><th>Regulator</th><th>How circulars arrive</th><th>Newest circular</th></tr></thead>
<tbody>${d.fresh.filter((f) => f.newest || f.how).map((f) => html`<tr><td>${regulator(f.source)}</td><td>${f.how ? howRead(f) : "Not recorded"}</td><td>${f.newest ? showDate(f.newest) : "None yet"}</td></tr>`)}</tbody></table></div>
<p>A regulator read nightly is checked once a night for new circulars. One added by hand appears when a person adds its circulars, so its newest circular can be some days behind the regulator's own list.</p></section>

<section aria-labelledby="rules-h"><h2 id="rules-h">Rulebooks covered</h2>
<p class="label">The regulator's documents Regex holds paragraph by paragraph, with every change since issue applied.</p>
<div class="table-wrap"><table><thead><tr><th>Regulator</th><th>Document</th><th>Issued</th><th>Products</th></tr></thead>
<tbody>${d.baselines.map((b) => html`<tr><td>${regulator(b.source)}</td><td>${b.source_url ? html`<a href="${b.source_url}" rel="noopener">${b.title}</a>` : b.title} <span class="small">(${b.circular_number})</span></td><td>${showDate(b.issued_date)}</td><td>${productLinks(b.products)}</td></tr>`)}</tbody></table></div>
<p>Circulars are covered from each document's issue onwards, when they touch a product on the map. Circulars that touch none of them, products shown in grey on <a href="/products">Products</a>, and other regulators are not covered. Circulars a regulator has not made public are listed by number, with no content.</p></section>

<section aria-labelledby="cite-h" id="sources"><h2 id="cite-h">Sources and citations</h2>
<p>Everything Regex shows comes from documents the regulators publish openly on their own websites, free for anyone to read. Regex uses no confidential, paid or otherwise non-public information. A circular a regulator has not made public is listed by its number only, with none of its content.</p>
${sites.length ? html`<h3>Regulators' websites</h3>
<ul class="plain sites">${sites.map(([key, s]) => html`<li>${s.name} (${regulator(key)}): <a href="${s.url}" rel="noopener">${s.url.replace("https://", "")}</a></li>`)}</ul>` : ""}
<h3>Rulebooks</h3>
<p class="label">Each document Regex holds paragraph by paragraph, at the address where the regulator publishes it.</p>
<ol class="refs">${d.baselines.map(citation)}</ol>
<h3>Circulars and paragraphs</h3>
<p>Each change entry names the circular it comes from and links to it on the regulator's website, and links every statement to the paragraph it rests on. A paragraph's page shows the regulator's text as published, with the date each version took effect. The regulator's text belongs to the regulator and is shown for reference; the regulator's own published version is the authority.</p>
<h3>Regex's own words</h3>
<p>Summaries, rule summaries and the interpretation of what a system must do are Regex's own, and labelled as such. An AI-drafted entry names the model and prompt version that wrote it until a person checks it. Regex's code is open source: <a href="https://github.com/khubli/regex" rel="noopener">github.com/khubli/regex</a>.</p></section>

<section aria-labelledby="follow-h"><h2 id="follow-h">Keep up</h2>
<ul class="plain follow">
<li><strong>Follow products.</strong> Follow a product from its page or the Products map. Circulars then shows only the products you follow, with a switch to show everything. Kept in this browser only.</li>
<li><strong>New since your last visit.</strong> Circulars marks the entries that arrived since you last opened it, in this browser.</li>
<li><strong>Feeds.</strong> <a href="/feeds/all.xml">Every product</a>, or one: ${html`${d.covered.map((n, i) => html`${i ? ", " : ""}<a href="${`/feeds/${productSlug(n)}.xml`}">${productName(n)}</a>`)}`}. Atom feeds of new change entries.</li>
<li><strong>Calendar.</strong> <a href="/calendar/all.ics">Every date to act on</a> (comply by, takes effect, expires), or one product's: ${html`${d.covered.map((n, i) => html`${i ? ", " : ""}<a href="${`/calendar/${productSlug(n)}.ics`}">${productName(n)}</a>`)}`}. Download and import it into your calendar.</li>
</ul>
<p class="small">Feeds and calendars sit behind the same sign-in as these pages, so a reader or calendar that cannot sign in cannot fetch them; download the file instead.</p></section>

<section aria-labelledby="mcp-h" id="mcp"><h2 id="mcp-h">Ask an AI assistant</h2>
<p>Regex is also an MCP server. Add <code class="mono">${d.origin}/mcp</code> as a connector in Claude, ChatGPT or any MCP client, and ask in your own words, for example "what changed for UPI apps since July?". It signs in with the same account as this site. Its answers keep the regulator's text, Regex's summary and Regex's interpretation apart, and cite the paragraph for every rule.</p></section>

<section aria-labelledby="read-h"><h2 id="read-h">How to read it</h2>
<p>Regex's summaries are labelled as Regex's words; anything marked <span class="interp-word">interpretation</span> is Regex's reading of what a system must do, not the regulator's. An AI-drafted entry says so, with the model and prompt version, until a person checks it. Regex is not legal or compliance advice.</p></section>
</div>`;
  return layout(ctx, "About and coverage", body);
}
