/**
 * Runs one deliberate analysis of one field. Sections are independent: a failing provider or a
 * malformed response yields an error section and the rest continues. The caller must have
 * recorded consent.
 *
 * Order (so the water plan never waits for slow satellite history):
 *   weather + soil -> water balance          (chained)
 *   latest observations -> history           (chained, in parallel with the above)
 * Cancellation: after the signal aborts, no new request is started and in-flight requests are
 * aborted; the run rejects with AnalysisError("aborted").
 */
import type { Field, FieldMeasurement } from "../types";
import { AnalysisError, postJson, type Fetcher } from "./client";
import { BALANCE_SCHEMA, coarsePoint, inputsHash, storedInputs, manualLayers, observationRequest, PayloadError, waterBalanceRequest } from "./payload";
import { postBalance, rangesOption } from "./ranges";
import type { AnalysisInputs, AnalysisResult, HistoryResponse, ObservationsResponse, Section, SoilLayerIn, SoilResponse, WaterBalanceResponse, WeatherResponse } from "./types";

export interface RunDeps {
  fetcher?: Fetcher;
  signal?: AbortSignal;
  now?: () => Date;
  /** Called as sections finish (for progressive display). */
  onSection?: (name: SectionName, s: Section<unknown>) => void;
}
export type SectionName = keyof Omit<AnalysisResult, "fieldId" | "inputsHash" | "inputs" | "createdAt" | "balanceSent">;

/** Kyrgyzstan uses UTC+6 all year (no daylight saving). */
export const BISHKEK_OFFSET_MS = 6 * 3600 * 1000;
export const MAX_WINDOW_DAYS = 120;
export const MAX_HISTORY_WINDOW_DAYS = 62;
/** Past seasons requested: with the current season this gives 6, enough for the 5-season trend gate. */
export const HISTORY_YEARS_BACK = 5;
/** Today (partial) + 7 complete future days. */
export const FORECAST_DAYS = 8;

const DAY = 86_400_000;
const ISO = /^\d{4}-\d{2}-\d{2}$/;

/** Local calendar date in Asia/Bishkek for an instant. */
export function bishkekDate(now: Date): string {
  return new Date(now.getTime() + BISHKEK_OFFSET_MS).toISOString().slice(0, 10);
}

/** Parse YYYY-MM-DD strictly (rejects 2025-02-30). Returns UTC midnight ms. */
export function parseIsoDate(s: string): number {
  if (!ISO.test(s)) throw new PayloadError("invalid_date", `"${s}" is not a YYYY-MM-DD date.`);
  const t = Date.parse(s + "T00:00:00Z");
  if (!Number.isFinite(t) || new Date(t).toISOString().slice(0, 10) !== s) throw new PayloadError("invalid_date", `"${s}" is not a real calendar date.`);
  return t;
}

const isoOf = (t: number) => new Date(t).toISOString().slice(0, 10);

export function defaultWindow(now: Date): { from: string; to: string } {
  const to = parseIsoDate(bishkekDate(now));
  return { from: isoOf(to - 45 * DAY), to: isoOf(to) };
}

/** Validate a user window before anything is derived from it. */
export function checkWindow(from: string, to: string, today: string): { from: string; to: string } {
  const a = parseIsoDate(from);
  const b = parseIsoDate(to);
  if (b < a) throw new PayloadError("date_range", "The end date is before the start date.");
  if (b > parseIsoDate(today)) throw new PayloadError("date_range", "The end date is in the future.");
  if ((b - a) / DAY > MAX_WINDOW_DAYS) throw new PayloadError("date_range", `Choose at most ${MAX_WINDOW_DAYS} days.`);
  return { from, to };
}

/** History compares the last (up to) 62 days of the window; December-January windows stay intact. */
export function historyWindow(win: { from: string; to: string }): { from: string; to: string } {
  const a = parseIsoDate(win.from);
  const b = parseIsoDate(win.to);
  return { from: isoOf(Math.max(a, b - (MAX_HISTORY_WINDOW_DAYS - 1) * DAY)), to: win.to };
}

/* ---------------- minimal response-shape checks (defence against partial or broken bodies) ---------------- */

const isObj = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null && !Array.isArray(x);

function expect(cond: boolean, what: string): void {
  if (!cond) throw new AnalysisError("invalid_response", `The service returned an incomplete ${what} result.`);
}

export function checkObservations(j: unknown): ObservationsResponse {
  expect(isObj(j) && Array.isArray(j.observations) && typeof j.status === "string" && isObj(j.search), "satellite");
  return j as unknown as ObservationsResponse;
}
export function checkHistory(j: unknown): HistoryResponse {
  expect(isObj(j) && Array.isArray(j.seasons) && Array.isArray(j.changesVsCurrent) && isObj(j.trend), "history");
  return j as unknown as HistoryResponse;
}
export function checkWeather(j: unknown): WeatherResponse {
  expect(isObj(j) && Array.isArray(j.days) && typeof j.today === "string" && ISO.test(j.today as string) && isObj(j.indicators), "weather");
  return j as unknown as WeatherResponse;
}
export function checkSoil(j: unknown): SoilResponse {
  expect(isObj(j) && isObj(j.layers) && ("fc33" in (j.layers as object)), "soil");
  return j as unknown as SoilResponse;
}
export function checkBalance(j: unknown): WaterBalanceResponse {
  expect(isObj(j), "water balance");
  const o = j as Record<string, unknown>;
  // A different version (e.g. v1 from a backend that has not been updated yet) is refused with its own
  // code, before any shape check: v1 lacks the per-day pump limit and the excluded-event report, so it
  // must not be shown, and "incomplete result" would wrongly suggest a broken answer.
  if (o.schema !== BALANCE_SCHEMA) {
    throw new AnalysisError("service_version", `The analysis service answered with ${typeof o.schema === "string" ? o.schema : "no version"}; this page needs ${BALANCE_SCHEMA}.`);
  }
  expect(typeof o.status === "string", "water balance");
  if (o.status !== "out_of_season") expect(isObj(o.initialStates) && isObj(o.quality), "water balance");
  return j as unknown as WaterBalanceResponse;
}

