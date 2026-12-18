import type { Farm, Field, FieldDraft } from "./types";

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

  listFields(farmId?: string): Promise<Field[]>;
  getField(id: string): Promise<Field | undefined>;
  createField(draft: FieldDraft): Promise<Field>;
  /** Partial update; `id`, `createdAt` and `schemaVersion` cannot change. Bumps `updatedAt`. */
  updateField(id: string, patch: Partial<FieldDraft>): Promise<Field>;
  deleteField(id: string): Promise<void>;

  /** Removes every farm and field (used by tests and a future "clear my data" control). */
  clear(): Promise<void>;
}
