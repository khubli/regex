// The MCP server: lets a chat assistant query Regex's rules and change entries.
// Streamable HTTP, stateless: each POST to /mcp carries one JSON-RPC message and gets one JSON answer.
// No sessions, no server-sent events, no writes. The Worker's Access check runs before this.
// See https://modelcontextprotocol.io/specification/2025-06-18/basic/transports
import * as Q from "./db.ts";
import { addDays, deadlines, isIsoDate, productName, productSlug, resolveTopics, status } from "./model.ts";
import { REVIEW, SUMMARY_REVIEW, VERIFY, regulator } from "./views.ts";

const VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26"];
const SERVER = { name: "regex", title: "Regex", version: "0.1.0" };

const INSTRUCTIONS = `Regex tracks Indian financial-regulator rules (RBI, NPCI, SEBI, FIU-IND) by paragraph, and the change entries that say what each circular amended, who must act and by when.
Keep three things apart when you answer: regulator_text is what the regulator published; regex_summary is Regex's own summary of a change, and its review_state says whether a person wrote or checked it; regex_interpretation (system impact) is Regex's reading, not the regulator's words; regex_rule_summary (in get_rules) is Regex's own short summary of a product's rules on a topic, each line citing the paragraphs it rests on. Say which is which.
Cite the paragraph and its url for every rule you state. If no paragraph supports a statement, say so rather than state it as fact.
Restricted circulars exist but are not public; Regex has no content for them.
Typical use: search for words, or get_rules for a product; then get_paragraph or get_change for the full text and history.`;

type Json = Record<string, unknown>;
type Tool = { name: string; title: string; description: string; inputSchema: Json; run: (db: Q.Db, ctx: McpCtx, args: Json) => Promise<unknown> };
export type McpCtx = { today: string; origin: string };

class InvalidArgs extends Error {}

const str = (args: Json, key: string, required = false): string | undefined => {
  const v = args[key];
  if (v === undefined || v === null || v === "") { if (required) throw new InvalidArgs(`${key} is required`); return undefined; }
  if (typeof v !== "string") throw new InvalidArgs(`${key} must be a string`);
  return v.trim();
};
const date = (args: Json, key: string) => {
  const v = str(args, key);
  if (v !== undefined && !isIsoDate(v)) throw new InvalidArgs(`${key} must be a date as YYYY-MM-DD`);
  return v;
};
const int = (args: Json, key: string, dflt: number, min: number, max: number) => {
  const v = args[key];
  if (v === undefined || v === null) return dflt;
  if (typeof v !== "number" || !Number.isInteger(v) || v < min || v > max) throw new InvalidArgs(`${key} must be a whole number from ${min} to ${max}`);
  return v;
};
const words = (q: string) => {
  const ws = q.toLowerCase().split(/\s+/).filter(Boolean).slice(0, 8);
  if (!ws.length) throw new InvalidArgs("query is empty");
  return ws;
};

const parse = <T>(s: string | null, dflt: T): T => (s ? JSON.parse(s) : dflt);
const paraUrl = (ctx: McpCtx, id: number) => `${ctx.origin}/paragraphs/${id}`;
const changeUrl = (ctx: McpCtx, slug: string) => `${ctx.origin}/changes/${slug}`;
const excerpt = (t: string, n = 300) => (t.length > n ? t.slice(0, n).replace(/\s+\S*$/, "") + " ..." : t);

/** One version of a paragraph as the regulator wrote it, with how far it has been checked. */
const regulatorText = (v: { text: string | null; tables: string | null; footnotes: string | null; verify_state?: string | null; origin?: string | null }) => ({
  text: v.text ?? "",
  tables: parse<string[][][]>(v.tables, []),
  footnotes: parse<{ mark: string; text: string }[]>(v.footnotes, []),
  ...(v.verify_state ? { verify_state: v.verify_state, verify_note: VERIFY[v.verify_state] ?? v.verify_state } : {}),
  ...(v.origin ? { origin: v.origin === "regulator" ? "the regulator's own published version" : "extracted from the amending circular" } : {}),
});

