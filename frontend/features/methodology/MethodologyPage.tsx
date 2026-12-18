"use client";

import { ArrowUpRight, Download } from "lucide-react";
import { useEffect, useState } from "react";
import { KindBadge, Label } from "@/components/ui";
import { useRisk } from "@/features/data";
import { PageHeader, Section } from "@/features/PageHeader";
import { API_BASE, exportUrl, useApi } from "@/lib/api";
import { loadGeo, type GeoMeta } from "@/lib/geo";
import type { SourceInfo } from "@/lib/types";

const EXPORTS = [
  { id: "national", label: "National electricity, annual", note: "OWID + World Bank, with derived columns" },
  { id: "regional", label: "Regional useful supply, 2024", note: "Settlement Center + population mapping" },
  { id: "river-flow", label: "Naryn monthly flow with anomaly", note: "GloFAS via Open-Meteo, modelled" },
  { id: "growing-seasons", label: "Growing-season summary", note: "April–September means and anomaly" },
  { id: "toktogul", label: "Toktogul volume reports", note: "Officially quoted figures with links" },
];

export function MethodologyPage() {
  const sources = useApi<{ sources: SourceInfo[] }>("/sources");
  const risk = useRisk();
  const [geo, setGeo] = useState<GeoMeta | null>(null);
  useEffect(() => { loadGeo().then((g) => setGeo(g.meta)); }, []);
  const r = risk.data?.data;
  return (
    <div className="pb-24">
      <PageHeader kicker="Sources and methods" title="Methodology" lead="Every number on this site comes from a public source. Where something is modelled, estimated, derived or illustrative rather than published, it is labelled next to it." />

      <Section id="kinds" n="01" title="How values are labelled">
        <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
          {([
            ["measured", "Published statistics, observations or mapped features."],
            ["modelled", "Physical model output (Copernicus GloFAS). Not a gauge reading."],
            ["derived", "Calculated here from published figures, formula shown."],
            ["reported", "A figure quoted by an official in a published source."],
            ["forecast", "A model projection for months that have not happened."],
            ["illustrative", "Animation that explains a process; not a measurement."],
          ] as const).map(([k, t]) => (
            <div key={k} className="panel ticks p-4"><KindBadge kind={k} /><p className="mt-3 text-[12.5px] leading-relaxed text-muted">{t}</p></div>
          ))}
        </div>
      </Section>

      <Section id="sources" n="02" title="Sources">
        <div className="panel ticks overflow-x-auto p-4">
          <table className="data">
            <thead><tr><th>Source</th><th>Provides</th><th>Kind</th><th>Cadence</th><th>Licence</th></tr></thead>
            <tbody>
              {sources.data?.sources.map((s) => (
                <tr key={s.id}>
                  <td><a href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-fg hover:underline">{s.name}<ArrowUpRight size={11} /></a></td>
                  <td>{s.provides}</td>
                  <td><KindBadge kind={s.kind} /></td>
                  <td>{s.cadence}</td>
                  <td className="text-faint">{s.licence}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!sources.data && <div className="skeleton h-40" />}
        </div>
      </Section>

      <Section id="score" n="03" title="Energy Security Index">
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="t-body space-y-3 text-[14px]">
            <p>The score runs from 0 to 100 and adds four parts. Higher is safer. It looks at the next 12 months starting from the current month, using the latest annual production and a demand forecast for those months.</p>
            <ul className="space-y-2">
              <li><b className="text-fg">Making enough at home (35):</b> production ÷ consumption, full points at 105%. <code className="t-num text-[12px] text-faint">clip(ratio / 1.05, 0, 1) × 35</code></li>
              <li><b className="text-fg">Reliance on hydropower (20):</b> full points up to 55% hydro share. <code className="t-num text-[12px] text-faint">clip(1 − max(0, share − 55) / 40, 0, 1) × 20</code></li>
              <li><b className="text-fg">How fast demand is growing (20):</b> mean of the last five annual growth rates. <code className="t-num text-[12px] text-faint">clip((0.065 − g) / 0.055, 0, 1) × 20</code></li>
              <li><b className="text-fg">Cushion for the next 12 months (25):</b> (production − forecast demand) ÷ forecast demand. <code className="t-num text-[12px] text-faint">clip((m + 0.20) / 0.35, 0, 1) × 25</code></li>
            </ul>
            <p>75 or more is <i>Secure</i>, 50 to 75 <i>Moderate Risk</i>, below 50 <i>High Risk</i>. The weights are planning assumptions, not an official method. The formulas are unchanged from the original dashboard (<code className="text-[12px]">energy_dashboard/policy.py</code>).</p>
          </div>
          {r && (
            <div className="panel ticks p-4">
              <Label>Thresholds in use</Label>
              <table className="data mt-2">
                <tbody>
                  {Object.entries(r.thresholds).map(([k, v]) => (
                    <tr key={k}><td>{k.replaceAll("_", " ")}</td><td className="num">{v}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Section>

      <Section id="forecast" n="04" title="Monthly demand forecast">
        <div className="t-body max-w-[820px] space-y-3 text-[14px]">
          <p>Public electricity data is yearly. To get months, each year&apos;s total is spread across the months using fixed winter-heavy weights. <b className="text-fg">This is an estimate, not measured monthly data</b>, so the forecast mostly repeats that seasonal shape with a trend.</p>
          <p>The model is Holt-Winters exponential smoothing (additive trend, multiplicative 12-month season). If it cannot be fitted, a seasonal average with a simple trend is used. Dry and wet years multiply demand and hydropower by fixed factors{r ? ` (dry: demand ×${r.scenarios[0].demand_multiplier}, hydro ×${r.scenarios[0].hydro_multiplier}; wet: demand ×${r.scenarios[2].demand_multiplier}, hydro ×${r.scenarios[2].hydro_multiplier})` : ""}. The shaded range is ±1.64 × the model&apos;s residual standard deviation: a rough guide, not a probability.</p>
        </div>
      </Section>

      <Section id="water" n="05" title="River flow and growing seasons">
        <div className="t-body max-w-[820px] space-y-3 text-[14px]">
          <p>River flow is daily discharge from the Copernicus GloFAS hydrological model for one grid cell on the Naryn arm of Toktogul (41.775°N, 73.025°E), served by the Open-Meteo Flood API and averaged by calendar month. The current incomplete month is dropped. GloFAS has no values for this cell before 1997.</p>
          <p>This is modelled flow, not a gauge measurement, and it runs well below the reservoir&apos;s published inflow. Use it as a signal of wetter or drier than usual. Anomalies compare each month with the same calendar month over 1997–2024. Growing seasons follow the Syr Darya basin convention (April–September); seasons more than 20% below or above average are marked dry or wet.</p>
        </div>
      </Section>

      <Section id="geo" n="06" title="The 3D model">
        <div className="t-body max-w-[820px] space-y-3 text-[14px]">
          <p>The terrain is built from the Copernicus DEM GLO-90, averaged to about 450 m cells, with vertical relief exaggerated ×3.2 so mountains read at country scale. {geo && `Elevations in the model range from ${geo.elevation_range_m[0]} to ${geo.elevation_range_m[1].toLocaleString()} m (averaging lowers the highest summits).`} Snow shading above about 4,000 m and the flowing meltwater are illustrative. The tributary network is derived from the elevation model by flow accumulation and is not a surveyed river map; the Naryn itself follows Natural Earth. Energy arcs show 2024 delivered supply by distribution area; their routing is illustrative and is not the transmission grid.</p>
          <ul className="space-y-1 text-[12.5px] text-faint">{geo?.attribution.map((a) => <li key={a}>{a}</li>)}</ul>
          <p className="text-[12.5px]">Assets are rebuilt with <code>tools/geo/build_geo_assets.py</code>.</p>
        </div>
      </Section>

      <Section id="limits" n="07" title="Good for, not for">
        <div className="grid gap-4 md:grid-cols-2">
          <div className="panel ticks p-4"><Label>Good for</Label><ul className="t-body mt-2 list-disc space-y-1 pl-4 text-[13.5px]"><li>Seeing whether water and power are tighter than usual</li><li>Starting conversations with farmers, students and planners</li><li>Comparing years and regions using public data</li></ul></div>
          <div className="panel ticks p-4"><Label>Not for</Label><ul className="t-body mt-2 list-disc space-y-1 pl-4 text-[13.5px]"><li>Running the grid or scheduling power plants</li><li>Official forecasts, budgets or binding decisions</li><li>Exact reservoir or river volumes</li></ul></div>
        </div>
      </Section>

      <Section id="downloads" n="08" title="Downloads">
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {EXPORTS.map((e) => (
            <a key={e.id} href={exportUrl(e.id)} download className="panel ticks group flex items-start justify-between p-4 transition-colors hover:border-line-strong">
              <div><p className="text-[14px]">{e.label}</p><p className="mt-1 text-[12px] text-faint">{e.note}</p></div>
              <Download size={15} className="text-muted group-hover:text-fg" />
            </a>
          ))}
          <a href={`${API_BASE}/electricity/briefing.pdf`} className="panel ticks group flex items-start justify-between p-4 transition-colors hover:border-line-strong">
            <div><p className="text-[14px]">Executive briefing (PDF)</p><p className="mt-1 text-[12px] text-faint">Normal-year scenario. Disabled while backup data is in use.</p></div>
            <Download size={15} className="text-muted group-hover:text-fg" />
          </a>
        </div>
      </Section>
    </div>
  );
}
