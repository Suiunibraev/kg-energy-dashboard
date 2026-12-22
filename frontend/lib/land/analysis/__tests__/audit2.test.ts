/**
 * Regression tests for the second independent review (frontend cases). Each test names the
 * reviewer case it covers; see docs/reports/fieldanalysis/audit2/.
 */
import "fake-indexeddb/auto";
import { describe, expect, it, vi } from "vitest";
import type { Field, FieldMeasurement } from "../../types";
import { describeBalance, reasonText } from "../explain";
import { freshResult, type FieldAnalysisRecord } from "../store";
import v1Body from "./fixtures/waterbalance_v1_main.json";
import { ANALYSIS_MODEL_VERSION, BALANCE_SCHEMA, defaultInputs, inputsHash, MAX_ANALYSIS_AREA_HA, PayloadError, rainByDate, sumByDate, waterBalanceRequest } from "../payload";
import { bishkekDate, checkWindow, defaultWindow, FORECAST_DAYS, historyWindow, parseIsoDate, runAnalysis } from "../run";
import type { WaterBalanceResponse, WeatherResponse } from "../types";

const ring = (x: number, y: number) => [[x, y], [x + 0.004, y], [x + 0.004, y + 0.002], [x, y + 0.002], [x, y]] as [number, number][];
function field(extra: Partial<Field> = {}): Field {
  return {
    id: "a", farmId: "f", name: "n", landClass: "agricultural_field", crop: "maize", plantingDate: "2026-05-01", irrigation: "furrow", notes: "",
    boundary: { geometry: { type: "Polygon", coordinates: [ring(74.6, 42.8)] }, crs: "EPSG:4326", source: "drawn" },
    createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z", schemaVersion: 1, ...extra,
  };
}
const meas = (areaHa = 7.27): FieldMeasurement => ({ areaM2: areaHa * 1e4, areaHa, areaKm2: areaHa / 100, areaAcres: areaHa * 2.47, perimeterM: 1100, centroid: [74.602, 42.801], bbox: [0, 0, 0, 0], vertexCount: 4 });

const day = (date: string, kind: string, extra: Record<string, unknown> = {}) => ({ date, kind, tmax: 30, tmin: 15, rh_max: 80, rh_min: 30, wind10: 3, u2_ms: 2.24, rs_mj: 25, rain_liquid_mm: 0, snow_we_mm: 0, precip_mm: 0, et0_provider_mm: 5, et0_mm: 5.2, et0_error: null, ...extra });
const weather: WeatherResponse = {
  schema: "dala.weather.v1", point: { lat: 42.8, lon: 74.6, precision: "" }, grid: { gridLatitude: 42.8, gridLongitude: 74.6, gridElevationM: 1034 },
  today: "2026-07-20", retrievedAt: null, issueTime: null, issueTimeNote: "",
  days: [day("2026-07-19", "model_past"), day("2026-07-20", "today_partial"), day("2026-07-21", "forecast", { u2_ms: 1.5, rh_min: 22 })] as WeatherResponse["days"],
  et0Comparison: { n: 0 }, indicators: { p7Mm: null, p30Mm: null, cwb30Mm: null, windowEnd: null, missingDays30: 0 },
  baseline: { status: "unavailable" }, notice: null, flags: [], source: { name: "", url: "", licence: "" },
};
const layers = [{ topM: 0, bottomM: 1, thetaFc: 0.3, thetaWp: 0.15 }];
const soilBody = { layers: { fc33: layers, fc10: [] } };

