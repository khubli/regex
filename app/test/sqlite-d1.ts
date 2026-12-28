// A stand-in for D1 over node:sqlite, so tests run the real queries on the demo database.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import type { Db, Stmt } from "../src/db.ts";

class Statement implements Stmt {
  private sql: string;
  private db: DatabaseSync;
  private args: unknown[] = [];
  constructor(db: DatabaseSync, sql: string) { this.db = db; this.sql = sql; }
  bind(...values: unknown[]): Stmt { const s = new Statement(this.db, this.sql); s.args = values; return s; }
  // D1 numbers ?1, ?2 the same way; node:sqlite takes them positionally, so expand the numbered ones
  private rows() {
    const numbered = /\?(\d+)/.test(this.sql);
    const sql = numbered ? this.sql.replace(/\?(\d+)/g, "?") : this.sql;
    const args = numbered ? [...this.sql.matchAll(/\?(\d+)/g)].map((m) => this.args[Number(m[1]) - 1]) : this.args;
    return this.db.prepare(sql).all(...(args as never[])).map((r) => ({ ...r }));
  }
  async all<T>() { return { results: this.rows() as T[] }; }
  async first<T>() { return (this.rows()[0] ?? null) as T | null; }
  async run() { return { results: this.rows() }; }
}

/** The demo database, read only; `sql` changes a test's own copy of it first. */
export function demoDb(sql?: string): Db {
  const dir = mkdtempSync(join(tmpdir(), "regex-app-"));
  const file = join(dir, "regex.sqlite");
  execFileSync("python3", [join(import.meta.dirname, "..", "..", "samples", "make_demo_db.py"), file], { stdio: "pipe" });
  if (sql) { const w = new DatabaseSync(file); w.exec(sql); w.close(); }
  const db = new DatabaseSync(file, { readOnly: true });
  return { prepare: (sql: string) => new Statement(db, sql) };
}

/** The sample's fourth amendment before its new text was read from the circular: its two paragraphs only awaited. */
export const UNREAD = `CREATE TEMP TABLE read_early AS SELECT id, paragraph_id, valid_from FROM paragraph_version WHERE verify_state = 'provisional';
  DELETE FROM change_paragraph WHERE version_after IN (SELECT id FROM read_early);
  DELETE FROM paragraph_version WHERE id IN (SELECT id FROM read_early);
  UPDATE paragraph_version SET valid_to = NULL WHERE (paragraph_id, valid_to) IN (SELECT paragraph_id, valid_from FROM read_early)`;

/** An empty writable database with the access request table, for the request page's tests. */
export function requestsDb(): Db & { raw: DatabaseSync } {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(join(import.meta.dirname, "..", "..", "schema", "0007_access_requests.sql"), "utf8"));
  return { raw: db, prepare: (sql: string) => new Statement(db, sql) };
}
