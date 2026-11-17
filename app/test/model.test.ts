import assert from "node:assert/strict";
import { test } from "node:test";
import { citeLinks } from "../src/views.ts";
import { html } from "../src/html.ts";
import { deadlines, family, resolveTopics, status, todayInIndia } from "../src/model.ts";
import { wordDiff } from "../src/textdiff.ts";

const T = { draft: null, comments_until: null, issued: "2031-07-10", effective: "2031-09-01", comply_by: "2031-09-01", expires: null };

test("status follows the dates", () => {
  assert.equal(status({ ...T, issued: null }, "2031-08-01"), "draft");
  assert.equal(status(T, "2031-08-31"), "upcoming");
  assert.equal(status(T, "2031-09-01"), "in force");
  assert.equal(status({ ...T, expires: "2031-09-30" }, "2031-09-30"), "in force");
  assert.equal(status({ ...T, expires: "2031-09-30" }, "2031-10-01"), "expired");
});

test("today is India's date", () => {
  assert.equal(todayInIndia(Date.parse("2026-11-17T19:00:00Z")), "2026-11-18");
});

test("deadlines fall in the window, soonest first, a shared date shown once", () => {
  const out = deadlines([{ slug: "b", timeline: T }, { slug: "a", timeline: { ...T, effective: "2031-06-01", comply_by: null, expires: "2031-08-15" } }],
    "2031-06-01", 100);
  assert.deepEqual(out.map((d) => [d.date, d.kind, d.slug]), [["2031-06-01", "Takes effect", "a"], ["2031-08-15", "Expires", "a"],
    ["2031-09-01", "Comply by", "b"]]);
  assert.deepEqual(deadlines([{ slug: "b", timeline: T }], "2031-06-02", 90), []);
});

test("a product page covers the product, the ones above it and the ones below", () => {
  const ps = [{ id: 1, name: "deposits", parent_id: null }, { id: 2, name: "upi", parent_id: null },
    { id: 3, name: "casa", parent_id: 1 }, { id: 4, name: "term deposits", parent_id: 1 }];
  assert.deepEqual([...family(ps, 1)].sort(), [1, 3, 4]);
  assert.deepEqual([...family(ps, 3)].sort(), [1, 3]);
  assert.deepEqual([...family(ps, 2)], [2]);
});

test("the deepest rule wins, and a rule without a topic keeps the one above", () => {
  const paras = [{ id: 1, para_id: "4", parent_id: null }, { id: 2, para_id: "4(1)", parent_id: 1 },
    { id: 3, para_id: "4(1)(i)", parent_id: 2 }, { id: 4, para_id: "9", parent_id: null }];
  const out = resolveTopics(paras, [{ para_id: "*", product: "deposits", topic: null },
    { para_id: "4", product: "deposits", topic: "interest rates" }, { para_id: "4(1)", product: "casa", topic: null },
    { para_id: "4(1)(i)", product: "casa", topic: "penalties" }]);
  assert.deepEqual(out.get(1), { product: "deposits", topic: "interest rates" });
  assert.deepEqual(out.get(2), { product: "casa", topic: "interest rates" });
  assert.deepEqual(out.get(3), { product: "casa", topic: "penalties" });
  assert.deepEqual(out.get(4), { product: "deposits", topic: null });
});

test("word diff marks removed and added words", () => {
  const [a, b] = wordDiff("rates shall be the same at every branch", "rates shall be shown online and the same at every branch");
  assert.deepEqual(a.filter((p) => p.kind !== "same"), []);
  assert.equal(b.filter((p) => p.kind === "new").map((p) => p.text).join(""), "shown online and ");
  const [c, d] = wordDiff("one two three", "one four three");
  assert.equal(c.find((p) => p.kind === "gone")?.text, "two");
  assert.equal(d.find((p) => p.kind === "new")?.text, "four");
});

test("text is escaped", () => {
  assert.equal(html`<p>${"<script>&"}</p>`.value, "<p>&lt;script&gt;&amp;</p>");
});

test("cited paragraph numbers become links, and only whole numbers", () => {
  const ctx = { on: "2031-01-01", today: "2031-01-01" };
  const out = citeLinks(ctx, "See 5(2)(iii), new; 5(2) is unchanged; 15(2) and <b> are not ours.",
    [{ para_id: "5(2)(iii)", paragraph_id: 31 }, { para_id: "5(2)", paragraph_id: 30 }]).value;
  assert.match(out, /<a class="cite" href="\/paragraphs\/31">5\(2\)\(iii\)<\/a>/);
  assert.match(out, /<a class="cite" href="\/paragraphs\/30">5\(2\)<\/a> is/);
  assert.match(out, / 15\(2\) and &lt;b&gt;/);
});
