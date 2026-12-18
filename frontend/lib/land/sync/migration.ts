/**
 * Phase 5 (development flag): explicit, opt-in copy of this device's fields to the signed-in
 * account. The local IndexedDB data is never modified or deleted by this module.
 *
 * Flow: preview (counts, areas, what is and is not included) → export a GeoJSON backup → copy in
 * batches (idempotent by record id, so a retry after a network failure is safe) → optional
 * rollback that deletes exactly the records this copy created on the server.
 *
 * Never included: field-analysis inputs, consent records and stored results (separate
 * "dala-analysis" database), and farm notes unless the user ticks "include notes".
 */
import type { Farm, Field, PolygonGeometry } from "../types";

export const MIGRATION_BATCH_MAX = 100;

export interface MigrationPreview {
  farms: number;
  fields: number;
  totalAreaHa: number;
  perFarm: { id: string; name: string; fields: number; areaHa: number }[];
  fieldsWithNotes: number;
  notesIncluded: boolean;
  notIncluded: string[];
}

export interface MigrationReceipt {
  schema: "dala.land.migration.v1";
  startedAt: string;
  finishedAt: string | null;
  complete: boolean;
  createdFarms: string[];
  createdFields: string[];
  unchanged: number;
  conflicts: { kind: "farm" | "field"; id: string }[];
  batchesDone: number;
  batchesTotal: number;
}

type ImportResult = { createdFarms: string[]; createdFields: string[]; unchanged: number; conflicts: { kind: "farm" | "field"; id: string }[] };
export type Requester = <T>(method: string, path: string, body?: unknown) => Promise<T>;

export function previewMigration(farms: Farm[], fields: Field[], includeNotes: boolean, areaHa: (g: PolygonGeometry) => number): MigrationPreview {
  const perFarm = farms.map((f) => {
    const own = fields.filter((x) => x.farmId === f.id);
    return { id: f.id, name: f.name, fields: own.length, areaHa: own.reduce((s, x) => s + areaHa(x.boundary.geometry), 0) };
  });
  return {
    farms: farms.length,
    fields: fields.length,
    totalAreaHa: perFarm.reduce((s, x) => s + x.areaHa, 0),
    perFarm,
    fieldsWithNotes: fields.filter((f) => f.notes.trim() !== "").length,
    notesIncluded: includeNotes,
    notIncluded: ["Field analysis inputs, consent and results", "Map position and settings", ...(includeNotes ? [] : ["Field notes"])],
  };
}

/** Batches of at most MIGRATION_BATCH_MAX fields; each batch carries the farms its fields need. */
export function migrationBatches(farms: Farm[], fields: Field[], includeNotes: boolean): { farms: Farm[]; fields: Field[] }[] {
  const byFarm = new Map(farms.map((f) => [f.id, f]));
  const out: { farms: Farm[]; fields: Field[] }[] = [];
  const orphans = fields.filter((f) => !byFarm.has(f.farmId));
  if (orphans.length) throw new Error(`${orphans.length} field(s) refer to a missing farm; repair local data before copying.`);
  const emptyFarms = farms.filter((f) => !fields.some((x) => x.farmId === f.id));
  let cur: { farms: Farm[]; fields: Field[] } = { farms: [...emptyFarms], fields: [] };
  for (const field of fields) {
    if (cur.fields.length >= MIGRATION_BATCH_MAX) {
      out.push(cur);
      cur = { farms: [], fields: [] };
    }
    const farm = byFarm.get(field.farmId)!;
    if (!cur.farms.some((f) => f.id === farm.id)) cur.farms.push(farm);
    cur.fields.push(includeNotes ? field : { ...field, notes: "" });
  }
  if (cur.farms.length || cur.fields.length) out.push(cur);
  return out;
}

export async function runMigration(
  request: Requester, farms: Farm[], fields: Field[],
  opts: { includeNotes: boolean; signal?: AbortSignal; onProgress?: (r: MigrationReceipt) => void; now?: () => Date } ,
): Promise<MigrationReceipt> {
  const now = opts.now ?? (() => new Date());
  const batches = migrationBatches(farms, fields, opts.includeNotes);
  const receipt: MigrationReceipt = {
    schema: "dala.land.migration.v1", startedAt: now().toISOString(), finishedAt: null, complete: false,
    createdFarms: [], createdFields: [], unchanged: 0, conflicts: [], batchesDone: 0, batchesTotal: batches.length,
  };
  for (const b of batches) {
    if (opts.signal?.aborted) break; // stop between batches; the server never holds half a batch
    const r = await request<ImportResult>("POST", "/import", b);
    receipt.createdFarms.push(...r.createdFarms);
    receipt.createdFields.push(...r.createdFields);
    receipt.unchanged += r.unchanged;
    receipt.conflicts.push(...r.conflicts);
    receipt.batchesDone += 1;
    opts.onProgress?.(structuredClone(receipt));
  }
  receipt.complete = receipt.batchesDone === receipt.batchesTotal;
  receipt.finishedAt = now().toISOString();
  return receipt;
}

/** Delete exactly what one migration created (fields first, then its farms). */
export async function rollbackMigration(request: Requester, receipt: MigrationReceipt): Promise<{ deletedFields: number; deletedFarms: number }> {
  let deletedFields = 0;
  let deletedFarms = 0;
  for (let i = 0; i < Math.max(receipt.createdFields.length, 1); i += 500) {
    const fieldIds = receipt.createdFields.slice(i, i + 500);
    const last = i + 500 >= receipt.createdFields.length;
    const r = await request<{ deletedFields: number; deletedFarms: number }>("POST", "/rollback", { fieldIds, farmIds: last ? receipt.createdFarms : [] });
    deletedFields += r.deletedFields;
    deletedFarms += r.deletedFarms;
  }
  return { deletedFields, deletedFarms };
}
