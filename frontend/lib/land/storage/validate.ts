/**
 * Validation and record construction shared by every LandRepository implementation, so the
 * in-memory and IndexedDB repositories behave identically.
 */
import {
  CROP_TYPES,
  IRRIGATION_METHODS,
  LAND_CLASSES,
  type Farm,
  type Field,
  type FieldBoundary,
  type FieldDraft,
  type PolygonGeometry,
  type ValidationResult,
} from "../types";
import { LandStorageError } from "./errors";

export const NAME_MAX_LENGTH = 120;
export const NOTES_MAX_LENGTH = 2000;
export const FIELD_SCHEMA_VERSION = 1 as const;

/** Same signature as validateBoundary in lib/land/geometry.ts; injected to keep storage independent of it. */
export type GeometryValidator = (input: unknown) => ValidationResult;

const DRAFT_KEYS = ["farmId", "name", "landClass", "crop", "plantingDate", "irrigation", "notes", "boundary"] as const;
const BOUNDARY_SOURCES = ["drawn", "imported"] as const;

function invalid(property: string, message: string): never {
  throw new LandStorageError("validation", message, { property });
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/** Trimmed, non-empty, ≤ 120 characters. `label` is used in the message, e.g. "Farm name". */
export function validateName(value: unknown, label: string, property = "name"): string {
  if (typeof value !== "string") invalid(property, `${label} is required.`);
  const name = value.trim();
  if (!name) invalid(property, `${label} cannot be empty.`);
  if (name.length > NAME_MAX_LENGTH) invalid(property, `${label} must be at most ${NAME_MAX_LENGTH} characters.`);
  return name;
}

/** True for a real calendar date written as YYYY-MM-DD. */
export function isIsoDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [y, m, d] = value.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[], property: string, label: string): T {
  if (typeof value !== "string" || !(allowed as readonly string[]).includes(value)) {
    invalid(property, `${label} must be one of: ${allowed.join(", ")}.`);
  }
  return value as T;
}

function validatePlantingDate(value: unknown): string | null {
  if (value === null || value === undefined || value === "") return null;
  if (!isIsoDate(value)) invalid("plantingDate", "Planting date must be a valid date (YYYY-MM-DD) or left empty.");
  return value;
}

function validateNotes(value: unknown): string {
  if (value === undefined || value === null) return "";
  if (typeof value !== "string") invalid("notes", "Notes must be text.");
  const notes = value.trim();
  if (notes.length > NOTES_MAX_LENGTH) invalid("notes", `Notes must be at most ${NOTES_MAX_LENGTH} characters.`);
  return notes;
}

function validateFarmId(value: unknown): string {
  if (typeof value !== "string" || !value) invalid("farmId", "Choose the farm this field belongs to.");
  return value;
}

/** Structural fallback when no geometry validator is injected: a Polygon of finite [lon, lat] pairs. */
function isPolygonShape(g: unknown): g is PolygonGeometry {
  return (
    isRecord(g) &&
    g.type === "Polygon" &&
    Array.isArray(g.coordinates) &&
    g.coordinates.length > 0 &&
    g.coordinates.every(
      (ring) =>
        Array.isArray(ring) &&
        ring.length >= 4 &&
        ring.every((p) => Array.isArray(p) && p.length >= 2 && p.every((n) => typeof n === "number" && Number.isFinite(n))),
    )
  );
}

function cloneGeometry(g: PolygonGeometry): PolygonGeometry {
  return { type: "Polygon", coordinates: g.coordinates.map((ring) => ring.map((p) => [p[0], p[1]])) };
}

function validateBoundaryInput(value: unknown, validateGeometry?: GeometryValidator): FieldBoundary {
  if (!isRecord(value)) invalid("boundary", "Draw or import the field boundary first.");
  const crs = value.crs ?? "EPSG:4326";
  if (crs !== "EPSG:4326") invalid("boundary", "Field boundaries must use WGS 84 longitude/latitude (EPSG:4326).");
  const source = oneOf(value.source, BOUNDARY_SOURCES, "boundary", "Boundary source");

  let geometry: PolygonGeometry;
  if (validateGeometry) {
    const result = validateGeometry(value.geometry);
    if (!result.ok) {
      const first = result.issues[0]?.message ?? "The field boundary is not a valid polygon.";
      throw new LandStorageError("validation", first, { property: "boundary", issues: result.issues });
    }
    const normalised = result.geometry ?? value.geometry;
    if (!isPolygonShape(normalised)) invalid("boundary", "The field boundary is not a valid polygon.");
    geometry = normalised;
  } else {
    if (!isPolygonShape(value.geometry)) invalid("boundary", "The field boundary is not a valid polygon.");
    geometry = value.geometry;
  }
  return { geometry: cloneGeometry(geometry), crs: "EPSG:4326", source };
}

