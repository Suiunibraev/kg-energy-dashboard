/**
 * Plain-language text built only from returned values. No value is invented: when a number is
 * missing, the sentence says it is missing and why.
 */
import type { Branch, IndexResult, ObservationsResponse, ObservationV2, SeasonEntry, WaterBalanceResponse, WeatherResponse } from "./types";
import { formatDate, formatNumber, type Locale } from "@/lib/i18n/core";
import en, { type Messages } from "@/lib/i18n/en";
import { describeRanges, usableRanges } from "./ranges";

/**
 * Every function takes the message catalogue and locale (default English), so the same code
 * produces Russian and Kyrgyz text. Texts written by the server (reasons in `b.reason`, notices,
 * measurement hints) arrive in English and are passed through unchanged.
 */
export interface Lang {
  t: Messages;
  locale: Locale;
}
const EN: Lang = { t: en, locale: "en" };

/** English reason texts (kept as an export for tests and existing callers). */
export const REASON_TEXT: Record<string, string> = en.reasons;

/**
 * Fixed English sentences produced on this device (skip reasons, crop notes) and stored with old
 * results. They are matched by their exact English text, so records saved before Phase 6 are
 * shown in the current language too. Anything unknown is shown as stored.
 */
export function knownText(text: string, L: Lang = EN): string {
  for (const [id, en0] of Object.entries(en.known)) if (en0 === text) return (L.t.known as Record<string, string>)[id] ?? text;
  return text;
}

export const reasonText = (code: string, L: Lang = EN) => (L.t.reasons as Record<string, string>)[code] ?? code.replaceAll("_", " ");

const HARMLESS_NOTES = ["same_pass_other_tile_less_coverage", "outside_tile"]; // as in the service

/**
 * Why there is no clear image. "None was clear" and "no image exists" are said only when every pass was checked.
 * Services before 2026-12-22 (and results saved from them) gave no counts and could say both after checking only the
 * newest passes or failing to read them, so without counts the answer is compared with what else it reports.
 */
export function noClearImageText(d: Pick<ObservationsResponse, "status" | "search">, L: Lang = EN): string {
  const s = d.search;
  if (s.allPassesChecked === undefined) {
    const unread = !!s.rejected?.length || !!s.notes?.some((n) => !HARMLESS_NOTES.includes(n.reason));
    const partial = unread || s.found > s.passesAnalysed;
    if (d.status === "no_scene" && s.found > 0) {
      if (unread) return reasonText("scenes_unreadable", L);
      return reasonText(partial || !s.notes?.length ? "no_clear_scene_in_checked_passes" : "no_scene", L);
    }
    return reasonText(d.status === "no_clear_scene" && partial ? "no_clear_scene_in_checked_passes" : d.status, L);
  }
  const text = reasonText(d.status, L);
  // When the search was cut off, the number of passes is not known and no total is shown.
  const partial = ["no_clear_scene_in_checked_passes", "clear_scene_not_measurable"].includes(d.status) && !s.truncated && s.passesChecked! < s.passesFound!;
  return partial ? `${text} ${L.t.results.passesChecked(s.passesChecked!, s.passesFound!)}` : text;
}

/** Shown beside the latest clear image when an image that is newer, or does not say when it was taken, could not be read. */
export function newerUnreadText(d: Pick<ObservationsResponse, "search">, L: Lang = EN): string {
  return (d.search.newerPassesUnread ?? 0) > 0 ? L.t.results.newerUnread : "";
}

/** The same rule for an earlier season, where only the least cloudy passes are read. */
export function seasonStatusText(x: Pick<SeasonEntry, "status" | "passes">, L: Lang = EN): string {
  return reasonText(x.status === "no_clear_scene" && !x.passes?.allPassesChecked ? "no_clear_scene_in_checked_passes" : x.status, L);
}

/** Empty when no day has two ET₀ values: the ECMWF tiles carry no second one. */
export function et0ComparisonText(c: WeatherResponse["et0Comparison"], L: Lang = EN): string {
  return c.n > 0 && c.meanDifferenceMm != null ? L.t.results.et0Compared(c.n, formatNumber(L.locale, c.meanDifferenceMm, 2, 2)) : "";
}


