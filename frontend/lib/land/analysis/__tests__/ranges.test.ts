/**
 * Ranges for the watering date and amount: what the page asks for, what it says in each language, and that a
 * backend without the option still gives a water balance. SYNTHETIC responses; the field is fictional.
 */
import { describe, expect, it, vi } from "vitest";
import en from "@/lib/i18n/en";
import ky from "@/lib/i18n/ky";
import ru from "@/lib/i18n/ru";
import { describeBalance } from "@/lib/land/analysis/explain";
import { defaultInputs } from "@/lib/land/analysis/payload";
import { rangesOption, roundSpread, usableRanges } from "@/lib/land/analysis/ranges";
import { runAnalysis } from "@/lib/land/analysis/run";
import type { AnalysisInputs, IrrigationRanges, SoilResponse, WaterBalanceResponse } from "@/lib/land/analysis/types";
import type { Field, FieldMeasurement } from "@/lib/land/types";

const LANGS = [{ t: en, locale: "en" }, { t: ru, locale: "ru" }, { t: ky, locale: "ky" }] as const;
const DAYS = ["2026-07-08", "2026-07-09", "2026-07-10", "2026-07-11", "2026-07-12", "2026-07-13", "2026-07-14", "2026-07-15"];

type Shortage = NonNullable<IrrigationRanges["shortage"]>;
const okRanges = (s: Partial<Shortage>, refill: IrrigationRanges["refill"] = null): IrrigationRanges => ({
  schema: "dala.ranges.v1", status: "ok", shortage: { verdict: "between", earliest: DAYS[1], latest: DAYS[6], best: DAYS[4], days: 8, lean: null, likelyToday: false, ...s }, refill,
});

function balance(ranges?: unknown, crossing: string | null = DAYS[4]): WaterBalanceResponse {
  return {
    schema: "dala.waterbalance.v2", status: "ok", flags: [], singlePrescriptionAllowed: true, window: { start: DAYS[0], today: DAYS[0], horizonEnd: DAYS[7], seasonEnd: "2026-09-01" },
    quality: { projectionDaysCovered: 8, projectionDaysExpected: 8, reasons: [] },
    initialStates: { recorded: { initialDepletionMm: 0, replay: [], currentDepletionMm: 20, currentTawMm: 150, currentRawMm: 75, branches: { no_additional_irrigation: { rows: DAYS.map((date) => ({ date })), firstRawCrossing: crossing, events: {} } } } },
    sensitivity: { status: "ok", ranked: [{ input: "field capacity", measurement: "soil texture test", spread: 1 }], skipped: [] },
    ...(ranges === undefined ? {} : { ranges }),
  } as unknown as WaterBalanceResponse;
}
const text = (b: WaterBalanceResponse, L: (typeof LANGS)[number] = LANGS[0]) => describeBalance(b, L as never).join("\n").replace(/[\u00a0\u202f]/g, " ");

