/**
 * Geodesic measurement and validation of field boundaries (My Land, Phase 1).
 *
 * All distances and areas are computed on the WGS 84 ellipsoid with GeographicLib
 * (C. F. F. Karney, "Algorithms for geodesics", J. Geodesy 87:43–55, 2013,
 * https://doi.org/10.1007/s00190-012-0578-z). Polygon edges are geodesics. Raw longitude /
 * latitude are never treated as Cartesian coordinates for area or length.
 *
 * The only planar computations on raw lon/lat are topological (ring orientation and edge
 * intersection tests). These are exact enough at field scale (edges of metres to a few km),
 * but they are NOT valid for rings that cross the antimeridian (±180°), which validation
 * rejects for that reason. See docs/MATHEMATICS.md, "Agricultural area calculations".
 */
import { Geodesic } from "geographiclib-geodesic";
import type { LngLat, PolygonGeometry, FieldMeasurement, ValidationIssue, ValidationResult } from "./types";

const geod = Geodesic.WGS84;

/** WGS 84 semi-major axis (m) and flattening, taken from the GeographicLib instance. */
const WGS84_A: number = geod.a;
const WGS84_F: number = geod.f;

/** International acre (1959 international yard and pound agreement): 4046.8564224 m² exactly. */
export const SQUARE_METRES_PER_ACRE = 4046.8564224;
/** Fields smaller than this are treated as degenerate. */
export const MIN_FIELD_AREA_M2 = 1;
/** Sanity limit for a single field: 10 000 km². */
export const MAX_FIELD_AREA_M2 = 10_000 * 1e6;
/** Coordinates are rounded to this many decimal places (1e-8° ≈ 1.1 mm of latitude). */
export const COORDINATE_DECIMALS = 8;
/** Most corners accepted for one field boundary (keeps the O(n²) intersection test fast). */
export const MAX_FIELD_VERTICES = 5000;

/* ─────────────────────────────── helpers ─────────────────────────────── */

const sameLngLat = (p: LngLat, q: LngLat) => p[0] === q[0] && p[1] === q[1];

/** Ring without its closing duplicate (works for open and closed rings). */
function openRing(ring: readonly LngLat[]): LngLat[] {
  const pts = ring.map((p) => [p[0], p[1]] as LngLat);
  while (pts.length > 1 && sameLngLat(pts[0], pts[pts.length - 1])) pts.pop();
  return pts;
}

/** Signed geodesic area (m², positive for counter-clockwise) and perimeter (m) of an open ring. */
function geodesicRing(pts: readonly LngLat[]): { area: number; perimeter: number } {
  const poly = geod.Polygon(false);
  for (const [lon, lat] of pts) poly.AddPoint(lat, lon);
  // reverse=false, sign=true: counter-clockwise rings give positive area, clockwise negative.
  const r = poly.Compute(false, true);
  return { area: r.area ?? 0, perimeter: r.perimeter };
}

/* ───────────── Lambert azimuthal equal-area projection (ellipsoidal) ─────────────
 * Snyder, "Map Projections — A Working Manual", USGS Professional Paper 1395 (1987),
 * pp. 187–190, eqs. (3-12), (24-2), (24-13…24-21), and (3-16) for the inverse latitude.
 * Being equal-area ON THE ELLIPSOID, planar areas in this projection equal true areas, so
 * the planar area-weighted centroid uses the correct weights.
 */
const E2 = WGS84_F * (2 - WGS84_F);
const E = Math.sqrt(E2);

/** Snyder (3-12): q(φ) = (1−e²)[sinφ/(1−e²sin²φ) − (1/2e)·ln((1−e sinφ)/(1+e sinφ))]. */
function qOf(sinPhi: number): number {
  const es = E * sinPhi;
  return (1 - E2) * (sinPhi / (1 - es * es) - (1 / (2 * E)) * Math.log((1 - es) / (1 + es)));
}
const QP = qOf(1);
/** Authalic radius R_q = a·sqrt(q_p/2) (≈ 6 371 007.18 m for WGS 84). */
export const AUTHALIC_RADIUS_M = WGS84_A * Math.sqrt(QP / 2);

interface Laea {
  forward(p: LngLat): [number, number];
  inverse(xy: [number, number]): LngLat;
}

