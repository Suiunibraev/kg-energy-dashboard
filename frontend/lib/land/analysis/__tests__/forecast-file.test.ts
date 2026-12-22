import { describe, expect, it, vi } from "vitest";
import { forecastFile, forecastFileName, FORECAST_EXPORT_SCHEMA } from "../forecast-file";
import { runAnalysis } from "../run";
import type { AnalysisResult } from "../types";
import type { Field, FieldMeasurement } from "../../types";
import { defaultInputs } from "../payload";

/* Fictional field and values. */
const boundary = { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[74.6, 42.8], [74.61, 42.8], [74.61, 42.81], [74.6, 42.8]]] } };
const field = { id: "f-secret", name: "SECRET NAME", notes: "SECRET NOTE", boundary, crop: "maize", plantingDate: "2026-05-01", landClass: "crop", irrigation: "furrow" } as unknown as Field;
const meas = { areaHa: 1.512, centroid: [74.605, 42.805] } as unknown as FieldMeasurement;
const day = (date: string, kind: string) => ({ date, kind, et0_mm: 5, rain_liquid_mm: 0, snow_we_mm: 0, rh_min: 30, u2_ms: 2 });
const weather = { today: "2026-07-20", days: [day("2026-07-19", "past"), day("2026-07-20", "today"), day("2026-07-21", "forecast")], indicators: {} };
const soil = { layers: { fc33: [{ topM: 0, bottomM: 1, thetaFc: 0.3, thetaWp: 0.14 }], fc10: [] } };
const rows = [{ date: "2026-07-20", d_end: 10, taw: 100, raw: 50 }];
const state = (r: unknown[]) => ({ replay: [], branches: { no_additional_irrigation: { rows: r } } });
const balance = { schema: "dala.waterbalance.v2", status: "ok", engineVersion: "dala-fa-0.2.1", quality: {}, flags: [], initialStates: { intermediate: state(rows) } };

async function run(bal: unknown = balance, inputs = defaultInputs(field), oldBackend = false) {
  const sent: Record<string, string> = {};
  const fetcher = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
    const key = String(url).split("/").pop()!;
    sent[key] = String(init?.body);
    if (oldBackend && key === "water-balance" && "ranges" in JSON.parse(sent[key])) {
      return Response.json({ detail: [{ type: "extra_forbidden", loc: ["body", "ranges"], msg: "" }] }, { status: 422 });
    }
    const body = { weather, soil, "water-balance": bal }[key];
    return body ? new Response(JSON.stringify(body)) : new Response("{}", { status: 503 });
  });
  const res = await runAnalysis(field, meas, inputs, { fetcher: fetcher as unknown as typeof fetch, now: () => new Date("2026-07-20T06:00:00Z") });
  return { res, sent };
}

describe("forecast file (P8-11)", () => {
  it("holds the exact request sent, the response and the issue time", async () => {
    const { res, sent } = await run();
    const f = forecastFile(res)!;
    expect(f.schema).toBe(FORECAST_EXPORT_SCHEMA);
    expect(f.issuedAt).toBe("2026-07-20T06:00:00.000Z");
    expect(JSON.stringify(f.request)).toBe(sent["water-balance"]);
    expect(f.response).toEqual(balance);
    expect(forecastFileName(f)).toBe("dala-forecast-2026-07-20-maize-1.51ha.json");
  });
  it("keeps the waterings the forecast was given", async () => {
    const inputs = defaultInputs(field);
    inputs.irrigationLog = [{ date: "2026-07-15", netMm: 12.5 }];
    const { res, sent } = await run(balance, inputs);
    expect(forecastFile(res)!.request.irrigationLog).toEqual({ "2026-07-15": 12.5 });
    expect(JSON.stringify(forecastFile(res)!.request)).toBe(sent["water-balance"]);
  });
  it("keeps the ranges option when it was answered, and leaves it out when an old backend refused it", async () => {
    const inputs = { ...defaultInputs(field), soilSource: "manual" as const, manualSoil: { thetaFc: 0.3, thetaWp: 0.14, depthM: 1 } };
    inputs.initial = { kind: "depletion", date: "2026-07-20", depletionMm: 5 };
    for (const old of [false, true]) {
      const { res, sent } = await run(balance, inputs, old);
      const f = forecastFile(res)!;
      expect(JSON.stringify(f.request)).toBe(sent["water-balance"]);
      expect(f.request.ranges).toEqual(old ? undefined : { soilMap: null });
    }
  });
  it("names and places nothing", async () => {
    const text = JSON.stringify(forecastFile((await run()).res));
    expect(text).not.toMatch(/SECRET|f-secret|coordinates|74\.6|42\.8/);
  });
  it("is absent without a usable forecast", async () => {
    expect(forecastFile((await run({ schema: "dala.waterbalance.v2", status: "out_of_season", reason: "x", flags: [] })).res)).toBeNull();
    expect(forecastFile((await run({ ...balance, initialStates: { intermediate: state([]) } })).res)).toBeNull();
    expect(forecastFile((await run({ ...balance, status: "incomplete_history" })).res)).toBeNull();
    expect(forecastFile((await run({ ...balance, status: "partial_projection" })).res)).not.toBeNull();
    const failed = (await run({ schema: "dala.waterbalance.v1" })).res;
    expect(failed.balance.status).toBe("error");
    expect(failed.balanceSent).toBeUndefined();
    expect(forecastFile(failed)).toBeNull();
  });
  it("sends no start date when the date input was cleared", async () => {
    const inputs = defaultInputs(field);
    inputs.initial = { kind: "depletion", date: "", depletionMm: 5 };
    const { res } = await run(balance, inputs);
    expect(forecastFile(res)!.request.initialDate).toBeNull();
  });
  it("is absent for a result saved before the request was kept", async () => {
    const { res } = await run();
    const old: AnalysisResult = { ...res };
    delete old.balanceSent;
    expect(forecastFile(old)).toBeNull();
  });
});
