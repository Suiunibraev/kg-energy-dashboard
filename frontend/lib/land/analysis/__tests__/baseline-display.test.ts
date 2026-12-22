/**
 * Review of PR 32 at 92523a1, m3: the water-balance rank, the reason it is withheld and an ERA5 baseline
 * fallback are shown to the farmer in every language, not only sent by the API. SYNTHETIC responses.
 */
import { describe, expect, it } from "vitest";
import en from "@/lib/i18n/en";
import ru from "@/lib/i18n/ru";
import ky from "@/lib/i18n/ky";
import { describeWeather, pastYearsComparable } from "@/lib/land/analysis/explain";
import type { WeatherResponse } from "@/lib/land/analysis/types";

const LANGS = [{ t: en, locale: "en" }, { t: ru, locale: "ru" }, { t: ky, locale: "ky" }] as const;

function weather(baseline: Record<string, unknown>, cwb30Mm: number | null = -80): WeatherResponse {
  return {
    indicators: { p7Mm: 3, p30Mm: 20, cwb30Mm, windowEnd: "2026-07-01", missingDays30: 0 },
    baseline: { status: "ok", comparable: true, years: "1991-2025", n: 35, p30Percentile: 40, ...baseline },
    notice: null, flags: [],
  } as unknown as WeatherResponse;
}

describe("baseline lines", () => {
  it.each(LANGS)("shows the water-balance rank with the compared value ($locale)", (L) => {
    const lines = describeWeather(weather({ cwb30Percentile: 23, cwb30CompareMm: -95 }), L as never);
    const line = lines.find((x) => x.includes("ET₀"))!;
    expect(line).toBeDefined();
    expect(line.replace(/[\u00a0\u202f\u2212]/g, (c) => (c === "\u2212" ? "-" : " "))).toMatch(/-95/);
    expect(line).toContain("23");
    expect(line).toContain("1991-2025");
  });

  it("uses the current window's own value on the Open-Meteo path (no cwb30CompareMm)", () => {
    const lines = describeWeather(weather({ cwb30Percentile: 50 }, -80), { t: en, locale: "en" } as never);
    expect(lines.some((x) => x.includes("was -80 mm") || x.includes("was −80 mm"))).toBe(true);
  });

  it.each(LANGS)("says why the water balance is not ranked ($locale)", (L) => {
    for (const reason of ["insufficient_baseline_years", "grid_elevation_missing", "current_window_incomplete",
      "baseline_et0_definition_differs", "something_new"]) {
      const lines = describeWeather(weather({ cwb30Percentile: null, cwb30PercentileReason: reason }), L as never);
      const why = L.t.explain.balanceReasons[reason] ?? L.t.explain.balanceReasons.other;
      expect(lines).toContain(L.t.explain.balanceNoRank(why));
      expect(why.length).toBeGreaterThan(5);
    }
  });

  it.each(LANGS)("shows an ERA5 fallback with its reason ($locale)", (L) => {
    const lines = describeWeather(weather({ cwb30Percentile: null, cwb30PercentileReason: "baseline_et0_definition_differs",
      fallbackFrom: { source: "era5", reason: "outside_coverage" } }), L as never);
    expect(lines).toContain(L.t.explain.baselineFallback(L.t.explain.fallbackReasons.outside_coverage));
    const other = describeWeather(weather({ fallbackFrom: { source: "era5", reason: "http_error" } }), L as never);
    expect(other).toContain(L.t.explain.baselineFallback(L.t.explain.fallbackReasons.other));
  });

  it("no fallback sentence and no rank line when the baseline is unavailable", () => {
    const w = weather({});
    (w as { baseline: unknown }).baseline = { status: "unavailable", reason: "unreachable", fallbackFrom: { source: "era5", reason: "x" } };
    const lines = describeWeather(w, { t: en, locale: "en" } as never);
    expect(lines).toContain(en.explain.noBaseline);
    expect(lines.some((x) => x.includes("Open-Meteo") || x.includes("ET₀"))).toBe(false);
  });

  it("English ordinals are correct", () => {
    for (const [n, w] of [["1", "1st"], ["2", "2nd"], ["3", "3rd"], ["11", "11th"], ["12", "12th"], ["13", "13th"], ["21", "21st"], ["23", "23rd"], ["40", "40th"], ["100", "100th"]]) {
      expect(en.explain.percentile(n, "1991-2025", 35)).toContain(`the ${w} percentile`);
      expect(en.explain.balancePercentile("-5", n, "1991-2025", 35)).toContain(`the ${w} percentile`);
    }
  });

  it("translations differ from English (drafts, pending native review)", () => {
    expect(ru.explain.baselineFallback("x")).not.toBe(en.explain.baselineFallback("x"));
    expect(ky.explain.balanceNoRank("x")).not.toBe(en.explain.balanceNoRank("x"));
  });
});

describe("past years that are not comparable (KNOWN_ISSUES WX-12)", () => {
  const notice = { level: "dry_period", text: "SYNTHETIC dry notice", percentile: 3, n: 35 };
  const ranked = { p30Percentile: 3, cwb30Percentile: 4, cwb30CompareMm: -95, fallbackFrom: { source: "era5", reason: "http_error" } };
  const cases: [string, Record<string, unknown>][] = [
    ["new backend: withheld", { status: "withheld", reason: "precipitation_sources_differ", comparable: false }],
    ["older backend or saved result: a rank without the mark", { ...ranked, comparable: undefined }],
    ["a rank marked not comparable", { ...ranked, comparable: false }],
  ];
  for (const L of LANGS) {
    it.each(cases)(`${L.locale}: %s shows the reason, no rank and no dry notice`, (_name, baseline) => {
      const w = { ...weather(baseline), notice } as unknown as WeatherResponse;
      const lines = describeWeather(w, L as never);
      expect(lines).toHaveLength(2); // the 30-day total and the reason
      expect(lines[0]).toContain("20");
      expect(lines[1]).toBe(L.t.explain.pastYearsNotComparable);
      expect(pastYearsComparable(w)).toBe(false);
    });
  }

  it("a comparable baseline still shows the rank and the notice", () => {
    const w = { ...weather({}), notice } as unknown as WeatherResponse;
    const lines = describeWeather(w, { t: en, locale: "en" } as never);
    expect(lines.some((x) => x.includes("40th percentile"))).toBe(true);
    expect(lines).toContain("SYNTHETIC dry notice");
    expect(lines).not.toContain(en.explain.pastYearsNotComparable);
  });

  it("an unknown 30-day total is not said to be left uncompared", () => {
    const w = weather({ status: "unavailable", comparable: undefined });
    w.indicators.p30Mm = null;
    expect(describeWeather(w, { t: en, locale: "en" } as never)).toEqual([en.explain.rain30Unknown, en.explain.noBaseline]);
  });

  it("the reason is translated (drafts, pending native review)", () => {
    expect(new Set(LANGS.map((L) => L.t.explain.pastYearsNotComparable)).size).toBe(3);
  });
});