describe("what the farmer reads", () => {
  it("gives the range with the best estimate beside it, for the date and the amount", () => {
    const s = text(balance(okRanges({}, { date: DAYS[5], netMm: { low: 40, best: 60, high: 90 }, volumeM3: { low: 1104, best: 1774, high: 2948 }, moreThanOneDay: "no", afterRecovery: false })));
    expect(s).toContain("between 9 July and 14 July. Best estimate: 12 July.");
    expect(s).toContain("on 13 July would take about 1,100 to 3,000 m³. Best estimate: 1,800 m³.");
    expect(s).toContain("has not been checked on fields in Kyrgyzstan");
    expect(s).not.toMatch(/projected to start running short/);
    expect(s).toContain("would most improve this estimate: soil texture test");
  });
  it("falls back to millimetres when the efficiency is unknown", () => {
    expect(text(balance(okRanges({}, { date: DAYS[5], netMm: { low: 41.2, best: 60, high: 89.1 }, volumeM3: null, moreThanOneDay: "no", afterRecovery: false })))).toContain("about 41 to 90 mm of water in the soil. Best estimate: 60 mm.");
  });
  it("cannot tell yet: no single date anywhere, one paired measurement named", () => {
    const s = text(balance(okRanges({ verdict: "cannot_tell", earliest: DAYS[0], latest: null })));
    expect(s).toContain("cannot tell yet");
    expect(s).toContain("any day from today to 15 July, or later");
    expect(s).toContain("same probe a day or two after a full watering");
    expect(s).not.toContain("12 July");
    expect(s).not.toContain("soil texture test");
    expect(text(balance(okRanges({ verdict: "cannot_tell", earliest: DAYS[0], latest: DAYS[7] })))).not.toContain("or later");
  });
  it("an open end says so, with or without a best date", () => {
    expect(text(balance(okRanges({ verdict: "open_ended", earliest: DAYS[2], latest: null })))).toContain("from 10 July on, or not by 15 July at all. Best estimate: 12 July.");
    expect(text(balance(okRanges({ verdict: "open_ended", earliest: DAYS[2], latest: null, best: null }), null))).toContain("Best estimate: no shortage by then.");
  });
  it("a date that does not move, today, and no shortage", () => {
    expect(text(balance(okRanges({ verdict: "one_day", earliest: DAYS[3], latest: DAYS[3], best: DAYS[3] })))).toMatch(/running short on 11 July\. This also held in most/);
    expect(text(balance(okRanges({ verdict: "one_day", earliest: DAYS[0], latest: DAYS[0], best: DAYS[0] })))).toMatch(/by the end of today\. This also held/);
    expect(text(balance(okRanges({ verdict: "none_in_window", earliest: null, latest: null, best: null }), null))).toMatch(/not projected to run short in the 8 .*This also held/);
  });
  it("says nothing the calculation does not support, in each state", () => {
    const open = (s: Partial<Shortage>, refill: IrrigationRanges["refill"] = null, over: Partial<WaterBalanceResponse> = {}) => text({ ...balance(okRanges(s, refill)), ...over });
    const amount = { date: DAYS[5], netMm: { low: 40, best: 60, high: 90 }, volumeM3: null, moreThanOneDay: "yes" as const, afterRecovery: false };
    expect(open({ lean: "earlier" })).toContain("sooner than in the best estimate");
    const last = { verdict: "open_ended", earliest: DAYS[7], latest: null } as const;
    expect(open({ ...last, best: null })).toContain("could run short on 15 July, or not in these days at all. Best estimate: no shortage by then.");
    expect(open({ ...last, best: DAYS[7] })).toContain("Best estimate: 15 July.");
    expect(open({ lean: "later" })).toContain("later than in the best estimate, or not at all");
    expect(open({})).not.toMatch(/more than half/i);
    expect(open({}, amount)).toContain("it takes more than one day");
    expect(open({}, { ...amount, moreThanOneDay: "maybe" })).toContain("it can take more than one day");
    expect(open({}, { ...amount, moreThanOneDay: "no", afterRecovery: false })).not.toContain("more than one day");
    expect(open({})).toContain("Up to one in five of these calculations fell outside a range");
    const same = { verdict: "one_day", earliest: DAYS[3], latest: DAYS[3], best: DAYS[3] } as const;
    expect(open(same)).not.toContain("fell outside"); // no range shown
    expect(open(same, amount)).toContain("fell outside");
    const unsure = { verdict: "cannot_tell", earliest: DAYS[0], latest: null, lean: "earlier" } as const;
    const ends = { window: { start: DAYS[0], today: DAYS[0], horizonEnd: DAYS[7], seasonEnd: DAYS[7] } } as Partial<WaterBalanceResponse>;
    expect(open(unsure, null, ends)).toContain("to 15 July, or not at all this season");
    expect(open(unsure)).not.toMatch(/this season|best estimate/);
    expect(open(unsure, null, { rainFed: true })).toContain("after rain that soaks the root zone");
    expect(open(unsure, null, { rainFed: true })).not.toContain("full watering");
  });
  it.each(LANGS)("every kind of answer is complete in $locale", (L) => {
    const day = (n: number) => (L.locale === "ky" ? `${String(n).padStart(2, "0")}.07.2026` : L.locale === "ru" ? `${n} июля` : `${n} July`);
    const amount = { date: DAYS[5], netMm: { low: 1, best: 2, high: 3 }, volumeM3: { low: 410, best: 560, high: 760 }, moreThanOneDay: "no" as const, afterRecovery: false };
    const between = text(balance(okRanges({}, amount)), L);
    for (const x of [day(9), day(14), day(12), "410", "760", "560"]) expect(between).toContain(x);
    const unsure = text(balance(okRanges({ verdict: "cannot_tell", earliest: DAYS[0], latest: null })), L);
    expect(unsure).toContain(day(15));
    expect(unsure).not.toContain(day(12));
    for (const v of ["open_ended", "one_day", "none_in_window"] as const) {
      expect(text(balance(okRanges({ verdict: v, earliest: DAYS[2], latest: v === "one_day" ? DAYS[2] : null, best: null })), L)).not.toMatch(/undefined|null|NaN|Invalid|%/);
    }
  });
});

