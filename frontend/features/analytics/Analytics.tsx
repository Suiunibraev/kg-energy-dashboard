"use client";

import { Maximize2, Minimize2 } from "lucide-react";
import { useState } from "react";
import { HoverReadout } from "@/components/map/MapOverlay";
import { StageSlot } from "@/components/stage/StageSlot";
import { CsvButton, KindBadge, Label, Segmented, SourceLine } from "@/components/ui";
import { ANALYSES, analysis, exportUrl, useAnalysis } from "@/features/analyses";
import { useOverview } from "@/features/data";
import { MetricItem } from "@/features/MetricItem";
import { EChart } from "@/visualizations/EChart";
import { store, useApp, type AnalysisId } from "@/lib/store";
import { SCENARIOS, type Scenario } from "@/lib/types";
import { YearRange } from "./YearRange";

export function AnalysisWorkspace({ id, tall = false }: { id: AnalysisId; tall?: boolean }) {
  const def = analysis(id);
  const a = useAnalysis(id, false);
  const scenario = useApp((s) => s.scenario);
  const horizon = useApp((s) => s.horizon);
  const [full, setFull] = useState(false);
  return (
    <div data-flip-id={`chart-${id}`} className={`panel ticks flex min-h-0 flex-col ${full ? "fixed inset-3 top-[calc(var(--nav-h)+12px)] z-40 bg-surface" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2"><Label>{def.group}</Label><KindBadge kind={def.kind} /></div>
          <h2 className="t-title mt-1 text-[22px] md:text-[26px]">{def.question}</h2>
        </div>
        <div className="flex items-center gap-2">
          {def.exportId && <CsvButton href={exportUrl(def.exportId)} label="Full CSV" />}
          {a.csv && <CsvButton onClick={a.csv} label="Selection" />}
          <button type="button" onClick={() => setFull((f) => !f)} className="flex h-7 w-7 items-center justify-center border border-line text-muted hover:text-fg" aria-label={full ? "Exit full screen" : "Full screen"}>
            {full ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
          </button>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 px-4 pt-3">
        {def.yearRange && a.years && <YearRange min={a.years[0]} max={a.years[1]} />}
        {def.scenario && (
          <Segmented<Scenario> label="Scenario" value={scenario} onChange={(s) => store.set({ scenario: s })} options={SCENARIOS.map((s) => ({ value: s, label: s.replace(" year", "") }))} />
        )}
        {def.horizon && (
          <label className="flex items-center gap-3">
            <span className="t-label !text-[9.5px]">Months ahead</span>
            <input type="range" className="range w-32" min={6} max={36} step={6} value={horizon} onChange={(e) => store.set({ horizon: Number(e.target.value) })} />
            <span className="t-num w-6 text-[12px]">{horizon}</span>
          </label>
        )}
      </div>
      <div className={`min-h-0 flex-1 px-2 pt-2 ${tall ? "min-h-[380px]" : "min-h-[300px]"}`}>
        {a.option ? <EChart option={a.option} className="h-full min-h-[280px] w-full" ariaLabel={def.question} /> : <div className={`h-full ${a.error ? "" : "skeleton"}`}>{a.error && <p className="p-4 text-[13px] text-crit">{a.error.message}</p>}</div>}
      </div>
      <div className="grid gap-4 border-t border-line px-4 py-3 md:grid-cols-[1.3fr_1fr]">
        <div>
          <Label className="!text-[9.5px]">Reading</Label>
          <p className="mt-1.5 text-[13.5px] leading-relaxed text-fg/90">{a.interpretation ?? "…"}</p>
        </div>
        <div>
          <Label className="!text-[9.5px]">Method</Label>
          <p className="mt-1.5 text-[12px] leading-relaxed text-muted">{a.meta?.method}</p>
          {a.meta?.notes.map((n) => <p key={n} className="mt-1 text-[11.5px] leading-relaxed text-faint">{n}</p>)}
        </div>
      </div>
      <SourceLine meta={a.meta} className="border-t border-line px-4 py-2.5" />
    </div>
  );
}

export function Analytics() {
  const id = useApp((s) => s.analysis);
  const ov = useOverview();
  const metrics = ov.data?.data.metrics ?? [];
  return (
    <div className="mx-auto grid min-h-[100svh] max-w-[1680px] gap-3 px-4 pb-24 pt-[calc(var(--nav-h)+20px)] md:px-6 lg:h-[100svh] lg:grid-cols-[260px_1fr_300px] lg:pb-20">
      <nav className="panel ticks scroll-y min-h-0 p-2 lg:row-span-2" aria-label="Analyses">
        <Label className="px-2 pb-2 pt-1">Analytics</Label>
        <h1 data-flip-id="title" className="sr-only">Analytics</h1>
        {(["Water", "Electricity"] as const).map((g) => (
          <div key={g} className="mb-2">
            <p className="px-2 pb-1 pt-2 font-mono text-[10px] uppercase tracking-[0.14em] text-faint">{g}</p>
            {ANALYSES.filter((x) => x.group === g).map((x) => (
              <button
                key={x.id}
                type="button"
                data-flip-id={x.id === id ? undefined : `chart-${x.id}`}
                onClick={() => store.set({ analysis: x.id })}
                className={`flex w-full items-center justify-between px-2 py-2 text-left text-[13px] transition-colors duration-200 ${x.id === id ? "bg-fg/[0.06] text-fg" : "text-muted hover:text-fg"}`}
                aria-current={x.id === id}
              >
                {x.title}
                {x.id === id && <span className="h-1 w-1 bg-water" />}
              </button>
            ))}
          </div>
        ))}
      </nav>

      <div className="min-h-0 lg:row-span-2">
        <AnalysisWorkspace key={id} id={id} />
      </div>

      <aside className="flex min-h-0 flex-col gap-3 lg:row-span-2">
        <StageSlot preset="inset" className="panel ticks h-[240px] shrink-0 overflow-hidden">
          <div className="absolute bottom-2 left-2"><HoverReadout /></div>
          <Label className="absolute left-2 top-2 !text-[9px]">Context map</Label>
        </StageSlot>
        <div className="panel ticks scroll-y min-h-0 flex-1 space-y-4 p-4">
          {metrics.map((m) => <MetricItem key={m.key} m={m} size="sm" />)}
        </div>
      </aside>
    </div>
  );
}