/** Oblique ellipsoidal LAEA centred at (lon0, lat0), angles in degrees, output metres. */
export function lambertAzimuthalEqualArea(lon0: number, lat0: number): Laea {
  const d2r = Math.PI / 180;
  const phi1 = lat0 * d2r;
  const lam0 = lon0 * d2r;
  const beta1 = Math.asin(qOf(Math.sin(phi1)) / QP);
  const sb1 = Math.sin(beta1);
  const cb1 = Math.cos(beta1);
  const m1 = Math.cos(phi1) / Math.sqrt(1 - E2 * Math.sin(phi1) ** 2);
  const Rq = AUTHALIC_RADIUS_M;
  const D = (WGS84_A * m1) / (Rq * cb1);

  return {
    forward([lon, lat]) {
      const beta = Math.asin(Math.max(-1, Math.min(1, qOf(Math.sin(lat * d2r)) / QP)));
      const dl = lon * d2r - lam0;
      const sb = Math.sin(beta);
      const cb = Math.cos(beta);
      const B = Rq * Math.sqrt(2 / (1 + sb1 * sb + cb1 * cb * Math.cos(dl)));
      return [B * D * cb * Math.sin(dl), (B / D) * (cb1 * sb - sb1 * cb * Math.cos(dl))];
    },
    inverse([x, y]) {
      const rho = Math.hypot(x / D, D * y);
      if (rho === 0) return [lon0, lat0];
      const ce = 2 * Math.asin(Math.min(1, rho / (2 * Rq)));
      const sce = Math.sin(ce);
      const cce = Math.cos(ce);
      const q = QP * (cce * sb1 + (D * y * sce * cb1) / rho);
      const lam = lam0 + Math.atan2(x * sce, D * rho * cb1 * cce - D * D * y * sb1 * sce);
      // Snyder (3-16): fixed-point iteration for φ from q, starting at φ = asin(q/2).
      let phi = Math.asin(Math.max(-1, Math.min(1, q / 2)));
      for (let i = 0; i < 20; i++) {
        const s = Math.sin(phi);
        const es2 = 1 - E2 * s * s;
        const dphi =
          ((es2 * es2) / (2 * Math.cos(phi))) *
          (q / (1 - E2) - s / es2 + (1 / (2 * E)) * Math.log((1 - E * s) / (1 + E * s)));
        phi += dphi;
        if (Math.abs(dphi) < 1e-15) break;
      }
      return [lam / d2r, phi / d2r];
    },
  };
}

/* ─────────────────────────────── measurement ─────────────────────────────── */

/**
 * Area, perimeter, centroid and bounding box of a polygon's exterior ring on WGS 84.
 * Accepts open or closed rings in either orientation; area is always positive.
 * Holes, if present, are ignored (validation rejects them before this is called).
 */
export function measurePolygon(g: PolygonGeometry): FieldMeasurement {
  const pts = openRing(g.coordinates[0] ?? []);
  const empty: FieldMeasurement = {
    areaM2: 0,
    areaHa: 0,
    areaKm2: 0,
    areaAcres: 0,
    perimeterM: 0,
    centroid: [NaN, NaN],
    bbox: [NaN, NaN, NaN, NaN],
    vertexCount: pts.length,
  };
  if (pts.length === 0) return empty;

  let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
  for (const [lon, lat] of pts) {
    w = Math.min(w, lon); e = Math.max(e, lon);
    s = Math.min(s, lat); n = Math.max(n, lat);
  }
  const bbox: [number, number, number, number] = [w, s, e, n];

  const { area, perimeter } = pts.length >= 2 ? geodesicRing(pts) : { area: 0, perimeter: 0 };
  const areaM2 = Math.abs(area);

  return {
    areaM2,
    areaHa: areaM2 / 1e4,
    areaKm2: areaM2 / 1e6,
    areaAcres: areaM2 / SQUARE_METRES_PER_ACRE,
    perimeterM: perimeter,
    centroid: centroidOf(pts, bbox),
    bbox,
    vertexCount: pts.length,
  };
}

/**
 * Area-weighted centroid: project to an ellipsoidal Lambert azimuthal equal-area plane centred
 * on the bbox centre, apply the planar polygon-centroid (shoelace) formula, project back.
 * Falls back to the vertex mean for degenerate (zero-area) rings.
 */
