import { describe, expect, it } from "vitest";
import { hasAnyData } from "../store";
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
