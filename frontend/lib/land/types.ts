/**
 * Shared data contracts for My Land (DALA Phase 1).
 *
 * Every geometry is GeoJSON (RFC 7946): positions are [longitude, latitude] in WGS 84 degrees,
 * polygon rings are closed (first position === last position) and the exterior ring is
 * counter-clockwise. Phase 1 fields are single polygons without holes.
 *
 * These types are deliberately storage-agnostic so the same shapes can later be persisted in
 * PostgreSQL/PostGIS (see docs/ARCHITECTURE.md, "My Land storage").
 */

/** [longitude, latitude] in decimal degrees (WGS 84). */
export type LngLat = [number, number];

/** A closed linear ring: first and last positions are identical, at least 4 positions. */
export type LinearRing = LngLat[];

export interface PolygonGeometry {
  type: "Polygon";
  /** Phase 1: exactly one ring (the exterior). Holes are rejected by validation. */
  coordinates: LinearRing[];
}

/** The geographical boundary of one field. */
export interface FieldBoundary {
  geometry: PolygonGeometry;
  /** Coordinate reference system of `geometry`. Always WGS 84 in Phase 1. */
  crs: "EPSG:4326";
  /** How the boundary was obtained. */
  source: "drawn" | "imported";
}

/** Geodesic measurements on the WGS 84 ellipsoid. All values are derived, never stored as truth. */
export interface FieldMeasurement {
  areaM2: number;
  areaHa: number;
  areaKm2: number;
  areaAcres: number;
  perimeterM: number;
  /** Area-weighted centre of the polygon, [lon, lat]. Inside the polygon for convex shapes only. */
  centroid: LngLat;
  /** [west, south, east, north] */
  bbox: [number, number, number, number];
  vertexCount: number;
}

export const LAND_CLASSES = ["agricultural_field", "pasture", "orchard", "greenhouse", "other"] as const;
export type LandClass = (typeof LAND_CLASSES)[number];
export const LAND_CLASS_LABEL: Record<LandClass, string> = {
  agricultural_field: "Agricultural field",
  pasture: "Pasture",
  orchard: "Orchard",
  greenhouse: "Greenhouse",
  other: "Other",
};

export const CROP_TYPES = ["wheat", "barley", "maize", "potatoes", "cotton", "rice", "alfalfa", "vegetables", "grassland", "other"] as const;
export type CropType = (typeof CROP_TYPES)[number];
export const CROP_LABEL: Record<CropType, string> = {
  wheat: "Wheat",
  barley: "Barley",
  maize: "Maize",
  potatoes: "Potatoes",
  cotton: "Cotton",
  rice: "Rice",
  alfalfa: "Alfalfa",
  vegetables: "Vegetables",
  grassland: "Grassland",
  other: "Other",
};

export const IRRIGATION_METHODS = ["none", "furrow", "flood", "sprinkler", "drip", "unknown"] as const;
export type IrrigationMethod = (typeof IRRIGATION_METHODS)[number];
export const IRRIGATION_LABEL: Record<IrrigationMethod, string> = {
  none: "Rain-fed (no irrigation)",
  furrow: "Furrow",
  flood: "Flood / basin",
  sprinkler: "Sprinkler",
  drip: "Drip",
  unknown: "Not sure",
};

export interface Farm {
  id: string; // UUID v4
  name: string;
  createdAt: string; // ISO 8601
  updatedAt: string; // ISO 8601
}

export interface Field {
  id: string; // UUID v4
  farmId: string;
  name: string;
  landClass: LandClass;
  crop: CropType;
  /** ISO date (YYYY-MM-DD) or null. */
  plantingDate: string | null;
  irrigation: IrrigationMethod;
  notes: string;
  boundary: FieldBoundary;
  createdAt: string;
  updatedAt: string;
  /** Schema version of this record, for future migrations. */
  schemaVersion: 1;
}

/** What the registration form produces (ids and timestamps are added by the repository). */
export type FieldDraft = Omit<Field, "id" | "createdAt" | "updatedAt" | "schemaVersion">;

export type ValidationCode =
  | "empty"
  | "not_polygon"
  | "invalid_coordinate"
  | "out_of_range"
  | "not_closed"
  | "too_few_vertices"
  | "duplicate_points"
  | "self_intersection"
  | "holes_not_supported"
  | "zero_area"
  | "too_large";

export interface ValidationIssue {
  code: ValidationCode;
  message: string; // plain-English, shown to the user
}

export interface ValidationResult {
  ok: boolean;
  issues: ValidationIssue[];
  /** Normalised geometry (closed, consecutive duplicates removed, CCW exterior) when ok. */
  geometry?: PolygonGeometry;
}

/* ─────────────── Phase 2 preparation: interfaces only, nothing implemented ─────────────── */

/** Quality flags for one satellite observation of one field (Sentinel-2 L2A SCL based, Phase 2). */
export interface ObservationQuality {
  /** Share of field pixels that were cloud, cloud shadow or cirrus (0–1). */
  cloudFraction: number;
  /** Share of field pixels usable for index computation (0–1). */
  validPixelFraction: number;
  /** Scene classification classes present, from the L2A SCL band. */
  sclClasses: number[];
  usable: boolean;
}

export type VegetationIndexName = "NDVI" | "NDMI";

/**
 * Zonal statistics of one index over one field for one observation.
 * @deprecated Phase 1 placeholder kept for existing records; field analysis uses
 * `IndexResult` in `lib/land/analysis/types.ts` (`dala.observation.v2`).
 */
export interface VegetationIndex {
  name: VegetationIndexName;
  /** Formula as text, e.g. "(B08 - B04) / (B08 + B04)". */
  formula: string;
  mean: number;
  median: number;
  min: number;
  max: number;
  stdDev: number;
  pixelCount: number;
}

/** @deprecated Phase 1 placeholder; see `ObservationV2` in `lib/land/analysis/types.ts`. */
export interface SatelliteObservation {
  fieldId: string;
  /** e.g. "sentinel-2-l2a" */
  collection: string;
  /** Provider scene/item id, so results can be traced to the source. */
  sceneId: string;
  acquiredAt: string; // ISO 8601
  /** Ground sampling distance of the bands used, metres. */
  resolutionM: number;
  quality: ObservationQuality;
  indices: VegetationIndex[];
}

/**
 * Future analysis service (Phase 2). The frontend will call the existing FastAPI backend;
 * the boundary is sent only when the user explicitly asks for an analysis.
 * No implementation exists in Phase 1.
 */
/** @deprecated Phase 1 placeholder; analysis runs through `lib/land/analysis/run.ts`. */
export interface FieldAnalysisService {
  listObservations(field: Pick<Field, "id" | "boundary">, range: { from: string; to: string }): Promise<SatelliteObservation[]>;
}
