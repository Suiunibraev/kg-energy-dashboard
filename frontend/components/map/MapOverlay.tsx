"use client";

import { AnimatePresence, motion } from "motion/react";
import { ArrowUpRight, Crosshair, Layers as LayersIcon, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useFlow, useGeography, useRegions, useReservoirs } from "@/features/data";
import { fmt, monthLabel, signed } from "@/lib/format";
import { REGION_TO_PES } from "@/lib/geo";
import { stage, store, useApp, type LayerId } from "@/lib/store";
import { KindBadge, Label } from "@/components/ui";

const LAYERS: { id: LayerId; label: string; color: string; note: string }[] = [
  { id: "rivers", label: "Rivers", color: "#38bdf8", note: "Naryn: Natural Earth. Network: derived from Copernicus DEM" },
  { id: "reservoirs", label: "Reservoirs & lakes", color: "#7dd3fc", note: "Natural Earth" },
  { id: "glaciers", label: "Glaciers & snow", color: "#dbe7ef", note: "Glaciers: Natural Earth. Snow above ~4,000 m: illustrative shading" },
  { id: "cropland", label: "Cropland", color: "#a3c98b", note: "ESA WorldCover 2021" },
  { id: "plants", label: "Power plants", color: "#2dd4bf", note: "WRI Global Power Plant Database" },
  { id: "regions", label: "Oblasts", color: "#94a3b8", note: "Natural Earth admin-1" },
  { id: "labels", label: "Labels", color: "#f1f5f9", note: "" },
];

