// Morning review 19 Dec 2026, findings 1 and 2: delivery text and excluded events (synthetic values).
import { describe, expect, it } from "vitest";
import { describeDelivery, describeExcluded, floor1 } from "../explain";
import ru from "@/lib/i18n/ru";
import ky from "@/lib/i18n/ky";
import type { Branch } from "../types";

const br = (over: Partial<Branch>): Branch => ({
  rows: [], firstRawCrossing: null, events: {}, feasibleWithoutStress: true,
  totals: { potentialEtcMm: 0, actualEtaMm: 0, unmetMm: 0, netIrrigationMm: 0, grossIrrigationMm: 0, grossVolumeM3: 0, pumpHours: 0, stressDays: 0, minKs: 1, maxAbsResidualMm: 0 },
  ...over,
});

describe("describeDelivery", () => {
  it("names the daily pump arithmetic when recorded water and the plan share a day", () => {
    const t = describeDelivery(br({
      deliveryFeasible: false, deliveryChecks: ["daily_pump_hours"],
      deliveryIssues: [{ date: "2025-07-20", issue: "pump_hours_exceed_one_day", hours: 34.7222, recordedNetMm: 25, additionalNetMm: 25, remainingNetMm: 9.56 }],
    }));
    expect(t).toBe("no: 20 Jul 2025: 25.0 mm already applied + 25.0 mm more needs 34.7 pump hours; only 9.5 mm more fits that day");
  });
  it("rounds what is left DOWN (9.56 is shown as 9.5, never 9.6)", () => {
    const t = describeDelivery(br({ deliveryFeasible: false, deliveryChecks: ["daily_pump_hours"],
      deliveryIssues: [{ date: "2025-07-20", issue: "pump_hours_exceed_one_day", hours: 30, recordedNetMm: 25, additionalNetMm: 10, remainingNetMm: 9.56 }] }));
    expect(t).toContain("only 9.5 mm");
    expect(floor1(34.56)).toBe(34.5);
    expect(floor1(9.6)).toBe(9.6);
  });
  it("never says yes when nothing was checked", () => {
    expect(describeDelivery(br({ deliveryFeasible: null, deliveryChecks: [] }))).toBe("not checked");
    expect(describeDelivery(br({ deliveryFeasible: true, deliveryChecks: [] }))).toBe("not checked");
  });
  it("says when pump hours were not checked", () => {
    expect(describeDelivery(br({ deliveryFeasible: true, deliveryChecks: ["per_event_limit"] }))).toBe("yes (pump hours not checked: flow unknown)");
    expect(describeDelivery(br({ deliveryFeasible: true, deliveryChecks: ["daily_pump_hours"] }))).toBe("yes");
  });
});

describe("describeExcluded", () => {
  it("reports every event that was not simulated, with its reason", () => {
    const t = describeExcluded("Your plan", br({ excludedEvents: [
      { date: "2025-07-26", netMm: 20, reason: "after_season_end", seasonEnd: "2025-07-22" },
      { date: "2025-07-25", netMm: 10, reason: "no_weather_for_date" },
    ] }));
    expect(t).toHaveLength(2);
    expect(t[0]).toContain("26 Jul 2025");
    expect(t[0]).toContain("22 Jul 2025");
    expect(t[1]).toContain("weather");
  });
  it("is empty for an empty schedule", () => {
    expect(describeExcluded("Your plan", br({ excludedEvents: [] }))).toEqual([]);
  });
});

describe("delivery and excluded text in Russian and Kyrgyz (draft translations, pending native review)", () => {
  const issue = { date: "2025-07-20", issue: "pump_hours_exceed_one_day", hours: 34.7222, recordedNetMm: 25, additionalNetMm: 25, remainingNetMm: 9.56 };
  it("uses decimal commas and the local date form", () => {
    const r = describeDelivery(br({ deliveryFeasible: false, deliveryChecks: ["daily_pump_hours"], deliveryIssues: [issue] }), { t: ru, locale: "ru" });
    expect(r).toContain("25,0");
    expect(r).toContain("9,5");
    expect(r).toContain("34,7");
    const k = describeDelivery(br({ deliveryFeasible: false, deliveryChecks: ["daily_pump_hours"], deliveryIssues: [issue] }), { t: ky, locale: "ky" });
    expect(k).toContain("20.07.2025");
    expect(k).toContain("9,5");
  });
  it("names every excluded event", () => {
    const e = br({ excludedEvents: [{ date: "2025-07-26", netMm: 20, reason: "after_season_end", seasonEnd: "2025-07-22" }] });
    expect(describeExcluded("План", e, { t: ky, locale: "ky" })[0]).toContain("26.07.2025");
    expect(describeExcluded("План", e, { t: ru, locale: "ru" })[0]).toMatch(/2025/);
  });
});