/** Strictly future dates in a weather response (today is partial and excluded). */
export function futureDays(w: WeatherResponse): number {
  return w.days.filter((d) => d.date > w.today).length;
}

export async function runAnalysis(field: Field, m: FieldMeasurement, inputs: AnalysisInputs, deps: RunDeps = {}): Promise<AnalysisResult> {
  const signal = deps.signal;
  const halt = () => {
    if (signal?.aborted) throw new AnalysisError("aborted", "Cancelled.");
  };
  halt(); // already cancelled: start nothing
  const now = deps.now?.() ?? new Date();
  const today = bishkekDate(now);
  const opts = { fetcher: deps.fetcher, signal };
  const point = coarsePoint(m.centroid);
  const note = <T,>(name: SectionName) => (s: Section<T>) => {
    deps.onSection?.(name, s as Section<unknown>);
    return s;
  };
  /** One section; cancellation propagates, everything else becomes an explained error. */
  async function sec<T>(name: SectionName, fn: () => Promise<T>): Promise<Section<T>> {
    halt();
    let s: Section<T>;
    try {
      s = { status: "ok", data: await fn() };
    } catch (e) {
      if (signal?.aborted || (e instanceof AnalysisError && e.code === "aborted")) throw new AnalysisError("aborted", "Cancelled.");
      const err = e instanceof AnalysisError || e instanceof PayloadError ? e : new AnalysisError("unknown", "Unexpected error.");
      s = { status: "error", code: err.code, message: err.message };
    }
    return note<T>(name)(s);
  }
  const skip = <T,>(name: SectionName, reason: string) => note<T>(name)({ status: "skipped", reason });

  let win: { from: string; to: string } | null = null;
  let winError: Section<never> | null = null;
  try {
    win = inputs.satelliteFrom && inputs.satelliteTo ? checkWindow(inputs.satelliteFrom, inputs.satelliteTo, today) : defaultWindow(now);
  } catch (e) {
    const err = e as PayloadError;
    winError = { status: "error", code: err.code, message: err.message };
  }

  const satellite = (async () => {
    if (!win) {
      return { observations: note<ObservationsResponse>("observations")(winError!), history: note<HistoryResponse>("history")(winError!) };
    }
    const w = win;
    const observations = await sec("observations", async () => checkObservations(await postJson("/observations", observationRequest(field, w.from, w.to, 6, !inputs.dataSaver), { ...opts, timeoutMs: 90_000 })));
    if (inputs.dataSaver) return { observations, history: skip<HistoryResponse>("history", "Skipped to save data (data saver is on).") };
    const hwin = historyWindow(w);
    const history = await sec("history", async () =>
      checkHistory(await postJson("/history", { boundary: observationRequest(field, hwin.from, hwin.to).boundary, from: hwin.from, to: hwin.to, yearsBack: HISTORY_YEARS_BACK, scenesPerSeason: 2 }, { ...opts, timeoutMs: 120_000 })));
    return { observations, history };
  })();

  const water = (async () => {
    const [weather, soil] = await Promise.all([
      sec("weather", async () => checkWeather(await postJson("/weather", { ...point, pastDays: 60, forecastDays: FORECAST_DAYS }, opts))),
      inputs.soilSource === "soilgrids"
        ? sec("soil", async () => checkSoil(await postJson("/soil", point, opts)))
        : Promise.resolve(skip<SoilResponse>("soil", "Using your own soil values.")),
    ]);
    halt();
    let balance: Section<WaterBalanceResponse>;
    let balanceSent: AnalysisResult["balanceSent"];
    const fc33 = soil.status === "ok" ? soil.data.layers.fc33 : null;
    const layers: SoilLayerIn[] | null = inputs.soilSource === "manual" ? manualLayers(inputs) : Array.isArray(fc33) ? fc33 : null;
    if (!inputs.modelCrop || !inputs.plantingDate) {
      balance = skip("balance", !inputs.modelCrop ? "Choose a supported crop to model water use." : "Add a planting date to model water use.");
    } else if (weather.status !== "ok") {
      balance = skip("balance", "Weather is unavailable, so water use cannot be modelled.");
    } else if (!layers) {
      balance = skip("balance", "Soil values are unavailable. Enter field capacity, wilting point and depth yourself.");
    } else {
      const wd = weather.data;
      balance = await sec("balance", async () => {
        const request = waterBalanceRequest(inputs, wd, layers, m.areaHa);
        const answer = await postBalance(request, rangesOption(inputs, soil.status === "ok" ? soil.data : null), opts);
        const data = checkBalance(answer.data);
        balanceSent = { issuedAt: (deps.now?.() ?? new Date()).toISOString(), request: answer.sent };
        return data;
      });
    }
    return { weather, soil, balance, balanceSent };
  })();

  const [sat, wat] = await Promise.all([satellite, water]);
  halt();
  return {
    fieldId: field.id,
    inputsHash: inputsHash(field, inputs),
    inputs: storedInputs(inputs),
    createdAt: now.toISOString(),
    observations: sat.observations, history: sat.history,
    weather: wat.weather, soil: wat.soil, balance: wat.balance,
    ...(wat.balanceSent ? { balanceSent: wat.balanceSent } : {}),
  };
}
