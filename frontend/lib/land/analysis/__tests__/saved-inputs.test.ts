import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { defaultInputs, inputsBasis, savedInputs } from "../payload";
import { indexedDbAnalysisStore, memoryAnalysisStore, type AnalysisStore } from "../store";
import type { AnalysisResult } from "../types";

const field = { crop: "maize", plantingDate: "2026-04-15", irrigation: "drip" } as const;
const inputs = defaultInputs(field);
const water = [{ date: "2026-05-01", netMm: 44 }];
const result = { fieldId: "f", inputsHash: "h" } as AnalysisResult;

const stores: [string, () => AnalysisStore][] = [["memory", memoryAnalysisStore], ["IndexedDB", () => indexedDbAnalysisStore(`t-${Math.random()}`)]];

describe.each(stores)("saving a typed change (%s)", (_, make) => {
  it("changes only what was typed, on top of what is stored now", async () => {
    const s = make();
    // another tab added a watering and ran an analysis after this panel was opened
    await s.put({ fieldId: "f", inputs: { ...inputs, irrigationLog: water }, result });
    await s.saveTyped("f", { efficiency: 0.8 }, inputs, inputsBasis(field));
    const rec = await s.get("f");
    expect(rec?.inputs?.irrigationLog).toEqual(water);
    expect(rec?.inputs?.efficiency).toBe(0.8);
    expect(rec?.result?.inputsHash).toBe("h");
  });
  it("does not bring back a result that was cleared", async () => {
    const s = make();
    await s.saveTyped("f", { efficiency: 0.8 }, inputs, inputsBasis(field));
    const rec = await s.get("f");
    expect(rec?.result).toBeUndefined();
    expect(rec?.consentAt).toBeUndefined();
  });
});

describe("saved inputs after the field was edited", () => {
  const rec = { fieldId: "f", inputs: { ...inputs, efficiency: 0.7, irrigationLog: water }, basis: inputsBasis(field) };
  it("are used as they are while the field is unchanged", () => {
    expect(savedInputs(field, rec)).toEqual(rec.inputs);
  });
  it("take the field's new planting date, crop and rain-fed state, and keep the rest", () => {
    const next = savedInputs({ crop: "potatoes", plantingDate: "2026-05-02", irrigation: "none" }, rec);
    expect(next).toMatchObject({ modelCrop: "potato", plantingDate: "2026-05-02", rainFed: true, efficiency: 0.7, irrigationLog: water });
  });
  it("are left alone for records written before the basis was stored", () => {
    expect(savedInputs({ ...field, plantingDate: "2026-05-02" }, { inputs }).plantingDate).toBe("2026-04-15");
  });
});
