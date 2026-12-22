/**
 * GeoJSON (RFC 7946) export and import for My Land fields. Pure functions plus one browser
 * download helper; no network access. Boundaries leave the device only through the explicit Analyze field action (lib/land/analysis).
 */
import { isIsoDate, NAME_MAX_LENGTH, NOTES_MAX_LENGTH } from "./storage/validate";
import {
  CROP_LABEL,
  CROP_TYPES,
  IRRIGATION_LABEL,
  IRRIGATION_METHODS,
  LAND_CLASS_LABEL,
  LAND_CLASSES,
  type CropType,
  type Farm,
  type Field,
  type FieldMeasurement,
  type IrrigationMethod,
  type LandClass,
  type LngLat,
  type PolygonGeometry,
  type ValidationResult,
} from "./types";

export const EXPORT_SCHEMA = "dala.fields.v1";
export const IMPORT_MAX_BYTES = 5 * 1024 * 1024;
export const IMPORT_MAX_FEATURES = 500;

/* ─────────────── Export ─────────────── */

export interface FieldFeatureProperties {
  id: string;
  name: string;
  farm: string | null;
  farmId: string;
  landClass: LandClass;
  crop: CropType;
  plantingDate: string | null;
  irrigation: IrrigationMethod;
  notes: string;
  createdAt: string;
  updatedAt: string;
  /** Derived (geodesic, WGS 84) — present only when a measure function was supplied. */
  area_ha?: number;
  /** Derived (geodesic, WGS 84) — present only when a measure function was supplied. */
  perimeter_m?: number;
}

export interface FieldFeature {
  type: "Feature";
  id: string;
  geometry: PolygonGeometry;
  properties: FieldFeatureProperties;
}

export interface FieldFeatureCollection {
  type: "FeatureCollection";
  features: FieldFeature[];
  /** Foreign member (RFC 7946 §6.1) describing the export. */
  dala: {
    schema: typeof EXPORT_SCHEMA;
    exportedAt: string;
    crs: "WGS 84 longitude/latitude (RFC 7946)";
    /** Properties computed at export time from the geometry, not stored data. */
    derivedProperties: string[];
  };
}

export type MeasureFn = (geometry: PolygonGeometry) => Pick<FieldMeasurement, "areaHa" | "perimeterM">;

const round = (n: number, digits: number) => Math.round(n * 10 ** digits) / 10 ** digits;

/** One Polygon Feature per field. No `crs` member: RFC 7946 coordinates are always WGS 84 lon/lat. */
export function fieldsToFeatureCollection(
  fields: Field[],
  farms: Farm[],
  opts: { measure?: MeasureFn; exportedAt?: Date } = {},
): FieldFeatureCollection {
  const farmNames = new Map(farms.map((f) => [f.id, f.name]));
  const features = fields.map((field): FieldFeature => {
    const properties: FieldFeatureProperties = {
      id: field.id,
      name: field.name,
      farm: farmNames.get(field.farmId) ?? null,
      farmId: field.farmId,
      landClass: field.landClass,
      crop: field.crop,
      plantingDate: field.plantingDate,
      irrigation: field.irrigation,
      notes: field.notes,
      createdAt: field.createdAt,
      updatedAt: field.updatedAt,
    };
    if (opts.measure) {
      const m = opts.measure(field.boundary.geometry);
      properties.area_ha = round(m.areaHa, 4);
      properties.perimeter_m = round(m.perimeterM, 1);
    }
    return {
      type: "Feature",
      id: field.id,
      geometry: {
        type: "Polygon",
        coordinates: field.boundary.geometry.coordinates.map((ring) => ring.map((p): LngLat => [p[0], p[1]])),
      },
      properties,
    };
  });
  return {
    type: "FeatureCollection",
    features,
    dala: {
      schema: EXPORT_SCHEMA,
      exportedAt: (opts.exportedAt ?? new Date()).toISOString(),
      crs: "WGS 84 longitude/latitude (RFC 7946)",
      derivedProperties: opts.measure ? ["area_ha", "perimeter_m"] : [],
    },
  };
}

