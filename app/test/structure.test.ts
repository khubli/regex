import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { before, test } from "node:test";
import type { Db } from "../src/db.ts";
import { GLOSSARY, type Term, defineTerms, termNotes } from "../src/glossary.ts";
import { esc, raw } from "../src/html.ts";
import { handle } from "../src/index.ts";
import { markdown, parse, problems, render } from "../src/structure.ts";
import { demoDb } from "./sqlite-d1.ts";

const CASES = JSON.parse(readFileSync(new URL("../../samples/structure/cases.json", import.meta.url), "utf-8")).cases;

test("the plain-text shape parses as the job reads it (samples/structure/cases.json)", () => {
  for (const c of CASES) {
    assert.deepEqual(parse(c.text), c.blocks, c.name);
    assert.equal(problems(c.text).length, c.problems, c.name);
  }
});

test("blocks render as a lead, themes, points, a Key numbers table and a checklist", () => {
  const text = (s: string) => raw(esc(s));
  const out = render(parse(CASES[2].text), text).value;
  assert.match(out, /^<p class="lead">Jar alerts change/);
  assert.match(out, /<h3 class="theme">Alerts<\/h3><ul class="points"><li>A text alert only above ₹800 \(4\(2\)\)\.<\/li>/);
  assert.match(out, /<table class="key-numbers"><thead><tr><th scope="col">What<\/th><th scope="col">Before<\/th><th scope="col">Now<\/th>/);
  assert.match(out, /<tr><th scope="row">Days to report<\/th><td>3 working days<\/td><td>5 calendar days<\/td><\/tr>/);
  assert.doesNotMatch(out, /\n/);                                  // .text keeps line breaks: none between blocks
  const one = render(parse(CASES[0].text), text).value;
  assert.equal(one, '<p class="">Lantern Banks must show the jar rate on the first screen (4(2), replaced).</p>');   // older entries: no lead
  const list = render(parse("- Add a field.\n- Alerts: send it nightly."), text, { checklist: true }).value;
  assert.match(list, /<ul class="checklist"><li><span class="box" aria-hidden="true"><\/span><span>Add a field\.<\/span><\/li>/);
  assert.match(list, /<strong class="run-in">Alerts:<\/strong> send it nightly\./);
});

test("Markdown keeps the shape: subheadings, points or tasks, a pipe table", () => {
  const md = markdown(parse(CASES[2].text), { level: 4 });
  assert.match(md, /^Jar alerts change[^\n]*\n\n#### Alerts\n\n- A text alert only above ₹800/);
  assert.match(md, /\| What \| Before \| Now \|\n\| --- \| --- \| --- \|\n\| Text alert above \| none \| ₹800 \|/);
  assert.equal(markdown(parse("- Add a field.\n- Send it."), { checklist: true }), "- [ ] Add a field.\n- [ ] Send it.");
});

test("a term's first use opens its definition; links and later uses are left alone", () => {
  const seen = new Set<Term>();
  const out = defineTerms('Upload to the KRA and CKYCRR; <a href="/x">KRA</a> KRAs again; DC2 and DC1, OVDs.', seen);
  assert.match(out, /^Upload to the <button type="button" class="term" popovertarget="term-kra" title="KYC Registration Agency">KRA<\/button>/);
  assert.match(out, /popovertarget="term-ckycrr"[^>]*>CKYCRR</);
  assert.match(out, /<a href="\/x">KRA<\/a> KRAs again/);
  assert.match(out, /popovertarget="term-dc1"[^>]*>DC2<\/button> and DC1,/);   // one definition for both cycles
  assert.match(out, />OVDs<\/button>/);
  assert.equal(defineTerms("The KRA once more.", seen), "The KRA once more.");
  assert.match(termNotes(seen), /<div class="term-note" id="term-kra" popover><p><strong>KRA<\/strong> · KYC Registration Agency<\/p>/);
  assert.equal(defineTerms("a SPREAD or KRAKEN, not a term; re-KYC neither", new Set()), "a SPREAD or KRAKEN, not a term; re-KYC neither");
  assert.equal(new Set(GLOSSARY.map((t) => t.term)).size, GLOSSARY.length);
});

let db: Db;
before(() => { db = demoDb(); });

test("change page: the structured summary, System impact as a checklist, terms defined, Copy as Markdown", async () => {
  const res = await handle(new Request("https://regex.test/changes/meridia-jars-amendment-2031"), db, "2031-08-01");
  const body = await res.text();
  const what = body.split(/<h2[^>]*>What changed/)[1].split("<h2")[0];
  assert.match(what, /<p class="lead">From 1 June to 30 September 2031/);
  assert.match(what, /<h3 class="theme">Foreign-coin jars<\/h3>/);
  assert.match(what, /<table class="key-numbers">/);
  assert.match(what, /<a class="cite" href="\/paragraphs\/\d+">5\(3\)<\/a>/);
  assert.match(body, /<section class="regulator"><div class="section-head"><h2>What changed<\/h2><button type="button" class="copy-md" data-copy="entry-md" hidden>/);
  const impact = body.split(/<h2[^>]*>System impact/)[1].split("<h2")[0];
  assert.match(impact, /<ul class="checklist"><li><span class="box"/);
  const md = body.split('<template id="entry-md">')[1].split("</template>")[0];
  assert.match(md, /^## Temporary lift of the rate limits on jars held from abroad\n\nRBI CBM\/DOR\/2031-32\/58, /);
  assert.match(md, /### What changed\n\n_Regex&#39;s summary of the regulator&#39;s text._/);
  assert.match(md, /#### Foreign-coin jars/);
  assert.match(md, /### System impact\n\n_Interpretation[^\n]*\n\n- \[ \] Add a dated exception/);
  const second = await (await handle(new Request("https://regex.test/changes/meridia-jars-second-amendment-2031"), db, "2031-08-01")).text();
  assert.match(second, /from the <button type="button" class="term" popovertarget="term-lcr"[^>]*>LCR<\/button> return/);
  assert.match(second, /<div class="term-note" id="term-lcr" popover>/);
});