describe("area, wind and stale settings", () => {
  it("refuses fields above 500 ha instead of clamping (600 ha case)", () => {
    const inp = defaultInputs(field());
    expect(() => waterBalanceRequest(inp, weather, layers, 600)).toThrow(PayloadError);
    try { waterBalanceRequest(inp, weather, layers, 600); } catch (e) { expect((e as PayloadError).code).toBe("area_unsupported"); }
    expect(waterBalanceRequest(inp, weather, layers, MAX_ANALYSIS_AREA_HA).areaHa).toBe(500);
    expect(() => waterBalanceRequest(inp, weather, layers, Number.NaN)).toThrow(/area/);
    expect(() => waterBalanceRequest(inp, weather, layers, 0)).toThrow(/area/);
  });
  it("passes the 2 m wind derived from 10 m wind to the model", () => {
    const req = waterBalanceRequest(defaultInputs(field()), weather, layers, 7);
    expect(req.weather.map((d) => d.u2)).toEqual([2.24, 2.24, 1.5]);
    expect(req.kcClimateAdjust).toBe(true);
  });
  it("sends every weather day (server decides relevance and reports gaps)", () => {
    expect(waterBalanceRequest(defaultInputs(field()), weather, layers, 7).weather).toHaveLength(3);
  });
  it("drops the planned watering and recorded log for a rain-fed field", () => {
    const inp = { ...defaultInputs(field()), rainFed: true, candidate: { date: "2026-07-21", netMm: 30 }, irrigationLog: [{ date: "2026-07-18", netMm: 20 }] };
    const req = waterBalanceRequest(inp, weather, layers, 7);
    expect(req.schedules).toEqual({});
    expect(req.irrigationLog).toEqual({});
    expect(req.efficiency).toBeNull();
  });
  it("keeps a planned watering dated today (today is a projected day) but not yesterday", () => {
    const base = { ...defaultInputs(field()), rainFed: false };
    expect(waterBalanceRequest({ ...base, candidate: { date: "2026-07-20", netMm: 25 } }, weather, layers, 7).schedules).toEqual({ your_plan: { "2026-07-20": 25 } });
    expect(waterBalanceRequest({ ...base, candidate: { date: "2026-07-19", netMm: 25 } }, weather, layers, 7).schedules).toEqual({});
  });
  it("hash changes when land class or irrigation method changes", () => {
    const f = field();
    const i = defaultInputs(f);
    const h = inputsHash(f, i);
    expect(inputsHash({ ...f, landClass: "pasture" } as Field, i)).not.toBe(h);
    expect(inputsHash({ ...f, irrigation: "drip" } as Field, i)).not.toBe(h);
  });
});

describe("lost applications", () => {
  it("sums two waterings on the same date instead of keeping only the last", () => {
    expect(sumByDate([{ date: "2026-07-18", netMm: 20 }, { date: "2026-07-18", netMm: 15 }, { date: "2026-07-19", netMm: 5 }])).toEqual({ "2026-07-18": 35, "2026-07-19": 5 });
  });
  it("refuses contradictory rain readings and invalid entries", () => {
    expect(() => rainByDate([{ date: "2026-07-18", mm: 3 }, { date: "2026-07-18", mm: 7 }])).toThrow(/Two different/);
    expect(rainByDate([{ date: "2026-07-18", mm: 3 }, { date: "2026-07-18", mm: 3 }])).toEqual({ "2026-07-18": 3 });
    expect(() => sumByDate([{ date: "", netMm: 5 }])).toThrow(PayloadError);
    expect(() => sumByDate([{ date: "2026-07-18", netMm: -1 }])).toThrow(PayloadError);
  });
});

describe("calendar and horizon", () => {
  it("uses the Bishkek date, not UTC (01:30 Bishkek is still the previous UTC day)", () => {
    expect(bishkekDate(new Date("2026-07-19T19:30:00Z"))).toBe("2026-07-20");
    expect(bishkekDate(new Date("2026-07-19T17:59:00Z"))).toBe("2026-07-19");
  });
  it("history window stays inside the chosen window across a year boundary (Jan 10 2027 case)", () => {
    const win = defaultWindow(new Date("2027-01-10T06:00:00Z"));
    expect(win).toEqual({ from: "2026-11-26", to: "2027-01-10" });
    const h = historyWindow(win);
    expect(h.to).toBe("2027-01-10");
    expect(h.from >= win.from).toBe(true);
    expect(h.from <= h.to).toBe(true);
  });
  it("refuses a year-long window (Jul 2025 to Jul 2026) and a future end", () => {
    expect(() => checkWindow("2025-07-01", "2026-07-01", "2026-07-20")).toThrow(/at most/);
    expect(() => checkWindow("2026-07-01", "2026-07-25", "2026-07-20")).toThrow(/future/);
    expect(() => checkWindow("2026-07-10", "2026-07-01", "2026-07-20")).toThrow(/before/);
  });
  it("Feb 29 is valid only in leap years; impossible dates are refused", () => {
    expect(() => parseIsoDate("2028-02-29")).not.toThrow();
    expect(() => parseIsoDate("2027-02-29")).toThrow(/real calendar date/);
    expect(() => parseIsoDate("2026-02-30")).toThrow();
    expect(() => parseIsoDate("2026-7-1")).toThrow();
  });
  it("asks for today plus seven complete future days", () => {
    expect(FORECAST_DAYS).toBe(8);
  });
});