function centroidOf(pts: readonly LngLat[], bbox: [number, number, number, number]): LngLat {
  const lon0 = (bbox[0] + bbox[2]) / 2;
  const lat0 = (bbox[1] + bbox[3]) / 2;
  const proj = lambertAzimuthalEqualArea(lon0, lat0);
  const xy = pts.map((p) => proj.forward(p));
  let a2 = 0, cx = 0, cy = 0;
  for (let i = 0; i < xy.length; i++) {
    const [x0, y0] = xy[i];
    const [x1, y1] = xy[(i + 1) % xy.length];
    const cr = x0 * y1 - x1 * y0;
    a2 += cr;
    cx += (x0 + x1) * cr;
    cy += (y0 + y1) * cr;
  }
  let c: [number, number];
  if (Math.abs(a2) > 1e-9) {
    c = [cx / (3 * a2), cy / (3 * a2)];
  } else {
    c = [xy.reduce((t, p) => t + p[0], 0) / xy.length, xy.reduce((t, p) => t + p[1], 0) / xy.length];
  }
  const [lon, lat] = proj.inverse(c);
  return [roundCoord(lon), roundCoord(lat)];
}

/** Planar area of a ring in the ellipsoidal LAEA projection (m²); used to cross-check. */
export function laeaRingArea(ring: readonly LngLat[]): number {
  const pts = openRing(ring);
  const lons = pts.map((p) => p[0]);
  const lats = pts.map((p) => p[1]);
  const proj = lambertAzimuthalEqualArea(
    (Math.min(...lons) + Math.max(...lons)) / 2,
    (Math.min(...lats) + Math.max(...lats)) / 2,
  );
  const xy = pts.map((p) => proj.forward(p));
  let a2 = 0;
  for (let i = 0; i < xy.length; i++) {
    const [x0, y0] = xy[i];
    const [x1, y1] = xy[(i + 1) % xy.length];
    a2 += x0 * y1 - x1 * y0;
  }
  return Math.abs(a2) / 2;
}

/** Geodesic length (m) of a polyline on WGS 84, e.g. a boundary that is still being drawn. */
export function measureLine(coords: LngLat[]): number {
  let total = 0;
  for (let i = 1; i < coords.length; i++) {
    const [lon1, lat1] = coords[i - 1];
    const [lon2, lat2] = coords[i];
    total += geod.Inverse(lat1, lon1, lat2, lon2, Geodesic.DISTANCE).s12 ?? 0;
  }
  return total;
}

/* ─────────────────────────────── validation ─────────────────────────────── */

function roundCoord(v: number): number {
  const r = Math.round(v * 1e8) / 1e8;
  return r === 0 ? 0 : r; // normalise -0
}

const fail = (...issues: ValidationIssue[]): ValidationResult => ({ ok: false, issues });

/** Twice the signed planar area in lon/lat degrees (orientation test only, never a measurement). */
function signedPlanar2(pts: readonly LngLat[]): number {
  let s = 0;
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i];
    const q = pts[(i + 1) % pts.length];
    s += p[0] * q[1] - q[0] * p[1];
  }
  return s;
}

/** Relative collinearity tolerance: |cross| ≤ TOL·|u|·|v| means sin(angle) ≤ 1e-10. */
const COLLINEAR_TOL = 1e-10;

function orient(a: LngLat, b: LngLat, c: LngLat): number {
  const ux = b[0] - a[0], uy = b[1] - a[1];
  const vx = c[0] - a[0], vy = c[1] - a[1];
  const cr = ux * vy - uy * vx;
  if (Math.abs(cr) <= COLLINEAR_TOL * Math.hypot(ux, uy) * Math.hypot(vx, vy)) return 0;
  return cr > 0 ? 1 : -1;
}

/** c is collinear with segment ab and lies within its bounding box (inclusive). */
function onSegment(a: LngLat, b: LngLat, c: LngLat): boolean {
  return (
    Math.min(a[0], b[0]) <= c[0] && c[0] <= Math.max(a[0], b[0]) &&
    Math.min(a[1], b[1]) <= c[1] && c[1] <= Math.max(a[1], b[1])
  );
}

/** Closed-segment intersection, including touching endpoints and collinear overlap. */
function segmentsIntersect(p1: LngLat, p2: LngLat, q1: LngLat, q2: LngLat): boolean {
  const d1 = orient(q1, q2, p1);
  const d2 = orient(q1, q2, p2);
  const d3 = orient(p1, p2, q1);
  const d4 = orient(p1, p2, q2);
  if (d1 * d2 < 0 && d3 * d4 < 0) return true;
  if (d1 === 0 && onSegment(q1, q2, p1)) return true;
  if (d2 === 0 && onSegment(q1, q2, p2)) return true;
  if (d3 === 0 && onSegment(p1, p2, q1)) return true;
  if (d4 === 0 && onSegment(p1, p2, q2)) return true;
  return false;
}

