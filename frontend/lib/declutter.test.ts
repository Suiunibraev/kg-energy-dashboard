import { describe, expect, it } from "vitest";
import { hiddenLabels, type LabelBox } from "./declutter";

const box = (left: number, top: number, weight = 1, w = 100, h = 14): LabelBox => ({ left, right: left + w, top, bottom: top + h, weight });

describe("map labels that would overlap (live test of 2026-12-22, finding 9)", () => {
  it("keeps the more important of two overlapping labels, whatever their order", () => {
    expect(hiddenLabels([box(0, 0, 1), box(50, 5, 3)])).toEqual([true, false]);
    expect(hiddenLabels([box(50, 5, 3), box(0, 0, 1)])).toEqual([false, true]);
  });
  it("keeps labels that only touch, and one of two equal labels at the same spot", () => {
    expect(hiddenLabels([box(0, 0), box(100, 0), box(0, 14)])).toEqual([false, false, false]);
    expect(hiddenLabels([box(0, 0), box(0, 0)])).toEqual([false, true]);
  });
  it("a hidden label hides nothing itself", () => {
    expect(hiddenLabels([box(0, 0, 3), box(60, 0, 2), box(120, 0, 1)])).toEqual([false, true, false]);
  });
});
