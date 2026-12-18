/**
 * Pure builders for what leaves the device. Only geometry, dates and agronomic numbers are sent;
 * never field names, notes, farm names or local ids. Weather and soil get a point rounded to
 * 0.01 degree (about 1 km), never the boundary.
 */
import type { Field, LngLat, PolygonGeometry } from "../types";
import type { AnalysisInputs, ModelCrop, ObservationRequest, SoilLayerIn, WeatherResponse } from "./types";
import { MODEL_CROPS } from "./types";

export const ANALYSIS_MODEL_VERSION = "dala-fa-0.1.0";

export function boundaryOnly(field: Pick<Field, "boundary">): PolygonGeometry {
  // copy coordinates only: the request carries nothing else from the field record
  return { type: "Polygon", coordinates: field.boundary.geometry.coordinates.map((ring) => ring.map(([x, y]) => [x, y] as LngLat)) };
}

export function observationRequest(field: Pick<Field, "boundary">, from: string, to: string, maxScenes = 6): ObservationRequest {
  return { schema: "dala.analysis.request.v1", boundary: boundaryOnly(field), from, to, maxScenes, layers: true };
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

export function isModelCrop(x: unknown): x is ModelCrop {
  return typeof x === "string" && (MODEL_CROPS as readonly string[]).includes(x);
}

export function waterBalanceRequest(inputs: AnalysisInputs, weather: WeatherResponse, layers: SoilLayerIn[], areaHa: number) {
  if (!inputs.modelCrop || !inputs.plantingDate) throw new Error("crop and planting date are required");
  const rainOverride = Object.fromEntries(inputs.rainLog.map((r) => [r.date, r.mm]));
  const irr = Object.fromEntries(inputs.irrigationLog.map((r) => [r.date, r.netMm]));
  const days = weather.days
    .filter((d) => d.date >= (inputs.initial.kind === "depletion" ? inputs.initial.date : "0000"))
    .map((d) => ({ date: d.date, kind: d.kind, et0: d.et0_mm, rain: d.rain_liquid_mm, snowWe: d.snow_we_mm ?? 0, rhMin: d.rh_min }));
  const schedules: Record<string, Record<string, number>> = {};
  if (inputs.candidate && inputs.candidate.date > weather.today) schedules["your_plan"] = { [inputs.candidate.date]: inputs.candidate.netMm };
  return {
    crop: inputs.modelCrop,
    plantingDate: inputs.plantingDate,
    today: weather.today,
    weather: days,
    layers,
    areaHa: Math.min(500, Math.max(0.0001, areaHa)),
    initialKind: inputs.initial.kind,
    initialDate: inputs.initial.kind === "depletion" ? inputs.initial.date : null,
    initialDepletionMm: inputs.initial.kind === "depletion" ? inputs.initial.depletionMm : null,
    efficiency: inputs.rainFed ? null : inputs.efficiency,
    flowLps: inputs.rainFed ? null : inputs.flowLps,
    rainFed: inputs.rainFed,
    runoffFraction: inputs.runoffFraction,
    rootDepthMaxM: inputs.rootDepthMaxM,
    stageOverride: inputs.stageOverride,
    userRain: rainOverride,
    irrigationLog: irr,
    schedules,
  };
}

export function manualLayers(inputs: AnalysisInputs): SoilLayerIn[] | null {
  const m = inputs.manualSoil;
  if (!m) return null;
  return [{ topM: 0, bottomM: m.depthM, thetaFc: m.thetaFc, thetaWp: m.thetaWp }];
}

/** Stable string hash (FNV-1a, 32-bit) of everything that should invalidate a stored result. */
export function inputsHash(field: Pick<Field, "boundary" | "crop" | "plantingDate">, inputs: AnalysisInputs, extra = ""): string {
  const s = JSON.stringify([ANALYSIS_MODEL_VERSION, field.boundary.geometry.coordinates, field.crop, field.plantingDate, inputs, extra]);
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}
