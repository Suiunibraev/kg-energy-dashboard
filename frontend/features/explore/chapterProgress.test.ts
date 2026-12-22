import { describe, expect, it } from "vitest";
import { chapterProgress } from "./chapterProgress";

// Expected values are worked by hand from the ScrollTrigger definition (start "top 85%", end "bottom 15%"),
// not from the function: a 1000 px viewport and a 600 px tall chapter give a 1300 px scroll span.
describe("chapterProgress", () => {
  const vh = 1000;
  it("is 0 before the chapter's top reaches 85 % of the viewport", () => {
    expect(chapterProgress(900, 1500, vh)).toBe(0);
    expect(chapterProgress(850, 1450, vh)).toBe(0); // exactly at the start
  });
  it("is 1 once the chapter's bottom passes 15 % of the viewport", () => {
    expect(chapterProgress(-450, 150, vh)).toBe(1); // exactly at the end
    expect(chapterProgress(-2000, -1400, vh)).toBe(1);
  });
  it("is the linear fraction of the scroll between start and end", () => {
    expect(chapterProgress(200, 800, vh)).toBeCloseTo(650 / 1300, 12); // scrolled 650 of 1300 px
    expect(chapterProgress(525, 1125, vh)).toBeCloseTo(325 / 1300, 12);
  });
  it("returns 0 for a degenerate span instead of dividing by zero", () => {
    expect(chapterProgress(0, 0, 0)).toBe(0);
    expect(chapterProgress(10, 0, 0)).toBe(0);
    expect(chapterProgress(Number.NaN, 0, vh)).toBe(0);
  });
});
