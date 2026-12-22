"use client";

import { ArrowDown, ArrowRight } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { FeaturePanel, HoverReadout, LayerControls, ResetButton } from "@/components/map/MapOverlay";
import { StageSlot } from "@/components/stage/StageSlot";
import { KindBadge, Label, Num } from "@/components/ui";
import { AnalysisWorkspace } from "@/features/analytics/Analytics";
import { useFlow, useReservoirs, useSeasons } from "@/features/data";
import { PageHeader, Section } from "@/features/PageHeader";
import { MONTH_NAMES, monthLabel, toneFor } from "@/lib/format";
import { store, useApp } from "@/lib/store";

function Figure({ label, value, unit, period, kind, digits = 0, signed = false, color }: { label: string; value: number | null | undefined; unit: string; period: string; kind: "modelled" | "reported" | "derived"; digits?: number; signed?: boolean; color?: string }) {
  return (
    <div className="border-t border-line pt-3">
      <Label>{label}</Label>
      <div className="mt-2 flex items-baseline gap-1 text-[34px] font-light" style={{ color }}>
        <Num value={value} digits={digits} signed={signed} />
        <span className="text-[12px] text-muted">{unit}</span>
      </div>
      <div className="mt-1 flex items-center gap-2"><span className="t-num text-[11px] text-faint">{period}</span><KindBadge kind={kind} /></div>
    </div>
  );
}

export function WaterPage() {
  const flow = useFlow();
  const seasons = useSeasons();
  const res = useReservoirs();
  const selection = useApp((s) => s.selection);
  const resRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    store.set({ layers: { ...store.get().layers, rivers: true, reservoirs: true, glaciers: true, cropland: true, plants: false, regions: false } });
    return () => store.set({ selection: null, focus: null, layers: { ...store.get().layers, cropland: false, plants: true } });
  }, []);

  const last = flow.data?.data.rows.at(-1);
  const season = seasons.data?.data.rows.at(-1);
  const rep = res.data?.data.reports.at(-1);

  return (
    <div className="pb-24">
      <PageHeader
        kicker="Naryn river · Toktogul reservoir · Fergana Valley"
        title="Water & Agriculture"
        lead="The Naryn fills the Toktogul Reservoir. The same water is released in summer for irrigation downstream and held back for hydropower in winter, so a dry summer can mean less water for both."
      >
        <div className="mt-8 grid grid-cols-2 gap-6 md:grid-cols-4">
          <Figure label="Naryn, latest month" value={last?.anomaly_pct} signed unit="% vs usual" period={last ? monthLabel(last.month) : "—"} kind="modelled" color={toneFor(last?.anomaly_pct)} />
          <Figure label="Growing season" value={season?.anomaly_pct} signed unit="% vs avg" period={season ? `Apr–Sep ${season.year}` : "—"} kind="modelled" color={toneFor(season?.anomaly_pct)} />
          <Figure label="Below-average seasons" value={seasons.data?.data.dry_season_streak} unit="in a row" period="most recent run" kind="derived" />
          <Figure label="Toktogul volume" value={rep?.volume_bcm} digits={2} unit="bn m³" period={rep ? `reported ${rep.date}` : "—"} kind="reported" />
        </div>
      </PageHeader>

      <Section id="map" n="01" title="Where the water goes">
        <StageSlot preset="water" className="panel ticks h-[62svh] min-h-[420px] overflow-hidden">
          <div className="absolute left-3 top-3"><LayerControls compact /></div>
          <div className="absolute right-3 top-3"><FeaturePanel /></div>
          <div className="absolute bottom-3 left-3 right-3 flex items-end justify-between">
            <HoverReadout />
            <ResetButton preset="water" />
          </div>
        </StageSlot>
        {selection?.kind === "toktogul" && (
          <button type="button" onClick={() => resRef.current?.scrollIntoView({ behavior: "smooth" })} className="mt-3 inline-flex items-center gap-2 text-[12.5px] text-water">
            Toktogul selected: jump to its measurements <ArrowDown size={13} />
          </button>
        )}
        {selection?.kind === "region" && (
          <p className="mt-3 text-[12.5px] text-muted">River flow is modelled for one point on the Naryn, so there is no separate water series for {selection.name}. Cropland in the region is shown on the map.</p>
        )}
        <FieldEntry />
      </Section>

      <Section id="flow" n="02" title="River flow">
        <AnalysisWorkspace id="flow" tall />
      </Section>
      <Section id="fingerprint" n="03" title="Months and years">
        <div className="grid gap-4 xl:grid-cols-[1.25fr_1fr]">
          <AnalysisWorkspace id="heatmap" tall />
          <ClimatologyNote />
        </div>
      </Section>
      <Section id="seasons" n="04" title="Growing seasons">
        <AnalysisWorkspace id="seasons" />
      </Section>
      <Section id="carryover" n="05" title="Water and next year's hydropower">
        <AnalysisWorkspace id="carryover" />
      </Section>
      <Section id="reservoir" n="06" title="Toktogul reservoir">
        <div ref={resRef} className={`transition-[box-shadow] duration-500 ${selection?.kind === "toktogul" ? "shadow-[0_0_0_1px_var(--color-water)]" : ""}`}>
          <AnalysisWorkspace id="reservoir" />
        </div>
      </Section>
    </div>
  );
}

function ClimatologyNote() {
  const flow = useFlow();
  const c = flow.data?.data.climatology;
  return (
    <div className="panel ticks p-5">
      <Label>Usual flow by month · {flow.data?.data.baseline_years.join("–")}</Label>
      <table className="data mt-3">
        <thead>
          <tr><th>Month</th><th>Usual</th><th>p10–p90</th><th>Season</th></tr>
        </thead>
        <tbody>
          {c?.map((m) => (
            <tr key={m.month_num}>
              <td>{MONTH_NAMES[m.month_num - 1]}</td>
              <td className="num">{m.normal_m3s.toFixed(0)} m³/s</td>
              <td className="num !text-muted">{m.p10_m3s.toFixed(0)}–{m.p90_m3s.toFixed(0)}</td>
              <td>{m.month_num >= 4 && m.month_num <= 9 ? <span className="text-agri">Irrigation</span> : <span className="text-hydro">Winter power</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-[11.5px] leading-relaxed text-faint">Modelled flow (GloFAS) for one grid cell on the Naryn arm of Toktogul. It runs well below the reservoir&apos;s published inflow, so read it as wetter or drier than usual, not as an exact inflow.</p>
    </div>
  );
}

/** Contextual entry point into My Land: from the national picture down to one field. */
function FieldEntry() {
  return (
    <div className="panel ticks mt-4 flex flex-col gap-4 p-5 md:flex-row md:items-center md:justify-between">
      <div className="max-w-[640px]">
        <Label className="flex items-center gap-2.5"><span className="h-px w-5 bg-agri" />Your field</Label>
        <p className="mt-2 text-[17px] tracking-[-0.01em]">Analyze a field</p>
        <p className="t-body mt-1 text-[13.5px]">
          Find your land on satellite imagery, draw its boundary and get its area in hectares. Fields are saved on your device. If you agree, the field is sent for an analysis of satellite images, weather, soil and crop water use.
        </p>
      </div>
      <Link href="/my-land" className="btn shrink-0 !border-agri !text-agri hover:!bg-agri/10">
        Analyze a field <ArrowRight size={15} />
      </Link>
    </div>
  );
}
