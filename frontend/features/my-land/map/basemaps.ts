/**
 * Basemap registry for the My Land map.
 *
 * The map runs ONE style that this module family controls (see LandMap.tsx). A basemap is a
 * swappable group of sources + layers inside that style, so switching basemaps never calls
 * `map.setStyle()` and never disturbs the Terra Draw layers or the field layers above it.
 *
 * Two kinds of basemap are supported:
 *  - "raster": an XYZ tile template (added as a raster source + raster layer)
 *  - "style":  a full MapLibre style document whose sources/layers are merged in (prefixed) on first use
 *
 * Adding a keyed high-resolution provider later: set NEXT_PUBLIC_LAND_HIRES_TILES (an XYZ template,
 * key included by the provider's own rules), NEXT_PUBLIC_LAND_HIRES_ATTRIBUTION (HTML) and optionally
 * NEXT_PUBLIC_LAND_HIRES_MAXZOOM. When set, it replaces the satellite raster; nothing keyed ships today.
 */

export type BasemapId = "satellite" | "standard";

export interface RasterBasemap {
  kind: "raster";
  id: BasemapId;
  label: string;
  /** XYZ template(s). Note EOX WMTS uses {z}/{y}/{x}. */
  tiles: string[];
  tileSize: number;
  minzoom: number;
  /** Highest zoom the provider has real data for; the map overzooms (upsamples) above it. */
  maxzoom: number;
  /** HTML shown by the MapLibre AttributionControl. Must stay linked and legible. */
  attribution: string;
  licence: string;
  /** Optional transparent labels overlay drawn on top of the imagery (off by default). */
  labels?: Omit<RasterBasemap, "kind" | "id" | "label" | "labels" | "licence"> & { licence: string };
}

export interface StyleBasemap {
  kind: "style";
  id: BasemapId;
  label: string;
  styleUrl: string;
  /** Overrides the attribution of every source in the merged style (the provider's credit line). */
  attribution: string;
  licence: string;
}

export type Basemap = RasterBasemap | StyleBasemap;

/* ───────────────────────────── providers ───────────────────────────── */

/**
 * EOX Sentinel-2 cloudless 2025 (Web Mercator). checked in a real browser on 2026-12-18 (WMTS capabilities + tile fetch):
 * XYZ jpg, 256 px, CORS *, native ~10 m → real data to z14, upsampled above.
 * Licence CC BY-NC-SA 4.0 — NON-COMMERCIAL use only.
 */
export const EOX_S2_CLOUDLESS: RasterBasemap = {
  kind: "raster",
  id: "satellite",
  label: "Satellite",
  tiles: ["https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/g/{z}/{y}/{x}.jpg"],
  tileSize: 256,
  minzoom: 0,
  maxzoom: 14,
  attribution:
    '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless – https://s2maps.eu</a> by ' +
    '<a href="https://eox.at" target="_blank" rel="noopener">EOX IT Services GmbH</a> ' +
    "(Contains modified Copernicus Sentinel data 2025), " +
    '<a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noopener">CC BY-NC-SA 4.0</a>',
  licence: "CC BY-NC-SA 4.0 (non-commercial)",
  labels: {
    // Layer `overlay_bright_3857`, image/png, checked against the EOX WMTS capabilities and a real tile
    // fetch on 2026-12-18. Off by default (showLabels=false on satellite).
    tiles: ["https://tiles.maps.eox.at/wmts/1.0.0/overlay_bright_3857/default/g/{z}/{y}/{x}.png"],
    tileSize: 256,
    minzoom: 0,
    maxzoom: 16,
    attribution:
      '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>, ' +
      'overlay by <a href="https://eox.at" target="_blank" rel="noopener">EOX</a>',
    licence: "ODbL (OSM data)",
  },
};

/**
 * OpenFreeMap "liberty" vector style. Keyless. URL checked reachable from a real browser on 2026-12-18;
 * internal source/sprite/glyph URLs are read from the style at runtime.
 */
export const OPENFREEMAP_LIBERTY: StyleBasemap = {
  kind: "style",
  id: "standard",
  label: "Map",
  styleUrl: "https://tiles.openfreemap.org/styles/liberty",
  attribution:
    '<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> ' +
    '<a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">© OpenMapTiles</a> ' +
    'Data from <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
  licence: "OpenMapTiles (CC BY 4.0) / OSM data (ODbL)",
};

/**
 * Glyphs (fonts for symbol labels such as field names). Served by OpenFreeMap, keyless.
 * ASSUMED: the font stack "Noto Sans Regular" exists at this endpoint (it is what liberty uses).
 * When the liberty style is merged, its own `glyphs` URL replaces this one if it differs.
 */
export const GLYPHS_URL = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
export const LABEL_FONT = ["Noto Sans Regular"];

/* ───────────────────────────── optional keyed provider ───────────────────────────── */

function hiresFromEnv(): RasterBasemap | null {
  // Must be referenced literally so Next inlines them at build time.
  const tiles = process.env.NEXT_PUBLIC_LAND_HIRES_TILES;
  const attribution = process.env.NEXT_PUBLIC_LAND_HIRES_ATTRIBUTION;
  if (!tiles || !attribution) return null;
  const maxzoom = Number(process.env.NEXT_PUBLIC_LAND_HIRES_MAXZOOM ?? "19");
  return {
    kind: "raster",
    id: "satellite",
    label: "Satellite",
    tiles: [tiles],
    tileSize: 256,
    minzoom: 0,
    maxzoom: Number.isFinite(maxzoom) ? maxzoom : 19,
    attribution,
    licence: "See provider terms",
    labels: EOX_S2_CLOUDLESS.labels,
  };
}

/** Resolve the provider used for each basemap id. */
export function getBasemap(id: "satellite"): RasterBasemap;
export function getBasemap(id: "standard"): StyleBasemap;
export function getBasemap(id: BasemapId): Basemap;
export function getBasemap(id: BasemapId): Basemap {
  if (id === "satellite") return hiresFromEnv() ?? EOX_S2_CLOUDLESS;
  return OPENFREEMAP_LIBERTY;
}

/** Natural Earth admin boundaries shipped with the app (country, neighbours, oblasts). */
export const ADMIN_BOUNDARIES = {
  url: "/geo/vectors.json",
  attribution:
    'Boundaries: <a href="https://www.naturalearthdata.com" target="_blank" rel="noopener">Natural Earth</a> (indicative, not legal)',
};

/** Kyrgyzstan extent [west, south, east, north]. */
export const KG_BBOX: [number, number, number, number] = [69.2, 39.1, 80.3, 43.3];
