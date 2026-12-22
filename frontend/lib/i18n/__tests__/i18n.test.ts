/**
 * Phase 6 checks: catalogue completeness, Cyrillic and Kyrgyz letters, decimal commas, plurals,
 * dates, units, and that user data (names, notes, ids, numbers) survives export/import unchanged
 * whatever the interface language. All data here is fictional.
 */
import { afterEach, describe, expect, it } from "vitest";
import { formatDate, formatNumber, parseLocaleNumber, plural, TRANSLATION_STATUS, LOCALES, type Locale } from "../core";
import en from "../en";
import ru from "../ru";
import ky from "../ky";
import { formatArea, formatLength, formatLngLat, setFormatLocale } from "@/lib/land/format";
import { fieldsToFeatureCollection, parseGeoJsonImport } from "@/lib/land/geojson";
import { validateBoundary } from "@/lib/land/geometry";
import { describeBalance, describeWeather, reasonText } from "@/lib/land/analysis/explain";
import type { Farm, Field, PolygonGeometry } from "@/lib/land/types";
import type { WaterBalanceResponse, WeatherResponse } from "@/lib/land/analysis/types";

const CATALOGUES = { en, ru, ky } as const;

/** Every key path with the kind of value (string, or function with its arity). */
function shape(o: unknown, prefix = ""): Map<string, string> {
  const out = new Map<string, string>();
  for (const [k, v] of Object.entries(o as Record<string, unknown>)) {
    const p = prefix ? `${prefix}.${k}` : k;
    if (typeof v === "function") out.set(p, `fn/${v.length}`);
    else if (typeof v === "string") out.set(p, "string");
    else if (v && typeof v === "object") for (const [kk, vv] of shape(v, p)) out.set(kk, vv);
    else out.set(p, typeof v);
  }
  return out;
}

/** Call every message with plausible arguments and return all produced strings. */
function render(o: unknown, prefix = ""): [string, string][] {
  const out: [string, string][] = [];
  for (const [k, v] of Object.entries(o as Record<string, unknown>)) {
    const p = prefix ? `${prefix}.${k}` : k;
    if (typeof v === "function") {
      const args = Array.from({ length: v.length }, (_, i) => (i % 2 === 0 ? 3 : "X"));
      out.push([p, String((v as (...a: unknown[]) => unknown)(...args))]);
    } else if (typeof v === "string") out.push([p, v]);
    else if (v && typeof v === "object") out.push(...render(v, p));
  }
  return out;
}

afterEach(() => setFormatLocale("en"));