export function describeIndex(i: IndexResult, L: Lang = EN): string {
  const f2 = (x: number) => formatNumber(L.locale, x, 2, 2);
  if (i.status !== "ok" || !i.stats) return L.t.explain.noValue(i.name, i.reasons.map((r) => reasonText(r, L)).join(" "));
  const s = i.stats;
  const what = i.name === "NDVI" ? L.t.explain.greenness : L.t.explain.moistureSignal;
  return L.t.explain.index(i.name, what, f2(s.mean), Math.round(s.valid_area_fraction * 100), f2(s.p10), f2(s.p90), i.resolutionM ?? "?");
}

export function describeObservation(o: ObservationV2, L: Lang = EN): string {
  const date = formatDate(L.locale, o.acquiredAt, { day: "numeric", month: "long", year: "numeric" });
  return L.t.explain.pass(date, o.platform, o.sceneId, Math.round(o.quality.cloudFraction * 100));
}

/** Past years may be shown only when the backend marked them comparable (KNOWN_ISSUES WX-12). */
export function pastYearsComparable(w: WeatherResponse): boolean {
  return w.baseline.status === "ok" && w.baseline.comparable === true;
}

export function describeWeather(w: WeatherResponse, L: Lang = EN): string[] {
  const out: string[] = [];
  const i = w.indicators;
  const n0 = (x: number) => formatNumber(L.locale, x, 0);
  if (i.p30Mm !== null) out.push(L.t.explain.rain30(i.windowEnd ?? "—", n0(i.p30Mm)));
  else out.push(L.t.explain.rain30Unknown);
  const comparable = pastYearsComparable(w);
  if (w.baseline.status !== "unavailable" && !comparable) {
    out.push(L.t.explain.pastYearsNotComparable);
  } else if (comparable && w.baseline.p30Percentile != null) {
    out.push(L.t.explain.percentile(n0(w.baseline.p30Percentile), String(w.baseline.years), w.baseline.n ?? 0));
  } else {
    out.push(L.t.explain.noBaseline);
  }
  if (comparable) {
    // Review of 92523a1, m3: the water-balance rank and a baseline fallback are shown, not only sent.
    const b = w.baseline, t = L.t.explain;
    const mm = b.cwb30CompareMm ?? (b.cwb30Percentile != null ? i.cwb30Mm : null);
    if (b.cwb30Percentile != null && mm != null) {
      out.push(t.balancePercentile(n0(mm), n0(b.cwb30Percentile), String(b.years), b.n ?? 0));
    } else if (b.cwb30PercentileReason) {
      out.push(t.balanceNoRank(t.balanceReasons[b.cwb30PercentileReason] ?? t.balanceReasons.other));
    }
    if (b.fallbackFrom) out.push(t.baselineFallback(t.fallbackReasons[b.fallbackFrom.reason] ?? t.fallbackReasons.other));
  }
  if (w.notice && comparable) out.push(w.notice.text);
  if (w.flags.includes("snowfall_in_window")) out.push(L.t.explain.snow);
  return out;
}

