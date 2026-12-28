// Every query the screens make. Reads only. Works on D1 and on the test shim over node:sqlite.
import type { MapRule, Product, Timeline } from "./model.ts";

export interface Stmt {
  bind(...values: unknown[]): Stmt;
  all<T = Record<string, unknown>>(): Promise<{ results: T[] }>;
  first<T = Record<string, unknown>>(): Promise<T | null>;
  run(): Promise<unknown>;
}
export interface Db { prepare(sql: string): Stmt }

const all = async <T>(db: Db, sql: string, ...args: unknown[]) => (await db.prepare(sql).bind(...args).all<T>()).results;
const first = <T>(db: Db, sql: string, ...args: unknown[]) => db.prepare(sql).bind(...args).first<T>();

export type ChangeRow = Timeline & {
  id: number; slug: string; title: string; review_state: string;
  circular_number: string; source: string; access: string; doc_issued: string | null;
};

export type Tag = { change_id: number; product: string; topic: string | null };

const CHANGE = `
  SELECT c.id, c.slug, c.title, c.review_state, d.circular_number, s.name AS source, d.access, d.issued_date AS doc_issued,
         t.draft, t.comments_until, COALESCE(t.issued, d.issued_date) AS issued, t.effective, t.comply_by, t.expires
  FROM change c JOIN document d ON d.id = c.document_id JOIN source s ON s.id = d.source_id
  LEFT JOIN timeline t ON t.change_id = c.id`;

/** Every product in the taxonomy, in its sector and suite order. A product with no place (the retired "deposits") is left out. */
export const products = (db: Db) => all<Product>(db, `SELECT p.id, p.name, su.name AS suite, se.name AS sector,
    (EXISTS (SELECT 1 FROM topic_map m WHERE m.product_id = p.id) OR EXISTS (SELECT 1 FROM topic_map_also a WHERE a.product_id = p.id)
     OR EXISTS (SELECT 1 FROM change_product cp WHERE cp.product_id = p.id)) AS covered
  FROM product p JOIN product_place pp ON pp.product_id = p.id JOIN suite su ON su.id = pp.suite_id JOIN sector se ON se.id = su.sector_id
  ORDER BY se.position, su.position, pp.position`);

/** Every change, newest first by issue date. */
export const changes = (db: Db) =>
  all<ChangeRow>(db, `${CHANGE} ORDER BY COALESCE(t.issued, d.issued_date) DESC, c.id DESC`);

export const tags = (db: Db) =>
  all<Tag & { product_id: number }>(db, `SELECT cp.change_id, cp.product_id, p.name AS product, t.name AS topic
    FROM change_product cp JOIN product p ON p.id = cp.product_id LEFT JOIN topic t ON t.id = cp.topic_id ORDER BY cp.rowid`);

export const roles = (db: Db) =>
  all<{ change_id: number; role: string }>(db, "SELECT change_id, role FROM applicability ORDER BY rowid");

export type RestrictedRow = { id: number; circular_number: string; title: string; issued_date: string | null; source: string };

/** Circulars that exist but are not public: listed, with no content. */
export const restricted = (db: Db) =>
  all<RestrictedRow>(db, `SELECT d.id, d.circular_number, d.title, d.issued_date, s.name AS source FROM document d
    JOIN source s ON s.id = d.source_id WHERE d.access = 'restricted' ORDER BY d.issued_date DESC`);

export type DocRow = { id: number; circular_number: string; title: string; source_url: string | null; issued_date: string | null;
  version_label: string | null; source: string; type: string; access: string };

const DOC = `SELECT d.id, d.circular_number, d.title, d.source_url, d.issued_date, d.version_label, s.name AS source, d.type, d.access
  FROM document d JOIN source s ON s.id = d.source_id`;

/** Baselines that have a topic map, each with every product its map names. */
export async function mappedBaselines(db: Db): Promise<(DocRow & { products: string[] })[]> {
  const [docs, named] = await Promise.all([
    all<DocRow>(db, `SELECT x.* FROM (${DOC}) x WHERE EXISTS (SELECT 1 FROM topic_map m WHERE m.document_id = x.id AND m.para_id = '*') ORDER BY x.id`),
    all<{ document_id: number; product: string }>(db, `SELECT DISTINCT m.document_id, p.name AS product FROM
      (SELECT document_id, product_id FROM topic_map UNION SELECT document_id, product_id FROM topic_map_also) m
      JOIN product p ON p.id = m.product_id ORDER BY p.id`)]);
  return docs.map((d) => ({ ...d, products: named.filter((n) => n.document_id === d.id).map((n) => n.product) }));
}