/** e.g. exportFileName("dala-fields", date) → "dala-fields-2026-12-18.geojson" (local calendar date). */
export function exportFileName(prefix = "dala-fields", date: Date = new Date()): string {
  const safe = prefix.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "") || "dala-fields";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${safe}-${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}.geojson`;
}

/** Save `text` as a file via a temporary object URL (browser only; no network). */
export function downloadText(filename: string, text: string, mime = "application/geo+json"): void {
  const url = URL.createObjectURL(new Blob([text], { type: mime }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.rel = "noopener";
  a.style.display = "none";
  document.body.appendChild(a);
  try {
    a.click();
  } finally {
    a.remove();
    // Revoke later: some browsers cancel a download whose URL is revoked immediately.
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
}

/** Hands a file to the farmer. Resolves false if they backed out; rejects if it could not be saved. */
export type FileSaver = (filename: string, text: string) => Promise<boolean>;
let saver: FileSaver | null = null;

/** The phone app sets its own way to save a file, because a download link does nothing there. */
export function setFileSaver(next: FileSaver | null): void {
  saver = next;
}

export async function saveText(filename: string, text: string): Promise<boolean> {
  if (saver) return saver(filename, text);
  downloadText(filename, text);
  return true;
}

/* ─────────────── Import ─────────────── */

/** Attributes recognised in imported feature properties; only valid values are kept. */
export type ImportedAttributes = {
  farm?: string;
  landClass?: LandClass;
  crop?: CropType;
  plantingDate?: string;
  irrigation?: IrrigationMethod;
  notes?: string;
};

export interface ImportCandidate {
  /** Normalised by the injected validator. */
  geometry: PolygonGeometry;
  name?: string;
  /** Recognised attributes mapped to My Land values (see ImportedAttributes). */
  properties: ImportedAttributes;
  /** Local identity hints only for a versioned DALA export. Never use as new database keys. */
  sourceFieldId?: string;
  sourceFarmId?: string;
  /** The feature's original properties, untouched. */
  raw: Record<string, unknown>;
}

export interface ImportRejection {
  /** Index of the feature in the file (0 for a bare geometry). */
  index: number;
  name?: string;
  reasons: string[];
}

export interface ImportResult {
  candidates: ImportCandidate[];
  rejected: ImportRejection[];
  warnings: string[];
}

export type GeoJsonImportErrorCode = "too_large" | "invalid_json" | "not_geojson" | "unsupported_crs" | "too_many_features";

/** Whole-file problems (nothing can be imported). Per-feature problems go to `rejected` instead. */
export class GeoJsonImportError extends Error {
  readonly code: GeoJsonImportErrorCode;
  constructor(code: GeoJsonImportErrorCode, message: string) {
    super(message);
    this.name = "GeoJsonImportError";
    this.code = code;
  }
}

const WGS84_CRS_NAMES = new Set([
  "urn:ogc:def:crs:ogc:1.3:crs84",
  "urn:ogc:def:crs:ogc::crs84",
  "crs84",
  "epsg:4326",
  "urn:ogc:def:crs:epsg::4326",
  "urn:ogc:def:crs:epsg:6.6:4326",
  "http://www.opengis.net/def/crs/ogc/1.3/crs84",
  "http://www.opengis.net/def/crs/epsg/0/4326",
]);

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/** null when acceptable (absent, null, or a WGS 84 name), otherwise a user-readable reason. */
function crsProblem(crs: unknown): string | null {
  if (crs === undefined || crs === null) return null;
  const name = isRecord(crs) && isRecord(crs.properties) ? crs.properties.name : undefined;
  if (isRecord(crs) && crs.type === "name" && typeof name === "string" && WGS84_CRS_NAMES.has(name.trim().toLowerCase())) {
    return null;
  }
  const label = typeof name === "string" ? ` (${name})` : "";
  return (
    `This file uses a different coordinate system${label}. Only WGS 84 longitude/latitude (EPSG:4326 / CRS84) is supported. ` +
    "Re-export it from your GIS as GeoJSON in WGS 84 (EPSG:4326)."
  );
}

const GEOMETRY_TYPES = new Set(["Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon", "GeometryCollection"]);

const DESCRIBE: Record<string, string> = {
  Point: "a point",
  MultiPoint: "a set of points",
  LineString: "a line",
  MultiLineString: "a set of lines",
};

/** Polygon coordinate arrays found in a geometry, or the reasons it cannot be used. */
function polygonParts(geometry: unknown, warn: (msg: string) => void, label: string): { parts: unknown[]; reasons: string[] } {
  if (geometry === null || geometry === undefined) return { parts: [], reasons: ["It has no geometry."] };
  if (!isRecord(geometry) || typeof geometry.type !== "string" || !GEOMETRY_TYPES.has(geometry.type)) {
    return { parts: [], reasons: ["Its geometry is not valid GeoJSON."] };
  }
  switch (geometry.type) {
    case "Polygon":
      return { parts: [geometry.coordinates], reasons: [] };
    case "MultiPolygon": {
      if (!Array.isArray(geometry.coordinates) || geometry.coordinates.length === 0) {
        return { parts: [], reasons: ["Its MultiPolygon has no polygons."] };
      }
      if (geometry.coordinates.length > 1) {
        warn(`${label} is a MultiPolygon with ${geometry.coordinates.length} parts; each part becomes a separate field.`);
      }
      return { parts: geometry.coordinates, reasons: [] };
    }
    case "GeometryCollection": {
      const members = Array.isArray(geometry.geometries) ? geometry.geometries : [];
      const parts: unknown[] = [];
      let skipped = 0;
      for (const g of members) {
        if (isRecord(g) && (g.type === "Polygon" || g.type === "MultiPolygon")) {
          parts.push(...polygonParts(g, warn, label).parts);
        } else skipped++;
      }
      if (parts.length === 0) return { parts: [], reasons: ["Its GeometryCollection contains no polygons."] };
      if (skipped) warn(`${label}: ${skipped} non-polygon member(s) of a GeometryCollection were ignored.`);
      if (parts.length > 1) warn(`${label} contains ${parts.length} polygons; each becomes a separate field.`);
      return { parts, reasons: [] };
    }
    default:
      return {
        parts: [],
        reasons: [`It is ${DESCRIBE[geometry.type] ?? geometry.type}, not an area. Only polygons can be imported as fields.`],
      };
  }
}

/** Keep only [lon, lat] of each position; returns whether any extra (Z/M) values were removed. */
function dropZ(coords: unknown): { coords: unknown; dropped: boolean } {
  let dropped = false;
  if (!Array.isArray(coords)) return { coords, dropped };
  const out = coords.map((ring) =>
    Array.isArray(ring)
      ? ring.map((p) => {
          if (Array.isArray(p) && p.length > 2) {
            dropped = true;
            return [p[0], p[1]];
          }
          return p;
        })
      : ring,
  );
  return { coords: out, dropped };
}

function lookup(props: Record<string, unknown>, keys: string[]): unknown {
  const lower = new Map(Object.keys(props).map((k) => [k.toLowerCase(), k]));
  for (const k of keys) {
    const real = lower.get(k.toLowerCase());
    if (real !== undefined && props[real] !== null && props[real] !== undefined && props[real] !== "") return props[real];
  }
  return undefined;
}

/** Match an enum by key or human label, case-insensitively. */
function matchEnum<T extends string>(value: unknown, allowed: readonly T[], labels: Record<T, string>): T | undefined {
  if (typeof value !== "string") return undefined;
  const v = value.trim().toLowerCase();
  return allowed.find((k) => k.toLowerCase() === v || labels[k].toLowerCase() === v);
}

function mapAttributes(
  props: Record<string, unknown>,
  warn: (msg: string) => void,
  label: string,
): { name?: string; attrs: ImportedAttributes } {
  const attrs: ImportedAttributes = {};
  let name: string | undefined;
  const rawName = lookup(props, ["name", "field_name", "fieldName", "field"]);
  if (typeof rawName === "string" || typeof rawName === "number") {
    name = String(rawName).trim() || undefined;
    if (name && name.length > NAME_MAX_LENGTH) {
      name = name.slice(0, NAME_MAX_LENGTH);
      warn(`${label}: name was shortened to ${NAME_MAX_LENGTH} characters.`);
    }
  }

  const farm = lookup(props, ["farm", "farm_name", "farmName"]);
  if (typeof farm === "string" && farm.trim()) attrs.farm = farm.trim().slice(0, NAME_MAX_LENGTH);

  const pick = <T extends string>(keys: string[], allowed: readonly T[], labels: Record<T, string>, what: string) => {
    const raw = lookup(props, keys);
    if (raw === undefined) return undefined;
    const v = matchEnum(raw, allowed, labels);
    if (v === undefined) warn(`${label}: ${what} "${String(raw)}" is not recognised and was left blank.`);
    return v;
  };
  const landClass = pick(["landClass", "land_class"], LAND_CLASSES, LAND_CLASS_LABEL, "land class");
  const crop = pick(["crop", "crop_type", "cropType"], CROP_TYPES, CROP_LABEL, "crop");
  const irrigation = pick(["irrigation", "irrigation_method"], IRRIGATION_METHODS, IRRIGATION_LABEL, "irrigation");
  if (landClass) attrs.landClass = landClass;
  if (crop) attrs.crop = crop;
  if (irrigation) attrs.irrigation = irrigation;

  const date = lookup(props, ["plantingDate", "planting_date"]);
  if (date !== undefined) {
    if (isIsoDate(date)) attrs.plantingDate = date;
    else warn(`${label}: planting date "${String(date)}" is not a YYYY-MM-DD date and was left blank.`);
  }

  const notes = lookup(props, ["notes", "note", "description"]);
  if (typeof notes === "string" && notes.trim()) {
    attrs.notes = notes.trim();
    if (attrs.notes.length > NOTES_MAX_LENGTH) {
      attrs.notes = attrs.notes.slice(0, NOTES_MAX_LENGTH);
      warn(`${label}: notes were shortened to ${NOTES_MAX_LENGTH} characters.`);
    }
  }
  return { name, attrs };
}

/** Positions that look like [lat, lon] in Kyrgyzstan (lat 39–44, lon 69–81) rather than [lon, lat]. */
function looksSwapped(p: unknown): boolean {
  return Array.isArray(p) && typeof p[0] === "number" && typeof p[1] === "number" && p[0] >= 39 && p[0] <= 44 && p[1] >= 69 && p[1] <= 81;
}

function byteLength(text: string): number {
  return typeof TextEncoder !== "undefined" ? new TextEncoder().encode(text).length : text.length;
}

/**
 * Parse a user-supplied GeoJSON file into field candidates. Nothing is saved here.
 *
 * Accepts FeatureCollection, Feature, Polygon, MultiPolygon (one candidate per part) and
 * GeometryCollection (polygons only). Throws GeoJsonImportError for whole-file problems:
 * too large, invalid JSON, not GeoJSON, non-WGS 84 `crs`, more than 500 features/polygons.
 */
export function parseGeoJsonImport(
  text: string,
  opts: { validate: (g: unknown) => ValidationResult; maxBytes?: number },
): ImportResult {
  const maxBytes = opts.maxBytes ?? IMPORT_MAX_BYTES;
  if (byteLength(text) > maxBytes) {
    throw new GeoJsonImportError(
      "too_large",
      `The file is larger than ${(maxBytes / 1024 / 1024).toFixed(maxBytes < 1024 * 1024 ? 2 : 0)} MB. Split it or simplify the boundaries and try again.`,
    );
  }
  let root: unknown;
  try {
    root = JSON.parse(text);
  } catch {
    throw new GeoJsonImportError("invalid_json", "The file is not valid JSON, so it cannot be read as GeoJSON.");
  }
  if (!isRecord(root) || typeof root.type !== "string") {
    throw new GeoJsonImportError("not_geojson", "The file is not GeoJSON (no \"type\" member found).");
  }
  const topCrs = crsProblem(root.crs);
  if (topCrs) throw new GeoJsonImportError("unsupported_crs", topCrs);

  type Entry = { index: number; geometry: unknown; props: Record<string, unknown>; crs?: unknown; notFeature?: boolean };
  let entries: Entry[];
  if (root.type === "FeatureCollection") {
    if (!Array.isArray(root.features)) throw new GeoJsonImportError("not_geojson", "The FeatureCollection has no \"features\" list.");
    if (root.features.length > IMPORT_MAX_FEATURES) {
      throw new GeoJsonImportError(
        "too_many_features",
        `The file has ${root.features.length} features; at most ${IMPORT_MAX_FEATURES} can be imported at once.`,
      );
    }
    entries = root.features.map((f, index): Entry => {
      if (!isRecord(f) || f.type !== "Feature") return { index, geometry: undefined, props: {}, notFeature: true };
      return { index, geometry: f.geometry, props: isRecord(f.properties) ? f.properties : {}, crs: f.crs };
    });
  } else if (root.type === "Feature") {
    entries = [{ index: 0, geometry: root.geometry, props: isRecord(root.properties) ? root.properties : {} }];
  } else if (GEOMETRY_TYPES.has(root.type)) {
    entries = [{ index: 0, geometry: root, props: {} }];
  } else {
    throw new GeoJsonImportError("not_geojson", `Unsupported GeoJSON type "${root.type}".`);
  }

  const native = isRecord(root.dala) && root.dala.schema === EXPORT_SCHEMA;
  const warnings: string[] = [];
  const warn = (m: string) => warnings.push(m);
  const candidates: ImportCandidate[] = [];
  const rejected: ImportRejection[] = [];
  let zDropped = 0;
  let positions = 0;
  let swapped = 0;
  let totalParts = 0;

  for (const entry of entries) {
    const rawName = lookup(entry.props, ["name", "field_name", "fieldName", "field"]);
    const displayName = typeof rawName === "string" || typeof rawName === "number" ? String(rawName).trim() || undefined : undefined;
    const label = displayName ? `Feature ${entry.index + 1} ("${displayName}")` : `Feature ${entry.index + 1}`;

    if (entry.notFeature) {
      rejected.push({ index: entry.index, reasons: ["It is not a GeoJSON Feature."] });
      continue;
    }
    const featureCrs = crsProblem(entry.crs);
    if (featureCrs) {
      rejected.push({ index: entry.index, name: displayName, reasons: [featureCrs] });
      continue;
    }
    const { parts, reasons } = polygonParts(entry.geometry, warn, label);
    if (reasons.length) {
      rejected.push({ index: entry.index, name: displayName, reasons });
      continue;
    }
    totalParts += parts.length;
    if (totalParts > IMPORT_MAX_FEATURES) {
      throw new GeoJsonImportError(
        "too_many_features",
        `The file contains more than ${IMPORT_MAX_FEATURES} polygons; at most ${IMPORT_MAX_FEATURES} can be imported at once.`,
      );
    }
    const { name, attrs } = mapAttributes(entry.props, warn, label);

    parts.forEach((part, i) => {
      const { coords, dropped } = dropZ(part);
      if (dropped) zDropped++;
      if (Array.isArray(coords)) {
        for (const ring of coords) {
          if (!Array.isArray(ring)) continue;
          for (const p of ring) {
            positions++;
            if (looksSwapped(p)) swapped++;
          }
        }
      }
      const partName = name && parts.length > 1 ? `${name} (part ${i + 1})`.slice(0, NAME_MAX_LENGTH) : name;
      const result = opts.validate({ type: "Polygon", coordinates: coords });
      if (result.ok) {
        const geometry = result.geometry ?? ({ type: "Polygon", coordinates: coords } as PolygonGeometry);
        const { id, farmId } = entry.props;
        candidates.push({
          geometry, name: partName, properties: { ...attrs }, raw: entry.props,
          ...(native && parts.length === 1 && typeof id === "string" && id ? { sourceFieldId: id } : {}),
          ...(native && typeof farmId === "string" && farmId ? { sourceFarmId: farmId } : {}),
        });
      } else {
        const why = result.issues.map((x) => x.message);
        rejected.push({
          index: entry.index,
          name: partName,
          reasons: parts.length > 1 ? why.map((m) => `Part ${i + 1}: ${m}`) : why.length ? why : ["Its polygon is not valid."],
        });
      }
    });
  }

  if (zDropped) warnings.push(`Height (Z) values were removed from ${zDropped} polygon(s); only longitude/latitude are kept.`);
  if (positions > 0 && swapped / positions > 0.5) {
    warnings.push(
      "Most coordinates look like [latitude, longitude] for Kyrgyzstan. GeoJSON requires [longitude, latitude], " +
        "so the fields may appear in the wrong place. Check the result on the map; if it is wrong, re-export the file with longitude first.",
    );
  }
  if (candidates.length === 0 && rejected.length === 0) warnings.push("The file contains no features.");
  return { candidates, rejected, warnings };
}
