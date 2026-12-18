// Scene projection: equirectangular with cos(lat0) scaling, 1 unit = 1 degree of latitude.
export const BOUNDS = { W: 69.0, S: 39.0, E: 80.5, N: 43.5 };
export const LAT0 = 41.25;
export const KX = Math.cos((LAT0 * Math.PI) / 180);
export const CX = (BOUNDS.W + BOUNDS.E) / 2;
export const CZ = (BOUNDS.S + BOUNDS.N) / 2;
export const WIDTH = (BOUNDS.E - BOUNDS.W) * KX;
export const DEPTH = BOUNDS.N - BOUNDS.S;
// Real vertical scale is 1/111 km per unit; exaggerate ×3.2 so relief reads at country scale.
export const VSCALE = (1 / 111_000) * 3.2;

export const toScene = (lon: number, lat: number): [number, number] => [(lon - CX) * KX, -(lat - CZ)];
export const fromScene = (x: number, z: number): [number, number] => [x / KX + CX, -z + CZ];

export interface HeightField { w: number; h: number; data: Uint16Array }

/** Bilinear elevation (m) at lon/lat. */
export function sampleHeight(hf: HeightField, lon: number, lat: number): number {
  const u = ((lon - BOUNDS.W) / (BOUNDS.E - BOUNDS.W)) * (hf.w - 1);
  const v = ((BOUNDS.N - lat) / (BOUNDS.N - BOUNDS.S)) * (hf.h - 1);
  const x0 = Math.max(0, Math.min(hf.w - 2, Math.floor(u)));
  const y0 = Math.max(0, Math.min(hf.h - 2, Math.floor(v)));
  const fx = Math.min(1, Math.max(0, u - x0));
  const fy = Math.min(1, Math.max(0, v - y0));
  const d = hf.data, w = hf.w;
  const a = d[y0 * w + x0], b = d[y0 * w + x0 + 1], c = d[(y0 + 1) * w + x0], e = d[(y0 + 1) * w + x0 + 1];
  return a * (1 - fx) * (1 - fy) + b * fx * (1 - fy) + c * (1 - fx) * fy + e * fx * fy;
}

export type Ring = [number, number][];
export interface GeoFeature { type: "Feature"; properties: { kind: string; name: string; iso?: string; class?: string }; geometry: { type: string; coordinates: unknown } }
export interface Vectors { type: "FeatureCollection"; features: GeoFeature[] }
export interface Streams { min_area_km2: number; streams: { a: number; c: [number, number][] }[] }
export interface GeoMeta { bounds: number[]; mesh: [number, number]; texture: [number, number]; elevation_range_m: [number, number]; country_max_m: number; peaks: { name: string; lat: number; lon: number; dem_m: number }[]; cropland_share_of_country_pct: number; glacier_share_of_country_pct: number; attribution: string[] }

export function polygons(f: GeoFeature): Ring[][] {
  const g = f.geometry;
  if (g.type === "Polygon") return [g.coordinates as Ring[]];
  if (g.type === "MultiPolygon") return g.coordinates as Ring[][];
  return [];
}
export function lines(f: GeoFeature): Ring[] {
  const g = f.geometry;
  if (g.type === "LineString") return [g.coordinates as Ring];
  if (g.type === "MultiLineString") return g.coordinates as Ring[];
  return [];
}

function inRing(lon: number, lat: number, ring: Ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
export function contains(f: GeoFeature, lon: number, lat: number) {
  return polygons(f).some((poly) => inRing(lon, lat, poly[0]) && !poly.slice(1).some((h) => inRing(lon, lat, h)));
}

export function centroid(f: GeoFeature): [number, number] {
  // area-weighted centroid of the largest polygon
  let best: Ring | null = null, bestA = 0;
  for (const poly of polygons(f)) {
    const r = poly[0];
    let a = 0;
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) a += r[j][0] * r[i][1] - r[i][0] * r[j][1];
    if (Math.abs(a) > bestA) { bestA = Math.abs(a); best = r; }
  }
  if (!best) return [0, 0];
  let cx = 0, cy = 0, A = 0;
  for (let i = 0, j = best.length - 1; i < best.length; j = i++) {
    const k = best[j][0] * best[i][1] - best[i][0] * best[j][1];
    A += k; cx += (best[j][0] + best[i][0]) * k; cy += (best[j][1] + best[i][1]) * k;
  }
  return [cx / (3 * A), cy / (3 * A)];
}

let geoPromise: Promise<{ hf: HeightField; vectors: Vectors; streams: Streams; meta: GeoMeta }> | null = null;
export function loadGeo() {
  if (!geoPromise) {
    geoPromise = Promise.all([
      fetch("/geo/meta.json").then((r) => r.json() as Promise<GeoMeta>),
      fetch("/geo/height.bin").then((r) => r.arrayBuffer()),
      fetch("/geo/vectors.json").then((r) => r.json() as Promise<Vectors>),
      fetch("/geo/streams.json").then((r) => r.json() as Promise<Streams>),
    ]).then(([meta, buf, vectors, streams]) => ({ meta, vectors, streams, hf: { w: meta.mesh[0], h: meta.mesh[1], data: new Uint16Array(buf) } }));
  }
  return geoPromise;
}

// Oblast (Natural Earth) to electricity distribution area (ПЭС) used by the regional data.
export const REGION_TO_PES: Record<string, string> = {
  Bishkek: "Bishkek City",
  Chuy: "Chuy",
  Osh: "Osh service territory",
  "Jalal-Abad": "Jalal-Abad",
  Batken: "Batken",
  Talas: "Talas",
  Naryn: "Naryn",
  "Issyk-Kul": "Issyk-Kul",
};
