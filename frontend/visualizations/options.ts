import type { EChartsCoreOption } from "echarts/core";
import { MONTH_NAMES, monthLabel } from "@/lib/format";
import type { BalanceRow, CarryoverData, FlowData, ForecastData, RegionRow, ReservoirReport, RiskData, SeasonsData } from "@/lib/types";
import { C, MONO, axis, base } from "./EChart";

type O = EChartsCoreOption;
/** Label January of every year, or every other year when the window is long. */
const yearTick = (n: number) => (v: string) => (v.endsWith("-01") && (n <= 180 || Number(v.slice(0, 4)) % 2 === 0) ? v.slice(0, 4) : "");
const r1 = (v: number | null | undefined, d = 1) => (v === null || v === undefined ? "—" : v.toFixed(d));
const tipRow = (color: string, label: string, value: string) =>
  `<div style="display:flex;justify-content:space-between;gap:18px"><span style="color:${C.muted}"><span style="display:inline-block;width:8px;height:2px;background:${color};margin-right:6px;vertical-align:middle"></span>${label}</span><span>${value}</span></div>`;

const inRange = (year: number, range?: [number, number] | null) => !range || (year >= range[0] && year <= range[1]);

/** Monthly modelled Naryn flow vs the same-month normal and its 10th–90th percentile range. */
export function flowOption(flow: FlowData, compact = false, range?: [number, number] | null): O {
  const rows = flow.rows.filter((r) => inRange(Number(r.month.slice(0, 4)), range));
  const x = rows.map((r) => r.month);
  return {
    ...base(compact),
    xAxis: axis(compact, { type: "category", data: x, boundaryGap: false, axisLabel: { color: C.faint, fontFamily: MONO, fontSize: 10, formatter: yearTick(x.length), interval: 0 }, splitLine: { show: false } }),
    yAxis: axis(compact, { type: "value", name: compact ? "" : "m³/s", min: 0, splitNumber: 4 }),
    tooltip: compact
      ? { show: false }
      : {
          ...(base().tooltip as object),
          formatter: (ps: { dataIndex: number }[]) => {
            const r = rows[ps[0].dataIndex];
            const a = r.anomaly_pct;
            return `<div style="margin-bottom:4px">${monthLabel(r.month)} · ${r.season}</div>${tipRow(C.water, "Modelled flow", `${r1(r.flow_m3s, 0)} m³/s`)}${tipRow(C.muted, "Usual for month", `${r1(r.normal_m3s, 0)} m³/s`)}${tipRow("rgba(56,189,248,0.3)", "Usual range (p10–p90)", `${r1(r.p10_m3s, 0)}–${r1(r.p90_m3s, 0)}`)}${tipRow(a !== null && a < 0 ? C.crit : C.water, "vs usual", `${a !== null && a > 0 ? "+" : ""}${r1(a, 0)}%`)}`;
          },
        },
    dataZoom: compact ? [] : [{ type: "inside", throttle: 30 }, { type: "slider", height: 18, bottom: 0, borderColor: C.line, backgroundColor: "transparent", fillerColor: "rgba(56,189,248,0.08)", dataBackground: { lineStyle: { color: C.lineStrong }, areaStyle: { color: "rgba(148,163,184,0.06)" } }, handleStyle: { color: C.fg, borderColor: C.fg }, textStyle: { color: C.faint, fontFamily: MONO, fontSize: 10 }, moveHandleSize: 0 }],
    grid: compact ? (base(true).grid as object) : { left: 8, right: 16, top: 28, bottom: 40, containLabel: true },
    series: [
      { name: "p10", type: "line", data: rows.map((r) => r.p10_m3s), stack: "band", symbol: "none", lineStyle: { opacity: 0 }, silent: true },
      { name: "range", type: "line", data: rows.map((r) => (r.p90_m3s ?? 0) - (r.p10_m3s ?? 0)), stack: "band", symbol: "none", lineStyle: { opacity: 0 }, areaStyle: { color: "rgba(56,189,248,0.09)" }, silent: true },
      { name: "Usual", type: "line", data: rows.map((r) => r.normal_m3s), symbol: "none", lineStyle: { color: C.faint, width: 1, type: [3, 3] }, silent: true },
      {
        name: "Flow",
        type: "line",
        data: rows.map((r) => r.flow_m3s),
        symbol: "circle",
        symbolSize: 3,
        showSymbol: false,
        lineStyle: { color: C.water, width: compact ? 1.2 : 1.6 },
        itemStyle: { color: C.water },
        emphasis: { focus: "none" },
      },
    ],
  };
}

