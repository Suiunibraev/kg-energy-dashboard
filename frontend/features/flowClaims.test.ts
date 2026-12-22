import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { FLOW_BASIS, FLOW_CAVEAT } from "@/lib/flow";
import type { AnalysisId } from "@/lib/store";
import type { Metric } from "@/lib/types";
import { ANALYSES, useAnalysis, type Resolved } from "./analyses";
import { metricColor } from "./MetricItem";

// Synthetic values, shaped like the older API: it still sends the labels, the count and the old wording (HY-01).
const saved = vi.hoisted(() => ({ rows: [] as Record<string, unknown>[] }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), downloadCsv: (_: string, rows: Record<string, unknown>[]) => { saved.rows = rows; } }));
vi.mock("./data", () => {
  const meta = { sources: [], units: {}, reporting_period: "", retrieved_at: "", method: "Dry/wet", kind: "modelled", availability: "live", notes: [] };
  const months = Array.from({ length: 12 }, (_, i) => ({ month: `2001-${String(i + 1).padStart(2, "0")}`, flow_m3s: 50, normal_m3s: 100, p10_m3s: 60, p90_m3s: 140, anomaly_pct: -50, season: "", days_with_data: 30 }));
  const seasons = [-45, -30].map((anomaly_pct, i) => ({ year: 2001 + i, flow_m3s: 100, anomaly_pct, classification: "dry" }));
  const state = (data: unknown) => () => ({ data: { meta, data }, error: undefined, loading: false });
  const none = () => ({ data: undefined, error: undefined, loading: true });
  return {
    useFlow: state({ rows: months, climatology: [], baseline_years: [1997, 2024], gauge: {} }),
    useSeasons: state({ rows: seasons, baseline_flow_m3s: 180, dry_season_streak: 2, months: [], threshold_pct: 20 }),
    useCarryover: state({ rows: [{ year: 2002, previous_summer_flow_m3s: 100, hydro_twh: 10 }], correlation: 0.5, n: 1, slope: null, intercept: null }),
    useBalance: none, useForecast: none, useRegions: none, useReservoirs: none, useRisk: none,
  };
});

const CLAIM = /\b(dry|drier|driest|wet|wetter|wettest|drought)\b|in a row|of the last \d+ months|20%/i;
const FLOW: AnalysisId[] = ["flow", "seasons", "heatmap", "carryover"];

function read(id: AnalysisId): Resolved {
  let out: Resolved | undefined;
  renderToStaticMarkup(createElement(function Probe() { out = useAnalysis(id, false); return null; }));
  return out!;
}

describe("river-flow analyses", () => {
  it.each(FLOW)("%s: the title and question make no dry or wet claim, and say modelled", (id) => {
    const a = ANALYSES.find((x) => x.id === id)!;
    expect(`${a.title} ${a.question}`).not.toMatch(CLAIM);
    expect(`${a.title} ${a.question}`).toMatch(/modelled/i);
  });

  it.each(FLOW)("%s: the reading carries the warning and no claim, also with the older API", (id) => {
    const text = read(id).interpretation!;
    expect(text).toContain(FLOW_CAVEAT);
    expect(text).not.toMatch(CLAIM);
  });

  it.each(FLOW)("%s: every downloaded row says modelled and none has a class", (id) => {
    read(id).csv!();
    expect(saved.rows.length).toBeGreaterThan(0);
    for (const r of saved.rows) {
      expect(r.flow_basis).toBe(FLOW_BASIS);
      expect(r).not.toHaveProperty("classification");
    }
  });

  it("the monthly tooltip does not turn red below usual", () => {
    const tip = (read("flow").option as unknown as { tooltip: { formatter: (p: unknown) => string } }).tooltip.formatter([{ dataIndex: 0 }]);
    expect(tip).toContain("-50%");
    expect(tip).not.toContain("#f87171");
  });

  it("headline figures have one colour whatever their size", () => {
    for (const key of ["season_deviation", "latest_month_flow"]) {
      expect(new Set([-60, 0, 60].map((value) => metricColor({ key, value } as Metric))).size).toBe(1);
    }
  });

  it.each(["overview/Overview.tsx", "explore/Story.tsx", "water/WaterPage.tsx", "methodology/MethodologyPage.tsx"])("%s shows the warning", (f) => {
    expect(readFileSync(join(__dirname, f), "utf8")).toContain("{FLOW_CAVEAT}");
  });
});