describe("answers without a usable range", () => {
  it("no range in the answer (old backend, older saved result, map without low and high values): a rough estimate", () => {
    const s = text(balance());
    expect(s).toContain("projected to start running short on 2026-07-12");
    expect(s).toContain("There is no range for this result, so treat it as a rough estimate");
  });
  it("asked but not possible: the single date is called a rough estimate", () => {
    const s = text(balance({ schema: "dala.ranges.v1", status: "unavailable", reason: "soil_map_unusable" }));
    expect(s).toContain("projected to start running short on 2026-07-12");
    expect(s).toContain("treat it as a rough estimate");
  });
  it("another version, an unknown verdict or a broken block is not shown", () => {
    for (const r of [{ ...okRanges({}), schema: "dala.ranges.v2" }, okRanges({ verdict: "maybe" as never }), { schema: "dala.ranges.v1", status: "ok" }]) {
      expect(usableRanges(balance(r))).toBeNull();
    }
  });
});

it("rounding never narrows a range and keeps the best estimate inside", () => {
  for (const s of [{ low: 1104, best: 1774, high: 2948 }, { low: 0, best: 0.4, high: 0.7 }, { low: 0, best: 0, high: 0 }, { low: 99.9, best: 100, high: 100.1 }, { low: 750, best: 750, high: 750 }]) {
    const r = roundSpread(s);
    expect(r.low).toBeLessThanOrEqual(s.low + 1e-6);
    expect(r.high).toBeGreaterThanOrEqual(s.high - 1e-6);
    expect(r.best).toBeGreaterThanOrEqual(r.low);
    expect(r.best).toBeLessThanOrEqual(r.high);
  }
});

/* ---------------- request ---------------- */

const stat = (a: number, b: number, c: number) => ({ "Q0.05": a, mean: b, "Q0.95": c });
const soil = (over: object = {}): SoilResponse => ({
  schema: "dala.soil.v1", default: "fc33", caveats: [], source: { name: "", url: "", licence: "", resolutionM: 250 },
  layers: { fc33: [{ topM: 0, bottomM: 1, thetaFc: 0.27, thetaWp: 0.135 }], fc10: [] },
  rows: [{ top_m: 0, bottom_m: 1, wv0033: stat(0.2, 0.3, 0.4), wv1500: stat(0.1, 0.15, 0.2), cfvo: stat(0, 0.1, 0.3), ...over }],
});
const field = { id: "f1", name: "SECRET NAME", crop: "maize", plantingDate: "2026-05-01", irrigation: "furrow", landClass: "irrigated", notes: "",
  boundary: { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[74.6, 42.8], [74.61, 42.8], [74.61, 42.81], [74.6, 42.8]]] } } } as unknown as Field;
const known: AnalysisInputs = { ...defaultInputs(field), initial: { kind: "depletion", date: "2026-07-01", depletionMm: 0 } };

