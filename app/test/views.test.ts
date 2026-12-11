import assert from "node:assert/strict";
import { test } from "node:test";
import { roleKey, roleName } from "../src/model.ts";
import { amendsList, citeLinks, opText, timeline, wordDates } from "../src/views.ts";

const ctx = { today: "2031-08-01" };

test("roles read in sentence case with short forms in capitals and one spelling", () => {
  assert.equal(roleName("psp banks"), "PSP banks");
  assert.equal(roleName("payee psps"), "Payee PSPs");
  assert.equal(roleName("upi apps"), "UPI apps");
  assert.equal(roleName("recognized stock exchanges"), "Recognised stock exchanges");
  assert.equal(roleKey("Recognized clearing corporations"), "recognised clearing corporations");
});

test("operations read as plain words", () => {
  assert.equal(opText({ operation: "substitute", scope: "paragraph", source_clause: "4(9)" }), "Replaced by clause 4(9) of this circular");
  assert.equal(opText({ operation: "insert", scope: "footnote", source_clause: null }), "Footnote added");
  assert.equal(opText({ operation: "delete", scope: "phrase", source_clause: "2" }), "Words removed by clause 2 of this circular");
});

test("a number with a percent sign or a currency is not a paragraph link", () => {
  const paras = [{ para_id: "85", paragraph_id: 9 }, { para_id: "7(3)", paragraph_id: 3 }];
  const out = citeLinks(ctx, "Pay 85% of the net loss, or 85 per cent, or Rs 85, under 85 and 7(3).", paras).value;
  assert.equal((out.match(/class="cite"/g) ?? []).length, 2);
  assert.match(out, /under <a class="cite" href="\/paragraphs\/9">85<\/a>/);
});

test("dates on the same day are one step of the timeline", () => {
  const c = { draft: null, comments_until: null, issued: "2031-07-01", effective: "2031-09-01", comply_by: "2031-09-01", expires: null,
    expires_moved_by_slug: null, expires_moved_by_title: null } as never;
  const out = timeline(ctx, c).value;
  assert.match(out, /<dt>Takes effect and comply by<\/dt><dd>1 Sep 2031/);
  assert.equal((out.match(/<div class="step /g) ?? []).length, 3);   // issued, today, the merged step
});

test("a long Amends list is shown as runs, with every paragraph behind Show all", () => {
  const del = "Removed by clause 4(8) of this circular, from 1 Jan 2027";
  const lines = [{ para_id: "63", paragraph_id: 1, label: "Replaced by clause 4(7) of this circular, from 1 Jan 2027" },
    ...Array.from({ length: 13 }, (_, i) => ({ para_id: String(64 + i), paragraph_id: 2 + i, label: del }))];
  const out = amendsList(lines).value;
  assert.match(out, /<li><a class="cite" href="\/paragraphs\/2">64<\/a> to <a class="cite" href="\/paragraphs\/14">76<\/a> Removed by clause 4\(8\)[^<]*<span class="n">\(13 paragraphs\)/);
  assert.match(out, /<details class="amends-all"><summary>Show all 14 paragraphs<\/summary>/);
  assert.doesNotMatch(amendsList(lines.slice(0, 5)).value, /details/);
});

test("ISO dates in an entry's text read as words", () => {
  assert.equal(wordDates("within three months of issue (2027-02-25); clause 2027-13-01 is not a date"),
    "within three months of issue (25 Feb 2027); clause 2027-13-01 is not a date");
});
