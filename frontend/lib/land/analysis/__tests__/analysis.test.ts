import "fake-indexeddb/auto";
import { describe, expect, it, vi } from "vitest";
import type { Field, FieldMeasurement } from "../../types";
import { AnalysisSession, postJson } from "../client";
import { describeBalance, describeIndex, reasonText } from "../explain";
import { coarsePoint, defaultInputs, inputsHash, modelCropFor, observationRequest, waterBalanceRequest } from "../payload";
import { runAnalysis } from "../run";
import { answersInTime, freshResult, indexedDbAnalysisStore, memoryAnalysisStore } from "../store";
import type { IndexResult, WeatherResponse } from "../types";

const ring = (x: number, y: number) => [[x, y], [x + 0.004, y], [x + 0.004, y + 0.002], [x, y + 0.002], [x, y]] as [number, number][];

function field(id: string, x: number, y: number, extra: Partial<Field> = {}): Field {
  return {
    id, farmId: "farm-secret-id", name: `Secret name ${id}`, landClass: "agricultural_field", crop: "maize",
    plantingDate: "2026-05-01", irrigation: "furrow", notes: "private note: neighbour dispute",
    boundary: { geometry: { type: "Polygon", coordinates: [ring(x, y)] }, crs: "EPSG:4326", source: "drawn" },
    createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z", schemaVersion: 1, ...extra,
  };
}
const meas = (f: Field): FieldMeasurement => ({ areaM2: 72700, areaHa: 7.27, areaKm2: 0.0727, areaAcres: 18, perimeterM: 1100, centroid: [f.boundary.geometry.coordinates[0][0][0] + 0.002, f.boundary.geometry.coordinates[0][0][1] + 0.001], bbox: [0, 0, 0, 0], vertexCount: 4 });

const weather: WeatherResponse = {
  schema: "dala.weather.v1", point: { lat: 42.8, lon: 74.6, precision: "" }, grid: { gridLatitude: 42.8, gridLongitude: 74.6, gridElevationM: 1034 },
  today: "2026-07-20", retrievedAt: null, issueTime: null, issueTimeNote: "",
  days: [{ date: "2026-07-19", kind: "model_past", tmax: 30, tmin: 15, rh_max: 80, rh_min: 30, wind10: 2, rs_mj: 25, rain_liquid_mm: 0, snow_we_mm: 0, precip_mm: 0, et0_provider_mm: 5, et0_mm: 5.2, et0_error: null },
         { date: "2026-07-21", kind: "forecast", tmax: 30, tmin: 15, rh_max: 80, rh_min: 30, wind10: 2, rs_mj: 25, rain_liquid_mm: 3, snow_we_mm: 0, precip_mm: 3, et0_provider_mm: 5, et0_mm: 5.1, et0_error: null }],
  et0Comparison: { n: 0 }, indicators: { p7Mm: null, p30Mm: null, cwb30Mm: null, windowEnd: null, missingDays30: 0 },
  baseline: { status: "unavailable" }, notice: null, flags: [], source: { name: "", url: "", licence: "" },
};

describe("payloads leave only what is needed", () => {
  it("observation request carries only geometry and dates", () => {
    const f = field("a", 74.6, 42.8);
    const body = JSON.stringify(observationRequest(f, "2026-06-01", "2026-07-15"));
    for (const secret of ["Secret name", "farm-secret-id", "neighbour", '"a"', "furrow", "drawn"]) expect(body).not.toContain(secret);
    expect(JSON.parse(body).boundary.coordinates[0]).toHaveLength(5);
  });
  it("weather and soil get a ~1 km point", () => {
    expect(coarsePoint([74.60437, 42.80119])).toEqual({ lat: 42.8, lon: 74.6 });
  });
  it("maps crops to supported models with reasons", () => {
    expect(modelCropFor("maize").crop).toBe("maize");
    expect(modelCropFor("potatoes").crop).toBe("potato");
    expect(modelCropFor("wheat")).toMatchObject({ crop: null, needsChoice: true });
    expect(modelCropFor("rice").reason).toMatch(/ponded/);
  });
  it("water balance request sends numbers only and future plans only", () => {
    const f = field("a", 74.6, 42.8);
    const inp = { ...defaultInputs(f), efficiency: 0.7, candidate: { date: "2026-07-22", netMm: 30 } };
    const req = waterBalanceRequest(inp, weather, [{ topM: 0, bottomM: 1, thetaFc: 0.3, thetaWp: 0.15 }], 7.27);
    expect(JSON.stringify(req)).not.toContain("Secret");
    expect(req.schedules).toEqual({ your_plan: { "2026-07-22": 30 } });
    const past = waterBalanceRequest({ ...inp, candidate: { date: "2026-07-10", netMm: 30 } }, weather, [], 1);
    expect(past.schedules).toEqual({});
  });
});