const timeline = (c: Q.ChangeRow) => Object.fromEntries(
  (["draft", "comments_until", "issued", "effective", "comply_by", "expires"] as const).filter((k) => c[k]).map((k) => [k, c[k]]));

async function productIds(db: Q.Db, name?: string) {
  const products = await Q.products(db);
  if (!name) return { products, ids: null as Set<number> | null, names: null as Set<string> | null };
  const key = productSlug(name.toLowerCase());
  const me = products.find((p) => productSlug(p.name) === key);
  if (!me) throw new InvalidArgs(`unknown product "${name}"; list_products names them`);
  return { products, ids: new Set([me.id]), names: new Set([me.name]) };
}

/** Product and topic for every paragraph of a document, from its hand-written topic map. */
async function topicsOf(db: Q.Db, documentId: number) {
  const [nodes, rules] = await Promise.all([Q.paragraphNodes(db, documentId), Q.topicRules(db, documentId)]);
  return resolveTopics(nodes, rules);
}

async function changeList(db: Q.Db, ctx: McpCtx) {
  const [changes, tags, roles] = await Promise.all([Q.changes(db), Q.tags(db), Q.roles(db)]);
  return changes.map((c) => ({
    row: c,
    tags: tags.filter((t) => t.change_id === c.id),
    summary: {
      slug: c.slug, title: c.title, regulator: regulator(c.source), circular: c.circular_number,
      status: status(c, ctx.today), timeline: timeline(c),
      who_must_act: roles.filter((r) => r.change_id === c.id).map((r) => r.role),
      products: tags.filter((t) => t.change_id === c.id).map((t) => (t.topic ? `${t.product}: ${t.topic}` : t.product)),
      review_state: REVIEW[c.review_state] ?? c.review_state, url: changeUrl(ctx, c.slug),
    },
  }));
}

