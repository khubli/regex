// Builds the public demo: every screen rendered from the invented samples as static HTML, for GitHub Pages.
//
//   node scripts/demo.ts [out] [base]       (defaults: _site and /, e.g. node scripts/demo.ts _site /regex/)
//
// It starts at the landing page and follows every link inside the site, so a screen nobody links to is
// left out, as it would be unreachable anyway. "Today" is fixed inside the samples' 2031, between their
// amendments. The demo has no service worker, no sign-in, no search and no MCP server: it is pages only.
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { handle } from "../src/index.ts";
import { demoDb } from "../test/sqlite-d1.ts";

const TODAY = "2031-08-01";
const out = process.argv[2] ?? "_site";
const base = (process.argv[3] ?? "/").replace(/\/?$/, "/");
const app = join(import.meta.dirname, "..");

const BANNER = `<div class="demo-banner" role="note">Demo with invented regulators, circulars and banks, dated 2031. `
  + `<a href="https://github.com/khubli/regex">Regex on GitHub</a></div>`;

// Every link and asset inside the site gets the base path; pages become folders, so links end in a slash.
function rebase(html: string): string {
  const isFile = (path: string) => /\.[a-z0-9]+$/.test(path);
  return html
    .replace(/(href|src)="\/([^"#?]*)/g, (_m, attr: string, path: string) =>
      `${attr}="${base}${path}${path && !isFile(path) && !path.endsWith("/") ? "/" : ""}`)
    .replace(/<html lang="en"/, '<html lang="en" data-demo="1"').replace(/<body>/, `<body>${BANNER}`);
}

const db = demoDb();
const seen = new Set<string>();
const queue = ["/"];
rmSync(out, { recursive: true, force: true });
while (queue.length) {
  const path = queue.shift()!;
  if (seen.has(path)) continue;
  seen.add(path);
  const res = await handle(new Request("https://demo.invalid" + path), db, TODAY);
  if (res.status !== 200) throw new Error(`${path}: ${res.status}`);
  const html = await res.text();
  if (/\.(xml|ics)$/.test(path)) {         // a feed or a calendar: written as the file itself
    const file = join(out, ...path.split("/").filter(Boolean));
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, html);
    continue;
  }
  for (const m of html.matchAll(/href="(\/(?:products|changes|paragraphs|about|feeds|calendar)(?:\/[^"#?]+)?)"/g)) queue.push(decodeURI(m[1]));
  const file = join(out, ...path.split("/").filter(Boolean).map(encodeURIComponent), "index.html");
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, rebase(html));
}
const missing = await handle(new Request("https://demo.invalid/no-such-page"), db, TODAY);
writeFileSync(join(out, "404.html"), rebase(await missing.text()));

// Static files, with the paths inside them rebased and the service worker left out.
cpSync(join(app, "public"), out, { recursive: true, filter: (src) => !src.endsWith("sw.js") });
// The filters work as on the site; the service worker is left out (the pages are marked data-demo).
const css = readFileSync(join(app, "public", "styles.css"), "utf8").replace(/url\("\/fonts\//g, 'url("fonts/');
writeFileSync(join(out, "styles.css"), css + `
/* The demo's banner */
.demo-banner { position: relative; z-index: 60; padding: 8px 16px; text-align: center; font: 500 13px/1.4 var(--font-text);
  background: var(--p-action); color: var(--p-action-ink); }
.demo-banner a { color: inherit; text-decoration: underline; text-underline-offset: 2px; }
/* Search needs the Worker; static pages cannot answer it */
.nav__search { display: none; }
`);
const manifest = JSON.parse(readFileSync(join(app, "public", "manifest.webmanifest"), "utf8"));
manifest.start_url = base;
manifest.icons = manifest.icons.map((i: { src: string }) => ({ ...i, src: base + i.src.replace(/^\//, "") }));
writeFileSync(join(out, "manifest.webmanifest"), JSON.stringify(manifest, null, 2) + "\n");
writeFileSync(join(out, ".nojekyll"), "");
console.log(`demo: ${seen.size} pages in ${out}, base ${base}`);