describe("invalidation", () => {
  it("hash changes with geometry, crop, stage and inputs", () => {
    const f = field("a", 74.6, 42.8);
    const i = defaultInputs(f);
    const h = inputsHash(f, i);
    expect(inputsHash(field("a", 74.61, 42.8), i)).not.toBe(h);
    expect(inputsHash({ ...f, crop: "potatoes" }, i)).not.toBe(h);
    expect(inputsHash(f, { ...i, stageOverride: "mid" })).not.toBe(h);
    expect(inputsHash(f, { ...i, efficiency: 0.6 })).not.toBe(h);
    expect(inputsHash(f, i)).toBe(h);
  });
  it("stale results are not served", async () => {
    const s = memoryAnalysisStore();
    await s.put({ fieldId: "a", result: { fieldId: "a", inputsHash: "old" } as never });
    expect(freshResult(await s.get("a"), "new")).toBeUndefined();
    expect(freshResult(await s.get("a"), "old")).toBeDefined();
  });
  it("late responses are rejected after switching or deleting a field", () => {
    const sess = new AnalysisSession();
    const a = sess.begin("A");
    expect(sess.isCurrent(a.token, "A")).toBe(true);
    const b = sess.begin("B");
    expect(a.signal.aborted).toBe(true);
    expect(sess.isCurrent(a.token, "A")).toBe(false);
    sess.invalidate("B");
    expect(sess.isCurrent(b.token, "B")).toBe(false);
  });
});

describe("runAnalysis", () => {
  it("sends only the analysed field and keeps going when providers fail", async () => {
    const a = field("a", 74.6, 42.8);
    const other = field("b", 74.7, 42.9); // exists on the device, must never be sent
    void other;
    const bodies: string[] = [];
    const fetcher = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
      bodies.push(String(init?.body));
      const u = String(url);
      if (u.endsWith("/observations")) return new Response(JSON.stringify({ detail: { code: "unreachable", message: "earth-search unavailable" } }), { status: 503 });
      if (u.endsWith("/history")) return new Response("oops", { status: 502 });
      if (u.endsWith("/weather")) return new Response(JSON.stringify(weather), { status: 200 });
      if (u.endsWith("/soil")) return new Response(JSON.stringify({ layers: { fc33: [{ topM: 0, bottomM: 1, thetaFc: 0.3, thetaWp: 0.15 }], fc10: [] } }), { status: 200 });
      if (u.endsWith("/water-balance")) return new Response(JSON.stringify({ schema: "dala.waterbalance.v2", status: "out_of_season", reason: "x", flags: [] }), { status: 200 });
      throw new Error("unexpected " + u);
    });
    const res = await runAnalysis(a, meas(a), defaultInputs(a), { fetcher: fetcher as unknown as typeof fetch, now: () => new Date("2026-07-20T06:00:00Z") });
    expect(res.observations).toMatchObject({ status: "error", code: "unreachable" });
    expect(res.history).toMatchObject({ status: "error" });
    expect(res.weather.status).toBe("ok");
    expect(res.balance.status).toBe("ok");
    const all = bodies.join("\n");
    expect(all).not.toContain("74.7"); // other field's coordinates
    expect(all).not.toContain("Secret");
    expect(all).not.toContain("neighbour");
    expect(all).not.toContain("farm-secret-id");
  });
  it("skips water balance honestly without a planting date", async () => {
    const a = field("a", 74.6, 42.8, { plantingDate: null });
    const fetcher = (async (u: string) => new Response(JSON.stringify(u.endsWith("/weather") ? weather : { layers: { fc33: [] } }), { status: 200 })) as unknown as typeof fetch;
    const res = await runAnalysis(a, meas(a), defaultInputs(a), { fetcher, now: () => new Date("2026-07-20T06:00:00Z") });
    expect(res.balance).toMatchObject({ status: "skipped" });
  });
});

describe("client errors", () => {
  it("maps network failure and timeout", async () => {
    await expect(postJson("/x", {}, { fetcher: (async () => { throw new TypeError("fail"); }) as unknown as typeof fetch })).rejects.toMatchObject({ code: "network" });
    const slow = ((_u: string, init: RequestInit) => new Promise((_r, rej) => init.signal?.addEventListener("abort", () => rej(new DOMException("x", "AbortError"))))) as unknown as typeof fetch;
    await expect(postJson("/x", {}, { fetcher: slow, timeoutMs: 20 })).rejects.toMatchObject({ code: "timeout" });
  });
});