function okFetcher(log: string[], overrides: Record<string, () => Response | Promise<Response>> = {}) {
  return vi.fn(async (url: string | URL | Request) => {
    const u = String(url);
    const key = u.slice(u.lastIndexOf("/") + 1);
    log.push(key);
    if (overrides[key]) return overrides[key]();
    if (key === "observations") return new Response(JSON.stringify({ schema: "x", status: "no_scene", observations: [], latestUsableSceneId: null, search: { from: "a", to: "b", adapter: "x" } }));
    if (key === "history") return new Response(JSON.stringify({ seasons: [], changesVsCurrent: [], trend: { NDVI: {} }, comparisonNote: "" }));
    if (key === "weather") return new Response(JSON.stringify(weather));
    if (key === "soil") return new Response(JSON.stringify(soilBody));
    if (key === "water-balance") return new Response(JSON.stringify({ schema: "dala.waterbalance.v2", status: "out_of_season", reason: "x", flags: [] }));
    throw new Error("unexpected " + u);
  });
}

describe("cancellation and broken responses", () => {
  const now = () => new Date("2026-07-20T06:00:00Z");
  it("makes zero requests when already cancelled", async () => {
    const log: string[] = [];
    const ctrl = new AbortController();
    ctrl.abort();
    await expect(runAnalysis(field(), meas(), defaultInputs(field()), { fetcher: okFetcher(log) as unknown as typeof fetch, signal: ctrl.signal, now })).rejects.toMatchObject({ code: "aborted" });
    expect(log).toEqual([]);
  });
  it("cancelling mid-run stops history and the water balance from being requested", async () => {
    const log: string[] = [];
    const ctrl = new AbortController();
    const hang = (signal?: AbortSignal | null) => new Promise<Response>((_r, rej) => signal?.addEventListener("abort", () => rej(new DOMException("x", "AbortError"))));
    const fetcher = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
      const u = String(url);
      const key = u.slice(u.lastIndexOf("/") + 1);
      log.push(key);
      if (key === "observations" || key === "weather" || key === "soil") {
        queueMicrotask(() => ctrl.abort());
        return hang(init?.signal);
      }
      return new Response("{}");
    });
    await expect(runAnalysis(field(), meas(), defaultInputs(field()), { fetcher: fetcher as unknown as typeof fetch, signal: ctrl.signal, now })).rejects.toMatchObject({ code: "aborted" });
    expect(log).not.toContain("history");
    expect(log).not.toContain("water-balance");
  });
  it("a soil 200 with {} becomes an explained section error; the rest still runs", async () => {
    const log: string[] = [];
    const seen: string[] = [];
    const res = await runAnalysis(field(), meas(), defaultInputs(field()), {
      fetcher: okFetcher(log, { soil: () => new Response("{}") }) as unknown as typeof fetch, now,
      onSection: (n, s) => seen.push(`${n}:${s.status}`),
    });
    expect(res.soil).toMatchObject({ status: "error", code: "invalid_response" });
    expect(res.balance.status).toBe("skipped");
    expect(res.weather.status).toBe("ok");
    expect(res.observations.status).toBe("ok");
    expect(seen).toContain("soil:error");
    expect(seen.length).toBe(5);
  });
  it("a 600 ha field gets a water-balance error, never a clamped request", async () => {
    const log: string[] = [];
    const res = await runAnalysis(field(), meas(600), defaultInputs(field()), { fetcher: okFetcher(log) as unknown as typeof fetch, now });
    expect(res.balance).toMatchObject({ status: "error", code: "area_unsupported" });
    expect(log).not.toContain("water-balance");
  });
  it("a malformed water-balance body is rejected, not rendered", async () => {
    const res = await runAnalysis(field(), meas(), defaultInputs(field()), {
      fetcher: okFetcher([], { "water-balance": () => new Response(JSON.stringify({ schema: "dala.waterbalance.v2", status: "ok" })) }) as unknown as typeof fetch, now,
    });
    expect(res.balance).toMatchObject({ status: "error", code: "invalid_response" });
  });
  it("requests 8 forecast days from the weather endpoint", async () => {
    let body = "";
    const f = okFetcher([], {});
    const wrap = vi.fn(async (u: string | URL | Request, init?: RequestInit) => {
      if (String(u).endsWith("/weather")) body = String(init?.body);
      return f(u);
    });
    await runAnalysis(field(), meas(), defaultInputs(field()), { fetcher: wrap as unknown as typeof fetch, now });
    expect(JSON.parse(body).forecastDays).toBe(8);
  });
  it("asks for five earlier seasons so a six-season trend is possible", async () => {
    const bodies: string[] = [];
    const f = okFetcher([], {});
    const wrap = vi.fn(async (u: string | URL | Request, init?: RequestInit) => {
      if (String(u).endsWith("/history")) bodies.push(String(init?.body));
      return f(u);
    });
    await runAnalysis(field(), meas(), defaultInputs(field()), { fetcher: wrap as unknown as typeof fetch, now });
    expect(bodies.length).toBe(1);
    expect(JSON.parse(bodies[0]).yearsBack).toBe(5);
  });
});