/** Validate a complete draft. Unknown properties are dropped. Farm existence is checked by the repository. */
export function validateFieldDraft(draft: unknown, validateGeometry?: GeometryValidator): FieldDraft {
  if (!isRecord(draft)) invalid("draft", "Field details are missing.");
  return {
    farmId: validateFarmId(draft.farmId),
    name: validateName(draft.name, "Field name"),
    landClass: oneOf(draft.landClass, LAND_CLASSES, "landClass", "Land class"),
    crop: oneOf(draft.crop, CROP_TYPES, "crop", "Crop"),
    plantingDate: validatePlantingDate(draft.plantingDate),
    irrigation: oneOf(draft.irrigation, IRRIGATION_METHODS, "irrigation", "Irrigation"),
    notes: validateNotes(draft.notes),
    boundary: validateBoundaryInput(draft.boundary, validateGeometry),
  };
}

/**
 * Validate a partial update. Only FieldDraft keys present in `patch` are returned; other keys
 * (including id, createdAt, updatedAt, schemaVersion) are ignored.
 */
export function validateFieldPatch(patch: unknown, validateGeometry?: GeometryValidator): Partial<FieldDraft> {
  if (!isRecord(patch)) invalid("patch", "Field changes are missing.");
  const out: Partial<FieldDraft> = {};
  for (const key of DRAFT_KEYS) {
    if (!(key in patch) || patch[key] === undefined) continue;
    const v = patch[key];
    switch (key) {
      case "farmId": out.farmId = validateFarmId(v); break;
      case "name": out.name = validateName(v, "Field name"); break;
      case "landClass": out.landClass = oneOf(v, LAND_CLASSES, key, "Land class"); break;
      case "crop": out.crop = oneOf(v, CROP_TYPES, key, "Crop"); break;
      case "plantingDate": out.plantingDate = validatePlantingDate(v); break;
      case "irrigation": out.irrigation = oneOf(v, IRRIGATION_METHODS, key, "Irrigation"); break;
      case "notes": out.notes = validateNotes(v); break;
      case "boundary": out.boundary = validateBoundaryInput(v, validateGeometry); break;
    }
  }
  return out;
}

/** ISO timestamp from `now`, forced strictly after `previous` so updatedAt always moves forward. */
export function nextTimestamp(now: () => Date, previous?: string): string {
  let t = now().getTime();
  const prev = previous ? Date.parse(previous) : NaN;
  if (Number.isFinite(prev) && t <= prev) t = prev + 1;
  return new Date(t).toISOString();
}

export function newId(): string {
  return crypto.randomUUID();
}

export function buildFarm(name: unknown, now: () => Date): Farm {
  const ts = nextTimestamp(now);
  return { id: newId(), name: validateName(name, "Farm name"), createdAt: ts, updatedAt: ts };
}

export function renamedFarm(farm: Farm, name: string, now: () => Date): Farm {
  return { ...farm, name, updatedAt: nextTimestamp(now, farm.updatedAt) };
}

export function buildField(draft: FieldDraft, now: () => Date): Field {
  const ts = nextTimestamp(now);
  return { id: newId(), ...draft, createdAt: ts, updatedAt: ts, schemaVersion: FIELD_SCHEMA_VERSION };
}

export function mergeField(existing: Field, patch: Partial<FieldDraft>, now: () => Date): Field {
  return {
    ...existing,
    ...patch,
    id: existing.id,
    createdAt: existing.createdAt,
    schemaVersion: FIELD_SCHEMA_VERSION,
    updatedAt: nextTimestamp(now, existing.updatedAt),
  };
}

const collator = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });

/** Stable listing order: by name (case-insensitive, numeric-aware), then creation time. */
export function byNameThenCreated<T extends { name: string; createdAt: string; id: string }>(a: T, b: T): number {
  return collator.compare(a.name, b.name) || a.createdAt.localeCompare(b.createdAt) || a.id.localeCompare(b.id);
}

export function notFound(what: "Farm" | "Field"): LandStorageError {
  return new LandStorageError("not_found", `${what} not found. It may have been deleted in another tab.`);
}

/** createField/updateField referenced a farm that does not exist. */
export function unknownFarm(): LandStorageError {
  return new LandStorageError("validation", "The selected farm no longer exists. Choose another farm.", { property: "farmId" });
}