export function describeBalance(b: WaterBalanceResponse, L: Lang = EN): string[] {
  const t = L.t.explain;
  const n0 = (x: number) => formatNumber(L.locale, x, 0);
  if (b.status === "out_of_season" || !b.initialStates) return [b.reason ?? t.notModelled];
  const out: string[] = [];
  const q = b.quality;
  if (b.status === "incomplete_history") {
    out.push(t.incompleteHistory(q?.missingHistoryCount ?? null, q?.firstMissingHistoryDate ?? null));
    const st = b.initialStates.recorded ?? Object.values(b.initialStates)[0];
    if (st?.lastReliableStateDate) out.push(t.reliableUntil(st.lastReliableStateDate));
    return out;
  }
  if (b.flags?.includes("implausibly_low_water_holding_capacity")) {
    out.push(t.soilImplausible);
  }
  if (b.status === "partial_projection" && q) {
    out.push(t.partialProjection(q.projectionDaysCovered, q.projectionDaysExpected));
  }
  const states = b.initialStates;
  const today = b.window?.today ?? q?.projectionStart;
  if (states.recorded) {
    const st = states.recorded;
    const nb = st.branches.no_additional_irrigation;
    if (st.currentDepletionMm != null && st.currentTawMm != null) {
      out.push(t.depletionNow(n0(st.currentDepletionMm), n0(st.currentTawMm)));
    }
    const ranges = usableRanges(b);
    if (ranges && nb?.rows.length) {
      out.push(...describeRanges(ranges, { today, end: nb.rows[nb.rows.length - 1].date, seasonEnd: b.window?.seasonEnd, rainFed: b.rainFed }, L));
    } else if (nb) {
      const days = q?.projectionDaysCovered ?? 8;
      out.push(nb.firstRawCrossing ? (nb.firstRawCrossing === today ? t.shortToday : t.shortOn(nb.firstRawCrossing)) : t.noShortage(days));
      if (b.status === "ok") out.push(t.rangeUnavailable); // refused, not asked for (no low and high map values), or saved before ranges
    }
  } else {
    out.push(t.unknownStart);
    for (const [name, st] of Object.entries(states)) {
      const nb = st.branches.no_additional_irrigation;
      if (!nb) continue;
      const c = nb.firstRawCrossing;
      const state = (t.soilState as Record<string, string>)[name] ?? name;
      out.push(t.ifSoil(state, c ? (c === today ? t.shortByEndToday : t.shortFrom(c)) : t.noShortInDays));
    }
  }
  const sens = b.sensitivity;
  // "Cannot tell yet" already names the measurement that helps.
  if (sens && sens.status !== "unavailable" && sens.ranked.length && usableRanges(b)?.shortage.verdict !== "cannot_tell") out.push(t.bestMeasurement(sens.ranked[0].measurement));
  return out;
}

/** One line per submitted event that the model did not simulate, so no event disappears silently. */
export function describeExcluded(branchLabel: string, br: Branch, L: Lang = EN): string[] {
  const t = L.t.explain;
  const n0 = (x: number) => formatNumber(L.locale, x, 1);
  const d = (iso: string) => formatDate(L.locale, iso);
  return (br.excludedEvents ?? []).map((e) => e.reason === "after_season_end"
    ? t.excludedAfterSeason(branchLabel, n0(e.netMm), d(e.date), e.seasonEnd ? d(e.seasonEnd) : "—")
    : t.excludedNoWeather(branchLabel, n0(e.netMm), d(e.date)));
}

/** Round down to 0.1 (a capacity shown to a grower must never be larger than the real one). */
export const floor1 = (x: number) => Math.floor(x * 10 + 1e-9) / 10;

/** Plain-language delivery check: what was checked, and the daily pump arithmetic for each failing date. */
export function describeDelivery(br: Branch, L: Lang = EN): string {
  const R = L.t.results;
  const n1 = (x: unknown) => formatNumber(L.locale, Number(x ?? 0), 1, 1);
  const d = (iso: string) => formatDate(L.locale, iso);
  const checks = br.deliveryChecks ?? [];
  if (br.deliveryFeasible == null || checks.length === 0) return R.notChecked;
  if (br.deliveryFeasible) return checks.includes("daily_pump_hours") ? R.yes : R.yesNoPump;
  const parts = (br.deliveryIssues ?? []).map((x) => {
    if (x.issue === "pump_hours_exceed_one_day") {
      return Number(x.recordedNetMm ?? 0) > 0
        ? R.deliveryPump(d(x.date), n1(x.recordedNetMm), n1(x.additionalNetMm), n1(x.hours), n1(floor1(Number(x.remainingNetMm ?? 0))))
        : R.deliveryPumpOne(d(x.date), n1(x.additionalNetMm), n1(x.hours));
    }
    if (x.issue === "exceeds_max_net_per_event") return R.deliveryPerEvent(d(x.date));
    if (x.issue === "not_a_rotation_day") return R.deliveryRotation(d(x.date));
    return `${d(x.date)}: ${x.issue.replaceAll("_", " ")}`;
  });
  return `${R.no}: ${parts.join("; ")}`;
}
