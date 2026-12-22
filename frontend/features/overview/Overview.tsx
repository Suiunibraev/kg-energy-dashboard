"use client";

import { ArrowUpRight, Maximize2 } from "lucide-react";
import { FeaturePanel, HoverReadout, LayerControls, ResetButton } from "@/components/map/MapOverlay";
import { StageSlot } from "@/components/stage/StageSlot";
import { KindBadge, Label } from "@/components/ui";
import { ANALYSES, AnalysisChart, analysis } from "@/features/analyses";
import { useOverview, useRisk } from "@/features/data";
import { MetricItem } from "@/features/MetricItem";
import type { AnalysisId } from "@/lib/store";
import { FLOW_CAVEAT } from "@/lib/flow";
import { scoreTone } from "@/lib/format";

const PREVIEWS: AnalysisId[] = ["flow", "seasons", "reservoir", "balance", "forecast", "regions"];

export function ChartCard({ id, onOpen, className = "" }: { id: AnalysisId; onOpen: (id: AnalysisId) => void; className?: string }) {
  const a = analysis(id);
  return (
    <button
      type="button"
      data-flip-id={`chart-${id}`}
      onClick={() => onOpen(id)}
      className={`panel ticks group flex min-h-0 flex-col p-3 text-left transition-colors duration-200 hover:border-line-strong ${className}`}
      aria-label={`Open ${a.title} in Analytics`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Label className="!text-[9.5px]">{a.group}</Label>
          <p className="mt-1 truncate text-[13.5px]">{a.title}</p>
        </div>
        <Maximize2 size={12} className="mt-1 shrink-0 text-faint transition-colors group-hover:text-fg" />
      </div>
      <AnalysisChart id={id} compact className="mt-2 min-h-[56px] w-full flex-1" />
    </button>
  );
}

export function Overview({ onOpen }: { onOpen: (id: AnalysisId) => void }) {
  const ov = useOverview();
  const risk = useRisk();
  const metrics = ov.data?.data.metrics ?? [];
  const r = risk.data?.data;
  return (
    // Fills the window when everything fits and grows past it on a short one (a 1440×789 laptop, 1024×768): with a
    // fixed height, two of the five indicators were hidden in a small scroll area that gave no sign of it.
    <div className="mx-auto flex min-h-[100svh] max-w-[1680px] flex-col px-4 pb-24 pt-[calc(var(--nav-h)+20px)] md:px-6 lg:pb-20">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Label>Overview · national system</Label>
          <h1 data-flip-id="title" className="t-title mt-2 text-[30px] md:text-[40px]">Kyrgyzstan today</h1>
        </div>
        <p className="max-w-[520px] text-[12.5px] text-muted">{ov.data?.data.year_over_year ?? ""}</p>
      </div>

      <div className="mt-4 grid flex-1 gap-3 lg:grid-cols-12 lg:grid-rows-[1fr_auto]">
        {/* map */}
        <StageSlot preset="overview" className="panel ticks min-h-[52svh] overflow-hidden lg:col-span-8 lg:min-h-0">
          <div className="absolute left-3 top-3 flex flex-col gap-2"><LayerControls compact /></div>
          <div className="absolute right-3 top-3"><FeaturePanel /></div>
          <div className="absolute bottom-3 left-3 right-3 flex items-end justify-between gap-2">
            <HoverReadout />
            <ResetButton preset="overview" />
          </div>
          <span className="t-label pointer-events-none absolute bottom-10 left-3 !text-[9px] text-faint">Drag to rotate · scroll to zoom · click a reservoir, plant or oblast</span>
        </StageSlot>

        {/* indicators */}
        <aside className="panel ticks flex flex-col p-4 lg:col-span-4" aria-label="Indicators">
          <Label>Indicators</Label>
          <div className="mt-3 grid flex-1 grid-cols-2 content-start gap-x-4 gap-y-5">
            {metrics.length
              ? metrics.map((m) => (
                  <div key={m.key} className={`border-t border-line pt-3 ${m.key === "season_deviation" ? "col-span-2" : ""}`}>
                    <MetricItem m={m} showKind size={m.key === "season_deviation" ? "md" : "sm"} />
                  </div>
                ))
              : Array.from({ length: 5 }).map((_, i) => <div key={i} className="skeleton h-16" />)}
          </div>
          {r && (
            <button type="button" onClick={() => onOpen("risk")} data-flip-id="chart-risk" className="mt-3 border-t border-line pt-3 text-left">
              <div className="flex items-center justify-between">
                <Label>Score breakdown · {r.scenario}</Label>
                <ArrowUpRight size={12} className="text-faint" />
              </div>
              <div className="mt-2 flex h-2 gap-px">
                {r.components.map((c) => (
                  <div key={c.key} className="relative bg-line" style={{ flex: c.weight }} title={`${c.label}: ${c.score.toFixed(1)}/${c.weight}`}>
                    <div className="absolute inset-y-0 left-0" style={{ width: `${(c.score / c.weight) * 100}%`, background: scoreTone((c.score / c.weight) * 100) }} />
                  </div>
                ))}
              </div>
              <div className="mt-1.5 flex justify-between font-mono text-[10px] text-faint">
                <span>{r.forecast_period}</span>
                <KindBadge kind="derived" />
              </div>
            </button>
          )}
        </aside>

        {/* chart previews */}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:col-span-12 lg:h-[150px] lg:grid-cols-6">
          {PREVIEWS.map((id) => <ChartCard key={id} id={id} onOpen={onOpen} className="h-[140px] lg:h-auto" />)}
        </div>
      </div>
      <p className="mt-2 text-[11px] text-faint">{ANALYSES.length} analyses in Analytics. Click any chart to expand it. <span className="text-muted">River flow: {FLOW_CAVEAT}</span></p>
    </div>
  );
}