export async function topicRules(db: Db, documentId: number): Promise<MapRule[]> {
  const [rules, also] = await Promise.all([
    all<{ para_id: string; product: string; topic: string | null }>(db, `SELECT m.para_id, p.name AS product, t.name AS topic FROM topic_map m
      JOIN product p ON p.id = m.product_id LEFT JOIN topic t ON t.id = m.topic_id WHERE m.document_id = ?`, documentId),
    all<{ para_id: string; product: string }>(db, `SELECT a.para_id, p.name AS product FROM topic_map_also a
      JOIN product p ON p.id = a.product_id WHERE a.document_id = ? ORDER BY p.id`, documentId)]);
  return rules.map((r) => ({ para_id: r.para_id, topic: r.topic,
    products: [r.product, ...also.filter((a) => a.para_id === r.para_id).map((a) => a.product)] }));
}

export type ParaRow = {
  id: number; para_id: string; parent_id: number | null; level: number; position: number; heading: string | null;
  version_id: number | null; text: string | null; tables: string | null; footnotes: string | null;
  valid_from: string | null; origin: string | null; verify_state: string | null;
  changed_by_slug: string | null; changed_by_title: string | null;
};

/** Every paragraph of a document, with the version in force on the date (none if it is not in force then). */
export const paragraphsOn = (db: Db, documentId: number, on: string) =>
  all<ParaRow>(db, `SELECT p.id, p.para_id, p.parent_id, p.level, p.position, p.heading,
      v.id AS version_id, v.text, v.tables, v.footnotes, v.valid_from, v.origin, v.verify_state,
      c.slug AS changed_by_slug, c.title AS changed_by_title
    FROM paragraph p
    LEFT JOIN paragraph_version v ON v.paragraph_id = p.id AND v.valid_from <= ?2 AND (v.valid_to IS NULL OR v.valid_to > ?2)
    LEFT JOIN change_paragraph cp ON cp.version_after = v.id
    LEFT JOIN change c ON c.id = cp.change_id
    WHERE p.document_id = ?1 ORDER BY p.position`, documentId, on);

/** `awaiting` marks an amendment whose new text the regulator has not published yet (change_awaiting) and Regex does not
 * have either; `provisional` one whose new text was read from the circular at issue. */
export type ComingRow = { paragraph_id: number; operation: string; date: string; slug: string; title: string; awaiting?: boolean;
  provisional?: number };

/** A change's row on a paragraph is provisional while the change still awaits that paragraph in the regulator's updated version. */
const PROVISIONAL = `EXISTS (SELECT 1 FROM change_awaiting w WHERE w.change_id = cp.change_id AND w.document_id = p.document_id AND w.para_id = p.para_id)`;

/** Changes to a document's paragraphs that take effect after the date. */
export const comingChanges = (db: Db, documentId: number, on: string) =>
  all<ComingRow>(db, `SELECT cp.paragraph_id, cp.operation, COALESCE(va.valid_from, vb.valid_to) AS date, c.slug, c.title,
      ${PROVISIONAL} AS provisional
    FROM change_paragraph cp JOIN change c ON c.id = cp.change_id JOIN paragraph p ON p.id = cp.paragraph_id
    LEFT JOIN paragraph_version va ON va.id = cp.version_after
    LEFT JOIN paragraph_version vb ON vb.id = cp.version_before
    WHERE p.document_id = ?1 AND COALESCE(va.valid_from, vb.valid_to) > ?2 ORDER BY date`, documentId, on);

export type AwaitingParaRow = { para_id: string; operation: string; date: string; slug: string; title: string };

/**
 * Paragraphs of a baseline that an entered amendment changes but no published version carries yet: an RBI
 * amendment waits for RBI's updated text, so comingChanges cannot see it. Kept until that version is applied,
 * whatever the date, since the text on screen is the old one until then. One whose new text was read from the
 * circular at issue has a provisional version, so comingChanges and paragraphsOn carry it instead.
 */
const NOT_APPLIED = `NOT EXISTS (SELECT 1 FROM change_paragraph cp JOIN paragraph q ON q.id = cp.paragraph_id
  WHERE cp.change_id = a.change_id AND q.document_id = a.document_id AND q.para_id = a.para_id)`;
export const awaitingParas = (db: Db, documentId: number) =>
  all<AwaitingParaRow>(db, `SELECT a.para_id, a.operation, a.effective AS date, c.slug, c.title
    FROM change_awaiting a JOIN change c ON c.id = a.change_id WHERE a.document_id = ? AND ${NOT_APPLIED} ORDER BY a.effective, c.id`, documentId);

