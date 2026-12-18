import { describe, expect, it } from "vitest";
import { formatArea, formatAreaAuto, formatLength, formatLngLat } from "../format";

describe("formatArea", () => {
  it("hectares with 2 decimals and en-US grouping", () => {
    expect(formatArea(123_456, "ha")).toBe("12.35 ha");
    expect(formatArea(12_345_678_900, "ha")).toBe("1,234,567.89 ha");
    expect(formatArea(0, "ha")).toBe("0.00 ha");
  });
  it("square metres, whole numbers", () => {
    expect(formatArea(1234.4, "m2")).toBe("1,234 m²");
    expect(formatArea(0.4, "m2")).toBe("0 m²");
  });
  it("square kilometres: 2 decimals, ~3 significant digits below 1 km²", () => {
    expect(formatArea(12_702_929.6, "km2")).toBe("12.70 km²");
    expect(formatArea(12_300, "km2")).toBe("0.0123 km²");
    expect(formatArea(271_953, "km2")).toBe("0.272 km²");
  });
  it("international acres", () => {
    expect(formatArea(4046.8564224, "acres")).toBe("1.00 acres");
    expect(formatArea(10_000, "acres")).toBe("2.47 acres");
    expect(formatArea(1_130_921.9, "acres")).toBe("279.46 acres");
  });
  it("non-finite input renders a dash", () => {
    expect(formatArea(NaN, "ha")).toBe("—");
    expect(formatArea(Infinity, "m2")).toBe("—");
  });
});

describe("formatAreaAuto", () => {
  it("m² below 1 ha, ha from 1 ha", () => {
    expect(formatAreaAuto(9_999.4)).toBe("9,999 m²");
    expect(formatAreaAuto(10_000)).toBe("1.00 ha");
    expect(formatAreaAuto(1_130_921.9)).toBe("113.09 ha");
  });
});

describe("formatLength", () => {
  it("metres below 1 km, kilometres above", () => {
    expect(formatLength(4.26)).toBe("4.3 m");
    expect(formatLength(400.14)).toBe("400 m");
    expect(formatLength(999.4)).toBe("999 m");
    expect(formatLength(999.6)).toBe("1.00 km");
    expect(formatLength(13_412.53)).toBe("13.41 km");
    expect(formatLength(299_395.9)).toBe("299.40 km");
    expect(formatLength(1_234_567)).toBe("1,234.57 km");
    expect(formatLength(NaN)).toBe("—");
  });
});

describe("formatLngLat", () => {
  it("decimal, latitude first, 5 decimals, hemisphere letters", () => {
    expect(formatLngLat([74.590123, 42.874612], "decimal")).toBe("42.87461° N, 74.59012° E");
    expect(formatLngLat([-60.5, -34.6])).toBe("34.60000° S, 60.50000° W");
  });
  it("DMS with 0.1″ precision and carry", () => {
    // 42.87 = 42° 52′ 12″; 74.59 = 74° 35′ 24″
    expect(formatLngLat([74.59, 42.87], "dms")).toBe("42°52′12.0″ N, 74°35′24.0″ E");
    // 59.99″ rounds up and carries into minutes and degrees
    expect(formatLngLat([0.99999999, -10.5], "dms")).toBe("10°30′00.0″ S, 1°00′00.0″ E");
  });
  it("non-finite renders a dash", () => {
    expect(formatLngLat([NaN, 1])).toBe("—");
  });
});
