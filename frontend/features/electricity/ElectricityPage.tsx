"use client";

import { FileDown } from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { FeaturePanel, HoverReadout, LayerControls, ResetButton } from "@/components/map/MapOverlay";
import { GeoSvg } from "@/components/stage/GeoSvg";
import { StageSlot } from "@/components/stage/StageSlot";
import { KindBadge, Label, Num, Segmented, SourceLine } from "@/components/ui";
import { AnalysisWorkspace } from "@/features/analytics/Analytics";
import { useBalance, useForecast, useRegions, useRisk } from "@/features/data";
import { PageHeader } from "@/features/PageHeader";
import { API_BASE } from "@/lib/api";
import { fmt, monthLabel, scoreTone, signed } from "@/lib/format";
import { REGION_TO_PES } from "@/lib/geo";
import { store, useApp } from "@/lib/store";
import { SCENARIOS, type Scenario } from "@/lib/types";
import { EChart } from "@/visualizations/EChart";
import { regionsOption, sankeyOption } from "@/visualizations/options";

const TABS = [
  { id: "use", label: "Production and use" },
  { id: "risk", label: "Risk, next 12 months" },
  { id: "monthly", label: "Monthly demand" },
  { id: "regions", label: "By region" },
] as const;
type Tab = (typeof TABS)[number]["id"];

export function ElectricityPage() {
  const [tab, setTab] = useState<Tab>("use");
  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("tab") as Tab | null;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read the deep-link tab after hydration
    if (t && TABS.some((x) => x.id === t)) setTab(t);
    store.set({ layers: { ...store.get().layers, plants: true, regions: true, cropland: false } });
    return () => store.set({ selection: null, focus: null, layers: { ...store.get().layers, regions: false } });
  }, []);
  const choose = (t: Tab) => {
    setTab(t);
    window.history.replaceState(null, "", `/electricity?tab=${t}`);
  };
  const balance = useBalance();
  const last = balance.data?.data.rows.at(-1);

  return (
    <div className="pb-24">
      <PageHeader kicker="National grid · Naryn cascade" title="Electricity" lead="How much electricity Kyrgyzstan makes and uses, how exposed the next twelve months look, and where the power goes.">
        <div className="mt-8 grid gap-4 lg:grid-cols-[1fr_1.2fr]">
          <div className="grid grid-cols-2 content-start gap-6">
            {last && (
              <>
                <Big label={`Produced, ${last.year}`} value={last.production_twh} unit="TWh" kind="measured" />
                <Big label={`Used, ${last.year}`} value={last.consumption_twh} unit="TWh" kind="measured" />
                <Big label="Shortfall before trade" value={last.domestic_gap_twh} unit="TWh" kind="derived" signedV color={(last.domestic_gap_twh ?? 0) < 0 ? "var(--color-crit)" : "var(--color-hydro)"} />
                <Big label="Net imports" value={last.net_imports_twh} unit="TWh" kind="measured" color="var(--color-warn)" />
              </>
            )}
          </div>
          <StageSlot preset="electricity" className="panel ticks h-[44svh] min-h-[340px] overflow-hidden">
            <div className="absolute left-3 top-3"><LayerControls compact /></div>
            <div className="absolute right-3 top-3"><FeaturePanel /></div>
            <div className="absolute bottom-3 left-3 right-3 flex items-end justify-between"><HoverReadout /><ResetButton preset="electricity" /></div>
          </StageSlot>
        </div>
      </PageHeader>

      <div className="sticky top-[var(--nav-h)] z-20 mt-10 border-y border-line bg-ink/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1680px] overflow-x-auto px-4 md:px-6" role="tablist">
          {TABS.map((t) => (
            <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => choose(t.id)} className={`relative shrink-0 px-4 py-3.5 text-[13px] transition-colors ${tab === t.id ? "text-fg" : "text-muted hover:text-fg"}`}>
              {t.label}
              {tab === t.id && <motion.span layoutId="elec-tab" className="absolute inset-x-4 bottom-0 h-px bg-warn" transition={{ type: "spring", stiffness: 420, damping: 38 }} />}
            </button>
          ))}
        </div>
      </div>

      <motion.div key={tab} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }} className="mx-auto max-w-[1680px] space-y-4 px-4 pt-6 md:px-6">
        {tab === "use" && <UseTab />}
        {tab === "risk" && <RiskTab />}
        {tab === "monthly" && <MonthlyTab />}
        {tab === "regions" && <RegionsTab />}
      </motion.div>
    </div>
  );
}

