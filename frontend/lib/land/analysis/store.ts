/**
 * Local-only storage of analysis inputs, consent and results, separate from the field database
 * ("dala-analysis", IndexedDB; in-memory fallback). Clearable per field or entirely. Nothing here
 * is sent anywhere.
 */
import { openDB, type IDBPDatabase } from "idb";
import type { Field } from "../types";
import { ANALYSIS_MODEL_VERSION, BALANCE_SCHEMA, inputsHash, savedInputs, type InputsBasis } from "./payload";
import type { AnalysisInputs, AnalysisResult } from "./types";

export const ANALYSIS_DB = "dala-analysis";
const STORE = "byField";

export interface FieldAnalysisRecord {
  fieldId: string;
  inputs?: AnalysisInputs;
  consentAt?: string;
  result?: AnalysisResult;
  basis?: InputsBasis;
  /** Changes with every guarded write, so a form can tell that what is stored is no longer what it was shown. */
  token?: string;
}

/** What one form knows of the stored record. */
export interface Writer {
  seen: Set<string>;
  had: boolean;
}

export const newWriter = (): Writer => ({ seen: new Set(), had: false });

/** Call with every record the form is shown. */
export function remember(w: Writer, rec: FieldAnalysisRecord | undefined): void {
  if (!rec) return;
  w.seen.add(rec.token ?? "");
  w.had = true;
}

/** Only over what the form has seen; and nothing new where a record it saw has been removed. */
export function mayWrite(cur: FieldAnalysisRecord | undefined, w: Writer): boolean {
  return cur ? w.seen.has(cur.token ?? "") : !w.had;
}

export interface AnalysisStore {
  get(fieldId: string): Promise<FieldAnalysisRecord | undefined>;
  put(rec: FieldAnalysisRecord): Promise<void>;
  /**
   * Save unless the stored record is newer than what ``writer`` has seen, or was removed, in one step: a removal
   * asked for later always comes after it. False when refused; nothing is changed then.
   */
  putOwn(rec: FieldAnalysisRecord, writer: Writer): Promise<boolean>;
  remove(fieldId: string): Promise<void>;
  clear(): Promise<void>;
}

const newToken = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

export function memoryAnalysisStore(): AnalysisStore {
  const m = new Map<string, FieldAnalysisRecord>();
  return {
    async get(id) { const v = m.get(id); return v ? structuredClone(v) : undefined; },
    async put(rec) { m.set(rec.fieldId, structuredClone(rec)); },
    async putOwn(rec, w) {
      if (!mayWrite(m.get(rec.fieldId), w)) return false;
      const token = newToken();
      w.seen.add(token);
      m.set(rec.fieldId, structuredClone({ ...rec, token }));
      w.had = true;
      return true;
    },
    async remove(id) { m.delete(id); },
    async clear() { m.clear(); },
  };
}

export const STORAGE_WAIT_MS = 5000;

/** Waits for storage at most ``waitMs``: true when it answered, false when it is still working (the work goes on). Rejects if it failed. */
export function answersInTime(work: Promise<unknown>, waitMs = STORAGE_WAIT_MS): Promise<boolean> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => resolve(false), waitMs);
    work.then(() => resolve(true), reject).finally(() => clearTimeout(timer));
  });
}

export function indexedDbAnalysisStore(dbName = ANALYSIS_DB): AnalysisStore {
  let dbp: Promise<IDBPDatabase> | null = null;
  const db = () => (dbp ??= openDB(dbName, 1, { upgrade(d) { d.createObjectStore(STORE, { keyPath: "fieldId" }); } }));
  return {
    async get(id) { return (await db()).get(STORE, id); },
    async put(rec) { await (await db()).put(STORE, rec); },
    async putOwn(rec, w) {
      const tx = (await db()).transaction(STORE, "readwrite");
      const free = mayWrite(await tx.store.get(rec.fieldId), w);
      if (free) {
        const token = newToken();
        w.seen.add(token); // before the commit, so that a save queued behind this one knows it
        await tx.store.put({ ...rec, token });
      }
      await tx.done;
      if (free) w.had = true;
      return free;
    },
    async remove(id) { await (await db()).delete(STORE, id); },
    async clear() { await (await db()).clear(STORE); },
  };
}

let singleton: AnalysisStore | null = null;
export function getAnalysisStore(): AnalysisStore {
  if (singleton) return singleton;
  singleton = typeof indexedDB !== "undefined" ? indexedDbAnalysisStore() : memoryAnalysisStore();
  return singleton;
}

/** False when every section failed or was skipped, as when the device is offline. */
export function hasAnyData(r: AnalysisResult): boolean {
  return [r.observations, r.history, r.weather, r.soil, r.balance].some((s) => s?.status === "ok");
}

const SECTIONS = ["observations", "history", "weather", "soil", "balance"] as const;

/**
 * Whether the saved result stays in place of a new run: the run brought nothing, or some part failed and a part that
 * the saved result has would be lost. A saved result of another engine version is never kept.
 */
export function keepsSaved(next: AnalysisResult, saved: AnalysisResult | undefined): boolean {
  if (!saved || !freshResult({ fieldId: saved.fieldId, result: saved }, saved.inputsHash)) return false;
  if (!hasAnyData(next)) return hasAnyData(saved);
  return SECTIONS.some((n) => next[n]?.status === "error") && SECTIONS.some((n) => saved[n]?.status === "ok" && next[n]?.status !== "ok");
}

/**
 * The stored result to show, possibly from older inputs (the panel then marks it). Never one computed for another
 * boundary, crop or engine version: hashing its own inputs with today's field must give its hash again.
 */
export function showableResult(rec: FieldAnalysisRecord | undefined, field: Field): AnalysisResult | undefined {
  const r = rec?.result;
  if (!r) return undefined;
  if (r.inputs && inputsHash(field, r.inputs) === r.inputsHash) return freshResult(rec, r.inputsHash);
  return freshResult(rec, inputsHash(field, savedInputs(field, rec)));
}

/** A stored result is shown only if it was computed from the same inputs. */
export function freshResult(rec: FieldAnalysisRecord | undefined, hash: string): AnalysisResult | undefined {
  if (!rec?.result || rec.result.inputsHash !== hash) return undefined;
  // Belt and braces: never re-show a stored water balance of another response version.
  const b = rec.result.balance;
  if (b?.status === "ok" && (b.data as { schema?: unknown } | undefined)?.schema !== BALANCE_SCHEMA) return undefined;
  // The hash holds the version this page expects, not the one that answered: during an update the old backend may still answer.
  for (const s of [rec.result.observations, rec.result.history, rec.result.balance]) {
    if (s?.status === "ok" && s.data?.engineVersion && s.data.engineVersion !== ANALYSIS_MODEL_VERSION) return undefined;
  }
  return rec.result;
}
