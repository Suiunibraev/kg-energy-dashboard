import { prepareImport, prepareNewFarm } from "./batch";
import type { LandRepository } from "../repository";
import type { Farm, Field, FieldDraft } from "../types";
import {
  buildFarm,
  buildField,
  byNameThenCreated,
  mergeField,
  notFound,
  renamedFarm,
  unknownFarm,
  validateFieldDraft,
  validateFieldPatch,
  validateName,
  type GeometryValidator,
} from "./validate";

export interface MemoryRepositoryOptions {
  validateGeometry?: GeometryValidator;
  now?: () => Date;
}

/**
 * Non-persistent LandRepository (fallback when IndexedDB is unavailable, and for tests).
 * Behaves exactly like the IndexedDB repository; records are copied in and out so callers
 * cannot mutate stored data by accident.
 */
export function createMemoryRepository(opts: MemoryRepositoryOptions = {}): LandRepository {
  const now = opts.now ?? (() => new Date());
  const farms = new Map<string, Farm>();
  const fields = new Map<string, Field>();
  const copy = <T>(v: T): T => structuredClone(v);

  return {
    async listFarms() {
      return [...farms.values()].map(copy).sort(byNameThenCreated);
    },

    async createFarm(name: string) {
      const farm = buildFarm(name, now);
      farms.set(farm.id, farm);
      return copy(farm);
    },

    async renameFarm(id: string, name: string) {
      const clean = validateName(name, "Farm name");
      const farm = farms.get(id);
      if (!farm) throw notFound("Farm");
      const next = renamedFarm(farm, clean, now);
      farms.set(id, next);
      return copy(next);
    },

    async deleteFarm(id: string) {
      farms.delete(id);
      for (const [fid, f] of fields) if (f.farmId === id) fields.delete(fid);
    },

    async saveWithNewFarm(name, edit) {
      const existing = edit.kind === "move" ? fields.get(edit.id) : undefined;
      const next = prepareNewFarm(name, edit, existing, now, opts.validateGeometry);
      farms.set(next.farm.id, next.farm);
      fields.set(next.field.id, next.field);
      return copy(next.field);
    },

    async importFields(rows, target) {
      const batch = prepareImport(rows, target, [...farms.values()], [...fields.values()], now, opts.validateGeometry);
      for (const farm of batch.farms) farms.set(farm.id, farm);
      for (const field of batch.fields) fields.set(field.id, field);
      return copy(batch);
    },

    async listFields(farmId?: string) {
      return [...fields.values()]
        .filter((f) => farmId === undefined || f.farmId === farmId)
        .map(copy)
        .sort(byNameThenCreated);
    },

    async getField(id: string) {
      const f = fields.get(id);
      return f ? copy(f) : undefined;
    },

    async createField(draft: FieldDraft) {
      const clean = validateFieldDraft(draft, opts.validateGeometry);
      if (!farms.has(clean.farmId)) throw unknownFarm();
      const field = buildField(clean, now);
      fields.set(field.id, field);
      return copy(field);
    },

    async updateField(id: string, patch: Partial<FieldDraft>) {
      const clean = validateFieldPatch(patch, opts.validateGeometry);
      const existing = fields.get(id);
      if (!existing) throw notFound("Field");
      if (clean.farmId !== undefined && !farms.has(clean.farmId)) throw unknownFarm();
      const next = mergeField(existing, clean, now);
      fields.set(id, next);
      return copy(next);
    },

    async deleteField(id: string) {
      fields.delete(id);
    },

    async clear() {
      farms.clear();
      fields.clear();
    },
  };
}
