// Morning review 19 Dec 2026, finding 6: strict number entry. Each case marked "reviewed" failed on ea8c59b.
import { describe, expect, it } from "vitest";
import { formatNumber, inputText, NUMBER_TAG, parseLocaleNumber, type Locale } from "../core";

const NBSP = "\u00A0", NNBSP = "\u202F";

describe("parseLocaleNumber", () => {
  it("rejects malformed grouping (reviewed: '1 2' gave 12, '1 2,3 4' gave 12.34)", () => {
    for (const s of ["1 2", "1 2,3 4", "12 34", "1 2345", "1  234", "12,34,5", "1,2345,678", "1 234 5", ",5", "5,", "1.234.567", "1,234 567"]) {
      for (const l of [undefined, "en", "ru", "ky"] as const) expect([s, l, parseLocaleNumber(s, l)]).toEqual([s, l, null]);
    }
  });
  it("accepts what English formatNumber shows (reviewed: '1,234.56' was rejected)", () => {
    expect(parseLocaleNumber(formatNumber("en", 1234.56), "en")).toBe(1234.56);
    expect(parseLocaleNumber("1,234,567.5", "en")).toBe(1234567.5);
    expect(parseLocaleNumber("1,234.56")).toBe(1234.56);
  });
  it("accepts Russian and Kyrgyz grouping with any space kind", () => {
    for (const sp of [" ", NBSP, NNBSP]) {
      expect(parseLocaleNumber(`1${sp}234,5`, "ru")).toBe(1234.5);
      expect(parseLocaleNumber(`12${sp}345${sp}678`, "ky")).toBe(12345678);
    }
    expect(parseLocaleNumber(formatNumber("ru", 1234.56), "ru")).toBe(1234.56);
    expect(parseLocaleNumber(formatNumber("ky", 98765.4), "ky")).toBe(98765.4);
  });
  it("comma-grouped thousands are not accepted in Russian or Kyrgyz", () => {
    expect(parseLocaleNumber("1,234.5", "ru")).toBeNull();
    expect(parseLocaleNumber("1,234,567", "ky")).toBeNull();
  });
  it("'1,234' is 1.234 in Russian/Kyrgyz and ambiguous in English or with no locale", () => {
    expect(parseLocaleNumber("1,234", "ru")).toBe(1.234);
    expect(parseLocaleNumber("1,234", "ky")).toBe(1.234);
    expect(parseLocaleNumber("1,234", "en")).toBeNull();
    expect(parseLocaleNumber("1,234")).toBeNull();
    // unambiguous comma decimals stay accepted everywhere
    for (const l of [undefined, "en", "ru", "ky"] as const) {
      expect(parseLocaleNumber("0,75", l)).toBe(0.75);
      expect(parseLocaleNumber("0,300", l)).toBe(0.3);
      expect(parseLocaleNumber("12,5", l)).toBe(12.5);
      expect(parseLocaleNumber("1234,567", l)).toBe(1234.567);
      expect(parseLocaleNumber(" 12.5 ", l)).toBe(12.5);
    }
  });
  it("rejects non-finite and exponent forms", () => {
    for (const s of ["NaN", "Infinity", "-Infinity", "1e5", "1E-3", "0x10", "9".repeat(400), "", " ", "-", "+5", "abc", "5 mm"]) expect(parseLocaleNumber(s, "en")).toBeNull();
  });
  it("keeps a minus sign", () => {
    expect(parseLocaleNumber("-2,5", "ru")).toBe(-2.5);
    expect(parseLocaleNumber("\u22122.5", "en")).toBe(-2.5);
  });
});

describe("inputText round trip", () => {
  const values = [0, 0.1, 0.3, 0.75, 0.8, 1, 2.5, 10, 25, 34.56, 1234.5, 0.0000001, 0.30000000000000004, 123456.789];
  it.each(["en", "ru", "ky"] as Locale[])("%s: shown value parses back to the same number", (l) => {
    for (const v of values) expect(parseLocaleNumber(inputText(l, v), l)).toBe(v);
  });
  it("switching language keeps the number unchanged", () => {
    for (const v of values) {
      const ru = parseLocaleNumber(inputText("ru", v), "ru")!;
      const en = parseLocaleNumber(inputText("en", ru), "en")!;
      expect(parseLocaleNumber(inputText("ky", en), "ky")).toBe(v);
    }
  });
  it("never shows an exponent", () => {
    expect(inputText("en", 0.0000001)).toBe("0.0000001");
    expect(inputText("ru", 0.0000001)).toBe("0,0000001");
  });
});

describe("Kyrgyz numbers", () => {
  it("use the decimal comma even where the browser has no Kyrgyz number data", () => {
    expect(NUMBER_TAG.ky).toBe("ru-RU");
    expect(formatNumber("ky", 12.5, 1)).toBe("12,5");
  });
});
