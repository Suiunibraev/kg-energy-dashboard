import { describe, expect, it, vi } from "vitest";
import {
  EXPORT_SCHEMA,
  exportFileName,
  fieldsToFeatureCollection,
  GeoJsonImportError,
  parseGeoJsonImport,
  type GeoJsonImportErrorCode,
} from "../geojson";
import type { Farm, Field, PolygonGeometry, ValidationResult } from "../types";

/** Synthetic test square near 0,0 (Gulf of Guinea) — not a real field. */
const SQUARE: PolygonGeometry = {
  type: "Polygon",
  coordinates: [[[0, 0], [0.001, 0], [0.001, 0.001], [0, 0.001], [0, 0]]],
};

/** Local fake validator: closed rings of ≥ 4 finite 2D positions; returns a copy as "normalised". */
function validate(input: unknown): ValidationResult {
  const g = input as PolygonGeometry;
  const ring = g?.type === "Polygon" && Array.isArray(g.coordinates) ? g.coordinates[0] : undefined;
  if (!Array.isArray(ring) || ring.length < 4) return { ok: false, issues: [{ code: "too_few_vertices", message: "Too few corners." }] };
  if (!ring.every((p) => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))) {
    return { ok: false, issues: [{ code: "invalid_coordinate", message: "Bad coordinate." }] };
  }
  return { ok: true, issues: [], geometry: { type: "Polygon", coordinates: [ring.map((p) => [p[0], p[1]])] } };
}

const farm: Farm = { id: "farm-1", name: "Test Farm", createdAt: "2026-01-01T00:00:00.000Z", updatedAt: "2026-01-01T00:00:00.000Z" };
const field: Field = {
  id: "field-1",
  farmId: farm.id,
  name: "North plot",
  landClass: "orchard",
  crop: "potatoes",
  plantingDate: "2026-04-15",
  irrigation: "drip",
  notes: "synthetic",
  boundary: { geometry: SQUARE, crs: "EPSG:4326", source: "drawn" },
  createdAt: "2026-01-02T00:00:00.000Z",
  updatedAt: "2026-01-03T00:00:00.000Z",
  schemaVersion: 1,
};

function importError(fn: () => unknown): GeoJsonImportErrorCode {
  try {
    fn();
  } catch (e) {
    expect(e).toBeInstanceOf(GeoJsonImportError);
    return (e as GeoJsonImportError).code;
  }
  throw new Error("expected GeoJsonImportError");
}

const fc = (features: unknown[], extra: Record<string, unknown> = {}) =>
  JSON.stringify({ type: "FeatureCollection", features, ...extra });
const feature = (geometry: unknown, properties: Record<string, unknown> = {}) => ({ type: "Feature", geometry, properties });

describe("fieldsToFeatureCollection", () => {
  it("produces an RFC 7946 FeatureCollection without crs", () => {
    const out = fieldsToFeatureCollection([field], [farm], { exportedAt: new Date("2026-12-18T10:00:00Z") });
    expect(out.type).toBe("FeatureCollection");
    expect("crs" in out).toBe(false);
    expect(out.dala).toMatchObject({ schema: EXPORT_SCHEMA, exportedAt: "2026-12-18T10:00:00.000Z", derivedProperties: [] });
    const f = out.features[0];
    expect(f).toMatchObject({ type: "Feature", id: "field-1", geometry: SQUARE });
    expect(f.properties).toEqual({
      id: "field-1",
      name: "North plot",
      farm: "Test Farm",
      farmId: "farm-1",
      landClass: "orchard",
      crop: "potatoes",
      plantingDate: "2026-04-15",
      irrigation: "drip",
      notes: "synthetic",
      createdAt: field.createdAt,
      updatedAt: field.updatedAt,
    });
  });

  it("adds derived measurements only when a measure function is injected", () => {
    const measure = vi.fn(() => ({ areaHa: 1.234567, perimeterM: 444.444 }));
    const out = fieldsToFeatureCollection([field], [farm], { measure });
    expect(measure).toHaveBeenCalledWith(SQUARE);
    expect(out.features[0].properties).toMatchObject({ area_ha: 1.2346, perimeter_m: 444.4 });
    expect(out.dala.derivedProperties).toEqual(["area_ha", "perimeter_m"]);
  });

  it("uses null farm name for unknown farms", () => {
    expect(fieldsToFeatureCollection([field], []).features[0].properties.farm).toBeNull();
  });
});