export type ChangeDetail = ChangeRow & {
  what_changed: string; system_impact: string | null; provider: string | null; model: string | null; prompt_version: string | null;
  document_id: number; doc_title: string; source_url: string | null; url_is_list: number | null; doc_type: string;
  expires_moved_by_slug: string | null; expires_moved_by_title: string | null;
  depends_number: string | null; depends_title: string | null; depends_url: string | null;
};

export const change = (db: Db, slug: string) =>
  first<ChangeDetail>(db, `SELECT c.id, c.slug, c.title, c.review_state, c.what_changed, c.system_impact, c.provider, c.model, c.prompt_version,
      d.id AS document_id, d.circular_number, d.title AS doc_title, d.source_url, (SELECT COUNT(*) > 1 FROM document x WHERE x.source_url = d.source_url) AS url_is_list, d.type AS doc_type, d.access, d.issued_date AS doc_issued,
      s.name AS source, t.draft, t.comments_until, COALESCE(t.issued, d.issued_date) AS issued, t.effective, t.comply_by, t.expires,
      m.slug AS expires_moved_by_slug, m.title AS expires_moved_by_title,
      dep.circular_number AS depends_number, dep.title AS depends_title, dep.source_url AS depends_url
    FROM change c JOIN document d ON d.id = c.document_id JOIN source s ON s.id = d.source_id
    LEFT JOIN timeline t ON t.change_id = c.id LEFT JOIN change m ON m.id = t.expires_moved_by
    LEFT JOIN document dep ON dep.id = t.depends_on
    WHERE c.slug = ?`, slug);

export type Version = { id: number; text: string; tables: string; footnotes: string; valid_from: string; valid_to: string | null;
  origin: string; verify_state: string };

export type ChangedParagraph = {
  paragraph_id: number; para_id: string; operation: string; scope: string; source_clause: string | null;
  baseline_number: string; baseline_title: string; baseline_url: string | null;
  before_id: number | null; before_text: string | null; before_footnotes: string | null; before_tables: string | null;
  after_id: number | null; after_text: string | null; after_footnotes: string | null; after_tables: string | null;
  after_from: string | null; after_verify: string | null; after_origin: string | null; before_to: string | null; provisional: number;
};

export const changedParagraphs = (db: Db, changeId: number) =>
  all<ChangedParagraph>(db, `SELECT cp.paragraph_id, p.para_id, cp.operation, cp.scope, cp.source_clause,
      d.circular_number AS baseline_number, d.title AS baseline_title, d.source_url AS baseline_url,
      vb.id AS before_id, vb.text AS before_text, vb.footnotes AS before_footnotes, vb.tables AS before_tables,
      va.id AS after_id, va.text AS after_text, va.footnotes AS after_footnotes, va.tables AS after_tables,
      va.valid_from AS after_from, va.verify_state AS after_verify, va.origin AS after_origin,
      vb.valid_to AS before_to, ${PROVISIONAL} AS provisional
    FROM change_paragraph cp JOIN paragraph p ON p.id = cp.paragraph_id JOIN document d ON d.id = p.document_id
    LEFT JOIN paragraph_version vb ON vb.id = cp.version_before LEFT JOIN paragraph_version va ON va.id = cp.version_after
    WHERE cp.change_id = ? ORDER BY p.position`, changeId);

export type AwaitingRow = { para_id: string; operation: string; scope: string; source_clause: string | null; effective: string;
  paragraph_id: number | null; baseline_number: string; baseline_title: string; baseline_url: string | null };

/** Paragraphs an entry names whose new text Regex does not have: no published version carries it, nor was it read at issue. */
export const awaiting = (db: Db, changeId: number) =>
  all<AwaitingRow>(db, `SELECT a.para_id, a.operation, a.scope, a.source_clause, a.effective, p.id AS paragraph_id,
      d.circular_number AS baseline_number, d.title AS baseline_title, d.source_url AS baseline_url
    FROM change_awaiting a JOIN document d ON d.id = a.document_id
    LEFT JOIN paragraph p ON p.document_id = a.document_id AND p.para_id = a.para_id
    WHERE a.change_id = ? AND ${NOT_APPLIED} ORDER BY COALESCE(p.position, 1e9), a.para_id`, changeId);

export type LinkRow = { kind: string; circular_number: string; title: string; source_url: string | null; url_is_list: number | null;
  source: string; slug: string | null };