describe("withheld recommendations are explained", () => {
  const base: WaterBalanceResponse = { schema: "dala.waterbalance.v2", status: "incomplete_history", flags: [] };
  it("incomplete history says why and shows no projection", () => {
    const b: WaterBalanceResponse = {
      ...base,
      quality: { historyComplete: false, missingHistoryDates: ["2026-07-10"], missingHistoryCount: 1, firstMissingHistoryDate: "2026-07-10", projectionDaysExpected: 8, projectionDaysCovered: 8, missingProjectionDates: [], horizonDays: 7, projectionStart: "2026-07-20", projectionEnd: "2026-07-27", todayIsPartial: true, recommendationWithheld: true, reasons: ["missing_history"] },
      initialStates: { recorded: { initialDepletionMm: 10, replay: [], currentDepletionMm: null, currentTawMm: null, currentRawMm: null, lastReliableStateDate: "2026-07-09", branches: {} } },
    };
    const lines = describeBalance(b).join(" ");
    expect(lines).toMatch(/missing for 1 past day/);
    expect(lines).toContain("2026-07-10");
    expect(lines).toContain("2026-07-09");
    expect(lines).not.toMatch(/running short|Refill/);
  });
  it("partial projection states coverage", () => {
    const st = { initialDepletionMm: 0, replay: [], currentDepletionMm: 20, currentTawMm: 150, currentRawMm: 75, branches: { no_additional_irrigation: { rows: [], firstRawCrossing: null, totals: {} as never, events: {}, feasibleWithoutStress: null } } };
    const b: WaterBalanceResponse = {
      ...base, status: "partial_projection",
      quality: { historyComplete: true, missingHistoryDates: [], missingHistoryCount: 0, firstMissingHistoryDate: null, projectionDaysExpected: 8, projectionDaysCovered: 5, missingProjectionDates: ["2026-07-25"], horizonDays: 7, projectionStart: "2026-07-20", projectionEnd: "2026-07-27", todayIsPartial: true, recommendationWithheld: true, reasons: ["incomplete_projection"] },
      initialStates: { recorded: st },
    };
    const lines = describeBalance(b);
    expect(lines[0]).toMatch(/5 of 8/);
    expect(lines.join(" ")).toMatch(/5 projected days/);
  });
});