describe("exportFileName", () => {
  it("formats the local date", () => {
    expect(exportFileName("dala-fields", new Date(2026, 11, 18, 23, 30))).toBe("dala-fields-2026-12-18.geojson");
    expect(exportFileName("My Fields!", new Date(2026, 0, 5))).toBe("my-fields-2026-01-05.geojson");
  });
});

describe("parseGeoJsonImport", () => {
  it("round-trips export → import preserving geometry and attributes", () => {
    const text = JSON.stringify(fieldsToFeatureCollection([field], [farm], { measure: () => ({ areaHa: 1, perimeterM: 2 }) }));
    const res = parseGeoJsonImport(text, { validate });
    expect(res.rejected).toEqual([]);
    expect(res.warnings).toEqual([]);
    expect(res.candidates).toHaveLength(1);
    const c = res.candidates[0];
    expect(c.geometry).toEqual(SQUARE);
    expect(c.name).toBe("North plot");
    expect(c.properties).toEqual({
      farm: "Test Farm",
      landClass: "orchard",
      crop: "potatoes",
      plantingDate: "2026-04-15",
      irrigation: "drip",
      notes: "synthetic",
    });
  });

  it("calls the validator and uses its normalised geometry", () => {
    const normalised: PolygonGeometry = { type: "Polygon", coordinates: [[[9, 9], [9, 8], [8, 8], [9, 9]]] };
    const v = vi.fn((): ValidationResult => ({ ok: true, issues: [], geometry: normalised }));
    const res = parseGeoJsonImport(JSON.stringify(SQUARE), { validate: v });
    expect(v).toHaveBeenCalledOnce();
    expect(res.candidates[0].geometry).toBe(normalised);
  });

  it("accepts a single Feature and a bare Polygon", () => {
    expect(parseGeoJsonImport(JSON.stringify(feature(SQUARE, { name: "One" })), { validate }).candidates[0].name).toBe("One");
    const bare = parseGeoJsonImport(JSON.stringify(SQUARE), { validate });
    expect(bare.candidates).toHaveLength(1);
    expect(bare.candidates[0].name).toBeUndefined();
  });

  it("maps alternative property names, labels and case; drops unknown enum values with a warning", () => {
    const res = parseGeoJsonImport(
      fc([feature(SQUARE, { Field_Name: "Alt", CROP: "Wheat", land_class: "Pasture", irrigation: "soaker", planting_date: "April" })]),
      { validate },
    );
    const c = res.candidates[0];
    expect(c.name).toBe("Alt");
    expect(c.properties).toEqual({ crop: "wheat", landClass: "pasture" });
    expect(c.raw.irrigation).toBe("soaker");
    expect(res.warnings.join("\n")).toMatch(/irrigation "soaker"/);
    expect(res.warnings.join("\n")).toMatch(/planting date "April"/);
  });

  it("splits a MultiPolygon into one candidate per part with a warning", () => {
    const shifted = SQUARE.coordinates[0].map(([x, y]) => [x + 1, y]);
    const multi = { type: "MultiPolygon", coordinates: [SQUARE.coordinates, [shifted]] };
    const res = parseGeoJsonImport(fc([feature(multi, { name: "Split", crop: "rice" })]), { validate });
    expect(res.candidates.map((c) => c.name)).toEqual(["Split (part 1)", "Split (part 2)"]);
    expect(res.candidates[1].geometry.coordinates[0][0]).toEqual([1, 0]);
    expect(res.candidates.every((c) => c.properties.crop === "rice")).toBe(true);
    expect(res.warnings.some((w) => /MultiPolygon with 2 parts/.test(w))).toBe(true);
  });

  it("takes only polygons from a GeometryCollection", () => {
    const gc = { type: "GeometryCollection", geometries: [SQUARE, { type: "Point", coordinates: [0, 0] }] };
    const res = parseGeoJsonImport(JSON.stringify(gc), { validate });
    expect(res.candidates).toHaveLength(1);
    expect(res.warnings.some((w) => /non-polygon/.test(w))).toBe(true);
    const none = parseGeoJsonImport(JSON.stringify({ type: "GeometryCollection", geometries: [] }), { validate });
    expect(none.rejected[0].reasons[0]).toMatch(/no polygons/);
  });

  it("rejects non-polygon features individually and keeps the rest", () => {
    const res = parseGeoJsonImport(
      fc([
        feature({ type: "Point", coordinates: [0, 0] }, { name: "Well" }),
        feature(SQUARE, { name: "Good" }),
        feature({ type: "LineString", coordinates: [[0, 0], [1, 1]] }),
        feature(null),
        { type: "NotAFeature" },
      ]),
      { validate },
    );
    expect(res.candidates.map((c) => c.name)).toEqual(["Good"]);
    expect(res.rejected.map((r) => r.index)).toEqual([0, 2, 3, 4]);
    expect(res.rejected[0]).toMatchObject({ name: "Well" });
    expect(res.rejected[0].reasons[0]).toMatch(/point.*Only polygons/);
    expect(res.rejected[1].reasons[0]).toMatch(/line/);
    expect(res.rejected[2].reasons[0]).toMatch(/no geometry/);
  });

  it("reports validator failures as rejections", () => {
    const tri = { type: "Polygon", coordinates: [[[0, 0], [1, 1], [0, 0]]] };
    const res = parseGeoJsonImport(fc([feature(tri, { name: "Tiny" })]), { validate });
    expect(res.rejected).toEqual([{ index: 0, name: "Tiny", reasons: ["Too few corners."] }]);
  });

  it("drops Z values with a warning", () => {
    const z = { type: "Polygon", coordinates: [SQUARE.coordinates[0].map(([x, y]) => [x, y, 812.5])] };
    const res = parseGeoJsonImport(JSON.stringify(z), { validate });
    expect(res.candidates[0].geometry).toEqual(SQUARE);
    expect(res.warnings.some((w) => /Height \(Z\)/.test(w))).toBe(true);
  });

  it("warns (but does not swap) when coordinates look like [lat, lon] in Kyrgyzstan", () => {
    // Synthetic square written lat-first: 42.0 N, 74.0 E.
    const swapped = { type: "Polygon", coordinates: [[[42, 74], [42.001, 74], [42.001, 74.001], [42, 74.001], [42, 74]]] };
    const res = parseGeoJsonImport(JSON.stringify(swapped), { validate });
    expect(res.candidates[0].geometry.coordinates[0][0]).toEqual([42, 74]);
    expect(res.warnings.some((w) => /\[latitude, longitude\]/.test(w))).toBe(true);

    const correct = { type: "Polygon", coordinates: [[[74, 42], [74.001, 42], [74.001, 42.001], [74, 42.001], [74, 42]]] };
    expect(parseGeoJsonImport(JSON.stringify(correct), { validate }).warnings).toEqual([]);
  });

  describe("whole-file rejections", () => {
    it("invalid JSON", () => {
      expect(importError(() => parseGeoJsonImport("{not json", { validate }))).toBe("invalid_json");
    });

    it("too large", () => {
      const text = JSON.stringify(SQUARE);
      expect(importError(() => parseGeoJsonImport(text, { validate, maxBytes: 10 }))).toBe("too_large");
      expect(importError(() => parseGeoJsonImport(" ".repeat(5 * 1024 * 1024 + 1), { validate }))).toBe("too_large");
    });

    it("not GeoJSON", () => {
      expect(importError(() => parseGeoJsonImport("[1,2]", { validate }))).toBe("not_geojson");
      expect(importError(() => parseGeoJsonImport('{"type":"Topology"}', { validate }))).toBe("not_geojson");
      expect(importError(() => parseGeoJsonImport('{"type":"FeatureCollection"}', { validate }))).toBe("not_geojson");
    });

    it("non-WGS 84 crs, with an explanation", () => {
      const utm = fc([feature(SQUARE)], { crs: { type: "name", properties: { name: "urn:ogc:def:crs:EPSG::32643" } } });
      let message = "";
      try {
        parseGeoJsonImport(utm, { validate });
      } catch (e) {
        expect((e as GeoJsonImportError).code).toBe("unsupported_crs");
        message = (e as Error).message;
      }
      expect(message).toMatch(/WGS 84/);
      expect(message).toMatch(/32643/);
    });

    it("accepts legacy WGS 84 crs declarations", () => {
      for (const name of ["urn:ogc:def:crs:OGC:1.3:CRS84", "EPSG:4326", "urn:ogc:def:crs:EPSG::4326"]) {
        const res = parseGeoJsonImport(fc([feature(SQUARE)], { crs: { type: "name", properties: { name } } }), { validate });
        expect(res.candidates).toHaveLength(1);
      }
    });

    it("more than 500 features", () => {
      const many = fc(Array.from({ length: 501 }, () => feature(SQUARE)));
      expect(importError(() => parseGeoJsonImport(many, { validate }))).toBe("too_many_features");
      expect(parseGeoJsonImport(fc(Array.from({ length: 500 }, () => feature(SQUARE))), { validate }).candidates).toHaveLength(500);
    });
  });

  it("warns on an empty collection", () => {
    expect(parseGeoJsonImport(fc([]), { validate }).warnings).toEqual(["The file contains no features."]);
  });
});