/**
 * Whether the (open) ring's edges intersect anywhere other than at the shared vertex of
 * consecutive edges. Detects proper crossings (bow-ties), a vertex touching another edge,
 * collinear overlaps and spikes (an edge doubling back over the previous one).
 * Planar in lon/lat: valid for field-scale rings that do not cross the antimeridian.
 * Sweep over edges sorted by min longitude; O(n log n + k) typical, O(n²) worst case.
 */
export function hasSelfIntersection(pts: readonly LngLat[]): boolean {
  const n = pts.length;
  if (n < 3) return false;
  const edges = Array.from({ length: n }, (_, i) => {
    const a = pts[i];
    const b = pts[(i + 1) % n];
    return { i, a, b, minX: Math.min(a[0], b[0]), maxX: Math.max(a[0], b[0]) };
  });
  // Adjacent edges (i, i+1) share vertex i+1: they only conflict if they fold back on each other.
  for (let i = 0; i < n; i++) {
    const a = pts[i], b = pts[(i + 1) % n], c = pts[(i + 2) % n];
    if (orient(a, b, c) === 0) {
      const dot = (a[0] - b[0]) * (c[0] - b[0]) + (a[1] - b[1]) * (c[1] - b[1]);
      if (dot > 0) return true; // c goes back along b→a: spike / overlap
    }
  }
  if (n === 3) return false;
  edges.sort((e1, e2) => e1.minX - e2.minX);
  for (let s = 0; s < n; s++) {
    const e1 = edges[s];
    for (let t = s + 1; t < n && edges[t].minX <= e1.maxX; t++) {
      const e2 = edges[t];
      const gap = Math.abs(e1.i - e2.i);
      if (gap === 1 || gap === n - 1) continue; // adjacent, handled above
      if (segmentsIntersect(e1.a, e1.b, e2.a, e2.b)) return true;
    }
  }
  return false;
}

function extractPolygon(input: unknown): { coords: unknown } | ValidationIssue {
  if (input === null || input === undefined) {
    return { code: "empty", message: "No boundary was provided. Draw or import a field outline." };
  }
  if (typeof input !== "object") {
    return { code: "not_polygon", message: "The boundary must be a GeoJSON Polygon." };
  }
  let g = input as { type?: unknown; geometry?: unknown; coordinates?: unknown };
  if (g.type === "Feature") {
    if (g.geometry === null || g.geometry === undefined) {
      return { code: "empty", message: "The GeoJSON Feature has no geometry. Draw or import a field outline." };
    }
    g = g.geometry as typeof g;
    if (typeof g !== "object") return { code: "not_polygon", message: "The boundary must be a GeoJSON Polygon." };
  }
  if (g.type !== "Polygon") {
    const kind = typeof g.type === "string" ? ` (got ${g.type})` : "";
    return {
      code: "not_polygon",
      message: `The boundary must be a single GeoJSON Polygon${kind}. Multi-part shapes, lines and points are not supported.`,
    };
  }
  if (!Array.isArray(g.coordinates) || g.coordinates.length === 0) {
    return { code: "empty", message: "The polygon has no coordinates. Draw or import a field outline." };
  }
  return { coords: g.coordinates };
}

/**
 * Validate and normalise a field boundary. Accepts a GeoJSON Polygon or a Feature wrapping one.
 *
 * Normalisation: drop altitude, round to 8 decimals, remove consecutive duplicates, close the
 * ring, orient the exterior counter-clockwise (RFC 7946 §3.1.6).
 */
