/**
 * Problems found in the live test of 2026-12-22. SYNTHETIC responses for a fictional field.
 *  1: "none was clear enough" was shown although only the newest 6 of 11 passes had been checked.
 *  3: an irrigation efficiency of 7 was sent and the service's refusal did not name the box.
 *  9: "ET₀ comparison over 0 days: mean difference — mm/day".
 */
import { describe, expect, it } from "vitest";
import en from "@/lib/i18n/en";
import ky from "@/lib/i18n/ky";
import ru from "@/lib/i18n/ru";
import { et0ComparisonText, noClearImageText, seasonStatusText } from "../explain";
import { inputLimitProblem, INPUT_LIMITS } from "../payload";
import type { ObservationsResponse, SeasonEntry } from "../types";

const LANGS = [{ t: en, locale: "en" }, { t: ru, locale: "ru" }, { t: ky, locale: "ky" }] as const;
const obs = (status: string, search: object) => ({ status, search: { adapter: "x", from: "2026-11-07", to: "2026-12-22", errors: [], ...search } }) as unknown as ObservationsResponse;

describe("no clear satellite image", () => {
  for (const L of LANGS) {
    it(`${L.locale}: says "none" only when every pass was checked`, () => {
      const all = noClearImageText(obs("no_clear_scene", { found: 11, passesAnalysed: 6, passesFound: 11, passesChecked: 11, allPassesChecked: true }), L);
      expect(all).toBe(L.t.reasons.no_clear_scene);
      const part = noClearImageText(obs("no_clear_scene_in_checked_passes", { found: 30, passesAnalysed: 6, passesFound: 32, passesChecked: 30, allPassesChecked: false }), L);
      expect(part).toContain(L.t.reasons.no_clear_scene_in_checked_passes);
      expect(part.match(/\d+/g)?.sort()).toEqual(["30", "32"]); // Kyrgyz names the total first
    });
    it(`${L.locale}: does not trust "no clear image" from a service that checks only the newest passes`, () => {
      expect(noClearImageText(obs("no_clear_scene", { found: 11, passesAnalysed: 6 }), L)).toBe(L.t.reasons.no_clear_scene_in_checked_passes);
      expect(noClearImageText(obs("no_clear_scene", { found: 6, passesAnalysed: 6 }), L)).toBe(L.t.reasons.no_clear_scene);
    });
    it(`${L.locale}: gives no count when the search itself was cut off`, () => {
      const cut = noClearImageText(obs("no_clear_scene_in_checked_passes", { found: 60, passesAnalysed: 6, passesFound: 20, passesChecked: 20, allPassesChecked: false }), L);
      expect(cut).toBe(L.t.reasons.no_clear_scene_in_checked_passes);
    });
    it(`${L.locale}: every new status has its own text`, () => {
      expect(L.t.reasons.scenes_unreadable).toBeTruthy();
      expect(noClearImageText(obs("scenes_unreadable", { found: 3, passesFound: 3, passesChecked: 0, allPassesChecked: false }), L)).toContain(L.t.reasons.scenes_unreadable);
    });
  }
  it("earlier seasons: an answer that does not say every pass was checked is not a claim about all of them", () => {
    const season = (s: object) => ({ year: 2025, from: "", to: "", summary: {}, ...s }) as unknown as SeasonEntry;
    expect(seasonStatusText(season({ status: "no_clear_scene" }))).toBe(en.reasons.no_clear_scene_in_checked_passes);
    expect(seasonStatusText(season({ status: "no_clear_scene", passes: { passesFound: 2, passesChecked: 2, allPassesChecked: true } }))).toBe(en.reasons.no_clear_scene);
    expect(seasonStatusText(season({ status: "no_scene" }))).toBe(en.reasons.no_scene);
  });
});

describe("form limits", () => {
  it("accepts each limit itself and refuses values just outside it", () => {
    for (const [key, { min, max }] of Object.entries(INPUT_LIMITS)) {
      const k = key as keyof typeof INPUT_LIMITS;
      expect(inputLimitProblem(k, min), `${key} min`).toBe(false);
      expect(inputLimitProblem(k, max), `${key} max`).toBe(false);
      expect(inputLimitProblem(k, min - 1e-6), `${key} below`).toBe(true);
      expect(inputLimitProblem(k, max + 1e-6), `${key} above`).toBe(true);
    }
  });
  it("refuses the value of the live test, and an empty box is not a wrong value", () => {
    expect(inputLimitProblem("efficiency", 7)).toBe(true);
    expect(inputLimitProblem("efficiency", 0.7)).toBe(false);
    expect(inputLimitProblem("efficiency", null)).toBe(false);
  });
});

describe("ET₀ comparison", () => {
  for (const L of LANGS) {
    it(`${L.locale}: is left out when there was nothing to compare`, () => {
      expect(et0ComparisonText({ n: 0 }, L)).toBe("");
      expect(L.t.results.weatherNote).not.toMatch(/ET₀/);
      expect(et0ComparisonText({ n: 45, meanDifferenceMm: 0.12 }, L)).toMatch(/45.*0[.,]12/);
    });
  }
});