/** 12-month climatology: when the Naryn runs high (snow and glacier melt). */
export function climatologyOption(flow: FlowData, compact = false): O {
  const c = flow.climatology;
  return {
    ...base(compact),
    grid: compact ? (base(true).grid as object) : { left: 6, right: 6, top: 18, bottom: 22, containLabel: true },
    xAxis: axis(compact, { type: "category", data: c.map((m) => MONTH_NAMES[m.month_num - 1].slice(0, 1)), boundaryGap: false, splitLine: { show: false } }),
    yAxis: axis(compact, { type: "value", splitNumber: 3, name: "m³/s" }),
    tooltip: { ...(base().tooltip as object), formatter: (ps: { dataIndex: number }[]) => { const m = c[ps[0].dataIndex]; return `${MONTH_NAMES[m.month_num - 1]}${tipRow(C.water, "Usual flow", `${m.normal_m3s.toFixed(0)} m³/s`)}${tipRow("rgba(56,189,248,0.3)", "p10–p90", `${m.p10_m3s.toFixed(0)}–${m.p90_m3s.toFixed(0)}`)}`; } },
    series: [
      { type: "line", data: c.map((m) => m.p10_m3s), stack: "b", symbol: "none", lineStyle: { opacity: 0 }, silent: true },
      { type: "line", data: c.map((m) => m.p90_m3s - m.p10_m3s), stack: "b", symbol: "none", lineStyle: { opacity: 0 }, areaStyle: { color: "rgba(56,189,248,0.12)" }, silent: true },
      { type: "line", data: c.map((m) => m.normal_m3s), symbol: "none", smooth: false, lineStyle: { color: C.water, width: 2 }, areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: "rgba(56,189,248,0.25)" }, { offset: 1, color: "rgba(56,189,248,0)" }] } } },
    ],
  };
}

export function seasonsOption(s: SeasonsData, compact = false, range?: [number, number] | null): O {
  const rows = s.rows.filter((r) => inRange(r.year, range));
  const color = (c: string) => (c === "dry" ? C.crit : c === "wet" ? C.water : "rgba(148,163,184,0.45)");
  return {
    ...base(compact),
    xAxis: axis(compact, { type: "category", data: rows.map((r) => r.year), splitLine: { show: false }, axisLabel: { color: C.faint, fontFamily: MONO, fontSize: 10, interval: compact ? 0 : "auto" } }),
    yAxis: axis(compact, { type: "value", name: compact ? "" : "% vs avg", splitNumber: 4 }),
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), axisPointer: { type: "shadow", shadowStyle: { color: "rgba(148,163,184,0.06)" } }, formatter: (ps: { dataIndex: number }[]) => { const r = rows[ps[0].dataIndex]; return `Apr–Sep ${r.year} · ${r.classification}${tipRow(color(r.classification), "Mean flow", `${r.flow_m3s.toFixed(0)} m³/s`)}${tipRow(color(r.classification), "vs 1997–2024 avg", `${r.anomaly_pct > 0 ? "+" : ""}${r.anomaly_pct.toFixed(0)}%`)}`; } },
    series: [
      {
        type: "bar",
        data: rows.map((r) => ({ value: r.anomaly_pct, itemStyle: { color: color(r.classification) } })),
        barWidth: "62%",
        markLine: compact ? undefined : { symbol: "none", silent: true, lineStyle: { color: C.lineStrong, type: "solid" }, label: { show: false }, data: [{ yAxis: 0 }, { yAxis: -s.threshold_pct, lineStyle: { color: "rgba(248,113,113,0.35)", type: [3, 3] } }, { yAxis: s.threshold_pct, lineStyle: { color: "rgba(56,189,248,0.35)", type: [3, 3] } }] },
      },
    ],
  };
}