describe("what the page asks for", () => {
  it("sends the map's low, middle and high values, or says the values are the grower's own", () => {
    expect(rangesOption(known, soil())).toEqual({ soilMap: [{ topM: 0, bottomM: 1, fc: [0.2, 0.3, 0.4], wp: [0.1, 0.15, 0.2], stones: [0, 0.1, 0.3] }] });
    expect(rangesOption({ ...known, soilSource: "manual" }, null)).toEqual({ soilMap: null });
    expect(rangesOption(known, soil({ cfvo: undefined }))!.soilMap![0].stones).toEqual([0, 0, 0]);
  });
  it("asks for nothing when it could only be refused or misleading", () => {
    expect(rangesOption({ ...known, initial: { kind: "unknown" } }, soil())).toBeNull();
    expect(rangesOption(known, null)).toBeNull();
    expect(rangesOption(known, { ...soil(), rows: undefined })).toBeNull();
    expect(rangesOption(known, soil({ wv1500: { mean: 0.15, "Q0.05": null, "Q0.95": 0.2 } }))).toBeNull();
    expect(rangesOption(known, soil({ cfvo: { mean: 0.1 } }))).toBeNull();
  });

  const run = async (answer: (body: Record<string, unknown>) => Response) => {
    const asked: Record<string, unknown>[] = [];
    const fetcher = vi.fn(async (u: string | URL | Request, init?: RequestInit) => {
      const name = String(u).split("/").pop();
      if (name === "weather") return Response.json({ schema: "dala.weather.v1", today: "2026-07-08", days: [], indicators: {}, baseline: { status: "unavailable" }, flags: [] });
      if (name === "soil") return Response.json(soil());
      if (name !== "water-balance") return Response.json({}, { status: 503 });
      asked.push(JSON.parse(String(init?.body)));
      return answer(asked[asked.length - 1]);
    });
    const res = await runAnalysis(field, { areaHa: 2, centroid: [74.6, 42.8] } as unknown as FieldMeasurement, known, { fetcher: fetcher as unknown as typeof fetch, now: () => new Date("2026-07-08T06:00:00Z") });
    return { asked, balance: res.balance };
  };
  const refusal = () => Response.json({ detail: [{ type: "extra_forbidden", loc: ["body", "ranges"], msg: "Extra inputs are not permitted" }] }, { status: 422 });

  it("a backend that refuses the option is asked again without it", async () => {
    const { asked, balance: b } = await run((body) => ("ranges" in body ? refusal() : Response.json(balance())));
    expect(asked.map((x) => "ranges" in x)).toEqual([true, false]);
    expect(b.status).toBe("ok");
  });
  it("a new backend is asked once; no name leaves the device", async () => {
    const { asked, balance: b } = await run(() => Response.json(balance(okRanges({}))));
    expect(asked).toHaveLength(1);
    expect(JSON.stringify(asked)).not.toContain("SECRET");
    expect(b.status).toBe("ok");
  });
  it("other failures are not retried", async () => {
    const { asked, balance: b } = await run(() => Response.json({ detail: { code: "initial_depletion", message: "" } }, { status: 422 }));
    expect(asked).toHaveLength(1);
    expect(b).toMatchObject({ status: "error", code: "initial_depletion" });
  });
});

describe("findings of the separate review of be6c637", () => {
  const wide = { verdict: "cannot_tell", earliest: DAYS[0], latest: null, best: DAYS[0] } as const;
  const amount = { date: DAYS[7], netMm: { low: 10, best: 20, high: 30 }, volumeM3: null, moreThanOneDay: "no", afterRecovery: true } as const;

  it("says that a shortage today is likely, also when it cannot tell the date", () => {
    for (const L of LANGS) {
      const said = L.t.explain.rangeLikelyToday;
      expect(text(balance(okRanges({ ...wide, likelyToday: true })), L)).toContain(said);
      expect(text(balance(okRanges({ ...wide })), L)).not.toContain(said);
      const early = text(balance(okRanges({ earliest: DAYS[0], lean: "earlier", likelyToday: true })), L);
      expect(early).toContain(said);
      expect(early).not.toContain(L.t.explain.rangeEarlier);
    }
  });

  it("says when the amount belongs to a later shortage, so nobody waits for that day", () => {
    for (const L of LANGS) {
      expect(text(balance(okRanges({}, amount)), L)).toContain(L.t.explain.rangeAfterRecovery);
      expect(text(balance(okRanges({}, { ...amount, afterRecovery: false })), L)).not.toContain(L.t.explain.rangeAfterRecovery);
    }
  });
});