export function validateBoundary(input: unknown): ValidationResult {
  const extracted = extractPolygon(input);
  if ("code" in extracted) return fail(extracted);
  const rings = extracted.coords as unknown[];

  if (rings.length > 1) {
    return fail({
      code: "holes_not_supported",
      message: "The boundary has holes (inner rings). Fields with holes are not supported yet; use the outer boundary only.",
    });
  }
  const ring = rings[0];
  if (!Array.isArray(ring) || ring.length === 0) {
    return fail({ code: "empty", message: "The polygon has no coordinates. Draw or import a field outline." });
  }

  // 1. Coordinates: numeric, finite, in range.
  const raw: LngLat[] = [];
  for (let i = 0; i < ring.length; i++) {
    const p = ring[i];
    if (!Array.isArray(p) || p.length < 2 || typeof p[0] !== "number" || typeof p[1] !== "number" ||
        !Number.isFinite(p[0]) || !Number.isFinite(p[1])) {
      return fail({
        code: "invalid_coordinate",
        message: `Point ${i + 1} is not a valid coordinate. Each point needs a numeric longitude and latitude.`,
      });
    }
    const [lon, lat] = p as [number, number];
    if (lon < -180 || lon > 180 || lat < -90 || lat > 90) {
      return fail({
        code: "out_of_range",
        message: `Point ${i + 1} is outside the valid range (longitude ${lon}, latitude ${lat}). Longitude must be between −180 and 180 and latitude between −90 and 90.`,
      });
    }
    raw.push([roundCoord(lon), roundCoord(lat)]);
  }

  // 2. Normalise: drop consecutive duplicates and the closing duplicate.
  const pts: LngLat[] = [];
  for (const p of raw) if (pts.length === 0 || !sameLngLat(pts[pts.length - 1], p)) pts.push(p);
  while (pts.length > 1 && sameLngLat(pts[0], pts[pts.length - 1])) pts.pop();

  const distinct = new Set(pts.map((p) => `${p[0]},${p[1]}`));
  if (distinct.size < 3) {
    return fail({
      code: "too_few_vertices",
      message: `A field boundary needs at least 3 distinct points; this one has ${distinct.size}.`,
    });
  }

  // Cap complexity: the self-intersection test is O(n²). Real field outlines have tens to a few
  // hundred corners; GPS-traced ones can have a few thousand.
  if (pts.length > MAX_FIELD_VERTICES) {
    return fail({
      code: "too_large",
      message: `The boundary has ${pts.length.toLocaleString("en-US")} points; at most ${MAX_FIELD_VERTICES.toLocaleString("en-US")} are supported. Simplify the outline and try again.`,
    });
  }

  // 3. Antimeridian / hemisphere-sized extents (planar topology tests below would be wrong).
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i], b = pts[(i + 1) % pts.length];
    if (Math.abs(a[0] - b[0]) > 180) {
      return fail({
        code: "out_of_range",
        message: "The boundary crosses the 180° meridian (antimeridian), which is not supported.",
      });
    }
  }
  const lons = pts.map((p) => p[0]);
  if (Math.max(...lons) - Math.min(...lons) > 180) {
    return fail({ code: "too_large", message: "The boundary spans more than 180° of longitude, far larger than any field." });
  }

  const issues: ValidationIssue[] = [];

  // 4. Repeated (non-consecutive) vertices.
  if (distinct.size !== pts.length) {
    issues.push({
      code: "duplicate_points",
      message: "The boundary passes through the same point more than once. Remove the repeated point so the outline is a simple loop.",
    });
  }

  // 5. Degenerate: every vertex on one line (would otherwise look like a fold-back spike).
  const allCollinear = pts.every((p, i) => i < 2 || orient(pts[0], pts[1], p) === 0);
  if (allCollinear) {
    issues.push({
      code: "zero_area",
      message: "The boundary encloses no area: all of its points lie on one line.",
    });
  } else if (issues.length === 0 && hasSelfIntersection(pts)) {
    // 6. Self-intersection (skipped when a repeated vertex already explains it). Checked before
    // area because the signed area of a self-intersecting ring is meaningless (a symmetric
    // bow-tie has zero net area).
    issues.push({
      code: "self_intersection",
      message: "The boundary crosses or touches itself. Move the points so that the edges do not cross.",
    });
  }

  // 7. Area on the ellipsoid: too small or implausibly large for one field.
  if (issues.length === 0) {
    const areaM2 = Math.abs(geodesicRing(pts).area);
    if (areaM2 < MIN_FIELD_AREA_M2) {
      issues.push({
        code: "zero_area",
        message: "The boundary encloses almost no area (less than 1 m²). Check that the points are not all in the same place.",
      });
    } else if (areaM2 > MAX_FIELD_AREA_M2) {
      issues.push({
        code: "too_large",
        message: `The boundary encloses about ${Math.round(areaM2 / 1e6).toLocaleString("en-US")} km², more than the 10,000 km² limit for a single field.`,
      });
    }
  }

  if (issues.length > 0) return { ok: false, issues };

  if (signedPlanar2(pts) < 0) pts.reverse();
  pts.push([pts[0][0], pts[0][1]]);
  return { ok: true, issues: [], geometry: { type: "Polygon", coordinates: [pts] } };
}