describe("explanations are grounded", () => {
  it("never prints a number for an unavailable index", () => {
    const i: IndexResult = { name: "NDVI", formula: "", resolutionM: 10, scale: 1e-4, offset: -0.1, status: "unavailable", reasons: ["no_valid_pixels"], stats: null, support: { pixelCount: 0, validAreaFraction: 0, interiorPixelCount: 0, interiorAreaFraction: 0, shiftSpread: null, interiorMinusAll: null } };
    expect(describeIndex(i)).toBe(`NDVI: no value. ${reasonText("no_valid_pixels")}`);
    expect(describeIndex(i)).not.toMatch(/\d\.\d/);
  });
  it("implausible soil capacity is explained, not silently used", () => {
    const st = { initialDepletionMm: 0, replay: [], currentDepletionMm: 0, currentTawMm: 1, currentRawMm: 0.5, branches: { no_additional_irrigation: { rows: [], firstRawCrossing: null, totals: {} as never, events: {}, feasibleWithoutStress: null } } };
    const lines = describeBalance({ schema: "dala.waterbalance.v2", status: "ok", flags: ["implausibly_low_water_holding_capacity"], initialStates: { recorded: st } });
    expect(lines[0]).toMatch(/typing error/);
    expect(lines[0]).toMatch(/No single watering amount/);
  });
  it("unknown initial state gives scenarios, not one answer", () => {
    const st = (c: string | null) => ({ initialDepletionMm: 0, replay: [], currentDepletionMm: 0, currentTawMm: 100, currentRawMm: 50, branches: { no_additional_irrigation: { rows: [], firstRawCrossing: c, totals: {} as never, events: {}, feasibleWithoutStress: null } } });
    const lines = describeBalance({ schema: "dala.waterbalance.v2", status: "ok", flags: [], initialStates: { wet: st(null), intermediate: st("2026-07-24"), dry: st("2026-07-21") } });
    expect(lines[0]).toMatch(/unknown/);
    expect(lines.join(" ")).toContain("from 2026-07-21");
  });
});

describe("store", () => {
  it("persists and clears in IndexedDB", async () => {
    const s = indexedDbAnalysisStore("dala-analysis-test");
    await s.put({ fieldId: "x", consentAt: "2026-07-20T00:00:00Z" });
    expect((await s.get("x"))?.consentAt).toBe("2026-07-20T00:00:00Z");
    await s.remove("x");
    expect(await s.get("x")).toBeUndefined();
    await s.put({ fieldId: "y" });
    await s.clear();
    expect(await s.get("y")).toBeUndefined();
  });

  it.each([["IndexedDB", () => indexedDbAnalysisStore("dala-analysis-first")], ["memory", memoryAnalysisStore]] as const)("a form that read nothing saves only where no other record exists (%s)", async (_, open) => {
    const s = open();
    const form = { saved: false }, other = { saved: false };
    expect(await s.putFirst({ fieldId: "x", consentAt: "first" }, form)).toBe(true);
    expect(await s.putFirst({ fieldId: "x", consentAt: "other" }, other)).toBe(false);
    expect(other.saved).toBe(false);
    expect((await s.get("x"))?.consentAt).toBe("first");
    // The form that wrote it may replace it, also while its first save is still waiting.
    expect(await Promise.all([s.putFirst({ fieldId: "x", consentAt: "a" }, form), s.putFirst({ fieldId: "x", consentAt: "b" }, form)])).toEqual([true, true]);
    expect((await s.get("x"))?.consentAt).toBe("b");
  });

  it.each([["IndexedDB", () => indexedDbAnalysisStore("dala-analysis-late")], ["memory", memoryAnalysisStore]] as const)("a removal asked for after a first save wins, although neither was awaited (%s)", async (_, open) => {
    const s = open();
    await Promise.all([s.putFirst({ fieldId: "x" }, { saved: false }), s.remove("x")]);
    expect(await s.get("x")).toBeUndefined();
  });

  it("tells slow storage from storage that failed, and lets slow work finish", async () => {
    let finish = () => {};
    const slow = new Promise<void>((r) => { finish = r; });
    expect(await answersInTime(slow, 10)).toBe(false);
    finish();
    expect(await answersInTime(slow, 10)).toBe(true);
    await expect(answersInTime(Promise.reject(new Error("full")), 10)).rejects.toThrow("full");
  });
});
