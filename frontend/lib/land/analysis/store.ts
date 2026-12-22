/**
 * Local-only storage of analysis inputs, consent and results, separate from the field database
 * ("dala-analysis", IndexedDB; in-memory fallback). Clearable per field or entirely. Nothing here
 * is sent anywhere.
 */
import { openDB, type IDBPDatabase } from "idb";
import { ANALYSIS_MODEL_VERSION, BALANCE_SCHEMA, savedInputs, type InputsBasis } from "./payload";
import type { AnalysisInputs, AnalysisResult } from "./types";

export const ANALYSIS_DB = "dala-analysis";
const STORE = "byField";

export interface FieldAnalysisRecord {
  fieldId: string;
  inputs?: AnalysisInputs;
  consentAt?: string;
  result?: AnalysisResult;
  basis?: InputsBasis;
}

export interface AnalysisStore {
  get(fieldId: string): Promise<FieldAnalysisRecord | undefined>;
  put(rec: FieldAnalysisRecord): Promise<void>;
  /**
   * Save one typed change on top of what is stored now, in one step, so that a panel opened earlier never puts back
   * a removed result or an older watering. `shown` is used only when nothing is stored yet.
   */
  saveTyped(fieldId: string, patch: Partial<AnalysisInputs>, shown: AnalysisInputs, basis: InputsBasis): Promise<void>;
  remove(fieldId: string): Promise<void>;
  clear(): Promise<void>;
}

function withTyped(rec: FieldAnalysisRecord | undefined, fieldId: string, patch: Partial<AnalysisInputs>, shown: AnalysisInputs, basis: InputsBasis): FieldAnalysisRecord {
  // on top of what is stored, so another tab's waterings stay; `shown` only when nothing is stored yet
  const under = rec?.inputs ? savedInputs(basis, rec) : shown;
  return { ...rec, fieldId, inputs: { ...under, ...patch }, basis };
}

export function memoryAnalysisStore(): AnalysisStore {
  const m = new Map<string, FieldAnalysisRecord>();
  return {
    async get(id) { const v = m.get(id); return v ? structuredClone(v) : undefined; },
    async put(rec) { m.set(rec.fieldId, structuredClone(rec)); },
    async saveTyped(id, patch, shown, basis) { m.set(id, structuredClone(withTyped(m.get(id), id, patch, shown, basis))); },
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
    async saveTyped(id, patch, shown, basis) {
      await answered(db().then(async (d) => {
        const tx = d.transaction(STORE, "readwrite");
        await tx.store.put(withTyped(await tx.store.get(id), id, patch, shown, basis));
        await tx.done;
      }), waitMs);
    },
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

/** False when every section failed or was skipped, as when the device is offline. */
export function hasAnyData(r: AnalysisResult): boolean {
  return [r.observations, r.history, r.weather, r.soil, r.balance].some((s) => s?.status === "ok");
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