describe("catalogues", () => {
  const enShape = shape(en);
  for (const loc of ["ru", "ky"] as const) {
    it(`${loc} has exactly the English keys, with the same kinds and arities`, () => {
      const s = shape(CATALOGUES[loc]);
      expect([...s.keys()].sort()).toEqual([...enShape.keys()].sort());
      for (const [k, kind] of enShape) expect(s.get(k), k).toBe(kind);
    });
    it(`${loc} has no empty strings and no "undefined"/"NaN"/"[object" leaks`, () => {
      for (const [k, text] of render(CATALOGUES[loc])) {
        expect(text.trim().length, k).toBeGreaterThan(0);
        expect(text, k).not.toMatch(/undefined|NaN|\[object/);
      }
    });
    it(`${loc} is marked as a draft that needs native review`, () => {
      expect(TRANSLATION_STATUS[loc]).toBe("draft_needs_native_review");
    });
  }
  it("Kyrgyz uses Kyrgyz-specific letters (Ө Ү Ң) where the glossary requires them", () => {
    expect(ky.myLand.title).toBe("Менин жерим");
    expect(ky.labels.crop.maize).toBe("Жүгөрү");
    expect(ky.form.plantingDate).toBe("Себүү күнү");
    const all = render(ky).map(([, t]) => t).join(" ");
    for (const ch of ["Ө", "ө", "Ү", "ү", "ң"]) expect(all).toContain(ch);
  });
  it("Russian text contains no Kyrgyz-only letters (catches mixed-up catalogues)", () => {
    const all = render(ru).map(([, t]) => t).join(" ");
    expect(all).not.toMatch(/[ӨөҮүҢң]/);
  });
  it("every non-English locale translates every validation code", () => {
    for (const loc of ["ru", "ky"] as const) {
      for (const code of Object.keys(en.validation)) {
        const t = (CATALOGUES[loc].validation as Record<string, string>)[code];
        expect(t, `${loc}.${code}`).toMatch(/[А-Яа-яЁёӨөҮүҢң]/);
      }
    }
  });
});

describe("plurals", () => {
  it("Russian picks one/few/many", () => {
    expect(ru.myLand.fieldCount(1)).toBe("1 поле");
    expect(ru.myLand.fieldCount(2)).toBe("2 поля");
    expect(ru.myLand.fieldCount(5)).toBe("5 полей");
    expect(ru.myLand.fieldCount(11)).toBe("11 полей");
    expect(ru.myLand.fieldCount(21)).toBe("21 поле");
    expect(ru.myLand.fieldCount(22)).toBe("22 поля");
    expect(ru.draw.points(3)).toBe("3 точки");
    expect(ru.draw.points(0)).toBe("0 точек");
  });
  it("Kyrgyz keeps the noun singular after a numeral", () => {
    expect(ky.myLand.fieldCount(1)).toBe("1 талаа");
    expect(ky.myLand.fieldCount(7)).toBe("7 талаа");
  });
  it("English one/other", () => {
    expect(en.myLand.fieldCount(1)).toBe("1 field");
    expect(en.myLand.fieldCount(0)).toBe("0 fields");
    expect(plural("en", 1, { one: "a", other: "b" })).toBe("a");
  });
});

describe("numbers, units and dates", () => {
  const NB = /[\u00a0\u202f ]/; // ICU group separator for ru is a no-break space
  it("Russian and Kyrgyz use a decimal comma and space grouping", () => {
    for (const loc of ["ru", "ky"] as Locale[]) {
      setFormatLocale(loc as "ru" | "ky");
      const ha = formatArea(12_345_678, "ha"); // 1 234,57 га
      expect(ha.replace(NB, " ").replace(NB, " ")).toBe("1 234,57 га");
      expect(formatArea(1234.4, "m2").replace(NB, " ")).toBe("1 234 м²");
      expect(formatLength(1500)).toBe("1,50 км");
      expect(formatLength(7.25)).toMatch(/^7,[23] м$/);
    }
  });
  it("English keeps a decimal point", () => {
    setFormatLocale("en");
    expect(formatArea(12_345_678, "ha")).toBe("1,234.57 ha");
  });
  it("coordinates keep a decimal point in every language, so they can be copied", () => {
    setFormatLocale("ru");
    expect(formatLngLat([74.59012, 42.87461])).toBe("42.87461° N, 74.59012° E");
  });
  it("core formatNumber matches", () => {
    expect(formatNumber("ru", 3.5, 1).replace(NB, " ")).toBe("3,5");
    expect(formatNumber("en", 3.5, 1)).toBe("3.5");
    expect(formatNumber("ky", Number.NaN)).toBe("—");
  });
  it("parses a decimal comma or point, rejects junk", () => {
    expect(parseLocaleNumber("12,5")).toBe(12.5);
    expect(parseLocaleNumber(" 12.5 ")).toBe(12.5);
    expect(parseLocaleNumber("1 234,5")).toBe(1234.5);
    expect(parseLocaleNumber("12,5,1")).toBeNull();
    expect(parseLocaleNumber("abc")).toBeNull();
    expect(parseLocaleNumber("")).toBeNull();
  });
  it("calendar dates are not shifted by time zone and use local month names", () => {
    expect(formatDate("en", "2026-04-15")).toBe("15 Apr 2026");
    expect(formatDate("ru", "2026-04-15", { day: "numeric", month: "long", year: "numeric" })).toMatch(/^15 апреля 2026/);
    // A timestamp late on 31 Dec UTC is already 1 Jan in Bishkek (UTC+6).
    expect(formatDate("en", "2026-12-31T20:00:00Z", { dateStyle: "medium" })).toBe("1 Jan 2027");
    expect(formatDate("ky", "not a date")).toBe("not a date");
    // Kyrgyz: numeric form, never English month names
    expect(formatDate("ky", "2026-04-15")).toBe("15.04.2026");
    expect(formatDate("ky", "2025-08-16T04:00:00Z", { dateStyle: "medium", timeStyle: "short" })).toBe("16.08.2025, 10:00");
    expect(formatDate("ky", "2025-08-16T04:00:00Z", { day: "numeric", month: "long", year: "numeric" })).toBe("16.08.2025");
  });
});

describe("user data is never translated: export/import round trip", () => {
  const ring: PolygonGeometry = { type: "Polygon", coordinates: [[[74.5, 42.8], [74.502, 42.8], [74.502, 42.8015], [74.5, 42.8015], [74.5, 42.8]]] };
  const farm: Farm = { id: "farm-ө-1", name: "Үй-бүлө чарбасы (ойдон чыгарылган)", createdAt: "2026-01-01T00:00:00.000Z", updatedAt: "2026-01-01T00:00:00.000Z" };
  const field: Field = {
    id: "field-ң-1",
    farmId: farm.id,
    name: "Өрүк бак — Ң-участок №2",
    landClass: "orchard",
    crop: "other",
    plantingDate: "2026-04-15",
    irrigation: "drip",
    notes: "Тестовая заметка: 12,5 мм; Үч жолу сугарылды. «кавычки» ёЁ",
    boundary: { geometry: ring, crs: "EPSG:4326", source: "drawn" },
    createdAt: "2026-01-02T00:00:00.000Z",
    updatedAt: "2026-01-03T00:00:00.000Z",
    schemaVersion: 1,
  };
  for (const loc of LOCALES) {
    it(`round-trips names, notes, ids and coordinates byte for byte (${loc} interface)`, () => {
      setFormatLocale(loc);
      const text = JSON.stringify(fieldsToFeatureCollection([field], [farm], { exportedAt: new Date("2026-12-18T10:00:00Z") }));
      const back = parseGeoJsonImport(text, { validate: validateBoundary });
      expect(back.rejected).toEqual([]);
      const c = back.candidates[0];
      expect(c.name).toBe(field.name);
      expect(c.properties.notes).toBe(field.notes);
      expect(c.properties.farm).toBe(farm.name);
      expect(c.sourceFieldId).toBe(field.id);
      expect(c.sourceFarmId).toBe(farm.id);
      expect(c.geometry.coordinates[0].slice(0, 4)).toEqual(ring.coordinates[0].slice(0, 4));
      // Numbers in the export are JSON numbers, never locale strings.
      expect(text).not.toMatch(/"areaHa":"/);
    });
  }
});

describe("analysis explanations in each language", () => {
  const st = { initialDepletionMm: 0, replay: [], currentDepletionMm: 20, currentTawMm: 150, currentRawMm: 75, branches: { no_additional_irrigation: { rows: [], firstRawCrossing: "2026-07-23", totals: {} as never, events: {}, feasibleWithoutStress: null } } };
  const b: WaterBalanceResponse = {
    schema: "dala.waterbalance.v2", status: "ok", flags: [],
    window: { today: "2026-07-20" } as never,
    initialStates: { recorded: st },
    quality: { historyComplete: true, missingHistoryDates: [], missingHistoryCount: 0, firstMissingHistoryDate: null, projectionDaysExpected: 8, projectionDaysCovered: 8, missingProjectionDates: [], horizonDays: 7, projectionStart: "2026-07-20", projectionEnd: "2026-07-27", todayIsPartial: true, recommendationWithheld: false, reasons: [] },
  };
  it("English text is unchanged by the refactor", () => {
    const lines = describeBalance(b);
    expect(lines[0]).toBe("Modelled root-zone depletion at the start of today: 20 mm of 150 mm available water.");
    expect(lines[1]).toBe("Without more water the crop is projected to start running short on 2026-07-23.");
  });
  for (const loc of ["ru", "ky"] as const) {
    it(`${loc}: same numbers and dates, translated words, no English left`, () => {
      const lines = describeBalance(b, { t: CATALOGUES[loc], locale: loc });
      const all = lines.join(" ");
      expect(all).toContain("20");
      expect(all).toContain("150");
      expect(all).toContain("2026-07-23");
      expect(all).not.toMatch(/\b(the|water|soil|without|start)\b/i);
    });
    it(`${loc}: reason codes are translated, unknown codes fall back readably`, () => {
      const L = { t: CATALOGUES[loc], locale: loc };
      expect(reasonText("no_clear_scene", L)).toMatch(/[А-Яа-яӨөҮүҢң]/);
      expect(reasonText("some_new_code", L)).toBe("some new code");
    });
  }
  it("weather summary uses a decimal comma only for decimals, and passes server notices through", () => {
    const w = {
      indicators: { p30Mm: 1234.4, windowEnd: "2026-07-19" },
      baseline: { status: "ok", comparable: true, p30Percentile: 12.4, years: "1991–2020", n: 30 },
      notice: { text: "Server notice (English)" },
      flags: [],
    } as unknown as WeatherResponse;
    const lines = describeWeather(w, { t: ru, locale: "ru" });
    expect(lines[0].replace(/[\u00a0\u202f]/g, " ")).toContain("1 234 мм");
    expect(lines).toContain("Server notice (English)");
  });
});

describe("device-made sentences are translatable", () => {
  it("every fixed skip reason in run.ts and every crop note in payload.ts has a translation", async () => {
    const fs = await import("node:fs");
    const path = await import("node:path");
    const dir = path.resolve(__dirname, "../../land/analysis");
    const src = fs.readFileSync(path.join(dir, "run.ts"), "utf8") + fs.readFileSync(path.join(dir, "payload.ts"), "utf8");
    const found = [...src.matchAll(/(?:skip(?:<\w+>)?\("\w+",\s*|reason: |\? |: )"([A-Z][^"]{15,})"/g)].map((m) => m[1]).filter((x) => !/^Check |^Two different|^Fields larger/.test(x));
    expect(found.length).toBeGreaterThanOrEqual(10);
    const known = Object.values(en.known);
    for (const text of found) expect(known, text).toContain(text);
    const { knownText } = await import("@/lib/land/analysis/explain");
    for (const text of found) expect(knownText(text, { t: ky, locale: "ky" })).not.toBe(text);
  });
});

describe("data saver (low-bandwidth path)", () => {
  it("asks for no pixel layers and no sensitivity ranking; default requests are unchanged", async () => {
    const { observationRequest, waterBalanceRequest, defaultInputs, inputsHash } = await import("@/lib/land/analysis/payload");
    const f = { boundary: { geometry: { type: "Polygon", coordinates: [[[74.5, 42.8], [74.51, 42.8], [74.51, 42.81], [74.5, 42.8]]] }, crs: "EPSG:4326", source: "drawn" }, crop: "maize", plantingDate: "2026-05-01", irrigation: "furrow", landClass: "agricultural_field" } as unknown as Field;
    expect(observationRequest(f, "2026-07-01", "2026-07-20").layers).toBe(true);
    expect(observationRequest(f, "2026-07-01", "2026-07-20", 6, false).layers).toBe(false);
    const base = defaultInputs(f);
    expect("dataSaver" in base).toBe(false); // stored records keep their hash
    const w = { today: "2026-07-20", days: [] } as unknown as WeatherResponse;
    expect(waterBalanceRequest(base, w, [], 1).sensitivity).toBe(true);
    expect(waterBalanceRequest({ ...base, dataSaver: true }, w, [], 1).sensitivity).toBe(false);
    expect(inputsHash(f, { ...base, dataSaver: true })).not.toBe(inputsHash(f, base));
  });
});