/** Documents the change's circular links to, other than the baseline it amends, with their own change if entered. */
export const links = (db: Db, documentId: number) =>
  all<LinkRow>(db, `SELECT l.kind, d.circular_number, d.title, d.source_url, (SELECT COUNT(*) > 1 FROM document x WHERE x.source_url = d.source_url) AS url_is_list,
      (SELECT s.name FROM source s WHERE s.id = d.source_id) AS source, (SELECT c.slug FROM change c WHERE c.document_id = d.id ORDER BY c.id LIMIT 1) AS slug
    FROM document_link l JOIN document d ON d.id = l.to_document
    WHERE l.from_document = ? AND l.kind != 'amends' ORDER BY d.circular_number`, documentId);

export type ParagraphInfo = { id: number; para_id: string; heading: string | null; document_id: number;
  circular_number: string; doc_title: string; source_url: string | null; url_is_list: number | null; source: string };

export const paragraph = (db: Db, id: number) =>
  first<ParagraphInfo>(db, `SELECT p.id, p.para_id, p.heading, p.document_id, d.circular_number, d.title AS doc_title, d.source_url,
      (SELECT COUNT(*) > 1 FROM document x WHERE x.source_url = d.source_url) AS url_is_list, s.name AS source
    FROM paragraph p JOIN document d ON d.id = p.document_id JOIN source s ON s.id = d.source_id WHERE p.id = ?`, id);

/** Each product and topic the topic maps pair, so a change's product chip can open its topic. */
export const mappedTopics = (db: Db) =>
  all<{ product: string; topic: string }>(db, `SELECT DISTINCT p.name AS product, t.name AS topic FROM
      (SELECT document_id, para_id, product_id, topic_id FROM topic_map
       UNION SELECT a.document_id, a.para_id, a.product_id, m.topic_id FROM topic_map_also a
         JOIN topic_map m ON m.document_id = a.document_id AND m.para_id = a.para_id) x
    JOIN product p ON p.id = x.product_id JOIN topic t ON t.id = x.topic_id`);

export type VersionRow = Version & { introduced_number: string; slug: string | null; title: string | null;
  removed_slug: string | null; removed_title: string | null };

export const versions = (db: Db, paragraphId: number) =>
  all<VersionRow>(db, `SELECT v.id, v.text, v.tables, v.footnotes, v.valid_from, v.valid_to, v.origin, v.verify_state,
      d.circular_number AS introduced_number, c.slug, c.title, r.slug AS removed_slug, r.title AS removed_title
    FROM paragraph_version v JOIN document d ON d.id = v.introduced_by
    LEFT JOIN change_paragraph cp ON cp.version_after = v.id LEFT JOIN change c ON c.id = cp.change_id
    LEFT JOIN change_paragraph cr ON cr.version_before = v.id AND cr.operation = 'delete' LEFT JOIN change r ON r.id = cr.change_id
    WHERE v.paragraph_id = ? ORDER BY v.valid_from DESC, v.id DESC`, paragraphId);

// For the MCP server: search, and the paragraph tree that topic rules resolve over.

export const paragraphNodes = (db: Db, documentId: number) =>
  all<{ id: number; para_id: string; parent_id: number | null }>(db,
    "SELECT id, para_id, parent_id FROM paragraph WHERE document_id = ? ORDER BY position", documentId);

export type MatchRow = { id: number; para_id: string; heading: string | null; document_id: number; circular_number: string;
  doc_title: string; source_url: string | null; source: string; text: string; tables: string; footnotes: string;
  valid_from: string; origin: string; verify_state: string };

const like = (w: string) => "%" + w.toLowerCase().replace(/[\\%_]/g, (c) => "\\" + c) + "%";

/** Paragraphs in force on the date whose text, tables or footnotes contain every word, in document order. */
export function searchParagraphs(db: Db, words: string[], on: string) {
  const where = words.map(() => "AND lower(v.text || ' ' || v.tables || ' ' || v.footnotes) LIKE ? ESCAPE '\\'").join(" ");
  return all<MatchRow>(db, `SELECT p.id, p.para_id, p.heading, p.document_id, d.circular_number, d.title AS doc_title, d.source_url,
      s.name AS source, v.text, v.tables, v.footnotes, v.valid_from, v.origin, v.verify_state
    FROM paragraph p JOIN document d ON d.id = p.document_id JOIN source s ON s.id = d.source_id
    JOIN paragraph_version v ON v.paragraph_id = p.id AND v.valid_from <= ? AND (v.valid_to IS NULL OR v.valid_to > ?)
    WHERE d.access = 'public' ${where} ORDER BY p.document_id, p.position LIMIT 200`, on, on, ...words.map(like));
}

