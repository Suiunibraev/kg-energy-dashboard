/**
 * Pure builders for what leaves the device. Only geometry, dates and agronomic numbers are sent;
 * never field names, notes, farm names or local ids. Weather and soil get a point rounded to
 * 0.01 degree (about 1 km), never the boundary.
 */
import type { Field, LngLat, PolygonGeometry } from "../types";
import type { AnalysisInputs, ModelCrop, ObservationRequest, SoilLayerIn, WeatherResponse } from "./types";
import { MODEL_CROPS } from "./types";

/** Engine whose saved results this page may show again. Must equal the backend's ENGINE_VERSION (backend/tests/test_schema_contract.py). */
export const ANALYSIS_MODEL_VERSION = "dala-fa-0.2.1";
/** The only water-balance response version this page can display (must match backend PLAN_SCHEMA). */
export const BALANCE_SCHEMA = "dala.waterbalance.v2";

export function boundaryOnly(field: Pick<Field, "boundary">): PolygonGeometry {
  // copy coordinates only: the request carries nothing else from the field record
  return { type: "Polygon", coordinates: field.boundary.geometry.coordinates.map((ring) => ring.map(([x, y]) => [x, y] as LngLat)) };
}

export function observationRequest(field: Pick<Field, "boundary">, from: string, to: string, maxScenes = 6, layers = true): ObservationRequest {
  return { schema: "dala.analysis.request.v1", boundary: boundaryOnly(field), from, to, maxScenes, layers };
}

export function coarsePoint([lon, lat]: LngLat, step = 0.01): { lat: number; lon: number } {
  const r = (v: number) => Math.round(Math.round(v / step) * step * 1e4) / 1e4;
  return { lat: r(lat), lon: r(lon) };
}

/** Phase 1 crop list -> FAO-56 model crop, or a reason why the model does not apply. */
export function modelCropFor(crop: Field["crop"]): { crop: ModelCrop | null; reason?: string; needsChoice?: boolean } {
  switch (crop) {
    case "maize":
      return { crop: "maize" };
    case "potatoes":
      return { crop: "potato" };
    case "wheat":
      return { crop: null, needsChoice: true, reason: "Choose spring wheat. Winter wheat needs a dormancy model that is not available yet." };
    case "rice":
      return { crop: null, reason: "Flooded rice needs a ponded-water model, which is not available." };
    case "alfalfa":
      return { crop: null, reason: "Alfalfa needs a model of cutting cycles, which is not available." };
    default:
      return { crop: null, reason: "No crop water parameters are available for this crop yet." };
  }
}

export function defaultInputs(field: Pick<Field, "crop" | "plantingDate" | "irrigation">): AnalysisInputs {
  const m = modelCropFor(field.crop);
  return {
    version: 1,
    modelCrop: m.crop,
    plantingDate: field.plantingDate,
    stageOverride: null,
    soilSource: "soilgrids",
    manualSoil: null,
    rootDepthMaxM: null,
    initial: { kind: "unknown" },
    irrigationLog: [],
    rainLog: [],
    efficiency: null,
    flowLps: null,
    rainFed: field.irrigation === "none",
    runoffFraction: 0,
    candidate: null,
    satelliteFrom: null,
    satelliteTo: null,
  };
}

/** The field's own values that saved inputs were started from. */
export type InputsBasis = Pick<Field, "crop" | "plantingDate" | "irrigation">;
export function inputsBasis({ crop, plantingDate, irrigation }: InputsBasis): InputsBasis {
  return { crop, plantingDate, irrigation };
}

/**
 * The inputs to show for a field: what was saved, except that a crop, planting date or irrigation method edited
 * on the field since then wins over the older value saved with them.
 */
export function savedInputs(field: InputsBasis, rec: { inputs?: AnalysisInputs; basis?: InputsBasis } | undefined): AnalysisInputs {
  const now = defaultInputs(field);
  if (!rec?.inputs) return now;
  const was = rec.basis;
  if (!was) return rec.inputs;
  return {
    ...rec.inputs,
    ...(was.crop !== field.crop ? { modelCrop: now.modelCrop } : {}),
    ...(was.plantingDate !== field.plantingDate ? { plantingDate: now.plantingDate } : {}),
    ...(was.irrigation !== field.irrigation ? { rainFed: now.rainFed } : {}),
  };
}

export function isModelCrop(x: unknown): x is ModelCrop {
  return typeof x === "string" && (MODEL_CROPS as readonly string[]).includes(x);
}

/**
 * Ranges the form accepts, checked against the service in backend/tests/test_schema_contract.py, so that a wrong
 * entry is named next to its box and nothing is sent. The upper ends are the service's. Some lower ends are stricter:
 * the service takes any efficiency, flow, soil depth or field capacity above 0. The largest depletion depends on the
 * soil, so the service checks that one and names it.
 */
export const INPUT_LIMITS = {
  thetaFc: { min: 0.05, max: 1 },
  thetaWp: { min: 0, max: 0.95 },
  soilDepthM: { min: 0.1, max: 5 },
  rootDepthMaxM: { min: 0.15, max: 3 },
  depletionMm: { min: 0, max: 2000 },
  efficiency: { min: 0.1, max: 1 },
  flowLps: { min: 0.1, max: 10000 },
  waterMm: { min: 0, max: 300 },
  plannedMm: { min: 0.1, max: 300 },
} as const;
export type InputLimit = keyof typeof INPUT_LIMITS;