function Big({ label, value, unit, kind, signedV = false, color }: { label: string; value: number | null | undefined; unit: string; kind: "measured" | "derived"; signedV?: boolean; color?: string }) {
  return (
    <div className="border-t border-line pt-3">
      <Label>{label}</Label>
      <div className="mt-2 flex items-baseline gap-1 text-[40px] font-light" style={{ color }}>
        <Num value={value} digits={1} signed={signedV} />
        <span className="text-[13px] text-muted">{unit}</span>
      </div>
      <KindBadge kind={kind} className="mt-1" />
    </div>
  );
}

function UseTab() {
  const balance = useBalance();
  const rows = balance.data?.data.rows ?? [];
  const last = rows.at(-1);
  const sankey = useMemo(() => (last ? sankeyOption(last) : null), [last]);
  return (
    <>
      <div className="grid gap-4 xl:grid-cols-2">
        <AnalysisWorkspace id="balance" />
        <AnalysisWorkspace id="mix" />
      </div>
      <div className="grid gap-4 xl:grid-cols-[1fr_1fr]">
        <AnalysisWorkspace id="trade" />
        <div className="panel ticks flex flex-col">
          <div className="border-b border-line px-4 py-3">
            <div className="flex items-center gap-2"><Label>Flows · {last?.year}</Label><KindBadge kind="measured" /></div>
            <h2 className="t-title mt-1 text-[22px] md:text-[26px]">Where the {last?.year} electricity came from</h2>
          </div>
          {sankey && <EChart option={sankey} className="h-[340px] w-full" ariaLabel="Electricity flows" />}
          <p className="border-t border-line px-4 py-3 text-[12px] leading-relaxed text-muted">Annual totals from Our World in Data. Only net trade is published, so imports and exports in the same year are netted. &ldquo;Other&rdquo; is production minus hydro and fossil (derived). Losses are not shown separately.</p>
          <SourceLine meta={balance.data?.meta} className="border-t border-line px-4 py-2.5" />
        </div>
      </div>
      <details className="panel ticks px-4 py-3">
        <summary className="cursor-pointer text-[13px] text-muted">Show the numbers</summary>
        <div className="scroll-y mt-3 max-h-[420px] overflow-x-auto">
          <table className="data">
            <thead><tr><th>Year</th><th>Produced</th><th>Used</th><th>Hydro</th><th>Fossil</th><th>Net imports</th><th>Gap</th><th>Residual</th><th>Hydro share</th></tr></thead>
            <tbody>
              {[...rows].reverse().map((r) => (
                <tr key={r.year}><td className="num">{r.year}</td><td className="num">{fmt(r.production_twh, 2)}</td><td className="num">{fmt(r.consumption_twh, 2)}</td><td className="num">{fmt(r.hydro_twh, 2)}</td><td className="num">{fmt(r.thermal_twh, 2)}</td><td className="num">{signed(r.net_imports_twh, 2)}</td><td className="num">{signed(r.domestic_gap_twh, 2)}</td><td className="num !text-faint">{fmt(r.residual_twh, 2)}</td><td className="num">{fmt(r.hydro_share_pct)}%</td></tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-[11.5px] text-faint">Residual = production + imports − consumption − exports. Values near zero are expected under the source accounting identity and do not indicate reserve adequacy.</p>
        </div>
      </details>
    </>
  );
}

function ScoreRing({ score, label }: { score: number; label: string }) {
  const r = 70, c = 2 * Math.PI * r;
  return (
    <div className="relative h-[180px] w-[180px]">
      <svg viewBox="0 0 180 180" className="h-full w-full -rotate-90">
        <circle cx="90" cy="90" r={r} fill="none" stroke="rgba(148,163,184,0.12)" strokeWidth="6" />
        {[50, 75].map((t) => (
          <line key={t} x1="90" y1="14" x2="90" y2="26" stroke="rgba(148,163,184,0.5)" strokeWidth="1" transform={`rotate(${t * 3.6} 90 90)`} />
        ))}
        <motion.circle cx="90" cy="90" r={r} fill="none" stroke={scoreTone(score)} strokeWidth="6" strokeDasharray={c} initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - score / 100) }} transition={{ duration: 1, ease: [0.16, 1, 0.3, 1] }} />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <Num value={score} digits={0} className="text-[48px] font-light leading-none" />
        <span className="mt-1 text-[11px] text-muted">of 100 · {label}</span>
      </div>
    </div>
  );
}