/** Year × month anomaly heatmap (seasonal fingerprint). */
export function heatmapOption(flow: FlowData, compact = false, range?: [number, number] | null): O {
  const years = [...new Set(flow.rows.map((r) => Number(r.month.slice(0, 4))))].filter((y) => inRange(y, range));
  const data = flow.rows
    .filter((r) => inRange(Number(r.month.slice(0, 4)), range) && r.anomaly_pct !== null)
    .map((r) => [Number(r.month.slice(5)) - 1, years.indexOf(Number(r.month.slice(0, 4))), Math.round(r.anomaly_pct as number)]);
  return {
    ...base(compact),
    grid: compact ? (base(true).grid as object) : { left: 8, right: 70, top: 16, bottom: 24, containLabel: true },
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), trigger: "item", formatter: (p: { value: number[] }) => `${MONTH_NAMES[p.value[0]]} ${years[p.value[1]]}${tipRow(p.value[2] < 0 ? C.crit : C.water, "vs usual for month", `${p.value[2] > 0 ? "+" : ""}${p.value[2]}%`)}` },
    xAxis: axis(compact, { type: "category", data: MONTH_NAMES, splitLine: { show: false }, axisLine: { show: false } }),
    yAxis: axis(compact, { type: "category", data: years, inverse: true, splitLine: { show: false }, axisLine: { show: false }, axisLabel: { color: C.faint, fontFamily: MONO, fontSize: 9.5, interval: years.length > 20 ? 1 : 0 } }),
    visualMap: { show: !compact, min: -60, max: 60, calculable: false, orient: "vertical", right: 0, top: "middle", itemHeight: 140, itemWidth: 8, text: ["wetter", "drier"], textStyle: { color: C.faint, fontFamily: MONO, fontSize: 10 }, inRange: { color: ["#f87171", "#7f3b3b", "#1a242e", "#1b4f6b", "#38bdf8"] } },
    series: [{ type: "heatmap", data, itemStyle: { borderColor: "#06090d", borderWidth: compact ? 0.5 : 1 }, emphasis: { itemStyle: { borderColor: C.fg, borderWidth: 1 } }, progressive: 0 }],
  };
}

export function reservoirOption(reports: ReservoirReport[], compact = false): O {
  const data = reports.map((r) => [r.date, r.volume_bcm]);
  return {
    ...base(compact),
    grid: compact ? (base(true).grid as object) : { left: 8, right: 24, top: 28, bottom: 28, containLabel: true },
    xAxis: axis(compact, { type: "time", splitLine: { show: false } }),
    yAxis: axis(compact, { type: "value", min: 0, max: 20, name: compact ? "" : "bn m³", splitNumber: 4 }),
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), trigger: "item", formatter: (p: { dataIndex: number }) => { const r = reports[p.dataIndex]; return `${r.date}${tipRow(C.water, "Reported volume", `${r.volume_bcm} bn m³`)}<div style="color:${C.faint};margin-top:4px;max-width:260px;white-space:normal">${r.reported_by}, via ${r.source_publication}</div>`; } },
    series: [
      { type: "line", data, symbol: "diamond", symbolSize: compact ? 6 : 12, lineStyle: { color: C.lineStrong, type: [2, 4], width: 1 }, itemStyle: { color: C.water }, label: { show: !compact, position: "top", color: C.fg, fontFamily: MONO, fontSize: 11, formatter: (p: { value: [string, number] }) => `${p.value[1]}` } },
    ],
  };
}

export function carryoverOption(c: CarryoverData, compact = false): O {
  const xs = c.rows.map((r) => r.previous_summer_flow_m3s);
  const lo = Math.min(...xs), hi = Math.max(...xs);
  const fit = c.slope !== null && c.intercept !== null ? [[lo, c.intercept + c.slope * lo], [hi, c.intercept + c.slope * hi]] : [];
  return {
    ...base(compact),
    xAxis: axis(compact, { type: "value", name: compact ? "" : "previous Apr–Sep flow, m³/s", nameLocation: "middle", nameGap: 26, scale: true }),
    yAxis: axis(compact, { type: "value", name: compact ? "" : "hydropower, TWh", scale: true }),
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), trigger: "item", formatter: (p: { dataIndex: number; seriesIndex: number }) => { if (p.seriesIndex) return ""; const r = c.rows[p.dataIndex]; return `${r.year}${tipRow(C.water, `Apr–Sep ${r.year - 1} flow`, `${r.previous_summer_flow_m3s.toFixed(0)} m³/s`)}${tipRow(C.hydro, `${r.year} hydropower`, `${r.hydro_twh.toFixed(2)} TWh`)}`; } },
    series: [
      { type: "scatter", data: c.rows.map((r) => [r.previous_summer_flow_m3s, r.hydro_twh, r.year]), symbolSize: compact ? 4 : 8, itemStyle: { color: C.hydro, opacity: 0.85 }, label: { show: !compact, formatter: (p: { value: number[] }) => String(p.value[2]).slice(2), position: "top", color: C.faint, fontSize: 9, fontFamily: MONO } },
      { type: "line", data: fit, symbol: "none", lineStyle: { color: C.lineStrong, type: [4, 4] }, silent: true },
    ],
  };
}

