"use client";

import { useEffect, useRef } from "react";
import type { EChartsCoreOption, EChartsType } from "echarts/core";
import { useApp } from "@/lib/store";

let echartsPromise: Promise<typeof import("echarts/core")> | null = null;
function loadECharts() {
  if (!echartsPromise) {
    echartsPromise = Promise.all([
      import("echarts/core"),
      import("echarts/charts"),
      import("echarts/components"),
      import("echarts/renderers"),
    ]).then(([core, charts, comps, renderers]) => {
      core.use([
        charts.LineChart, charts.BarChart, charts.ScatterChart, charts.HeatmapChart, charts.SankeyChart, charts.CustomChart,
        comps.GridComponent, comps.TooltipComponent, comps.DataZoomComponent, comps.MarkLineComponent, comps.MarkAreaComponent,
        comps.MarkPointComponent, comps.VisualMapComponent, comps.LegendComponent, comps.AxisPointerComponent,
        renderers.CanvasRenderer,
      ]);
      return core;
    });
  }
  return echartsPromise;
}

export const C = {
  fg: "#f1f5f9", muted: "#94a3b8", faint: "#64748b", line: "rgba(148,163,184,0.12)", lineStrong: "rgba(148,163,184,0.28)",
  water: "#38bdf8", hydro: "#2dd4bf", agri: "#a3c98b", warn: "#f5b942", crit: "#f87171", ice: "#dbe7ef", bg: "#0c1117",
};

export const MONO = "var(--font-geist-mono), ui-monospace, monospace";

/** Shared look: transparent background, minimal grid, mono axis labels, custom tooltip. */
export const base = (compact = false): EChartsCoreOption => ({
  backgroundColor: "transparent",
  animationDuration: 900,
  animationDurationUpdate: 600,
  animationEasing: "cubicOut",
  animationEasingUpdate: "cubicInOut",
  textStyle: { fontFamily: MONO, color: C.muted, fontSize: 10.5 },
  grid: compact ? { left: 2, right: 2, top: 4, bottom: 2, containLabel: false } : { left: 8, right: 16, top: 28, bottom: 28, containLabel: true },
  tooltip: compact
    ? { show: false }
    : {
        trigger: "axis",
        backgroundColor: "rgba(12,17,23,0.96)",
        borderColor: C.lineStrong,
        borderWidth: 1,
        padding: [8, 10],
        textStyle: { color: C.fg, fontFamily: MONO, fontSize: 11 },
        axisPointer: { type: "cross", lineStyle: { color: C.lineStrong, type: "dashed" }, crossStyle: { color: C.lineStrong }, label: { backgroundColor: "#18222c", color: C.fg, fontFamily: MONO, fontSize: 10 } },
        extraCssText: "border-radius:0;box-shadow:none;",
      },
});

export const axis = (compact: boolean, extra: Record<string, unknown> = {}) => ({
  show: !compact,
  axisLine: { lineStyle: { color: C.lineStrong } },
  axisTick: { show: false },
  axisLabel: { color: C.faint, fontFamily: MONO, fontSize: 10 },
  splitLine: { show: !compact, lineStyle: { color: C.line } },
  nameTextStyle: { color: C.faint, fontFamily: MONO, fontSize: 10 },
  ...extra,
});

export function EChart({ option, className = "", onClick, ariaLabel }: { option: EChartsCoreOption; className?: string; onClick?: (p: unknown) => void; ariaLabel?: string }) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<EChartsType | null>(null);
  const reduced = useApp((s) => s.reducedMotion);
  const clickRef = useRef(onClick);
  useEffect(() => {
    clickRef.current = onClick;
  }, [onClick]);

  useEffect(() => {
    let disposed = false;
    let ro: ResizeObserver | null = null;
    loadECharts().then((echarts) => {
      if (disposed || !el.current) return;
      chart.current = echarts.init(el.current, undefined, { renderer: "canvas" });
      chart.current.on("click", (p) => clickRef.current?.(p));
      ro = new ResizeObserver(() => chart.current?.resize({ animation: { duration: 0 } }));
      ro.observe(el.current);
      chart.current.setOption({ ...option, animation: !reduced }, { notMerge: true });
    });
    return () => {
      disposed = true;
      ro?.disconnect();
      chart.current?.dispose();
      chart.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    chart.current?.setOption({ ...option, animation: !reduced }, { notMerge: false, replaceMerge: ["series", "xAxis", "yAxis", "visualMap", "dataZoom"] });
  }, [option, reduced]);

  return <div ref={el} className={className} role="img" aria-label={ariaLabel} />;
}