function RiskTab() {
  const risk = useRisk();
  const scenario = useApp((s) => s.scenario);
  const r = risk.data?.data;
  return (
    <>
      <div className="panel ticks p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <Label>Energy Security Index · {r?.forecast_period}</Label>
            <h2 className="t-title mt-1 text-[26px]">How exposed is the next year?</h2>
          </div>
          <div className="flex items-center gap-3">
            <span className="t-label !text-[9.5px]">Kind of year</span>
            <Segmented<Scenario> label="Scenario" value={scenario} onChange={(s) => store.set({ scenario: s })} options={SCENARIOS.map((s) => ({ value: s, label: s.replace(" year", "") }))} />
          </div>
        </div>
        {r ? (
          <div className="mt-6 grid gap-8 lg:grid-cols-[auto_1fr_1fr]">
            <ScoreRing score={r.score} label={r.label} />
            <div>
              <Label className="mb-3">What makes up the score</Label>
              <div className="space-y-4">
                {r.components.map((c) => (
                  <div key={c.key}>
                    <div className="flex items-baseline justify-between text-[13px]"><span>{c.label}</span><span className="t-num"><Num value={c.score} digits={1} /><span className="text-faint">/{c.weight}</span></span></div>
                    <div className="mt-1.5 h-1 bg-line"><motion.div className="h-1" animate={{ width: `${(c.score / c.weight) * 100}%` }} transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }} style={{ background: scoreTone((c.score / c.weight) * 100) }} /></div>
                    <p className="mt-1 text-[11.5px] text-faint">{c.indicator}. {c.explanation}</p>
                  </div>
                ))}
              </div>
              <p className="t-num mt-4 text-[11.5px] text-muted">Total {r.score.toFixed(1)} = {r.components.map((c) => c.score.toFixed(1)).join(" + ")}</p>
            </div>
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                {Object.entries(r.briefing).map(([k, v]) => (
                  <div key={k} className="border-t border-line pt-2"><Label className="!text-[9.5px]">{k.replace("_", " ")}</Label><p className="mt-1 text-[13px]">{v}</p></div>
                ))}
              </div>
              <p className="text-[13px] leading-relaxed text-fg/90">{r.executive_summary}</p>
              <a href={r.briefing_pdf_available ? `${API_BASE}/electricity/briefing.pdf?scenario=${encodeURIComponent(scenario)}` : undefined} aria-disabled={!r.briefing_pdf_available} className={`btn ${r.briefing_pdf_available ? "" : "pointer-events-none opacity-40"}`}>
                <FileDown size={14} /> Download the briefing (PDF)
              </a>
              {!r.briefing_pdf_available && <p className="text-[11.5px] text-warn">Turned off while backup national data is in use.</p>}
            </div>
          </div>
        ) : (
          <div className="skeleton mt-6 h-[240px]" />
        )}
        <SourceLine meta={risk.data?.meta} className="mt-5 border-t border-line pt-3" />
      </div>

      {r && (
        <div className="grid gap-4 xl:grid-cols-2">
          <div className="panel ticks p-5">
            <Label>Dry, normal and wet years</Label>
            <table className="data mt-3">
              <thead><tr><th>Scenario</th><th>Demand ×</th><th>Hydro ×</th><th>Demand</th><th>Score</th><th>Balance</th></tr></thead>
              <tbody>
                {r.scenarios.map((s) => (
                  <tr key={s.scenario} className={s.scenario === scenario ? "bg-fg/[0.04]" : ""}>
                    <td className="!text-fg">{s.scenario}</td><td className="num">{s.demand_multiplier.toFixed(2)}</td><td className="num">{s.hydro_multiplier.toFixed(2)}</td><td className="num">{s.forecast_demand}</td><td className="num">{s.security_index}</td><td className="num">{s.net_balance}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-3 text-[12px] leading-relaxed text-muted">{r.scenario_summary}</p>
            <p className="mt-2 text-[11.5px] text-faint">Dry and wet years are fixed adjustments, not built from river data yet. The score only uses the demand change, which is why it barely moves; the balance column shows the bigger difference.</p>
          </div>
          <div className="panel ticks p-5">
            <Label>Warning thresholds</Label>
            <table className="data mt-3">
              <thead><tr><th>Rule</th><th>Trigger</th><th>Now</th><th>Status</th></tr></thead>
              <tbody>
                {r.rules.map((x) => (
                  <tr key={x.rule}><td className="!text-fg">{x.rule}</td><td>{x.trigger}</td><td className="num">{x.value}</td><td className={x.status === "Normal" ? "text-muted" : x.status === "Moderate" ? "text-warn" : "text-crit"}>{x.status}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {r && r.actions.length > 0 && (
        <div className="panel ticks p-5">
          <Label>Suggested actions</Label>
          <ol className="mt-3 divide-y divide-line">
            {r.actions.map((a, i) => (
              <li key={i} className="grid gap-2 py-3 md:grid-cols-[90px_1fr_1fr]">
                <span className={`font-mono text-[11px] uppercase tracking-[0.12em] ${a.priority === "High" ? "text-crit" : "text-warn"}`}>{a.priority}</span>
                <span className="text-[13.5px]">{a.action}</span>
                <span className="text-[12px] text-muted">{a.evidence}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </>
  );
}

function MonthlyTab() {
  const f = useForecast();
  const d = f.data?.data;
  return (
    <>
      <div className="grid grid-cols-2 gap-6 md:grid-cols-4">
        {d && (
          <>
            <div className="border-t border-line pt-3"><Label>Busiest winter month</Label><p className="mt-2 text-[34px] font-light"><Num value={d.winter_peak_twh} digits={2} /> <span className="text-[12px] text-muted">TWh</span></p><p className="t-num text-[11px] text-faint">{d.winter_peak_month ? monthLabel(d.winter_peak_month) : "—"}</p></div>
            <div className="border-t border-line pt-3"><Label>Busiest summer month</Label><p className="mt-2 text-[34px] font-light"><Num value={d.summer_peak_twh} digits={2} /> <span className="text-[12px] text-muted">TWh</span></p><p className="t-num text-[11px] text-faint">{d.summer_peak_month ? monthLabel(d.summer_peak_month) : "—"}</p></div>
            <div className="border-t border-line pt-3"><Label>Next 12 months</Label><p className="mt-2 text-[34px] font-light"><Num value={d.next_12_months_twh} digits={1} /> <span className="text-[12px] text-muted">TWh</span></p><p className="t-num text-[11px] text-faint">{d.scenario}</p></div>
            <div className="border-t border-line pt-3"><Label>Forecast window</Label><p className="mt-2 text-[15px]">{d.forecast_period}</p><KindBadge kind="forecast" className="mt-2" /></div>
          </>
        )}
      </div>
      <AnalysisWorkspace id="forecast" tall />
    </>
  );
}

function RegionsTab() {
  const regions = useRegions();
  const selection = useApp((s) => s.selection);
  const [metric, setMetric] = useState<"useful_supply_gwh" | "per_capita_kwh">("useful_supply_gwh");
  const rows = useMemo(() => regions.data?.data.rows ?? [], [regions.data]);
  const byOblast = useMemo(() => {
    const m: Record<string, (typeof rows)[number]> = {};
    for (const [ob, pes] of Object.entries(REGION_TO_PES)) {
      const r = rows.find((x) => x.region === pes);
      if (r) m[ob] = r;
    }
    return m;
  }, [rows]);
  const max = Math.max(1, ...rows.map((r) => r[metric]));
  const fills = Object.fromEntries(Object.entries(byOblast).map(([k, r]) => [k, `rgba(245,185,66,${0.08 + 0.62 * (r[metric] / max)})`]));
  const selName = selection?.kind === "region" ? selection.name : null;
  const option = useMemo(() => (rows.length ? regionsOption(rows, metric, false, selName ? REGION_TO_PES[selName] : null) : null), [rows, metric, selName]);
  return (
    <div className="panel ticks">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          <div className="flex items-center gap-2"><Label>2024 · eight distribution areas (ПЭС)</Label><KindBadge kind="mixed" /></div>
          <h2 className="t-title mt-1 text-[26px]">Where is electricity used?</h2>
        </div>
        <Segmented label="Metric" value={metric} onChange={setMetric} options={[{ value: "useful_supply_gwh", label: "Delivered, GWh" }, { value: "per_capita_kwh", label: "Per person, kWh" }]} />
      </div>
      <div className="grid gap-4 p-4 lg:grid-cols-[1.3fr_1fr]">
        <div className="relative">
          <GeoSvg fills={fills} showTerrain={false} className="h-[380px] w-full" label={(n) => (byOblast[n] ? `${Math.round(byOblast[n][metric]).toLocaleString()}` : null)} />
          <p className="mt-1 text-[11px] text-faint">Click an oblast to link the map, chart and panel. Osh includes Osh city; Bishkek and Chuy are separate areas.</p>
        </div>
        <div>{option && <EChart option={option} className="h-[360px] w-full" ariaLabel="Regional electricity" />}</div>
      </div>
      <div className="border-t border-line px-4 py-3 text-[12.5px] leading-relaxed text-muted">
        {regions.data && `The eight areas delivered ${Math.round(regions.data.data.total_gwh).toLocaleString()} GWh in ${regions.data.data.year}, about ${fmt(regions.data.data.share_of_national_pct, 0)}% of national use. The two figures are counted differently, so the share is a rough comparison, not a reconciliation. Regional production, losses and risk are not published, so they are not estimated.`}
      </div>
      <SourceLine meta={regions.data?.meta} className="border-t border-line px-4 py-2.5" />
    </div>
  );
}