/** Change ids whose title, summary or circular (its number or title) contains every word. */
export async function searchChanges(db: Db, words: string[]): Promise<Set<number>> {
  const where = words.map(() => `AND lower(c.title || ' ' || c.what_changed || ' ' || COALESCE(c.system_impact, '') || ' '
    || d.circular_number || ' ' || COALESCE(d.title, '')) LIKE ? ESCAPE '\\'`).join(" ");
  const rows = await all<{ id: number }>(db, `SELECT c.id FROM change c JOIN document d ON d.id = c.document_id WHERE 1 = 1 ${where}`, ...words.map(like));
  return new Set(rows.map((r) => r.id));
}

/** The summary and interpretation of every change entry, for search results to quote. */
export const changeTexts = (db: Db) =>
  all<{ id: number; what_changed: string; system_impact: string | null }>(db, "SELECT id, what_changed, system_impact FROM change");

/** Every topic a hand-written map names, with each product it is mapped for. */
export const mapTopics = (db: Db) =>
  all<{ product: string; topic: string }>(db, `SELECT DISTINCT p.name AS product, t.name AS topic FROM topic_map m
      JOIN topic t ON t.id = m.topic_id JOIN product p ON p.id = m.product_id
    UNION SELECT DISTINCT p.name, t.name FROM topic_map m JOIN topic t ON t.id = m.topic_id
      JOIN topic_map_also a ON a.document_id = m.document_id AND a.para_id = m.para_id JOIN product p ON p.id = a.product_id
    ORDER BY 1, 2`);

export type SummaryCite = { summary_id: number; paragraph_id: number; para_id: string };
export type SummaryLine = { id: number; topic: string; document_id: number; position: number; text: string; review_state: string;
  provider: string | null; model: string | null; prompt_version: string | null; written: string | null;
  out_of_date: number; cites: SummaryCite[] };

/**
 * Regex's rule summary of a product, line by line, with the paragraphs each line cites. A line is out
 * of date on the date when a paragraph it cites has no version in force then, or one other than the
 * version it was written against.
 */
export async function ruleSummary(db: Db, productId: number, on: string): Promise<SummaryLine[]> {
  const [lines, cites] = await Promise.all([
    all<Omit<SummaryLine, "cites">>(db, `SELECT s.id, t.name AS topic, s.document_id, s.position, s.text, s.review_state, s.provider, s.model,
        s.prompt_version, s.written,
        EXISTS (SELECT 1 FROM rule_summary_cite c WHERE c.summary_id = s.id AND NOT EXISTS (
          SELECT 1 FROM paragraph_version v WHERE v.paragraph_id = c.paragraph_id AND v.valid_from <= ? AND (v.valid_to IS NULL OR v.valid_to > ?)
            AND (c.against IS NULL OR substr(v.content_hash, 1, length(c.against)) = c.against))) AS out_of_date
      FROM rule_summary s JOIN topic t ON t.id = s.topic_id WHERE s.product_id = ? ORDER BY t.name, s.position`, on, on, productId),
    all<SummaryCite>(db, `SELECT c.summary_id, c.paragraph_id, p.para_id FROM rule_summary_cite c
      JOIN rule_summary s ON s.id = c.summary_id JOIN paragraph p ON p.id = c.paragraph_id
      WHERE s.product_id = ? ORDER BY c.summary_id, c.position`, productId)]);
  return lines.map((l) => ({ ...l, cites: cites.filter((c) => c.summary_id === l.id) }));
}

// For the freshness line, the About page, the feeds and the calendar.

export type FreshRow = { source: string; how: string | null; down_since: string | null; built: string | null; newest: string | null };

/** Each regulator: how its circulars arrive (null before the build records it), and its newest circular's date. */
export const freshness = (db: Db) =>
  all<FreshRow>(db, `SELECT s.name AS source, st.how, st.down_since, st.built,
      (SELECT MAX(x) FROM (SELECT COALESCE(t.issued, d.issued_date) AS x FROM change c JOIN document d ON d.id = c.document_id
           LEFT JOIN timeline t ON t.change_id = c.id WHERE d.source_id = s.id
         UNION ALL SELECT d.issued_date FROM document d WHERE d.source_id = s.id AND d.access = 'restricted')) AS newest
    FROM source s LEFT JOIN source_status st ON st.source_id = s.id ORDER BY s.name`);

export type FeedRow = ChangeRow & { what_changed: string };

/** Every change with Regex's summary, newest first, for the feeds. */
export const feedChanges = (db: Db) =>
  all<FeedRow>(db, `SELECT x.*, c.what_changed FROM (${CHANGE}) x JOIN change c ON c.id = x.id
    ORDER BY COALESCE(x.issued, '') DESC, x.id DESC`);