describe("response version (deployment compatibility, 2026-12-19)", () => {
  const now = () => new Date("2026-07-20T06:00:00Z");
  const run = (body: unknown) =>
    runAnalysis(field(), meas(), defaultInputs(field()), {
      fetcher: okFetcher([], { "water-balance": () => new Response(JSON.stringify(body)) }) as unknown as typeof fetch, now,
    });
  it("a real v1 response from the previous backend is refused as a version mismatch, not as a broken answer", async () => {
    const res = await run(v1Body);
    expect(v1Body.schema).toBe("dala.waterbalance.v1");
    expect(res.balance).toMatchObject({ status: "error", code: "service_version" });
    expect((res.balance as { message: string }).message).toContain("dala.waterbalance.v1");
    // the other sections are unaffected
    expect(res.weather.status).toBe("ok");
    expect(res.soil.status).toBe("ok");
  });
  it("a body with no version or an unknown version is refused the same way", async () => {
    for (const body of [{ status: "ok", initialStates: {}, quality: {} }, { schema: "dala.waterbalance.v3", status: "ok", initialStates: {}, quality: {} }, { schema: 2, status: "ok" }]) {
      expect((await run(body)).balance).toMatchObject({ status: "error", code: "service_version" });
    }
  });
  it("the page's expected version is v2 and has its own explanation", () => {
    expect(BALANCE_SCHEMA).toBe("dala.waterbalance.v2");
    expect(reasonText("service_version")).toMatch(/different version/);
  });
  it("a stored result whose water balance is another version is not shown again", () => {
    const hash = "abc";
    const mk = (schema: string) => ({ fieldId: "a", updatedAt: "", inputs: defaultInputs(field()), result: { inputsHash: hash, balance: { status: "ok", data: { schema } } } }) as unknown as FieldAnalysisRecord;
    expect(freshResult(mk("dala.waterbalance.v1"), hash)).toBeUndefined();
    expect(freshResult(mk("dala.waterbalance.v2"), hash)).toBeDefined();
  });
  it("a stored result computed by another engine version is not shown again (FA-22)", () => {
    // A new page can save an answer from a backend that has not been updated yet, under the new key.
    const hash = "abc";
    const ok = (engineVersion?: string) => ({ status: "ok", data: { schema: BALANCE_SCHEMA, ...(engineVersion ? { engineVersion } : {}) } });
    const mk = (sections: object) => ({ fieldId: "a", updatedAt: "", inputs: defaultInputs(field()), result: { inputsHash: hash, ...sections } }) as unknown as FieldAnalysisRecord;
    for (const name of ["observations", "history", "balance"]) {
      expect(freshResult(mk({ [name]: ok("dala-fa-0.0.0") }), hash), name).toBeUndefined();
      expect(freshResult(mk({ [name]: ok(ANALYSIS_MODEL_VERSION) }), hash), name).toBeDefined();
    }
    // A failed or skipped section, or one without a version, says nothing about the engine.
    expect(freshResult(mk({ balance: { status: "error", code: "network", message: "" }, history: { status: "skipped", reason: "" }, observations: ok() }), hash)).toBeDefined();
  });
  it("results saved under another engine version are hidden by the key alone (FA-22)", () => {
    // A weather-only result names no engine version, so only the key can tell that it is old.
    const mk = (engine?: string) => ({ fieldId: "a", inputs: defaultInputs(field()), result: { inputsHash: inputsHash(field(), defaultInputs(field()), "", engine), weather: { status: "ok", data: {} } } }) as unknown as FieldAnalysisRecord;
    const now = inputsHash(field(), defaultInputs(field()));
    expect(now).toBe(inputsHash(field(), defaultInputs(field()), "", ANALYSIS_MODEL_VERSION)); // the default names this page's engine
    expect(freshResult(mk("dala-fa-0.2.0"), now)).toBeUndefined();
    expect(freshResult(mk(), now)).toBeDefined();
  });
});