const TOOLS: Tool[] = [
  {
    name: "list_products", title: "List products",
    description: "The products in Regex's map, each in a sector (banking, broking, wealth and asset management, across all sectors) and a suite: the ones it covers, with the baselines mapped to them and how many change entries each has, and the rest marked not covered yet.",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
    async run(db, ctx) {
      const [products, baselines, list] = await Promise.all([Q.products(db), Q.mappedBaselines(db), changeList(db, ctx)]);
      return {
        today: ctx.today,
        products: products.filter((p) => p.covered).map((p) => ({
          product: p.name, display_name: productName(p.name), sector: p.sector, suite: p.suite,
          baselines: baselines.filter((b) => b.products.includes(p.name)).map((b) => ({ regulator: regulator(b.source), circular: b.circular_number, title: b.title })),
          change_entries: list.filter((c) => c.tags.some((t) => t.product_id === p.id)).length,
          url: `${ctx.origin}/products/${productSlug(p.name)}`,
        })),
        not_covered_yet: products.filter((p) => !p.covered).map((p) => ({ product: p.name, sector: p.sector, suite: p.suite })),
      };
    },
  },
  {
    name: "search", title: "Search rules and changes",
    description: "Find paragraphs in force today whose text contains every word of the query (case is ignored), and change entries whose title, summary or circular (number or title) does. Optionally only one product. Returns excerpts; use get_paragraph or get_change for the full text.",
    inputSchema: { type: "object", properties: {
      query: { type: "string", description: "Words that must all appear, e.g. \"premature withdrawal penalty\"" },
      product: { type: "string", description: "Optional product name from list_products, e.g. \"term deposits\"" },
      limit: { type: "integer", minimum: 1, maximum: 50, default: 20, description: "Most paragraphs to return" },
    }, required: ["query"], additionalProperties: false },
    async run(db, ctx, args) {
      const ws = words(str(args, "query", true)!);
      const limit = int(args, "limit", 20, 1, 50);
      const { ids, names } = await productIds(db, str(args, "product"));
      const [rows, changeIds, list] = await Promise.all([Q.searchParagraphs(db, ws, ctx.today), Q.searchChanges(db, ws), changeList(db, ctx)]);
      const topics = new Map<number, Awaited<ReturnType<typeof topicsOf>>>();
      const paragraphs = [];
      for (const r of rows) {
        if (!topics.has(r.document_id)) topics.set(r.document_id, await topicsOf(db, r.document_id));
        const t = topics.get(r.document_id)!.get(r.id) ?? { products: [], topic: null };
        if (names && !t.products.some((x) => names.has(x))) continue;
        paragraphs.push({
          paragraph_id: r.id, para: r.para_id, heading: r.heading, regulator: regulator(r.source), baseline: r.circular_number,
          products: t.products, topic: t.topic, in_force_from: r.valid_from,
          regulator_text_excerpt: excerpt([r.text, ...parse<{ text: string }[]>(r.footnotes, []).map((f) => f.text)].join("\n")),
          url: paraUrl(ctx, r.id),
        });
        if (paragraphs.length >= limit) break;
      }
      const changes = list.filter((c) => changeIds.has(c.row.id) && (!ids || c.tags.some((t) => ids.has(t.product_id)))).map((c) => c.summary);
      return { today: ctx.today, query: ws.join(" "), paragraphs, more_paragraphs: paragraphs.length >= limit, changes };
    },
  },
  {
    name: "get_rules", title: "Rules in force for a product",
    description: "The paragraphs in force on a date (default today) for a product, grouped by topic, with Regex's own summary of each topic where one is written (regex_rule_summary: Regex's words, not the regulator's; each line cites its paragraphs and says if it is out of date). Without a topic it lists topics and paragraph excerpts; with a topic it returns full regulator text. Paragraphs with a change coming later say so.",
    inputSchema: { type: "object", properties: {
      product: { type: "string", description: "Product name from list_products" },
      topic: { type: "string", description: "Optional topic name from an earlier get_rules answer, for full text" },
      on: { type: "string", description: "Optional date, YYYY-MM-DD; default today" },
    }, required: ["product"], additionalProperties: false },
    async run(db, ctx, args) {
      const { names, ids } = await productIds(db, str(args, "product", true));
      const on = date(args, "on") ?? ctx.today;
      const topic = str(args, "topic")?.toLowerCase();
      const summary = await Q.ruleSummary(db, [...ids!][0], on);
      const summaryOf = (docId: number, name: string) => {
        const lines = summary.filter((l) => l.document_id === docId && l.topic === name);
        if (!lines.length) return {};
        return { regex_rule_summary: {
          review_state: [...new Set(lines.map((l) => SUMMARY_REVIEW[l.review_state] ?? l.review_state))].join("; "),
          ...(lines[0].written ? { written: lines[0].written } : {}),
          lines: lines.map((l) => ({ text: l.text, out_of_date: !!l.out_of_date,
            cites: l.cites.map((c) => ({ para: c.para_id, paragraph_id: c.paragraph_id, url: paraUrl(ctx, c.paragraph_id) })) })),
        } };
      };
      const out = [];
      for (const doc of await Q.mappedBaselines(db)) {
        const [paras, rules, coming] = await Promise.all([Q.paragraphsOn(db, doc.id, on), Q.topicRules(db, doc.id), Q.comingChanges(db, doc.id, on)]);
        const resolved = resolveTopics(paras, rules);
        const groups = new Map<string, unknown[]>();
        for (const p of paras) {
          const t = resolved.get(p.id)!;
          if (!t.products.some((x) => names!.has(x)) || p.version_id === null) continue;
          if (!p.text && p.tables === "[]") continue;                                    // an empty heading unit
          const name = t.topic ?? p.heading ?? "other paragraphs";
          if (topic && name.toLowerCase() !== topic) continue;
          const next = coming.filter((c) => c.paragraph_id === p.id).map((c) => ({ date: c.date, operation: c.operation, change: c.slug, url: changeUrl(ctx, c.slug),
            ...(c.provisional ? { provisional: true } : {}) }));
          groups.set(name, [...(groups.get(name) ?? []), {
            paragraph_id: p.id, para: p.para_id, heading: p.heading, in_force_from: p.valid_from,
            ...(topic ? { regulator_text: regulatorText(p) } : { regulator_text_excerpt: excerpt(p.text ?? "") }),
            ...(p.changed_by_slug ? { last_changed_by: p.changed_by_slug } : {}),
            ...(next.length ? { changes_coming: next } : {}),
            url: paraUrl(ctx, p.id),
          }]);
        }
        if (groups.size) out.push({ regulator: regulator(doc.source), baseline: doc.circular_number, title: doc.title, source_url: doc.source_url,
          topics: [...groups].map(([name, paragraphs]) => ({ topic: name, ...summaryOf(doc.id, name), paragraphs })) });
      }
      return { on, product: str(args, "product"), ...(topic ? { topic } : {}), baselines: out,
        ...(out.length ? {} : { note: topic ? "No paragraphs in force under that topic." : "No mapped paragraphs in force for this product." }) };
    },
  },
  {
    name: "get_paragraph", title: "Get a paragraph and its history",
    description: "One paragraph of a baseline: every version of its text with the dates it applied, and the change entry that made each version. paragraph_id comes from search or get_rules.",
    inputSchema: { type: "object", properties: {
      paragraph_id: { type: "integer", description: "The paragraph_id from search or get_rules" },
    }, required: ["paragraph_id"], additionalProperties: false },
    async run(db, ctx, args) {
      const id = int(args, "paragraph_id", 0, 1, Number.MAX_SAFE_INTEGER);
      const p = await Q.paragraph(db, id);
      if (!p) throw new InvalidArgs(`no paragraph ${id}`);
      const versions = await Q.versions(db, id);
      return {
        paragraph_id: p.id, para: p.para_id, heading: p.heading, baseline: p.circular_number, title: p.doc_title, source_url: p.source_url,
        url: paraUrl(ctx, p.id),
        versions: versions.map((v) => ({
          valid_from: v.valid_from, valid_to_exclusive: v.valid_to, in_force_today: v.valid_from <= ctx.today && (!v.valid_to || v.valid_to > ctx.today),
          introduced_by: v.introduced_number, ...(v.slug ? { change: v.slug, change_url: changeUrl(ctx, v.slug) } : {}),
          regulator_text: regulatorText(v),
        })),
      };
    },
  },
  {
    name: "list_changes", title: "List change entries",
    description: "Change entries, newest first: what each circular amended, its status today (draft, upcoming, in force, expired), dates, who must act and products. Filter by product, regulator, status or issue date. Restricted circulars are listed with no content.",
    inputSchema: { type: "object", properties: {
      product: { type: "string", description: "Optional product name from list_products" },
      regulator: { type: "string", enum: ["rbi", "npci", "sebi", "fiu-ind"] },
      status: { type: "string", enum: ["draft", "upcoming", "in force", "expired"] },
      issued_since: { type: "string", description: "Optional date, YYYY-MM-DD: only changes issued on or after it" },
      limit: { type: "integer", minimum: 1, maximum: 100, default: 30 },
    }, additionalProperties: false },
    async run(db, ctx, args) {
      const { ids } = await productIds(db, str(args, "product"));
      const reg = str(args, "regulator")?.toLowerCase(), st = str(args, "status"), since = date(args, "issued_since");
      const limit = int(args, "limit", 30, 1, 100);
      const hits = (await changeList(db, ctx)).filter((c) =>
        (!ids || c.tags.some((t) => ids.has(t.product_id))) && (!reg || c.row.source === reg) &&
        (!st || c.summary.status === st) && (!since || (c.row.issued ?? "") >= since));
      const restricted = (await Q.restricted(db)).filter((r) => (!reg || r.source === reg) && (!since || (r.issued_date ?? "") >= since) && !ids && !st)
        .map((r) => ({ regulator: regulator(r.source), circular: r.circular_number, title: r.title, issued: r.issued_date, note: "Restricted: not public, so Regex holds no content for it." }));
      return { today: ctx.today, changes: hits.slice(0, limit).map((c) => c.summary), more: hits.length > limit, restricted };
    },
  },
  {
    name: "get_change", title: "Get a change entry",
    description: "One change entry in full: the circular, its dates and status, who must act, each paragraph it changed with the regulator's text before and after, which of that text is provisional (copied from the circular at issue, ahead of the regulator's updated version), paragraphs still awaiting that version, Regex's summary and Regex's system-impact interpretation, kept apart.",
    inputSchema: { type: "object", properties: {
      slug: { type: "string", description: "The change's slug from list_changes or search" },
    }, required: ["slug"], additionalProperties: false },
    async run(db, ctx, args) {
      const slug = str(args, "slug", true)!;
      const c = await Q.change(db, slug);
      if (!c) throw new InvalidArgs(`no change "${slug}"`);
      const [tags, roles, paras, links, awaiting] = await Promise.all([Q.tags(db), Q.roles(db), Q.changedParagraphs(db, c.id), Q.links(db, c.document_id), Q.awaiting(db, c.id)]);
      return {
        slug: c.slug, url: changeUrl(ctx, c.slug), status: status(c, ctx.today), today: ctx.today,
        circular: { regulator: regulator(c.source), number: c.circular_number, title: c.doc_title, type: c.doc_type, source_url: c.source_url },
        timeline: { ...timeline(c), ...(c.expires_moved_by_slug ? { expires_moved_by: c.expires_moved_by_slug } : {}),
          ...(c.depends_number ? { depends_on: { circular: c.depends_number, title: c.depends_title, source_url: c.depends_url } } : {}) },
        who_must_act: roles.filter((r) => r.change_id === c.id).map((r) => r.role),
        products: tags.filter((t) => t.change_id === c.id).map((t) => ({ product: t.product, topic: t.topic })),
        regulator_text: {
          note: "What the regulator published: each paragraph this change touched, before and after.",
          paragraphs: paras.map((p) => ({
            paragraph_id: p.paragraph_id, para: p.para_id, baseline: p.baseline_number, operation: p.operation, scope: p.scope,
            amending_clause: p.source_clause, url: paraUrl(ctx, p.paragraph_id), ...(p.provisional ? { provisional: true } : {}),
            ...(p.after_id === null && p.before_to ? { removed_from: p.before_to } : {}),
            before: p.before_id === null ? null : regulatorText({ text: p.before_text, tables: p.before_tables, footnotes: p.before_footnotes }),
            after: p.after_id === null ? null : { from: p.after_from, ...regulatorText({ text: p.after_text, tables: p.after_tables, footnotes: p.after_footnotes, verify_state: p.after_verify, origin: p.after_origin }) },
          })),
          awaiting_updated_version: awaiting.map((a) => ({ para: a.para_id, baseline: a.baseline_number, operation: a.operation, scope: a.scope,
            amending_clause: a.source_clause, effective: a.effective, ...(a.paragraph_id ? { url: paraUrl(ctx, a.paragraph_id) } : {}),
            note: "The circular changes this paragraph; the regulator has not yet published the updated text, so Regex shows none." })),
        },
        regex_summary: { title: c.title, what_changed: c.what_changed, review_state: REVIEW[c.review_state] ?? c.review_state,
          ...(c.review_state === "ai_drafted" ? { drafted_by: { provider: c.provider, model: c.model, prompt_version: c.prompt_version },
            note: "Drafted by AI and checked by code, not yet by a person." } : {}) },
        regex_interpretation: c.system_impact
          ? { system_impact: c.system_impact, note: "Regex's reading of what this means for systems. Not the regulator's words." }
          : null,
        related_circulars: links.map((l) => ({ kind: l.kind, circular: l.circular_number, title: l.title, source_url: l.source_url, ...(l.slug ? { change: l.slug } : {}) })),
      };
    },
  },
  {
    name: "upcoming_deadlines", title: "Upcoming deadlines",
    description: "Dates someone has to act on in the next N days (default 90): comply-by, takes-effect and expiry dates of change entries, soonest first. Optionally one product.",
    inputSchema: { type: "object", properties: {
      days: { type: "integer", minimum: 1, maximum: 730, default: 90 },
      product: { type: "string", description: "Optional product name from list_products" },
    }, additionalProperties: false },
    async run(db, ctx, args) {
      const days = int(args, "days", 90, 1, 730);
      const { ids } = await productIds(db, str(args, "product"));
      const list = (await changeList(db, ctx)).filter((c) => !ids || c.tags.some((t) => ids.has(t.product_id)));
      const info = new Map(list.map((c) => [c.row.slug, c.summary]));
      const due = deadlines(list.map((c) => ({ slug: c.row.slug, timeline: c.row })), ctx.today, days);
      return { today: ctx.today, until: addDays(ctx.today, days),
        deadlines: due.map((d) => ({ date: d.date, kind: d.kind, change: d.slug, title: info.get(d.slug)!.title,
          circular: info.get(d.slug)!.circular, who_must_act: info.get(d.slug)!.who_must_act, url: info.get(d.slug)!.url })) };
    },
  },
];

