/**
 * Local-only storage of analysis inputs, consent and results, separate from the field database
 * ("dala-analysis", IndexedDB; in-memory fallback). Clearable per field or entirely. Nothing here
 * is sent anywhere.
 */
import { openDB, type IDBPDatabase } from "idb";
import { ANALYSIS_MODEL_VERSION, BALANCE_SCHEMA } from "./payload";
import type { AnalysisInputs, AnalysisResult } from "./types";

export const ANALYSIS_DB = "dala-analysis";
const STORE = "byField";

export interface FieldAnalysisRecord {
  fieldId: string;
  inputs?: AnalysisInputs;
  consentAt?: string;
  result?: AnalysisResult;
}

export interface AnalysisStore {
  get(fieldId: string): Promise<FieldAnalysisRecord | undefined>;
  put(rec: FieldAnalysisRecord): Promise<void>;
  remove(fieldId: string): Promise<void>;
  clear(): Promise<void>;
}

export function memoryAnalysisStore(): AnalysisStore {
  const m = new Map<string, FieldAnalysisRecord>();
  return {
    async get(id) { const v = m.get(id); return v ? structuredClone(v) : undefined; },
    async put(rec) { m.set(rec.fieldId, structuredClone(rec)); },
    async remove(id) { m.delete(id); },
    async clear() { m.clear(); },
  };
}

export const STORAGE_WAIT_MS = 5000;

/** Browser storage can fail to answer at all. Fail instead, so that the panel says so and stays usable; a late answer is ignored. */
function answered<T>(work: Promise<T>, waitMs: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("storage did not answer")), waitMs);
    work.then(resolve, reject).finally(() => clearTimeout(timer));
  });
}

export function indexedDbAnalysisStore(dbName = ANALYSIS_DB, waitMs = STORAGE_WAIT_MS): AnalysisStore {
  let dbp: Promise<IDBPDatabase> | null = null;
  const db = () => (dbp ??= openDB(dbName, 1, { upgrade(d) { d.createObjectStore(STORE, { keyPath: "fieldId" }); } }));
  return {
    async get(id) { return answered(db().then((d) => d.get(STORE, id)), waitMs); },
    async put(rec) { await answered(db().then((d) => d.put(STORE, rec)), waitMs); },
    async remove(id) { await answered(db().then((d) => d.delete(STORE, id)), waitMs); },
    async clear() { await answered(db().then((d) => d.clear(STORE)), waitMs); },
  };
}

let singleton: AnalysisStore | null = null;
export function getAnalysisStore(): AnalysisStore {
  if (singleton) return singleton;
  singleton = typeof indexedDB !== "undefined" ? indexedDbAnalysisStore() : memoryAnalysisStore();
  return singleton;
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
