/**
 * Runs one deliberate analysis of one field. Sections are independent: a failing provider
 * yields an error section and the rest continues. The caller must have recorded consent.
 */
import type { Field, FieldMeasurement } from "../types";
import { AnalysisError, postJson, section, type Fetcher } from "./client";
import { coarsePoint, inputsHash, manualLayers, observationRequest, waterBalanceRequest } from "./payload";
import type { AnalysisInputs, AnalysisResult, HistoryResponse, ObservationsResponse, Section, SoilLayerIn, SoilResponse, WaterBalanceResponse, WeatherResponse } from "./types";

export interface RunDeps {
  fetcher?: Fetcher;
  signal?: AbortSignal;
  now?: () => Date;
  /** Called as sections finish (for progressive display). */
  onSection?: (name: keyof Omit<AnalysisResult, "fieldId" | "inputsHash" | "createdAt">, s: Section<unknown>) => void;
}

const iso = (d: Date) => d.toISOString().slice(0, 10);

export function defaultWindow(now: Date): { from: string; to: string } {
  const to = new Date(now);
  const from = new Date(now);
  from.setUTCDate(from.getUTCDate() - 45);
  return { from: iso(from), to: iso(to) };
}

export async function runAnalysis(field: Field, m: FieldMeasurement, inputs: AnalysisInputs, deps: RunDeps = {}): Promise<AnalysisResult> {
  const now = deps.now?.() ?? new Date();
  const win = inputs.satelliteFrom && inputs.satelliteTo ? { from: inputs.satelliteFrom, to: inputs.satelliteTo } : defaultWindow(now);
  const opts = { fetcher: deps.fetcher, signal: deps.signal };
  const point = coarsePoint(m.centroid);
  const note = <T,>(name: Parameters<NonNullable<RunDeps["onSection"]>>[0]) => (s: Section<T>) => { deps.onSection?.(name, s as Section<unknown>); return s; };

  const obsP = section(() => postJson<ObservationsResponse>("/observations", observationRequest(field, win.from, win.to), { ...opts, timeoutMs: 90_000 })).then(note("observations"));
  const wxP = section(() => postJson<WeatherResponse>("/weather", { ...point, pastDays: 60, forecastDays: 7 }, opts)).then(note("weather"));
  const soilP: Promise<Section<SoilResponse>> = inputs.soilSource === "soilgrids"
    ? section(() => postJson<SoilResponse>("/soil", point, opts)).then(note("soil"))
    : Promise.resolve<Section<SoilResponse>>({ status: "skipped", reason: "Using your own soil values." }).then(note("soil"));
  const [observations, weather, soil] = await Promise.all([obsP, wxP, soilP]);

  // history is the heaviest call; run it after the first wave so one field never floods the API
  const hwin = { from: win.to.slice(0, 4) + win.from.slice(4), to: win.to };
  const longWindow = (Date.parse(hwin.to) - Date.parse(hwin.from)) / 86400000 > 62;
  const history: Section<HistoryResponse> = await (longWindow
    ? Promise.resolve<Section<HistoryResponse>>({ status: "skipped", reason: "History compares up to 62 days; shorten the window." })
    : section(() => postJson<HistoryResponse>("/history", { boundary: observationRequest(field, hwin.from, hwin.to).boundary, from: hwin.from, to: hwin.to, yearsBack: 3, scenesPerSeason: 2 }, { ...opts, timeoutMs: 120_000 })))
    .then(note("history"));

  let balance: Section<WaterBalanceResponse>;
  const layers: SoilLayerIn[] | null = inputs.soilSource === "manual" ? manualLayers(inputs)
    : soil.status === "ok" && Array.isArray(soil.data.layers.fc33) ? soil.data.layers.fc33 : null;
  if (!inputs.modelCrop || !inputs.plantingDate) {
    balance = { status: "skipped", reason: !inputs.modelCrop ? "Choose a supported crop to model water use." : "Add a planting date to model water use." };
  } else if (weather.status !== "ok") {
    balance = { status: "skipped", reason: "Weather is unavailable, so water use cannot be modelled." };
  } else if (!layers) {
    balance = { status: "skipped", reason: "Soil values are unavailable. Enter field capacity, wilting point and depth yourself." };
  } else {
    const wd = weather.data;
    balance = await section(() => postJson<WaterBalanceResponse>("/water-balance", waterBalanceRequest(inputs, wd, layers, m.areaHa), opts));
  }
  note("balance")(balance);
  if (deps.signal?.aborted) throw new AnalysisError("aborted", "Cancelled.");
  return {
    fieldId: field.id,
    inputsHash: inputsHash(field, inputs),
    createdAt: now.toISOString(),
    observations, history, weather, soil, balance,
  };
}
