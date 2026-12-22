import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { heatmapOption, seasonsOption } from "@/visualizations/options";
import { FLOW_CAVEAT } from "./flow";
import type { FlowData, SeasonsData } from "./types";

// Synthetic values. The old and the new API send the same numbers; only the deprecated fields differ (HY-01).
const numbers = [{ year: 2001, flow_m3s: 100, anomaly_pct: -45 }, { year: 2002, flow_m3s: 180, anomaly_pct: 0 }, { year: 2003, flow_m3s: 260, anomaly_pct: 45 }];
const shared = { baseline_flow_m3s: 180, months: [4, 5, 6, 7, 8, 9] };
const later: SeasonsData = { ...shared, rows: numbers };
const older = { ...shared, dry_season_streak: 8, threshold_pct: 20, rows: numbers.map((r, i) => ({ ...r, classification: ["dry", "near normal", "wet"][i] })) } as SeasonsData;

type Tip = { tooltip: { formatter: (p: unknown) => string } };

describe("modelled flow is shown without dry or wet claims", () => {
  it.each([["an API that still sends the labels", older], ["an API without them", later]])("draws the seasons the same with %s", (_, data) => {
    const option = seasonsOption(data);
    const text = JSON.stringify(option);
    expect(text).toBe(JSON.stringify(seasonsOption(later)));
    expect(text).not.toMatch(/248,113,113|#f87171/);
    const tip = [0, 1, 2].map((dataIndex) => (option as unknown as Tip).tooltip.formatter([{ dataIndex }])).join(" ");
    expect(tip).toContain("Modelled");
    expect(tip).not.toMatch(/dry|wet|near normal|undefined|NaN/i);
  });

  it("scales the months without red or the words wetter and drier", () => {
    const flow: FlowData = {
      baseline_years: [1997, 2024], gauge: { lat: 0, lon: 0, label: "" }, climatology: [],
      rows: [-50, 50].map((anomaly_pct, i) => ({ month: `2001-0${i + 1}`, flow_m3s: 1, normal_m3s: 1, p10_m3s: 1, p90_m3s: 1, anomaly_pct, season: "", days_with_data: 28 })),
    };
    expect(JSON.stringify(heatmapOption(flow))).not.toMatch(/#f87171|wetter|drier/i);
  });

  it("names the model and the official inflow", () => {
    expect(FLOW_CAVEAT).toMatch(/model/);
    expect(FLOW_CAVEAT).toMatch(/official Toktogul inflow/);
  });

  it("no page says that Toktogul volumes are no longer public (HY-02)", () => {
    const root = join(__dirname, "..");
    const bad = ["features/analyses.tsx", "features/explore/Story.tsx", "components/map/MapOverlay.tsx"].filter((f) => /restricted since|public volume figures exist|numbers are public|officials gave|quoted by officials/i.test(readFileSync(join(root, f), "utf8")));
    expect(bad).toEqual([]);
  });

  it("has no page that reads the old labels or repeats their wording", () => {
    const root = join(__dirname, "..");
    const files = ["features", "components", "visualizations", "app"].flatMap((d) => readdirSync(join(root, d), { recursive: true }).map(String).filter((f) => /\.tsx?$/.test(f) && !f.includes("my-land") && !f.includes(".test.")).map((f) => join(root, d, f)));
    expect(files.length).toBeGreaterThan(20);
    const bad = files.filter((f) => /\.classification|dry_season_streak|threshold_pct|wetter or drier|"wetter"|"drier"|driest|seasons were dry|ran dry or wet|dry irrigation years|below-average season/i.test(readFileSync(f, "utf8")));
    expect(bad).toEqual([]);
  });
});
