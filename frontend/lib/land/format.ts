/**
 * Human-readable formatting of field measurements in the interface language.
 * English uses en-US grouping ("1,234.5"); Russian and Kyrgyz use a decimal comma and a space
 * as the group separator ("1 234,5") with Cyrillic unit abbreviations (га, м², км).
 * Values are formatted for display only; never parse these strings back into numbers.
 * Coordinates always use a decimal point and N/E letters, so they can be copied into other tools.
 */
import type { LngLat } from "./types";

type FormatLocale = "en" | "ru" | "ky";
const TAG: Record<FormatLocale, string> = { en: "en-US", ru: "ru-RU", ky: "ru-RU" };
const UNITS: Record<FormatLocale, Record<"m2" | "ha" | "km2" | "acres" | "m" | "km", string>> = {
  en: { m2: "m²", ha: "ha", km2: "km²", acres: "acres", m: "m", km: "km" },
  ru: { m2: "м²", ha: "га", km2: "км²", acres: "акр.", m: "м", km: "км" },
  ky: { m2: "м²", ha: "га", km2: "км²", acres: "акр", m: "м", km: "км" },
};
let LOCALE: FormatLocale = "en";
/** Set by the i18n store when the interface language changes. */
export function setFormatLocale(l: FormatLocale) {
  LOCALE = l;
}
export function getFormatLocale(): FormatLocale {
  return LOCALE;
}
const u = (k: keyof (typeof UNITS)["en"]) => UNITS[LOCALE][k];

export type AreaUnit = "ha" | "m2" | "km2" | "acres";

const SQUARE_METRES_PER_ACRE = 4046.8564224; // international acre, exact

// Kyrgyz uses ru-RU number rules: ICU number data for "ky" is thin on some engines, and the
// conventions (comma decimal, space grouping) are the same.
export const fmt = (v: number, maxDecimals: number, minDecimals = maxDecimals) =>
  v.toLocaleString(TAG[LOCALE], { minimumFractionDigits: minDecimals, maximumFractionDigits: maxDecimals });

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
      return `${fmt(m2, 0)} ${u("m2")}`;
    case "ha":
      return `${fmt(m2 / 1e4, 2)} ${u("ha")}`;
    case "km2": {
      const v = m2 / 1e6;
      return `${fmt(v, decimalsFor(v, 2), 2)} ${u("km2")}`;
    }
    case "acres":
      return `${fmt(m2 / SQUARE_METRES_PER_ACRE, 2)} ${u("acres")}`;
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
  if (a < 10) return `${fmt(m, 1)} ${u("m")}`;
  // Round first so 999.6 m shows as "1.00 km" rather than "1,000 m".
  if (Math.round(a) < 1000) return `${fmt(m, 0)} ${u("m")}`;
  return `${fmt(m / 1000, 2)} ${u("km")}`;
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
