import { describe, expect, it } from "vitest";
import { inputsHash, ANALYSIS_MODEL_VERSION, BALANCE_SCHEMA, defaultInputs, storedInputs, sumByDate } from "../payload";
import { hasAnyData, keepsSaved, showableResult } from "../store";
import type { Field } from "../../types";
import type { AnalysisResult, Section } from "../types";

const error = { status: "error", code: "network", message: "x" } as Section<never>;
const skipped = { status: "skipped", reason: "x" } as Section<never>;
const result = (patch: Partial<AnalysisResult> = {}): AnalysisResult => ({
  fieldId: "f", inputsHash: "h", createdAt: "2026-01-01T00:00:00Z",
  observations: error, history: error, weather: error, soil: error, balance: skipped, ...patch,
});

describe("whether a finished run brought anything back", () => {
  it("is false when every section failed or was skipped", () => {
    expect(hasAnyData(result())).toBe(false);
    expect(hasAnyData(result({ history: skipped, soil: skipped }))).toBe(false);
  });
  it("is true as soon as one section succeeded", () => {
    for (const name of ["observations", "history", "weather", "soil", "balance"] as const) {
      expect(hasAnyData(result({ [name]: { status: "ok", data: {} } }))).toBe(true);
    }
  });
});

describe("whether the saved result stays in place of a new run", () => {
  const ok = { status: "ok", data: {} } as Section<never>;
  const balance = { status: "ok", data: { schema: BALANCE_SCHEMA, engineVersion: ANALYSIS_MODEL_VERSION } } as Section<never>;
  const full = result({ observations: ok, history: ok, weather: ok, soil: ok, balance });
  it("stays when the run brought nothing, or lost a part the saved one has", () => {
    expect(keepsSaved(result(), full)).toBe(true);
    expect(keepsSaved(result({ weather: ok }), full)).toBe(true);
    expect(keepsSaved(result({ ...full, soil: error }), full)).toBe(true);
    expect(keepsSaved(result({ ...full, balance: skipped, weather: error }), full)).toBe(true);
  });
  it("is replaced by a run that lost nothing, or where nothing failed", () => {
    expect(keepsSaved(full, full)).toBe(false);
    expect(keepsSaved(result({ ...full, history: skipped }), full)).toBe(false); // left out on purpose, as by data saver
    expect(keepsSaved(result({ weather: ok }), result({ weather: ok }))).toBe(false);
    expect(keepsSaved(result({ weather: ok }), undefined)).toBe(false);
  });
  it("never keeps a result of another engine version", () => {
    const old = result({ ...full, balance: { status: "ok", data: { engineVersion: "0.0.0-old", schema: "x" } } as Section<never> });
    expect(ANALYSIS_MODEL_VERSION).not.toBe("0.0.0-old");
    expect(keepsSaved(result(), old)).toBe(false);
  });
});

describe("which stored result is shown", () => {
  const field = { boundary: { geometry: { coordinates: [] } }, crop: "maize", plantingDate: "2026-04-15", landClass: "arable", irrigation: "drip" } as unknown as Field;
  const inputs = defaultInputs(field);
  const saved = result({ inputs, inputsHash: inputsHash(field, inputs), weather: { status: "ok", data: {} } as Section<never> });
  const typed = { ...inputs, irrigationLog: [{ date: "2026-05-01", netMm: 44 }] };
  it("is the last one, also after an input has changed", () => {
    expect(showableResult({ fieldId: "f", inputs: typed, result: saved }, field)).toBe(saved);
  });
  it("is none when the field itself has changed", () => {
    expect(showableResult({ fieldId: "f", inputs: typed, result: saved }, { ...field, crop: "barley" } as Field)).toBeUndefined();
  });
  it("is none for an older record whose inputs have moved on", () => {
    expect(showableResult({ fieldId: "f", inputs: typed, result: { ...saved, inputs: undefined } }, field)).toBeUndefined();
  });
});

describe("a watering row without a depth", () => {
  const rows = [{ date: "2026-05-01", netMm: null }, { date: "2026-05-02", netMm: 0 }];
  it("is not stored, sent or counted, while an entered zero is", () => {
    const inputs = { ...defaultInputs({ crop: "maize", plantingDate: "2026-04-15", irrigation: "drip" }), irrigationLog: rows };
    expect(storedInputs(inputs).irrigationLog).toEqual([rows[1]]);
    expect(sumByDate(rows)).toEqual({ "2026-05-02": 0 });
  });
});
