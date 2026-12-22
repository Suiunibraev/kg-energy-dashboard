"use client";

import { useMemo } from "react";
import { downloadCsv, exportUrl } from "@/lib/api";
import { fmt, monthLabel, signed } from "@/lib/format";
import { FLOW_BASIS, FLOW_CAVEAT } from "@/lib/flow";
import { useApp, type AnalysisId } from "@/lib/store";
import type { DataKind, Meta } from "@/lib/types";
import { EChart } from "@/visualizations/EChart";
import * as opt from "@/visualizations/options";
import { useBalance, useCarryover, useFlow, useForecast, useRegions, useReservoirs, useRisk, useSeasons } from "./data";

export interface AnalysisDef {
  id: AnalysisId;
  title: string;
  question: string;
  group: "Water" | "Electricity";
  kind: DataKind;
  yearRange?: boolean;
  scenario?: boolean;
  horizon?: boolean;
  exportId?: string;
}

export const ANALYSES: AnalysisDef[] = [
  { id: "flow", title: "Naryn river flow", question: "How does modelled Naryn flow compare with usual?", group: "Water", kind: "modelled", yearRange: true, exportId: "river-flow" },
  { id: "seasons", title: "Growing-season flow", question: "How did modelled flow in each growing season compare with average?", group: "Water", kind: "modelled", yearRange: true, exportId: "growing-seasons" },
  { id: "heatmap", title: "Seasonal fingerprint", question: "How did each month's modelled flow compare with usual?", group: "Water", kind: "modelled", yearRange: true, exportId: "river-flow" },
  { id: "reservoir", title: "Toktogul reservoir", question: "What do we know about Toktogul's volume?", group: "Water", kind: "reported", exportId: "toktogul" },
  { id: "carryover", title: "Summer flow → next year's hydropower", question: "Does modelled summer flow line up with next year's hydropower?", group: "Water", kind: "derived" },
  { id: "balance", title: "Production and consumption", question: "Is Kyrgyzstan making enough electricity?", group: "Electricity", kind: "measured", yearRange: true, exportId: "national" },
  { id: "mix", title: "Generation mix", question: "Where does the electricity come from?", group: "Electricity", kind: "measured", yearRange: true, exportId: "national" },
  { id: "trade", title: "Net imports", question: "How much does Kyrgyzstan rely on imports?", group: "Electricity", kind: "measured", yearRange: true, exportId: "national" },
  { id: "forecast", title: "Monthly demand outlook", question: "What does demand look like month by month?", group: "Electricity", kind: "forecast", scenario: true, horizon: true },
  { id: "risk", title: "Energy security score", question: "How exposed is the next year?", group: "Electricity", kind: "derived", scenario: true },
  { id: "regions", title: "Use by distribution area", question: "Where is electricity used?", group: "Electricity", kind: "measured", exportId: "regional" },
];
export const analysis = (id: AnalysisId) => ANALYSES.find((a) => a.id === id)!;

export interface Resolved {
  ready: boolean;
  error?: Error;
  meta?: Meta;
  option?: ReturnType<typeof opt.flowOption>;
  interpretation?: string;
  csv?: () => void;
  years?: [number, number];
}

