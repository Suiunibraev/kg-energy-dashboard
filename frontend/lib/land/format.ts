/**
 * Human-readable formatting of field measurements (en-US digit grouping).
 * Values are formatted for display only; never parse these strings back into numbers.
 */
import type { LngLat } from "./types";

export type AreaUnit = "ha" | "m2" | "km2" | "acres";

const SQUARE_METRES_PER_ACRE = 4046.8564224; // international acre, exact

const fmt = (v: number, maxDecimals: number, minDecimals = maxDecimals) =>
  v.toLocaleString("en-US", { minimumFractionDigits: minDecimals, maximumFractionDigits: maxDecimals });

const DASH = "—";

/** Decimals that give ~4 significant digits for small values, fewer as values grow. */
function decimalsFor(v: number, base: number): number {
  const a = Math.abs(v);
  if (a === 0 || a >= 1) return base;
  // ~3 significant digits, e.g. 0.0123 km² → 4 decimals → "0.0123"
  return Math.min(6, Math.max(base, 2 - Math.floor(Math.log10(a))));
}

/**
 * Format an area given in square metres in the requested unit.
 * ha: 2 decimals ("12.35 ha"); m²: whole numbers ("1,234 m²"); km²: 2 decimals, more for
 * values below 1 km² (~3 significant digits); acres: 2 decimals ("30.52 acres").
 */
export function formatArea(m2: number, unit: AreaUnit): string {
  if (!Number.isFinite(m2)) return DASH;
  switch (unit) {
    case "m2":
      return `${fmt(m2, 0)} m²`;
    case "ha":
      return `${fmt(m2 / 1e4, 2)} ha`;
    case "km2": {
      const v = m2 / 1e6;
      return `${fmt(v, decimalsFor(v, 2), 2)} km²`;
    }
    case "acres":
      return `${fmt(m2 / SQUARE_METRES_PER_ACRE, 2)} acres`;
  }
}

/** Square metres below 1 ha, hectares otherwise. */
export function formatAreaAuto(m2: number): string {
  if (!Number.isFinite(m2)) return DASH;
  return Math.abs(m2) < 1e4 ? formatArea(m2, "m2") : formatArea(m2, "ha");
}

/** Metres (whole, or 1 decimal below 10 m) below 1000 m; kilometres with 2 decimals above. */
export function formatLength(m: number): string {
  if (!Number.isFinite(m)) return DASH;
  const a = Math.abs(m);
  if (a < 10) return `${fmt(m, 1)} m`;
  // Round first so 999.6 m shows as "1.00 km" rather than "1,000 m".
  if (Math.round(a) < 1000) return `${fmt(m, 0)} m`;
  return `${fmt(m / 1000, 2)} km`;
}

/** Degrees, minutes, seconds (1 decimal) with carry handled so seconds never read 60.0. */
function toDms(value: number): string {
  const tenths = Math.round(Math.abs(value) * 36000); // tenths of an arc-second
  const d = Math.floor(tenths / 36000);
  const m = Math.floor((tenths % 36000) / 600);
  const s = (tenths % 600) / 10;
  return `${d}°${String(m).padStart(2, "0")}′${s.toFixed(1).padStart(4, "0")}″`;
}

/**
 * Format a [lon, lat] position latitude-first, as people read coordinates.
 * decimal: "42.87461° N, 74.59012° E" (5 decimals ≈ 1 m); dms: "42°52′28.6″ N, 74°35′24.4″ E".
 */
export function formatLngLat([lon, lat]: LngLat, style: "decimal" | "dms" = "decimal"): string {
  if (!Number.isFinite(lon) || !Number.isFinite(lat)) return DASH;
  const ns = lat < 0 ? "S" : "N";
  const ew = lon < 0 ? "W" : "E";
  if (style === "dms") return `${toDms(lat)} ${ns}, ${toDms(lon)} ${ew}`;
  // Avoid "-0.00000" style output: hemisphere letter carries the sign.
  return `${Math.abs(lat).toFixed(5)}° ${ns}, ${Math.abs(lon).toFixed(5)}° ${ew}`;
}
