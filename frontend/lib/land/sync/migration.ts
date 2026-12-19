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
/** The API refuses more than 500 farms, 500 fields or 500 ids of either kind in one request. */
export const API_ARRAY_MAX = 500;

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
  /** updatedAt of each record as this copy sent it; rollback keeps a record edited since. */
  versions?: Record<string, string>;
  /** Ids sent in the request now in progress (not pre-existing). Saved before sending, so a retry
   *  after a lost response can still claim them. */
  inFlight?: string[];
}

export interface RollbackResult {
  deletedFields: number;
  deletedFarms: number;
  keptEdited: string[];
  keptNonEmptyFarms: string[];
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

/**
 * Batches of at most MIGRATION_BATCH_MAX fields and at most API_ARRAY_MAX farms. Farms without fields
 * go first, in chunks. A farm is sent once, in the first batch that has one of its fields, so it is
 * created before its fields and never counted twice in the receipt.
 */
export function migrationBatches(farms: Farm[], fields: Field[], includeNotes: boolean): { farms: Farm[]; fields: Field[] }[] {
  const byFarm = new Map(farms.map((f) => [f.id, f]));
  const out: { farms: Farm[]; fields: Field[] }[] = [];
  const orphans = fields.filter((f) => !byFarm.has(f.farmId));
  if (orphans.length) throw new Error(`${orphans.length} field(s) refer to a missing farm; repair local data before copying.`);
  const withFields = new Set(fields.map((f) => f.farmId));
  const emptyFarms = farms.filter((f) => !withFields.has(f.id));
  for (let i = 0; i < emptyFarms.length; i += API_ARRAY_MAX) out.push({ farms: emptyFarms.slice(i, i + API_ARRAY_MAX), fields: [] });
  const sent = new Set<string>();
  let cur: { farms: Farm[]; fields: Field[] } = { farms: [], fields: [] };
  for (const field of fields) {
    if (cur.fields.length >= MIGRATION_BATCH_MAX) {
      out.push(cur);
      cur = { farms: [], fields: [] };
    }
    if (!sent.has(field.farmId)) {
      cur.farms.push(byFarm.get(field.farmId)!);
      sent.add(field.farmId);
    }
    cur.fields.push(includeNotes ? field : { ...field, notes: "" });
  }
  if (cur.farms.length || cur.fields.length) out.push(cur);
  return out;
}

const ids = (xs: { id: string }[]) => xs.map((x) => x.id);

/**
 * Copy in batches. Before the first batch the account's existing ids are read, so a record that
 * already existed is never claimed by this copy. A record of this copy that the server reports as
 * unchanged (a retry after a lost response) is still counted as created by this copy. Pass the
 * stored receipt of an interrupted copy as ``previous`` to continue it.
 */
export async function runMigration(
  request: Requester, farms: Farm[], fields: Field[],
  opts: { includeNotes: boolean; signal?: AbortSignal; onProgress?: (r: MigrationReceipt) => void; now?: () => Date; previous?: MigrationReceipt | null } ,
): Promise<MigrationReceipt> {
  const now = opts.now ?? (() => new Date());
  const batches = migrationBatches(farms, fields, opts.includeNotes);
  const prev = opts.previous && !opts.previous.complete ? opts.previous : null;
  const receipt: MigrationReceipt = {
    schema: "dala.land.migration.v1", startedAt: prev?.startedAt ?? now().toISOString(), finishedAt: null, complete: false,
    createdFarms: [...(prev?.createdFarms ?? [])], createdFields: [...(prev?.createdFields ?? [])], unchanged: 0, conflicts: [],
    batchesDone: 0, batchesTotal: batches.length, versions: { ...(prev?.versions ?? {}) },
  };
  const mine = new Set([...receipt.createdFarms, ...receipt.createdFields, ...(prev?.inFlight ?? [])]);
  const existing = new Set<string>([
    ...ids(await request<{ id: string }[]>("GET", "/farms")),
    ...ids(await request<{ id: string }[]>("GET", "/fields")),
  ].filter((x) => !mine.has(x)));
  for (const b of batches) {
    if (opts.signal?.aborted) break; // stop between batches; the server never holds half a batch
    receipt.inFlight = [...b.farms, ...b.fields].map((x) => x.id).filter((x) => !existing.has(x));
    opts.onProgress?.(structuredClone(receipt));
    const r = await request<ImportResult>("POST", "/import", b);
    const conflicted = new Set(r.conflicts.map((c) => c.id));
    // A sent record is this copy's when the server created it now, or reports it unchanged although
    // it did not exist before the copy (created in an earlier attempt whose response was lost).
    const claim = (list: string[], sentRecs: { id: string; updatedAt: string }[]) => {
      for (const rec of sentRecs) {
        if (conflicted.has(rec.id) || existing.has(rec.id)) continue;
        if (!list.includes(rec.id)) list.push(rec.id);
        mine.add(rec.id);
        receipt.versions![rec.id] = rec.updatedAt;
      }
    };
    claim(receipt.createdFarms, b.farms);
    claim(receipt.createdFields, b.fields);
    receipt.unchanged += [...b.farms, ...b.fields].filter((x) => existing.has(x.id) && !conflicted.has(x.id)).length;
    receipt.conflicts.push(...r.conflicts);
    receipt.batchesDone += 1;
    receipt.inFlight = [];
    opts.onProgress?.(structuredClone(receipt));
  }
  receipt.complete = receipt.batchesDone === receipt.batchesTotal;
  receipt.finishedAt = now().toISOString();
  return receipt;
}

/**
 * Delete what one copy created: every field first (chunks of API_ARRAY_MAX), then its farms (chunks
 * of API_ARRAY_MAX). The server keeps a record edited since the copy and a farm that still has
 * other fields, and reports both. Each request is repeatable, so an interrupted rollback can simply
 * be run again.
 */
export async function rollbackMigration(request: Requester, receipt: MigrationReceipt): Promise<RollbackResult> {
  const out: RollbackResult = { deletedFields: 0, deletedFarms: 0, keptEdited: [], keptNonEmptyFarms: [] };
  const versionsFor = (xs: string[]) => xs.filter((id) => receipt.versions?.[id]).map((id) => ({ id, updatedAt: receipt.versions![id] }));
  const send = async (fieldIds: string[], farmIds: string[]) => {
    const r = await request<Partial<RollbackResult> & { deletedFields: number; deletedFarms: number }>("POST", "/rollback", { fieldIds, farmIds, versions: versionsFor([...fieldIds, ...farmIds]) });
    out.deletedFields += r.deletedFields;
    out.deletedFarms += r.deletedFarms;
    out.keptEdited.push(...(r.keptEdited ?? []));
    out.keptNonEmptyFarms.push(...(r.keptNonEmptyFarms ?? []));
  };
  for (let i = 0; i < receipt.createdFields.length; i += API_ARRAY_MAX) await send(receipt.createdFields.slice(i, i + API_ARRAY_MAX), []);
  for (let i = 0; i < receipt.createdFarms.length; i += API_ARRAY_MAX) await send([], receipt.createdFarms.slice(i, i + API_ARRAY_MAX));
  return out;
}