/** Resolve data, chart option, plain-language reading and export for one analysis. */
export function useAnalysis(id: AnalysisId, compact: boolean): Resolved {
  const range = useApp((s) => s.yearRange);
  const flow = useFlow();
  const seasons = useSeasons();
  const reservoirs = useReservoirs();
  const carry = useCarryover();
  const balance = useBalance();
  const forecast = useForecast();
  const risk = useRisk();
  const regions = useRegions();
  const selection = useApp((s) => s.selection);

  return useMemo<Resolved>(() => {
    switch (id) {
      case "flow": {
        const d = flow.data;
        if (!d) return { ready: false, error: flow.error };
        const rows = d.data.rows;
        const last = rows[rows.length - 1];
        const below = rows.slice(-12).filter((r) => (r.anomaly_pct ?? 0) < 0).length;
        return {
          ready: true, meta: d.meta, option: flowOption(d.data, compact, range), years: [Number(rows[0].month.slice(0, 4)), Number(last.month.slice(0, 4))],
          interpretation: `In ${monthLabel(last.month)} the modelled Naryn flow was ${fmt(last.flow_m3s, 0)} m³/s, ${signed(last.anomaly_pct)}% against a usual ${monthLabel(last.month).split(" ")[0]}. ${below} of the last 12 months ran below their usual level in the model. ${FLOW_CAVEAT}`,
          csv: () => downloadCsv("naryn_flow_selection.csv", rows.filter((r) => !range || (+r.month.slice(0, 4) >= range[0] && +r.month.slice(0, 4) <= range[1])).map((r) => ({ ...r, flow_basis: FLOW_BASIS }))),
        };
      }
      case "seasons": {
        const d = seasons.data;
        if (!d) return { ready: false, error: seasons.error };
        const rows = d.data.rows;
        const last = rows[rows.length - 1];
        return {
          ready: true, meta: d.meta, option: opt.seasonsOption(d.data, compact, range), years: [rows[0].year, last.year],
          interpretation: `The model puts river flow in the ${last.year} growing season (April–September) ${Math.abs(last.anomaly_pct).toFixed(0)}% ${last.anomaly_pct < 0 ? "below" : "above"} its own 1997–2024 average. ${FLOW_CAVEAT}`,
          csv: () => downloadCsv("growing_seasons.csv", rows.map((r) => ({ year: r.year, flow_m3s: r.flow_m3s, anomaly_pct: r.anomaly_pct, flow_basis: FLOW_BASIS }))),
        };
      }
      case "heatmap": {
        const d = flow.data;
        if (!d) return { ready: false, error: flow.error };
        const worst = [...d.data.rows].filter((r) => r.anomaly_pct !== null).sort((a, b) => (a.anomaly_pct as number) - (b.anomaly_pct as number))[0];
        return {
          ready: true, meta: d.meta, option: opt.heatmapOption(d.data, compact, range), years: [Number(d.data.rows[0].month.slice(0, 4)), Number(d.data.rows.at(-1)!.month.slice(0, 4))],
          interpretation: `Each cell compares one month with the same calendar month's 1997–2024 average. The lowest modelled month against its usual level is ${monthLabel(worst.month)} at ${signed(worst.anomaly_pct)}%. ${FLOW_CAVEAT}`,
          csv: () => downloadCsv("naryn_monthly_anomaly.csv", d.data.rows.map((r) => ({ month: r.month, anomaly_pct: r.anomaly_pct, flow_basis: FLOW_BASIS })) as Record<string, unknown>[]),
        };
      }
      case "reservoir": {
        const d = reservoirs.data;
        if (!d) return { ready: false, error: reservoirs.error };
        const r = d.data.reports;
        const last = r[r.length - 1];
        return {
          ready: true, meta: d.meta, option: opt.reservoirOption(r, compact),
          interpretation: `Only ${r.length} public volume figures exist since ${r[0].date.slice(0, 4)}. The latest, ${last.volume_bcm} bn m³ on ${last.date}, was stated by ${last.reported_by}. Regular figures have been restricted since May 2025, so nothing is interpolated between reports.`,
          csv: () => downloadCsv("toktogul_reports.csv", r as unknown as Record<string, unknown>[]),
        };
      }
      case "carryover": {
        const d = carry.data;
        if (!d) return { ready: false, error: carry.error };
        return {
          ready: true, meta: d.meta, option: opt.carryoverOption(d.data, compact),
          interpretation: `Across ${d.data.n} years the correlation between the previous summer's modelled flow and annual hydropower output is r = ${fmt(d.data.correlation, 2)}. Above zero means that years with more modelled summer flow tend to be followed by more hydropower. This is descriptive: it does not control for reservoir operation, imports or demand.`,
          csv: () => downloadCsv("summer_flow_vs_hydropower.csv", d.data.rows.map((r) => ({ ...r, flow_basis: FLOW_BASIS }))),
        };
      }
      case "balance":
      case "mix":
      case "trade": {
        const d = balance.data;
        if (!d) return { ready: false, error: balance.error };
        const rows = d.data.rows;
        const last = rows[rows.length - 1];
        const o = id === "balance" ? opt.balanceOption(rows, compact, range) : id === "mix" ? opt.mixOption(rows, compact, range) : opt.tradeOption(rows, compact, range);
        const text =
          id === "balance"
            ? `In ${last.year} Kyrgyzstan produced ${fmt(last.production_twh)} TWh and used ${fmt(last.consumption_twh)} TWh, so it made ${fmt(last.coverage_pct, 0)}% of what it used. ${d.data.summary}`
            : id === "mix"
              ? `Hydropower made ${fmt(last.hydro_share_pct, 0)}% of electricity generated in ${last.year} (${fmt(last.hydro_twh)} TWh). Fossil plants made ${fmt(last.thermal_twh)} TWh. "Other" is production minus hydro and fossil, derived here.`
              : `In ${last.year} Kyrgyzstan was a net ${(last.net_imports_twh ?? 0) > 0 ? "importer" : "exporter"} of ${fmt(Math.abs(last.net_imports_twh ?? 0))} TWh. Amber bars are net import years, teal bars net export years.`;
        return { ready: true, meta: d.meta, option: o, interpretation: text, years: [rows[0].year, last.year], csv: () => downloadCsv("national_electricity_selection.csv", rows.filter((r) => !range || (r.year >= range[0] && r.year <= range[1])) as unknown as Record<string, unknown>[]) };
      }
      case "forecast": {
        const d = forecast.data;
        if (!d) return { ready: false, error: forecast.error };
        const f = d.data;
        return {
          ready: true, meta: d.meta, option: opt.forecastOption(f, compact),
          interpretation: `${f.scenario}: demand over the next 12 months is about ${fmt(f.next_12_months_twh)} TWh. The busiest winter month is ${f.winter_peak_month ? monthLabel(f.winter_peak_month) : "—"} at ${fmt(f.winter_peak_twh, 2)} TWh. Past months are each year's total spread with fixed seasonal weights, not measured monthly demand, and the band is a rough range, not a probability.`,
          csv: () => downloadCsv(`demand_forecast_${f.scenario.replace(" ", "_").toLowerCase()}.csv`, f.rows as unknown as Record<string, unknown>[]),
        };
      }
      case "risk": {
        const d = risk.data;
        if (!d) return { ready: false, error: risk.error };
        return {
          ready: true, meta: d.meta, option: opt.riskOption(d.data, compact), interpretation: d.data.executive_summary,
          csv: () => downloadCsv("security_index_components.csv", d.data.components as unknown as Record<string, unknown>[]),
        };
      }
      case "regions": {
        const d = regions.data;
        if (!d) return { ready: false, error: regions.error };
        const rows = d.data.rows;
        const top = rows[0];
        const perCap = [...rows].sort((a, b) => b.per_capita_kwh - a.per_capita_kwh)[0];
        const sel = selection?.kind === "region" ? selection.name : null;
        return {
          ready: true, meta: d.meta, option: opt.regionsOption(rows, "useful_supply_gwh", compact, sel === "Osh" ? "Osh service territory" : sel === "Bishkek" ? "Bishkek City" : sel),
          interpretation: `${top.region.replace(" service territory", "")} took the most electricity in ${d.data.year} (${Math.round(top.useful_supply_gwh).toLocaleString()} GWh). Per person, ${perCap.region.replace(" service territory", "")} is highest at ${Math.round(perCap.per_capita_kwh).toLocaleString()} kWh. Together the eight areas delivered ${Math.round(d.data.total_gwh).toLocaleString()} GWh, about ${fmt(d.data.share_of_national_pct, 0)}% of national use (counted differently, so not a reconciliation).`,
          csv: () => downloadCsv("regional_supply_2024.csv", rows as unknown as Record<string, unknown>[]),
        };
      }
    }
  }, [id, compact, range, flow.data, flow.error, seasons.data, seasons.error, reservoirs.data, reservoirs.error, carry.data, carry.error, balance.data, balance.error, forecast.data, forecast.error, risk.data, risk.error, regions.data, regions.error, selection]);
}

const flowOption = opt.flowOption;

export function AnalysisChart({ id, compact = false, className = "" }: { id: AnalysisId; compact?: boolean; className?: string }) {
  const a = useAnalysis(id, compact);
  if (!a.ready || !a.option) return <div className={`${a.error ? "" : "skeleton"} ${className}`}>{a.error && <p className="p-3 text-[12px] text-crit">Unavailable: {a.error.message}</p>}</div>;
  return <EChart option={a.option} className={className} ariaLabel={analysis(id).question} />;
}

export { exportUrl };
