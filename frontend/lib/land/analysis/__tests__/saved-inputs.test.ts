import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { defaultInputs, inputsBasis, savedInputs } from "../payload";
import { indexedDbAnalysisStore, memoryAnalysisStore, newWriter, remember, type AnalysisStore } from "../store";
import type { AnalysisResult } from "../types";

const field = { crop: "maize", plantingDate: "2026-04-15", irrigation: "drip" } as const;
const inputs = defaultInputs(field);
const water = [{ date: "2026-05-01", netMm: 44 }];
const result = { fieldId: "f", inputsHash: "h" } as AnalysisResult;

const stores: [string, () => AnalysisStore][] = [["memory", memoryAnalysisStore], ["IndexedDB", () => indexedDbAnalysisStore(`t-${Math.random()}`)]];

describe.each(stores)("a guarded write (%s)", (_, make) => {
  const rec = (netMm: number) => ({ fieldId: "f", inputs: { ...inputs, irrigationLog: [{ date: "2026-05-01", netMm }] }, result });
  const depths = async (s: AnalysisStore) => (await s.get("f"))?.inputs?.irrigationLog.map((e) => e.netMm);

  it("is refused over a record the form has not seen, and allowed once it has", async () => {
    const s = make(), a = newWriter(), b = newWriter();
    expect(await s.putOwn(rec(10), b)).toBe(true);
    expect(await s.putOwn(rec(44), a)).toBe(false);
    expect(await depths(s)).toEqual([10]);
    remember(a, await s.get("f"));
    expect(await s.putOwn(rec(44), a)).toBe(true);
    expect(await s.putOwn(rec(11), b)).toBe(false); // b has not seen a's write
    expect(await depths(s)).toEqual([44]);
  });
  it("lets the same form save again, also while its first save is still waiting", async () => {
    const s = make(), a = newWriter();
    expect(await Promise.all([s.putOwn(rec(1), a), s.putOwn(rec(2), a)])).toEqual([true, true]);
    expect(await depths(s)).toEqual([2]);
  });
  it("does not bring back a record that was removed", async () => {
    const s = make(), a = newWriter();
    await s.putOwn(rec(10), a);
    await s.remove("f");
    expect(await s.putOwn(rec(44), a)).toBe(false);
    expect(await s.get("f")).toBeUndefined();
  });
  it("treats a record saved without a token as seen once it was read", async () => {
    const s = make(), a = newWriter();
    await s.put(rec(10));
    remember(a, await s.get("f"));
    expect(await s.putOwn(rec(12), a)).toBe(true);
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
