/**
 * Plain-language text built only from returned values. No value is invented: when a number is
 * missing, the sentence says it is missing and why.
 */
import type { Branch, IndexResult, ObservationV2, WaterBalanceResponse, WeatherResponse } from "./types";

export const REASON_TEXT: Record<string, string> = {
  no_valid_pixels: "No clear pixels over the field (cloud, shadow, snow or missing data).",
  low_valid_area_fraction: "Less than 60% of the field was clearly visible.",
  too_few_pixels: "Too few satellite pixels cover the field for a stable value.",
  no_interior_pixels: "The field is narrower than one satellite pixel, so every pixel mixes in neighbouring land.",
  mixed_edge_pixels: "Most of the field lies in edge pixels that mix in neighbouring land.",
  boundary_sensitive: "The value changes too much between edge and inner pixels to be reliable.",
  shift_sensitive: "Moving the boundary by half a pixel changes the value too much.",
  no_scene: "The satellite archive has no image for these dates.",
  no_clear_scene: "Images exist, but none was clear enough over this field.",
  unreachable: "The data service could not be reached.",
  timeout: "The data service took too long to answer.",
  network: "No connection to the analysis service.",
  busy: "The analysis service is busy. Try again in a minute.",
  rate_limited: "The data provider is limiting requests. Try again later.",
  unsupported_crop: "This crop has no water-use model yet.",
  too_large: "Analysis is limited to fields up to 500 ha.",
  outside_supported_region: "The field is outside the area DALA supports.",
  area_unsupported: "Water use is modelled only for fields up to 500 ha.",
  area_invalid: "The field area could not be measured.",
  invalid_response: "The service returned an incomplete result.",
  service_version: "The analysis service is on a different version from this page, so the water balance is not shown. This can happen for a few minutes during an update. Try again later.",
  date_range: "The chosen dates are not valid.",
  rain_fed_conflict: "A rain-fed field cannot have irrigation entries.",
  irrigation_log_in_future: "An irrigation entry is dated in the future. Enter it as a planned watering instead.",
  schedule_in_past: "A planned watering is dated before today.",
  schedule_outside_horizon: "A planned watering is beyond the 7-day projection.",
  initial_date_in_future: "The date of the known soil water is in the future.",
  initial_before_planting: "The date of the known soil water is before planting.",
  initial_depletion: "The entered depletion is outside 0 to the water the root zone can hold on that date.",
  theta_below_wilting_point: "A soil moisture reading is below the wilting point.",
  soil_profile_gap: "The soil layers have a gap.",
  soil_profile_overlap: "The soil layers overlap.",
  root_depth_max_too_small: "The maximum root depth is shallower than the starting root depth.",
  duplicate_rain: "Two different rain readings were entered for the same day.",
  invalid_irrigation: "An irrigation entry is incomplete.",
  invalid_rain: "A rain entry is incomplete.",
};

export const reasonText = (code: string) => REASON_TEXT[code] ?? code.replaceAll("_", " ");

const f2 = (x: number) => x.toFixed(2);

export function describeIndex(i: IndexResult): string {
  if (i.status !== "ok" || !i.stats) return `${i.name}: no value. ${i.reasons.map(reasonText).join(" ")}`;
  const s = i.stats;
  const what = i.name === "NDVI" ? "greenness" : "canopy moisture signal";
  return `${i.name} (${what}) averaged ${f2(s.mean)} over ${Math.round(s.valid_area_fraction * 100)}% of the field, with most pixels between ${f2(s.p10)} and ${f2(s.p90)}. It is an index from ${i.resolutionM} m pixels, not a measure of soil water.`;
}

export function describeObservation(o: ObservationV2): string {
  const d = new Date(o.acquiredAt);
  const date = d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "Asia/Bishkek" });
  return `Satellite pass of ${date} (${o.platform}, scene ${o.sceneId}). Cloud and shadow covered ${Math.round(o.quality.cloudFraction * 100)}% of the field.`;
}

export function describeWeather(w: WeatherResponse): string[] {
  const out: string[] = [];
  const i = w.indicators;
  if (i.p30Mm !== null) out.push(`Rain and snow in the 30 days to ${i.windowEnd}: ${i.p30Mm.toFixed(0)} mm at the weather grid cell.`);
  else out.push("The 30-day total is unknown because some days are missing.");
  if (w.baseline.status === "ok" && w.baseline.p30Percentile != null) {
    out.push(`That is at the ${w.baseline.p30Percentile.toFixed(0)}th percentile of the same 30 days in ${w.baseline.years} (n = ${w.baseline.n}).`);
  } else {
    out.push("No long-term comparison is available right now.");
  }
  if (w.notice) out.push(w.notice.text);
  if (w.flags.includes("snowfall_in_window")) out.push("Some precipitation fell as snow; it is not counted as water in the soil until it melts, and melt is not modelled.");
  return out;
}

