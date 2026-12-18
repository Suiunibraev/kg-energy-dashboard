/**
 * Plain-language text built only from returned values. No value is invented: when a number is
 * missing, the sentence says it is missing and why.
 */
import type { IndexResult, ObservationV2, WaterBalanceResponse, WeatherResponse } from "./types";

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
  if (b.status !== "ok" || !b.initialStates) return [b.reason ?? "Water use could not be modelled."];
  const out: string[] = [];
  const states = b.initialStates;
  if (states.recorded) {
    const st = states.recorded;
    const nb = st.branches.no_additional_irrigation;
    out.push(`Modelled root-zone depletion now: ${st.currentDepletionMm.toFixed(0)} mm of ${st.currentTawMm.toFixed(0)} mm available water.`);
    out.push(nb.firstRawCrossing ? `Without more water the crop is projected to start running short on ${nb.firstRawCrossing}.` : "Without more water the crop is not projected to run short in the next 7 days.");
  } else {
    out.push("Today's soil water is unknown, so DALA shows wet, middle and dry starting points instead of one answer.");
    for (const [name, st] of Object.entries(states)) {
      const c = st.branches.no_additional_irrigation.firstRawCrossing;
      out.push(`If the soil was ${name === "intermediate" ? "half dry" : name}: ${c ? `shortage from ${c}` : "no shortage within 7 days"}.`);
    }
  }
  if (b.sensitivity?.length) out.push(`The measurement that would most improve this estimate: ${b.sensitivity[0].measurement}.`);
  return out;
}