const yr = (rows: BalanceRow[], range?: [number, number] | null) => rows.filter((r) => inRange(r.year, range));

export function balanceOption(rows0: BalanceRow[], compact = false, range?: [number, number] | null): O {
  const rows = yr(rows0, range);
  return {
    ...base(compact),
    legend: compact ? { show: false } : { top: 0, right: 0, icon: "rect", itemWidth: 10, itemHeight: 2, textStyle: { color: C.muted, fontFamily: MONO, fontSize: 10 } },
    xAxis: axis(compact, { type: "category", data: rows.map((r) => r.year), splitLine: { show: false } }),
    yAxis: [axis(compact, { type: "value", name: compact ? "" : "TWh", splitNumber: 4, scale: true })],
    series: [
      { name: "Produced", type: "line", data: rows.map((r) => r.production_twh), symbol: "none", lineStyle: { color: C.hydro, width: 2 }, itemStyle: { color: C.hydro } },
      { name: "Used", type: "line", data: rows.map((r) => r.consumption_twh), symbol: "none", lineStyle: { color: C.fg, width: 1.5 }, itemStyle: { color: C.fg } },
      {
        name: "Shortfall before trade",
        type: "bar",
        data: rows.map((r) => ({ value: r.domestic_gap_twh, itemStyle: { color: (r.domestic_gap_twh ?? 0) < 0 ? "rgba(248,113,113,0.55)" : "rgba(45,212,191,0.35)" } })),
        barWidth: "45%",
        yAxisIndex: 0,
      },
    ],
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), valueFormatter: (v: number) => `${v?.toFixed(2)} TWh` },
  };
}

export function mixOption(rows0: BalanceRow[], compact = false, range?: [number, number] | null): O {
  const rows = yr(rows0, range);
  const area = (name: string, key: keyof BalanceRow, color: string) => ({ name, type: "line", stack: "mix", data: rows.map((r) => r[key]), symbol: "none", lineStyle: { width: 0 }, areaStyle: { color, opacity: 0.85 }, itemStyle: { color } });
  return {
    ...base(compact),
    legend: compact ? { show: false } : { top: 0, right: 0, icon: "rect", itemWidth: 10, itemHeight: 6, textStyle: { color: C.muted, fontFamily: MONO, fontSize: 10 } },
    xAxis: axis(compact, { type: "category", data: rows.map((r) => r.year), boundaryGap: false, splitLine: { show: false } }),
    yAxis: axis(compact, { type: "value", name: compact ? "" : "TWh", splitNumber: 4 }),
    series: [area("Hydropower", "hydro_twh", "rgba(45,212,191,0.75)"), area("Fossil (thermal)", "thermal_twh", "rgba(245,185,66,0.7)"), area("Other (derived)", "other_twh", "rgba(148,163,184,0.5)")],
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), valueFormatter: (v: number) => `${v?.toFixed(2)} TWh` },
  };
}

export function tradeOption(rows0: BalanceRow[], compact = false, range?: [number, number] | null): O {
  const rows = yr(rows0, range);
  return {
    ...base(compact),
    legend: compact ? { show: false } : { top: 0, right: 0, icon: "rect", itemWidth: 10, itemHeight: 2, textStyle: { color: C.muted, fontFamily: MONO, fontSize: 10 } },
    xAxis: axis(compact, { type: "category", data: rows.map((r) => r.year), splitLine: { show: false } }),
    yAxis: axis(compact, { type: "value", name: compact ? "" : "TWh", splitNumber: 4 }),
    series: [
      { name: "Net imports", type: "bar", data: rows.map((r) => ({ value: r.net_imports_twh, itemStyle: { color: (r.net_imports_twh ?? 0) > 0 ? "rgba(245,185,66,0.75)" : "rgba(45,212,191,0.55)" } })), barWidth: "55%" },
    ],
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), valueFormatter: (v: number) => `${v > 0 ? "+" : ""}${v?.toFixed(2)} TWh (${v > 0 ? "net importer" : "net exporter"})` },
  };
}