export function describeBalance(b: WaterBalanceResponse): string[] {
  if (b.status === "out_of_season" || !b.initialStates) return [b.reason ?? "Water use could not be modelled."];
  const out: string[] = [];
  const q = b.quality;
  if (b.status === "incomplete_history") {
    out.push(`Weather is missing for ${q?.missingHistoryCount ?? "some"} past day(s)${q?.firstMissingHistoryDate ? `, starting ${q.firstMissingHistoryDate}` : ""}, so today's soil water cannot be tracked. No projection or watering amount is shown.`);
    const st = b.initialStates.recorded ?? Object.values(b.initialStates)[0];
    if (st?.lastReliableStateDate) out.push(`The model is reliable up to the end of ${st.lastReliableStateDate}.`);
    return out;
  }
  if (b.flags?.includes("implausibly_low_water_holding_capacity")) {
    out.push("The soil values leave almost no water for the crop (field capacity minus wilting point is below 0.02 m³/m³ in a rooted layer). This is usually a typing error: check the soil numbers. No single watering amount is suggested.");
  }
  if (b.status === "partial_projection" && q) {
    out.push(`The forecast covers only ${q.projectionDaysCovered} of ${q.projectionDaysExpected} projected days. The projection stops early and no watering amount is recommended.`);
  }
  const states = b.initialStates;
  const today = b.window?.today ?? q?.projectionStart;
  const when = (c: string) => (c === today ? "by the end of today" : `from ${c}`);
  if (states.recorded) {
    const st = states.recorded;
    const nb = st.branches.no_additional_irrigation;
    if (st.currentDepletionMm != null && st.currentTawMm != null) {
      out.push(`Modelled root-zone depletion at the start of today: ${st.currentDepletionMm.toFixed(0)} mm of ${st.currentTawMm.toFixed(0)} mm available water.`);
    }
    if (nb) {
      const days = q?.projectionDaysCovered ?? 8;
      out.push(nb.firstRawCrossing ? (nb.firstRawCrossing === today ? "Without more water the crop is projected to be short of water by the end of today." : `Without more water the crop is projected to start running short on ${nb.firstRawCrossing}.`) : `Without more water the crop is not projected to run short in the ${days} projected days (today and the next ${Math.max(0, days - 1)}).`);
    }
  } else {
    out.push("Today's soil water is unknown, so DALA shows wet, middle and dry starting points instead of one answer.");
    for (const [name, st] of Object.entries(states)) {
      const nb = st.branches.no_additional_irrigation;
      if (!nb) continue;
      const c = nb.firstRawCrossing;
      out.push(`If the soil was ${name === "intermediate" ? "half dry" : name}: ${c ? `short of water ${when(c)}` : "no shortage in the projected days"}.`);
    }
  }
  const sens = b.sensitivity;
  if (sens && sens.status !== "unavailable" && sens.ranked.length) out.push(`The measurement that would most improve this estimate: ${sens.ranked[0].measurement}.`);
  return out;
}

/** One line per submitted event that the model did not simulate, so no event disappears silently. */
export function describeExcluded(branchLabel: string, br: Branch): string[] {
  return (br.excludedEvents ?? []).map((e) => e.reason === "after_season_end"
    ? `${branchLabel}: the ${e.netMm.toFixed(0)} mm planned for ${e.date} was not counted. It is after the crop season ends (${e.seasonEnd}), and DALA does not model past the season. This comparison is incomplete.`
    : `${branchLabel}: the ${e.netMm.toFixed(0)} mm planned for ${e.date} was not counted, because the weather for that day (or a day before it) is missing. This comparison is incomplete.`);
}

/** Round down to 0.1 (a capacity shown to a grower must never be larger than the real one). */
export const floor1 = (x: number) => Math.floor(x * 10 + 1e-9) / 10;

/** Plain-language delivery check: what was checked, and the daily pump arithmetic for each failing date. */
export function describeDelivery(br: Branch): string {
  const checks = br.deliveryChecks ?? [];
  if (br.deliveryFeasible == null || checks.length === 0) return "not checked";
  if (br.deliveryFeasible) return checks.includes("daily_pump_hours") ? "yes" : "yes (pump hours not checked: flow unknown)";
  const parts = (br.deliveryIssues ?? []).map((x) => {
    if (x.issue === "pump_hours_exceed_one_day") {
      // what is left is rounded DOWN, so a grower who enters the shown amount stays within the day
      const rec = Number(x.recordedNetMm ?? 0), add = Number(x.additionalNetMm ?? 0), left = floor1(Number(x.remainingNetMm ?? 0));
      return rec > 0
        ? `${x.date}: ${rec.toFixed(1)} mm already applied + ${add.toFixed(1)} mm more needs ${Number(x.hours).toFixed(1)} pump hours; only ${left.toFixed(1)} mm more fits that day`
        : `${x.date}: ${add.toFixed(1)} mm needs ${Number(x.hours).toFixed(1)} pump hours, more than one day`;
    }
    if (x.issue === "exceeds_max_net_per_event") return `${x.date}: above the per-watering limit`;
    if (x.issue === "not_a_rotation_day") return `${x.date}: not a canal day`;
    return `${x.date}: ${x.issue.replaceAll("_", " ")}`;
  });
  return `no: ${parts.join("; ")}`;
}