export function LayerControls({ compact = false }: { compact?: boolean }) {
  const layers = useApp((s) => s.layers);
  const [open, setOpen] = useState(!compact);
  return (
    <div className="pointer-events-auto panel ticks w-[210px] bg-ink/80 backdrop-blur-md">
      <button type="button" onClick={() => setOpen((o) => !o)} className="flex w-full items-center justify-between px-3 py-2" aria-expanded={open}>
        <Label className="flex items-center gap-2"><LayersIcon size={12} /> Layers</Label>
        <span className="font-mono text-[10px] text-faint">{open ? "−" : "+"}</span>
      </button>
      {open && (
        <ul className="border-t border-line px-1.5 py-1.5">
          {LAYERS.map((l) => (
            <li key={l.id}>
              <button
                type="button"
                title={l.note}
                onClick={() => store.set((s) => ({ layers: { ...s.layers, [l.id]: !s.layers[l.id] } }))}
                className="flex w-full items-center gap-2.5 px-1.5 py-1.5 text-left text-[12.5px] text-muted transition-colors hover:text-fg"
                aria-pressed={layers[l.id]}
              >
                <span className="flex h-3 w-3 items-center justify-center border" style={{ borderColor: l.color }}>
                  {layers[l.id] && <span className="h-1.5 w-1.5" style={{ background: l.color }} />}
                </span>
                <span className={layers[l.id] ? "text-fg" : ""}>{l.label}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function HoverReadout() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const on = () => {
      const h = stage.hover;
      if (!ref.current) return;
      ref.current.textContent = h ? `${h.lat.toFixed(3)}°N  ${h.lon.toFixed(3)}°E  ·  ${Math.round(h.elevation).toLocaleString()} m` : "Hover the terrain";
    };
    stage.hoverListeners.add(on);
    on();
    return () => { stage.hoverListeners.delete(on); };
  }, []);
  return <div ref={ref} className="pointer-events-none font-mono text-[10.5px] tracking-[0.06em] text-muted" aria-live="off" />;
}

export function ResetButton({ preset }: { preset: string }) {
  return (
    <button
      type="button"
      className="pointer-events-auto flex h-8 items-center gap-1.5 border border-line bg-ink/80 px-2.5 text-[11.5px] text-muted backdrop-blur-md hover:text-fg"
      onClick={() => {
        store.set({ selection: null, focus: null });
        window.dispatchEvent(new CustomEvent("kg:reset", { detail: preset }));
      }}
    >
      <Crosshair size={12} /> Reset view
    </button>
  );
}

/** Contextual panel for whatever is selected on the map. */
export function FeaturePanel({ className = "" }: { className?: string }) {
  const selection = useApp((s) => s.selection);
  const geo = useGeography();
  const res = useReservoirs();
  const regions = useRegions();
  const flow = useFlow();

  let body: React.ReactNode = null;
  if (selection?.kind === "toktogul") {
    const r = res.data?.data.reports ?? [];
    const last = r[r.length - 1];
    body = (
      <>
        <Label>Reservoir · 41.8°N 72.9°E</Label>
        <h3 className="t-title mt-1 text-[22px]">Toktogul Reservoir</h3>
        <p className="mt-2 text-[12.5px] leading-relaxed text-muted">The largest reservoir on the Naryn. Summer releases serve irrigation downstream; winter releases serve the Toktogul hydropower plant.</p>
        {last && (
          <div className="mt-3 flex items-baseline gap-2 border-t border-line pt-3">
            <span className="t-num text-[28px] font-light">{last.volume_bcm}</span>
            <span className="text-[12px] text-muted">bn m³ on {last.date}</span>
          </div>
        )}
        <ul className="mt-2 space-y-1 font-mono text-[11px] text-faint">
          {r.map((x) => (
            <li key={x.date} className="flex justify-between"><span>{x.date}</span><span className="text-muted">{x.volume_bcm} bn m³</span></li>
          ))}
        </ul>
        <div className="mt-3 flex items-center gap-2"><KindBadge kind="reported" /><span className="text-[11px] text-faint">Regular figures restricted since May 2025</span></div>
        <Link href="/water#reservoir" className="mt-3 inline-flex items-center gap-1 text-[12px] text-water hover:underline">Reservoir analysis <ArrowUpRight size={12} /></Link>
      </>
    );
  } else if (selection?.kind === "plant") {
    const p = geo.data?.plants.find((x) => x.id === selection.id);
    if (p)
      body = (
        <>
          <Label>{p.fuel === "Hydro" ? "Hydropower plant" : "Thermal plant"} · {p.lat.toFixed(2)}°N {p.lon.toFixed(2)}°E</Label>
          <h3 className="t-title mt-1 text-[22px]">{p.name}</h3>
          <div className="mt-3 flex items-baseline gap-2 border-t border-line pt-3">
            <span className="t-num text-[28px] font-light">{p.capacity_mw.toLocaleString()}</span>
            <span className="text-[12px] text-muted">MW capacity · {p.fuel}</span>
          </div>
          {p.on_naryn && <p className="mt-2 text-[12.5px] leading-relaxed text-muted">Part of the Naryn cascade below Toktogul, so its output depends on how much water Toktogul releases.</p>}
          <div className="mt-3 flex items-center gap-2"><KindBadge kind="reported" /><a href={geo.data?.plants_source.url} target="_blank" rel="noreferrer" className="text-[11px] text-faint underline">{geo.data?.plants_source.name}</a></div>
          <p className="mt-1 text-[11px] text-faint">Listed as “{p.source_name}”. Plant-level generation is not published in a form this site can load, so none is shown.</p>
        </>
      );
  } else if (selection?.kind === "region") {
    const pes = REGION_TO_PES[selection.name];
    const r = regions.data?.data.rows.find((x) => x.region === pes);
    body = (
      <>
        <Label>Oblast · distribution area {r?.source_label}</Label>
        <h3 className="t-title mt-1 text-[22px]">{selection.name}</h3>
        {r ? (
          <dl className="mt-3 grid grid-cols-2 gap-3 border-t border-line pt-3">
            <div><dt className="t-label">Delivered 2024</dt><dd className="t-num mt-1 text-[20px] font-light">{Math.round(r.useful_supply_gwh).toLocaleString()} <span className="text-[11px] text-muted">GWh</span></dd></div>
            <div><dt className="t-label">Per person</dt><dd className="t-num mt-1 text-[20px] font-light">{Math.round(r.per_capita_kwh).toLocaleString()} <span className="text-[11px] text-muted">kWh</span></dd></div>
            <div><dt className="t-label">Share of use</dt><dd className="t-num mt-1 text-[20px] font-light">{fmt(r.demand_share_pct)}<span className="text-[11px] text-muted">%</span></dd></div>
            <div><dt className="t-label">Population</dt><dd className="t-num mt-1 text-[20px] font-light">{(r.population / 1e6).toFixed(2)}<span className="text-[11px] text-muted">M</span></dd></div>
          </dl>
        ) : (
          <p className="mt-2 text-[12.5px] text-muted">No regional electricity figure for this area.</p>
        )}
        <p className="mt-2 text-[11px] leading-relaxed text-faint">Delivered: official (Settlement Center). Per person and share: derived. Distribution areas are network areas, not exact oblast borders{selection.name === "Osh" ? "; Osh includes Osh city" : ""}.</p>
        <Link href="/electricity?tab=regions" className="mt-3 inline-flex items-center gap-1 text-[12px] text-warn hover:underline">Regional analysis <ArrowUpRight size={12} /></Link>
      </>
    );
  } else if (selection?.kind === "point") {
    const last = flow.data?.data.rows.at(-1);
    body = (
      <>
        <Label>Terrain sample</Label>
        <p className="t-num mt-2 text-[15px]">{selection.lat.toFixed(4)}°N {selection.lon.toFixed(4)}°E</p>
        <div className="mt-2 flex items-baseline gap-2 border-t border-line pt-3">
          <span className="t-num text-[28px] font-light">{Math.round(selection.elevation).toLocaleString()}</span>
          <span className="text-[12px] text-muted">m, Copernicus DEM (averaged to ~450 m cells)</span>
        </div>
        {last && <p className="mt-2 text-[12px] text-faint">Nearest river series: modelled Naryn flow (GloFAS), {monthLabel(last.month)} {signed(last.anomaly_pct)}% vs usual. It can differ from official inflow.</p>}
      </>
    );
  }

  return (
    <AnimatePresence>
      {body && (
        <motion.div
          key={JSON.stringify(selection)}
          initial={{ opacity: 0, x: 12 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: 12 }}
          transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
          className={`pointer-events-auto panel ticks relative w-[300px] max-w-[calc(100vw-32px)] bg-ink/85 p-4 backdrop-blur-md ${className}`}
        >
          <button type="button" onClick={() => store.set({ selection: null })} className="absolute right-3 top-3 text-faint hover:text-fg" aria-label="Close">
            <X size={14} />
          </button>
          {body}
        </motion.div>
      )}
    </AnimatePresence>
  );
}