export function forecastOption(f: ForecastData, compact = false): O {
  const rows = compact ? f.rows.slice(-Math.min(f.rows.length, 36)) : f.rows;
  const hist = rows.map((r) => (r.period === "Estimated history" ? r.value_twh : null));
  const fc = rows.map((r, i) => (r.period === "Forecast" || rows[i + 1]?.period === "Forecast" ? r.value_twh : null));
  return {
    ...base(compact),
    xAxis: axis(compact, { type: "category", data: rows.map((r) => r.month), boundaryGap: false, splitLine: { show: false }, axisLabel: { color: C.faint, fontFamily: MONO, fontSize: 10, formatter: (v: string) => (v.endsWith("-01") ? v.slice(0, 4) : "") , interval: 0} }),
    yAxis: axis(compact, { type: "value", name: compact ? "" : "TWh / month", splitNumber: 4, min: 0 }),
    dataZoom: compact ? [] : [{ type: "inside", startValue: Math.max(0, rows.length - f.months - 36) }],
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), formatter: (ps: { dataIndex: number }[]) => { const r = rows[ps[0].dataIndex]; return `${monthLabel(r.month)} · ${r.period === "Forecast" ? "forecast" : "estimated from annual total"}${tipRow(r.period === "Forecast" ? C.warn : C.muted, "Demand", `${r.value_twh.toFixed(3)} TWh`)}${r.lower_twh !== null ? tipRow("rgba(245,185,66,0.3)", "Illustrative range", `${r.lower_twh.toFixed(2)}–${r.upper_twh?.toFixed(2)}`) : ""}`; } },
    series: [
      { type: "line", data: rows.map((r) => r.lower_twh), stack: "band", symbol: "none", lineStyle: { opacity: 0 }, silent: true },
      { type: "line", data: rows.map((r) => (r.upper_twh !== null && r.lower_twh !== null ? r.upper_twh - r.lower_twh : null)), stack: "band", symbol: "none", lineStyle: { opacity: 0 }, areaStyle: { color: "rgba(245,185,66,0.12)" }, silent: true },
      { name: "Estimated history", type: "line", data: hist, symbol: "none", lineStyle: { color: C.faint, width: 1.2, type: [4, 3] } },
      { name: "Forecast", type: "line", data: fc, symbol: "none", lineStyle: { color: C.warn, width: 2 } },
    ],
  };
}

export function riskOption(r: RiskData, compact = false): O {
  const comps = r.components;
  return {
    ...base(compact),
    grid: compact ? (base(true).grid as object) : { left: 8, right: 52, top: 6, bottom: 6, containLabel: true },
    xAxis: { type: "value", max: 35, show: false },
    yAxis: { type: "category", data: comps.map((c) => c.label), inverse: true, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { show: !compact, color: C.muted, fontFamily: MONO, fontSize: 10.5 } },
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), trigger: "item", axisPointer: undefined, formatter: (p: { dataIndex: number }) => { const c = comps[p.dataIndex]; return `${c.label}${tipRow(C.hydro, "Points", `${c.score.toFixed(1)} / ${c.weight}`)}<div style="color:${C.faint};max-width:280px;white-space:normal;margin-top:4px">${c.indicator}</div>`; } },
    series: [
      { type: "bar", data: comps.map((c) => c.weight), barWidth: 10, itemStyle: { color: "rgba(148,163,184,0.12)" }, barGap: "-100%", silent: true, label: { show: !compact, position: "right", color: C.faint, fontFamily: MONO, fontSize: 10, formatter: (p: { dataIndex: number }) => `${comps[p.dataIndex].score.toFixed(1)}/${comps[p.dataIndex].weight}` } },
      { type: "bar", data: comps.map((c) => ({ value: c.score, itemStyle: { color: c.score / c.weight > 0.66 ? C.hydro : c.score / c.weight > 0.33 ? C.warn : C.crit } })), barWidth: 10 },
    ],
  };
}