/** True when a value was entered and lies outside its range. An empty box is not a wrong value. */
export function inputLimitProblem(key: InputLimit, v: number | null): boolean {
  return v !== null && (v < INPUT_LIMITS[key].min || v > INPUT_LIMITS[key].max);
}

/** The inputs as they are kept and used: without watering rows that have no depth yet. */
export function storedInputs(inputs: AnalysisInputs): AnalysisInputs {
  return { ...inputs, irrigationLog: inputs.irrigationLog.filter((r) => r.netMm !== null) };
}

/** Dates whose waterings together exceed what the service accepts for one day (it takes one total per day). */
export function overwateredDates(rows: { date: string; netMm: number | null }[]): Set<string> {
  const total = new Map<string, number>();
  for (const r of rows) if (r.date) total.set(r.date, (total.get(r.date) ?? 0) + (r.netMm ?? 0));
  return new Set([...total].filter(([, mm]) => mm > INPUT_LIMITS.waterMm.max).map(([d]) => d));
}

/** Largest field the analysis service accepts (matches backend MAX_AREA_HA). Larger fields are refused, never resized. */
export const MAX_ANALYSIS_AREA_HA = 500;

export class PayloadError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}

/**
 * Sum recorded applications per date. Two entries on one date are two separate applications
 * (e.g. morning and evening), so their depths add; the backend takes one total per day.
 */
export function sumByDate(rows: { date: string; netMm: number | null }[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const r of rows) {
    if (r.netMm === null) continue; // no depth entered: not a watering yet
    if (!r.date || !Number.isFinite(r.netMm) || r.netMm < 0) throw new PayloadError("invalid_irrigation", `Check the watering on ${r.date || "(no date)"}.`);
    out[r.date] = (out[r.date] ?? 0) + r.netMm;
  }
  return out;
}

/**
 * Rain readings replace the model value for that day. Two different readings for one date are
 * contradictory (a gauge has one daily total), so they are refused rather than summed or guessed.
 */
export function rainByDate(rows: { date: string; mm: number }[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const r of rows) {
    if (!r.date || !Number.isFinite(r.mm) || r.mm < 0) throw new PayloadError("invalid_rain", `Check the rain reading on ${r.date || "(no date)"}.`);
    if (r.date in out && out[r.date] !== r.mm) throw new PayloadError("duplicate_rain", `Two different rain readings on ${r.date}; keep one daily total.`);
    out[r.date] = r.mm;
  }
  return out;
}

export function waterBalanceRequest(inputs: AnalysisInputs, weather: WeatherResponse, layers: SoilLayerIn[], areaHa: number) {
  if (!inputs.modelCrop || !inputs.plantingDate) throw new PayloadError("missing_crop", "crop and planting date are required");
  if (!(areaHa > 0) || !Number.isFinite(areaHa)) throw new PayloadError("area_invalid", "The field area is not valid.");
  if (areaHa > MAX_ANALYSIS_AREA_HA) {
    throw new PayloadError("area_unsupported", `Fields larger than ${MAX_ANALYSIS_AREA_HA} ha cannot be analysed yet. Split the field into smaller parts.`);
  }
  // Every supplied day goes to the server; it decides what is relevant and reports gaps.
  const days = weather.days.map((d) => ({
    date: d.date, kind: d.kind, et0: d.et0_mm, rain: d.rain_liquid_mm, snowWe: d.snow_we_mm ?? 0, rhMin: d.rh_min,
    u2: d.u2_ms ?? null,
  }));
  const schedules: Record<string, Record<string, number>> = {};
  // a planned watering is only meaningful for an irrigated field and only from today on
  if (!inputs.rainFed && inputs.candidate && inputs.candidate.date >= weather.today) schedules["your_plan"] = { [inputs.candidate.date]: inputs.candidate.netMm };
  return {
    crop: inputs.modelCrop,
    plantingDate: inputs.plantingDate,
    today: weather.today,
    weather: days,
    layers,
    areaHa,
    initialKind: inputs.initial.kind,
    initialDate: (inputs.initial.kind === "depletion" && inputs.initial.date) || null, // a cleared date input is ""
    initialDepletionMm: inputs.initial.kind === "depletion" ? inputs.initial.depletionMm : null,
    efficiency: inputs.rainFed ? null : inputs.efficiency,
    flowLps: inputs.rainFed ? null : inputs.flowLps,
    rainFed: inputs.rainFed,
    runoffFraction: inputs.runoffFraction,
    rootDepthMaxM: inputs.rootDepthMaxM,
    stageOverride: inputs.stageOverride,
    kcClimateAdjust: true,
    userRain: rainByDate(inputs.rainLog),
    irrigationLog: inputs.rainFed ? {} : sumByDate(inputs.irrigationLog),
    schedules,
    sensitivity: !inputs.dataSaver,
  };
}

export function manualLayers(inputs: AnalysisInputs): SoilLayerIn[] | null {
  const m = inputs.manualSoil;
  if (!m) return null;
  return [{ topM: 0, bottomM: m.depthM, thetaFc: m.thetaFc, thetaWp: m.thetaWp }];
}

/** Stable string hash (FNV-1a, 32-bit) of everything that should invalidate a stored result. */
export function inputsHash(field: Pick<Field, "boundary" | "crop" | "plantingDate" | "landClass" | "irrigation">, inputs: AnalysisInputs, extra = "", engine = ANALYSIS_MODEL_VERSION): string {
  const s = JSON.stringify([engine, field.boundary.geometry.coordinates, field.crop, field.plantingDate, field.landClass, field.irrigation, storedInputs(inputs), extra]);
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}
