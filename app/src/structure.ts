// The plain-text shape of an entry's What changed and System impact, read into blocks and shown as HTML or Markdown.
// The rules are regex_job.structure's (job/regex_job/structure.py); samples/structure/cases.json tests both.
//
//   A lead line.            the first block, when it is a paragraph
//   Alerts:                 a short line ending ":" (at most six words) is a subheading
//   - a point               a line starting "- " is a point of a list
//   | What | Before | Now | a line starting "|" is a table row; the first is the header; a row of dashes is skipped
//
// A blank line ends a block. An entry written before these conventions is one or two paragraphs.
import { type Html, html } from "./html.ts";

export type Block =
  | { kind: "p"; text: string }
  | { kind: "h"; text: string }
  | { kind: "ul"; items: string[] }
  | { kind: "table"; head: string[]; rows: string[][] };

const HEADING_WORDS = 6;
const HEADING_CHARS = 48;
const SEPARATOR = /^:?-{2,}:?$/;

function cells(line: string): string[] {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|")) s = s.slice(0, -1);
  return s.split("|").map((c) => c.trim());
}

export function isHeading(line: string): boolean {
  const s = line.trim();
  return s.endsWith(":") && s.length > 1 && s.length <= HEADING_CHARS && s.split(/\s+/).length <= HEADING_WORDS
    && !s.startsWith("- ") && !s.startsWith("|");
}

export function parse(text: string | null): Block[] {
  const blocks: Block[] = [];
  let cur: Block | null = null;
  const close = () => { if (cur) blocks.push(cur); cur = null; };
  for (const raw of (text ?? "").replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.trim();
    if (!line) close();
    else if (line.startsWith("- ") || line === "-") {
      if (cur?.kind !== "ul") { close(); cur = { kind: "ul", items: [] }; }
      (cur as { items: string[] }).items.push(line.slice(2).trim());
    } else if (line.startsWith("|")) {
      const cs = cells(line);
      if (cur?.kind !== "table") { close(); cur = { kind: "table", head: cs, rows: [] }; }
      else if (!cs.every((c) => SEPARATOR.test(c))) (cur as { rows: string[][] }).rows.push(cs);
    } else if (isHeading(line)) {
      close();
      blocks.push({ kind: "h", text: line.slice(0, -1).trim() });
    } else if (cur?.kind === "p") (cur as { text: string }).text += "\n" + line;
    else { close(); cur = { kind: "p", text: line }; }
  }
  close();
  return blocks;
}

/** What breaks the conventions; the job refuses an entry with any, so the page only meets them in tests. */
export function problems(text: string): string[] {
  const out: string[] = [];
  const bs = parse(text);
  bs.forEach((b, i) => {
    if (b.kind === "table") {
      b.rows.forEach((r, n) => { if (r.length !== b.head.length) out.push(`table row ${n + 1} has ${r.length} cells, its header ${b.head.length}`); });
      if (!b.rows.length) out.push("a table has a header and no rows");
    } else if (b.kind === "ul" && b.items.some((x) => !x)) out.push("a list has an empty point");
    else if (b.kind === "h" && (i + 1 === bs.length || bs[i + 1].kind === "h")) out.push(`subheading "${b.text}" has nothing under it`);
  });
  return out;
}

/** True when the text uses the conventions beyond plain paragraphs. */
export const structured = (bs: Block[]) => bs.some((b) => b.kind !== "p");

// A run-in theme at the start of a paragraph or point ("Alerts: an instant SMS ...") is shown in bold.
const RUN_IN = /^([A-Z][\w'’-]*(?:,? [\w'’-]+){0,4}):\s/;

/**
 * The blocks as HTML. `inline` turns a piece of text into Html (links to cited paragraphs, terms to define).
 * With checklist, list points show as items to tick off (System impact).
 */
export function render(bs: Block[], inline: (s: string) => Html, opts: { checklist?: boolean } = {}): Html {
  const runIn = (s: string) => {
    const m = RUN_IN.exec(s);
    return m ? html`<strong class="run-in">${inline(m[1])}:</strong> ${inline(s.slice(m[0].length))}` : inline(s);
  };
  const lead = bs.length > 1 && bs[0].kind === "p";
  return html`${bs.map((b, i) => {
    switch (b.kind) {
      case "p": return html`<p class="${i === 0 && lead ? "lead" : ""}">${i === 0 && lead ? inline(b.text) : runIn(b.text)}</p>`;
      case "h": return html`<h3 class="theme">${inline(b.text)}</h3>`;
      case "ul": return opts.checklist
        ? html`<ul class="checklist">${b.items.map((x) => html`<li><span class="box" aria-hidden="true"></span><span>${runIn(x)}</span></li>`)}</ul>`
        : html`<ul class="points">${b.items.map((x) => html`<li>${runIn(x)}</li>`)}</ul>`;
      case "table": {
        const keyNumbers = i > 0 && bs[i - 1].kind === "h" && /^key numbers$/i.test((bs[i - 1] as { text: string }).text);
        return html`<div class="table-wrap"><table class="${keyNumbers ? "key-numbers" : "summary-table"}"><thead><tr>${
          b.head.map((c) => html`<th scope="col">${inline(c)}</th>`)}</tr></thead><tbody>${
          b.rows.map((r) => html`<tr>${r.map((c, n) => n === 0 ? html`<th scope="row">${inline(c)}</th>` : html`<td>${inline(c)}</td>`)}</tr>`)}</tbody></table></div>`;
      }
    }
  })}`;
}

/** The blocks as Markdown, under a heading level (### for themes under a ## section). Points become tasks with checklist. */
export function markdown(bs: Block[], opts: { checklist?: boolean; level?: number } = {}): string {
  const hashes = "#".repeat(opts.level ?? 3);
  const row = (cs: string[]) => `| ${cs.map((c) => c.replace(/\|/g, "/")).join(" | ")} |`;
  return bs.map((b) => {
    switch (b.kind) {
      case "p": return b.text.replace(/\n/g, " ");
      case "h": return `${hashes} ${b.text}`;
      case "ul": return b.items.map((x) => `- ${opts.checklist ? "[ ] " : ""}${x}`).join("\n");
      case "table": return [row(b.head), row(b.head.map(() => "---")), ...b.rows.map(row)].join("\n");
    }
  }).join("\n\n");
}