const rpcError = (id: unknown, code: number, message: string) => ({ jsonrpc: "2.0", id: id ?? null, error: { code, message } });
const ok = (id: unknown, result: unknown) => ({ jsonrpc: "2.0", id, result });

/** Answers one JSON-RPC message. Returns null for a notification, which gets no answer. */
export async function rpc(db: Q.Db, ctx: McpCtx, msg: unknown): Promise<Json | null> {
  if (!msg || typeof msg !== "object" || Array.isArray(msg)) return rpcError(null, -32600, "Invalid request");
  const { id, method, params } = msg as { id?: unknown; method?: unknown; params?: Json };
  if (typeof method !== "string") return id === undefined ? null : rpcError(id, -32600, "Invalid request");   // a response from the client
  if (id === undefined) return null;                                                                            // notifications/initialized and the like
  switch (method) {
    case "initialize": {
      const asked = typeof params?.protocolVersion === "string" ? params.protocolVersion : "";
      return ok(id, { protocolVersion: VERSIONS.includes(asked) ? asked : VERSIONS[0], capabilities: { tools: { listChanged: false } },
        serverInfo: SERVER, instructions: INSTRUCTIONS });
    }
    case "ping": return ok(id, {});
    case "tools/list":
      return ok(id, { tools: TOOLS.map(({ name, title, description, inputSchema }) =>
        ({ name, title, description, inputSchema, annotations: { readOnlyHint: true, openWorldHint: false } })) });
    case "tools/call": {
      const tool = TOOLS.find((t) => t.name === params?.name);
      if (!tool) return rpcError(id, -32602, `Unknown tool: ${String(params?.name)}`);
      const args = (params?.arguments ?? {}) as Json;
      if (typeof args !== "object" || Array.isArray(args)) return rpcError(id, -32602, "arguments must be an object");
      try {
        const result = await tool.run(db, ctx, args);
        return ok(id, { content: [{ type: "text", text: JSON.stringify(result, null, 1) }], structuredContent: result });
      } catch (err) {
        if (err instanceof InvalidArgs) return ok(id, { content: [{ type: "text", text: err.message }], isError: true });
        throw err;
      }
    }
    default: return rpcError(id, -32601, `Method not found: ${method}`);
  }
}

const JSON_HEADERS = { "content-type": "application/json", "cache-control": "no-store" };

/** The /mcp route. POST only; GET would open an event stream, which this server does not offer. */
export async function handleMcp(request: Request, db: Q.Db, today: string): Promise<Response> {
  if (request.method !== "POST") return new Response("Method not allowed", { status: 405, headers: { allow: "POST", ...JSON_HEADERS } });
  let msg: unknown;
  try { msg = await request.json(); } catch { return Response.json(rpcError(null, -32700, "Parse error"), { status: 400, headers: JSON_HEADERS }); }
  const answer = await rpc(db, { today, origin: new URL(request.url).origin }, msg);
  return answer === null ? new Response(null, { status: 202 }) : Response.json(answer, { headers: JSON_HEADERS });
}
