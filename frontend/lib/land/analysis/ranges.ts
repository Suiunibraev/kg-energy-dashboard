/**
 * Ranges for the watering date and amount: the option that asks for them, the request with a fallback for a
 * backend that does not know it, and the text a farmer reads. The numbers come from the backend
 * (backend/app/fieldanalysis/ranges.py, docs/MATHEMATICS.md section 15.13).
 */
import { formatDate, formatNumber } from "@/lib/i18n/core";
import { AnalysisError, postJson } from "./client";
import type { Lang } from "./explain";
import type { AnalysisInputs, IrrigationRanges, SoilMapLayerIn, SoilResponse, Spread, WaterBalanceResponse } from "./types";

/**
 * The option that asks for ranges, or null when it would be refused or meaningless: the soil water at the start is
 * unknown, or the map gives no low and high values. ``soilMap`` null means the soil values are the grower's own.
 */
export function rangesOption(inputs: AnalysisInputs, soil: SoilResponse | null): { soilMap: SoilMapLayerIn[] | null } | null {
  if (inputs.initial.kind === "unknown") return null;
  if (inputs.soilSource === "manual") return { soilMap: null };
  const triple = (s: Partial<Record<string, number | null>> | undefined): number[] | null => {
    const v = [s?.["Q0.05"], s?.mean, s?.["Q0.95"]];
    return v.every((x): x is number => typeof x === "number" && Number.isFinite(x)) ? v : null;
  };
  const out: SoilMapLayerIn[] = [];
  for (const r of soil?.rows ?? []) {
    const fc = triple(r.wv0033), wp = triple(r.wv1500);
    // no stone value at all: the backend also counts that as no stones
    const stones = r.cfvo?.mean == null ? [0, 0, 0] : triple(r.cfvo);
    if (!fc || !wp || !stones) return null;
    out.push({ topM: r.top_m, bottomM: r.bottom_m, fc, wp, stones });
  }
  return out.length ? { soilMap: out } : null;
}

type RangesOption = NonNullable<ReturnType<typeof rangesOption>>;

/**
 * The water-balance request with the ranges option; asks again without it when the backend refuses it. ``sent`` is
 * the request that was answered, for the forecast file.
 */
export async function postBalance<R extends object>(request: R, ranges: RangesOption | null, opts: Parameters<typeof postJson>[2]): Promise<{ data: unknown; sent: R & { ranges?: RangesOption } }> {
  if (ranges) {
    const sent = { ...request, ranges };
    try {
      return { data: await postJson("/water-balance", sent, opts), sent };
    } catch (e) {
      // A backend from before the ranges refuses the unknown option (HTTP 422).
      if (!(e instanceof AnalysisError) || e.code !== "invalid_request") throw e;
    }
  }
  return { data: await postJson("/water-balance", request, opts), sent: request };
}

const VERDICTS = ["none_in_window", "open_ended", "between", "one_day", "cannot_tell"];

/** The ranges of a response when this page can show them; null for an old backend, another version or no range. */
export function usableRanges(b: WaterBalanceResponse): (IrrigationRanges & { shortage: NonNullable<IrrigationRanges["shortage"]> }) | null {
  const r = b.ranges;
  if (!r || r.schema !== "dala.ranges.v1" || r.status !== "ok" || !r.shortage || !VERDICTS.includes(r.shortage.verdict) || !b.initialStates?.recorded) return null;
  return r as IrrigationRanges & { shortage: NonNullable<IrrigationRanges["shortage"]> };
}

/** Two significant figures of the high end, low rounded down and high rounded up, so rounding never narrows a range. */
export function roundSpread(s: Spread): Spread {
  const step = s.high > 0 ? 10 ** Math.max(0, Math.floor(Math.log10(s.high)) - 1) : 1;
  return { low: Math.floor(s.low / step + 1e-9) * step, best: Math.round(s.best / step) * step, high: Math.ceil(s.high / step - 1e-9) * step };
}

export interface RangeContext { today?: string; end: string; seasonEnd?: string | null; rainFed?: boolean }

/** The shortage date and the water needed as ranges with a best estimate, or "cannot tell yet" and what would help. */
export function describeRanges(r: NonNullable<ReturnType<typeof usableRanges>>, { today, end, seasonEnd, rainFed }: RangeContext, L: Lang): string[] {
  const t = L.t.explain;
  const day = (iso: string) => formatDate(L.locale, iso, { day: "numeric", month: "long" });
  const s = r.shortage;
  const out: string[] = [];
  if (s.verdict === "cannot_tell") {
    const after = s.latest !== null ? null : seasonEnd && seasonEnd <= end ? "never" : "later";
    return [t.rangeCannotTell(day(end), after), ...(s.likelyToday ? [t.rangeLikelyToday] : []), rainFed ? t.rangeHelpRain : t.rangeHelp, t.rangeNote];
  }
  if (s.verdict === "none_in_window") out.push(`${t.noShortage(s.days)} ${t.rangeHolds}`);
  else if (s.verdict === "one_day") out.push(`${s.earliest === today ? t.shortToday : t.shortOn(day(s.earliest!))} ${t.rangeHolds}`);
  else if (s.verdict === "open_ended" && s.earliest! >= end) out.push(t.rangeLastDay(day(end), s.best !== null));
  else if (s.verdict === "open_ended") out.push(t.rangeOpen(day(s.earliest!), day(end), s.best ? day(s.best) : null));
  else out.push(t.rangeBetween(day(s.earliest!), day(s.latest!), day(s.best!)));
  if (s.verdict === "open_ended" || s.verdict === "between") {
    if (s.likelyToday) out.push(t.rangeLikelyToday);
    else if (s.lean) out.push(s.lean === "earlier" ? t.rangeEarlier : t.rangeLater);
  }
  if (r.refill) {
    const v = roundSpread(r.refill.volumeM3 ?? r.refill.netMm);
    const n = (x: number) => formatNumber(L.locale, x, 0);
    out.push((r.refill.volumeM3 ? t.rangeVolume : t.rangeNet)(day(r.refill.date), n(v.low), n(v.high), n(v.best)));
    if (r.refill.afterRecovery) out.push(t.rangeAfterRecovery);
    if (r.refill.moreThanOneDay !== "no") out.push(r.refill.moreThanOneDay === "yes" ? t.rangeManyDays : t.rangeMaybeDays);
  }
  out.push(t.rangeNote);
  if (r.refill || s.verdict === "open_ended" || s.verdict === "between") out.push(t.rangeOutside);
  return out;
}
