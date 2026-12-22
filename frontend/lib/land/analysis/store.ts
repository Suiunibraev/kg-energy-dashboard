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
  /** Saves unless the field has a record that ``form`` did not write, in one step: a removal asked for later always comes
   * after it. False if another record was there and is kept. Sets ``form.saved``, so that the same form may save again. */
  putFirst(rec: FieldAnalysisRecord, form: { saved: boolean }): Promise<boolean>;
  remove(fieldId: string): Promise<void>;
  clear(): Promise<void>;
}

export function memoryAnalysisStore(): AnalysisStore {
  const m = new Map<string, FieldAnalysisRecord>();
  return {
    async get(id) { const v = m.get(id); return v ? structuredClone(v) : undefined; },
    async put(rec) { m.set(rec.fieldId, structuredClone(rec)); },
    async putFirst(rec, form) {
      if (m.has(rec.fieldId) && !form.saved) return false;
      form.saved = true;
      m.set(rec.fieldId, structuredClone(rec));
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
    async putFirst(rec, form) {
      const tx = (await db()).transaction(STORE, "readwrite");
      const free = (await tx.store.getKey(rec.fieldId)) === undefined || form.saved;
      if (free) {
        form.saved = true;
        await tx.store.put(rec);
      }
      await tx.done;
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