export function regionsOption(rows: RegionRow[], metric: "useful_supply_gwh" | "per_capita_kwh", compact = false, selected?: string | null): O {
  const sorted = [...rows].sort((a, b) => b[metric] - a[metric]);
  const label = (n: string) => n.replace(" service territory", "");
  return {
    ...base(compact),
    grid: compact ? (base(true).grid as object) : { left: 8, right: 64, top: 6, bottom: 6, containLabel: true },
    xAxis: { type: "value", show: false },
    yAxis: { type: "category", data: sorted.map((r) => label(r.region)), inverse: true, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { show: !compact, color: C.muted, fontFamily: MONO, fontSize: 10.5 } },
    tooltip: compact ? { show: false } : { ...(base().tooltip as object), trigger: "item", axisPointer: undefined, formatter: (p: { dataIndex: number }) => { const r = sorted[p.dataIndex]; return `${label(r.region)} · ${r.source_label}${tipRow(C.warn, "Delivered 2024 (official)", `${Math.round(r.useful_supply_gwh).toLocaleString()} GWh`)}${tipRow(C.muted, "Per person (derived)", `${Math.round(r.per_capita_kwh).toLocaleString()} kWh`)}${tipRow(C.muted, "Share of national use (derived)", `${r.demand_share_pct.toFixed(1)}%`)}`; } },
    series: [
      {
        type: "bar",
        data: sorted.map((r) => ({ value: r[metric], itemStyle: { color: selected && label(r.region) === label(selected) ? C.warn : "rgba(245,185,66,0.45)" } })),
        barWidth: compact ? 5 : 12,
        label: { show: !compact, position: "right", color: C.fg, fontFamily: MONO, fontSize: 10.5, formatter: (p: { value: number }) => Math.round(p.value).toLocaleString() },
      },
    ],
  };
}

export function sankeyOption(row: BalanceRow): O {
  const nodes = [
    { name: "Hydropower", itemStyle: { color: C.hydro } },
    { name: "Fossil", itemStyle: { color: C.warn } },
    { name: "Other", itemStyle: { color: C.faint } },
    { name: "Domestic generation", itemStyle: { color: "#5eead4" } },
    { name: "Net imports", itemStyle: { color: "#fbbf24" } },
    { name: "Consumption", itemStyle: { color: C.fg } },
    { name: "Net exports", itemStyle: { color: C.faint } },
  ];
  const net = row.net_imports_twh ?? 0;
  const links = [
    { source: "Hydropower", target: "Domestic generation", value: row.hydro_twh ?? 0 },
    { source: "Fossil", target: "Domestic generation", value: row.thermal_twh ?? 0 },
    { source: "Other", target: "Domestic generation", value: Math.max(0, row.other_twh ?? 0) },
    { source: "Domestic generation", target: "Consumption", value: Math.min(row.production_twh ?? 0, row.consumption_twh ?? 0) },
  ];
  if (net > 0) links.push({ source: "Net imports", target: "Consumption", value: net });
  else links.push({ source: "Domestic generation", target: "Net exports", value: -net });
  const used = new Set(links.flatMap((l) => [l.source, l.target]));
  return {
    ...base(false),
    tooltip: { ...(base().tooltip as object), trigger: "item", axisPointer: undefined, formatter: (p: { data: { source?: string; target?: string; value?: number; name?: string } }) => (p.data.source ? `${p.data.source} → ${p.data.target}<br/>${p.data.value?.toFixed(2)} TWh` : p.data.name ?? "") },
    series: [
      {
        type: "sankey",
        left: 8, right: 120, top: 12, bottom: 12,
        nodeWidth: 8, nodeGap: 14, draggable: false,
        data: nodes.filter((n) => used.has(n.name)),
        links: links.filter((l) => l.value > 0.005),
        label: { color: C.fg, fontFamily: MONO, fontSize: 10.5 },
        lineStyle: { color: "gradient", opacity: 0.28, curveness: 0.55 },
        emphasis: { focus: "adjacency" },
      },
    ],
  };
}
