import type { Farm, Field, FieldDraft } from "./types";
import type { ImportCandidate } from "./geojson";

export type NewFarmEdit =
  | { kind: "create"; draft: Omit<FieldDraft, "farmId"> }
  | { kind: "move"; id: string; patch: Omit<Partial<FieldDraft>, "farmId"> };

export type ImportTarget =
  | { kind: "preserve" }
  | { kind: "new"; name: string }
  | { kind: "existing"; id: string };

export interface ImportBatch {
  farms: Farm[];
  fields: Field[];
  skipped: number;
}

/** Failure to read the latest lists must never masquerade as failure to commit. */
export async function commitAndRefresh<T>(
  write: () => Promise<T>, refresh: () => Promise<void>, markStale: () => void,
): Promise<T> {
  const value = await write();
  try {
    await refresh();
  } catch {
    markStale();
  }
  return value;
}

/**
 * Storage abstraction for farms and fields.
 *
 * Phase 1 implementation: IndexedDB in the user's browser (lib/land/storage/indexeddb.ts).
 * Nothing is sent to a server. A future PostgreSQL/PostGIS implementation can satisfy the
 * same interface behind the FastAPI backend.
 */
export interface LandRepository {
  listFarms(): Promise<Farm[]>;
  createFarm(name: string): Promise<Farm>;
  renameFarm(id: string, name: string): Promise<Farm>;
  /** Deletes the farm and all of its fields. */
  deleteFarm(id: string): Promise<void>;

  /** Commit the parent and child together, without compensating deletes. */
  saveWithNewFarm(name: string, edit: NewFarmEdit): Promise<Field>;
  /** Recheck duplicates against the current store inside the write transaction. */
  importFields(rows: ImportCandidate[], target: ImportTarget): Promise<ImportBatch>;

  listFields(farmId?: string): Promise<Field[]>;
  getField(id: string): Promise<Field | undefined>;
  createField(draft: FieldDraft): Promise<Field>;
  /** Partial update; `id`, `createdAt` and `schemaVersion` cannot change. Bumps `updatedAt`. */
  updateField(id: string, patch: Partial<FieldDraft>): Promise<Field>;
  deleteField(id: string): Promise<void>;

  /** Removes every farm and field (used by tests and a future "clear my data" control). */
  clear(): Promise<void>;
}
