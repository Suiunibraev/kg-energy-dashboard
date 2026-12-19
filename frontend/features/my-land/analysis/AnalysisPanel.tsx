"use client";

import { LoaderCircle, RefreshCw, ShieldCheck, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Label } from "@/components/ui";
import { AnalysisSession } from "@/lib/land/analysis/client";
import { describeBalance, describeDelivery, describeExcluded, describeIndex, floor1, describeObservation, describeWeather, reasonText } from "@/lib/land/analysis/explain";
import { defaultInputs, inputsHash, MAX_ANALYSIS_AREA_HA, modelCropFor } from "@/lib/land/analysis/payload";
import { bishkekDate, runAnalysis, type SectionName } from "@/lib/land/analysis/run";
import { freshResult, getAnalysisStore, type FieldAnalysisRecord } from "@/lib/land/analysis/store";
import { MODEL_CROP_LABEL, MODEL_CROPS, type AnalysisInputs, type AnalysisResult, type Branch, type ModelCrop, type Section } from "@/lib/land/analysis/types";
import type { Field, FieldMeasurement } from "@/lib/land/types";
import { ActionButton } from "../parts";
import { Bars, Legend, LineChart } from "./charts";

const KIND_TAG: Record<string, string> = { observation: "Observation", forecast: "Forecast", estimate: "Model estimate", input: "Your input" };

function Tag({ kind }: { kind: keyof typeof KIND_TAG }) {
  return <span className="chip" data-kind={kind}>{KIND_TAG[kind]}</span>;
}

function Block({ title, kind, children, source }: { title: string; kind: keyof typeof KIND_TAG; children: React.ReactNode; source?: React.ReactNode }) {
  return (
    <section className="grid gap-2 border border-line p-3" aria-label={title}>
      <div className="flex items-center justify-between gap-2">
        <Label>{title}</Label>
        <Tag kind={kind} />
      </div>
      {children}
      {source && <p className="text-[10.5px] leading-relaxed text-faint">{source}</p>}
    </section>
  );
}

function SectionError({ s }: { s: Section<unknown> }) {
  if (s.status === "error") return <p role="status" className="text-[12px] text-warn">Unavailable: {reasonText(s.code)} {s.message && s.message !== reasonText(s.code) ? `(${s.message})` : ""}</p>;
  if (s.status === "skipped") return <p className="text-[12px] text-faint">{s.reason}</p>;
  return null;
}

const fmt = (x: number | null | undefined, d = 2) => (x === null || x === undefined || Number.isNaN(x) ? "—" : x.toFixed(d));

export function AnalysisPanel({ field, m, onClose }: { field: Field; m: FieldMeasurement; onClose: () => void }) {
  const store = useMemo(() => getAnalysisStore(), []);
  const session = useRef(new AnalysisSession());
  const [rec, setRec] = useState<FieldAnalysisRecord | null>(null);
  const [inputs, setInputs] = useState<AnalysisInputs>(() => defaultInputs(field));
  const [consentOpen, setConsentOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [live, setLive] = useState<Partial<Record<SectionName, Section<unknown>>>>({});
  const [storageNote, setStorageNote] = useState<string | null>(null);
  const clearGen = useRef(0);

  useEffect(() => {
    let alive = true;
    const s = session.current;
    store.get(field.id).then(
      (r) => {
        if (!alive) return;
        const base = r?.inputs ?? defaultInputs(field);
        setRec(r ?? { fieldId: field.id });
        setInputs(base);
        setResult(freshResult(r, inputsHash(field, base)) ?? null);
      },
      () => {
        if (!alive) return;
        setRec({ fieldId: field.id });
        setStorageNote("Stored analyses could not be read on this device (browser storage unavailable). New results are shown but may not be kept.");
      },
    );
    return () => { alive = false; s.cancel(); };
  }, [field, store]);

  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    return () => prev?.focus?.();
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (consentOpen) setConsentOpen(false);
      else onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [consentOpen, onClose]);

  const hash = inputsHash(field, inputs);
  const stale = !!result && result.inputsHash !== hash;

  const update = (patch: Partial<AnalysisInputs>) => setInputs((i) => ({ ...i, ...patch }));

  const start = useCallback(async () => {
    setConsentOpen(false);
    const consentAt = new Date().toISOString();
    const { token, signal } = session.current.begin(field.id);
    const gen = clearGen.current;
    setRunning(true);
    setLive({});
    setStorageNote(null);
    try {
      const res = await runAnalysis(field, m, inputs, {
        signal,
        onSection: (name, s) => { if (session.current.isCurrent(token, field.id)) setLive((p) => ({ ...p, [name]: s })); },
      });
      if (!session.current.isCurrent(token, field.id) || gen !== clearGen.current) return; // field switched, edited, cleared or deleted meanwhile
      const next = { fieldId: field.id, inputs, consentAt, result: res };
      setRec(next);
      setResult(res);
      try {
        await store.put(next);
        // A clear that started while the write was in flight wins: remove what was just written.
        if (gen !== clearGen.current) await store.remove(field.id);
      } catch {
        setStorageNote("This result could not be saved on this device (browser storage is full or unavailable). It is shown now but will be gone after you close the panel.");
      }
    } catch {
      /* cancelled: nothing to show */
    } finally {
      if (session.current.isCurrent(token, field.id)) setRunning(false);
      setLive({});
    }
  }, [field, m, inputs, store]);

  const clear = async () => {
    clearGen.current += 1;
    session.current.cancel();
    setRec({ fieldId: field.id });
    setResult(null);
    setRunning(false);
    setLive({});
    try {
      await store.remove(field.id);
      setStorageNote(null);
    } catch {
      setStorageNote("The stored analysis could not be removed from this device's storage. Try again, or clear site data in the browser settings.");
    }
  };

  const cropInfo = modelCropFor(field.crop);

  // Portal to <body>: the field panel is inside a transformed (animated) container, which would
  // otherwise trap position:fixed and let the map controls and site header draw over the dialog.
  return createPortal(
    <div className="fixed inset-0 z-[1000] flex justify-end bg-black/40" role="dialog" aria-modal="true" aria-label={`Analysis of ${field.name}`}>
      <div className="flex h-full w-full max-w-[760px] flex-col overflow-hidden border-l border-line bg-ink shadow-2xl">
        <header className="flex items-start justify-between gap-3 border-b border-line p-4">
          <div className="min-w-0">
            <Label className="text-agri">Field analysis · satellite, weather, soil and water</Label>
            <h2 className="mt-1 truncate text-[20px]">{field.name}</h2>
            <p className="text-[11.5px] text-faint">{m.areaHa.toFixed(2)} ha. Results are estimates for planning, not field measurements. Nothing here has been validated on Kyrgyz farms yet.</p>
          </div>
          <button ref={closeRef} type="button" onClick={onClose} aria-label="Close analysis" className="flex h-8 w-8 shrink-0 items-center justify-center text-muted hover:text-fg"><X size={16} /></button>
        </header>

        <div className="grid flex-1 gap-3 overflow-y-auto p-4">
          <InputsForm field={field} inputs={inputs} update={update} cropReason={cropInfo.reason} />

          <div className="flex flex-wrap items-center gap-2">
            <ActionButton tone="primary" onClick={() => setConsentOpen(true)} disabled={running}>
              {running ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />}{result ? "Analyze again" : "Analyze field"}
            </ActionButton>
            {running && <ActionButton tone="ghost" onClick={() => { session.current.cancel(); setRunning(false); setLive({}); }}>Cancel</ActionButton>}
            {(result || rec?.consentAt) && <ActionButton tone="ghost" onClick={clear}><Trash2 size={13} />Clear stored analysis</ActionButton>}
            {stale && <span className="chip" role="status">Inputs changed since the last analysis: results are hidden until you analyze again</span>}
          </div>
          {m.areaHa > MAX_ANALYSIS_AREA_HA && <p role="status" className="text-[12px] text-warn">This field is {m.areaHa.toFixed(0)} ha. Water use is modelled only for fields up to {MAX_ANALYSIS_AREA_HA} ha; split it into smaller fields for a water estimate.</p>}
          {storageNote && <p role="status" className="text-[12px] text-warn">{storageNote}</p>}
          {running && <p className="text-[12px] text-muted" role="status" aria-live="polite">Working… {SECTION_ORDER.map((n) => `${SECTION_LABEL[n]}: ${live[n] ? (live[n]!.status === "ok" ? "done" : live[n]!.status === "skipped" ? "skipped" : "unavailable") : "waiting"}`).join(" · ")}</p>}
          {running && Object.keys(live).length > 0 && <Results r={provisional(field.id, hash, live)} inputs={inputs} partial />}

          {!running && result && !stale && <Results r={result} inputs={inputs} />}
          {!result && !running && <p className="text-[12.5px] text-faint">No analysis yet. Nothing about this field has left your device.</p>}
        </div>
      </div>

      {consentOpen && <ConsentDialog onCancel={() => setConsentOpen(false)} onAccept={start} />}
    </div>,
    document.body,
  );
}

const SECTION_ORDER: SectionName[] = ["weather", "soil", "balance", "observations", "history"];
const SECTION_LABEL: Record<SectionName, string> = { observations: "satellite", history: "earlier seasons", weather: "weather", soil: "soil", balance: "water model" };

/** Sections that have arrived so far; the rest show as pending. Never stored. */
function provisional(fieldId: string, hash: string, live: Partial<Record<SectionName, Section<unknown>>>): AnalysisResult {
  const pending = { status: "skipped", reason: "Still working…" } as const;
  const g = <T,>(n: SectionName) => (live[n] ?? pending) as Section<T>;
  return { fieldId, inputsHash: hash, createdAt: new Date().toISOString(), observations: g("observations"), history: g("history"), weather: g("weather"), soil: g("soil"), balance: g("balance") };
}

function ConsentDialog({ onCancel, onAccept }: { onCancel: () => void; onAccept: () => void }) {
  const [ok, setOk] = useState(false);
  return (
    <div className="fixed inset-0 z-[1010] flex items-center justify-center bg-black/60 p-4" role="alertdialog" aria-modal="true" aria-labelledby="consent-title">
      <div className="grid max-w-[520px] gap-3 border border-line-strong bg-ink p-5 text-[12.5px] leading-relaxed">
        <h3 id="consent-title" className="flex items-center gap-2 text-[16px]"><ShieldCheck size={16} />Before DALA analyzes this field</h3>
        <p>Saving, opening and editing fields stays on this device. Analysis is different: to compute it, this browser sends the following to the DALA server.</p>
        <ul className="list-disc pl-5">
          <li>This field&apos;s boundary and the date range, to read Sentinel-2 satellite pixels over it.</li>
          <li>A point rounded to about 1 km, for weather and soil estimates.</li>
          <li>The crop, planting date and the soil and irrigation numbers you entered, for the water model.</li>
        </ul>
        <p>The DALA server passes only a rounded box (about 1 km) to Element 84 Earth Search and only the rounded point to Open-Meteo and ISRIC SoilGrids. Field names, notes, farm names, other fields and device ids are never sent. The server does not store or log boundaries. Results are kept only in this browser, and you can clear them.</p>
        <label className="flex items-start gap-2"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} className="mt-1" />I understand and want to analyze this field.</label>
        <div className="flex justify-end gap-2">
          <ActionButton tone="ghost" onClick={onCancel}>Don&apos;t send</ActionButton>
          <ActionButton tone="primary" onClick={onAccept} disabled={!ok}>Send and analyze</ActionButton>
        </div>
      </div>
    </div>
  );
}

function NumberInput({ label, value, onChange, step = "any", min, max, unit, hint }: { label: string; value: number | null; onChange: (v: number | null) => void; step?: string; min?: number; max?: number; unit?: string; hint?: string }) {
  return (
    <label className="grid gap-1 text-[11.5px] text-muted">
      <span>{label}{unit ? ` (${unit})` : ""}</span>
      <input type="number" inputMode="decimal" step={step} min={min} max={max} value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
        className="border border-line bg-transparent px-2 py-1.5 text-[13px] text-fg" />
      {hint && <span className="text-[10.5px] text-faint">{hint}</span>}
    </label>
  );
}

function InputsForm({ field, inputs, update, cropReason }: { field: Field; inputs: AnalysisInputs; update: (p: Partial<AnalysisInputs>) => void; cropReason?: string }) {
  return (
    <Block title="Your inputs" kind="input" source="Stored on this device only. Changing any input hides old results until you analyze again.">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <label className="grid gap-1 text-[11.5px] text-muted">
          <span>Crop model</span>
          <select value={inputs.modelCrop ?? ""} onChange={(e) => update({ modelCrop: (e.target.value || null) as ModelCrop | null })} className="border border-line bg-ink px-2 py-1.5 text-[13px] text-fg">
            <option value="">Not modelled</option>
            {MODEL_CROPS.map((c) => <option key={c} value={c}>{MODEL_CROP_LABEL[c]}</option>)}
          </select>
          {!inputs.modelCrop && cropReason && <span className="text-[10.5px] text-faint">{cropReason}</span>}
        </label>
        <label className="grid gap-1 text-[11.5px] text-muted">
          <span>Planting date</span>
          <input type="date" value={inputs.plantingDate ?? ""} onChange={(e) => update({ plantingDate: e.target.value || null })} className="border border-line bg-transparent px-2 py-1.5 text-[13px] text-fg" />
        </label>
        <label className="grid gap-1 text-[11.5px] text-muted">
          <span>Crop stage today</span>
          <select value={inputs.stageOverride ?? ""} onChange={(e) => update({ stageOverride: (e.target.value || null) as AnalysisInputs["stageOverride"] })} className="border border-line bg-ink px-2 py-1.5 text-[13px] text-fg">
            <option value="">From planting date</option>
            <option value="initial">Initial</option>
            <option value="development">Development</option>
            <option value="mid">Mid-season</option>
            <option value="late">Late season</option>
          </select>
        </label>
        <label className="grid gap-1 text-[11.5px] text-muted">
          <span>Soil values</span>
          <select value={inputs.soilSource} onChange={(e) => update({ soilSource: e.target.value as AnalysisInputs["soilSource"], manualSoil: e.target.value === "manual" ? inputs.manualSoil ?? { thetaFc: 0.3, thetaWp: 0.15, depthM: 1.0 } : inputs.manualSoil })} className="border border-line bg-ink px-2 py-1.5 text-[13px] text-fg">
            <option value="soilgrids">SoilGrids estimate (coarse)</option>
            <option value="manual">My own values</option>
          </select>
        </label>
        {inputs.soilSource === "manual" && inputs.manualSoil && (
          <>
            <NumberInput label="Field capacity" unit="m³/m³" value={inputs.manualSoil.thetaFc} min={0.05} max={0.6} step="0.01" onChange={(v) => update({ manualSoil: { ...inputs.manualSoil!, thetaFc: v ?? 0.3 } })} />
            <NumberInput label="Wilting point" unit="m³/m³" value={inputs.manualSoil.thetaWp} min={0} max={0.5} step="0.01" onChange={(v) => update({ manualSoil: { ...inputs.manualSoil!, thetaWp: v ?? 0.15 } })} />
            <NumberInput label="Soil depth" unit="m" value={inputs.manualSoil.depthM} min={0.1} max={3} step="0.1" onChange={(v) => update({ manualSoil: { ...inputs.manualSoil!, depthM: v ?? 1 } })} />
          </>
        )}
        <NumberInput label="Max root depth" unit="m" value={inputs.rootDepthMaxM} min={0.1} max={3} step="0.1" onChange={(v) => update({ rootDepthMaxM: v })} hint="Blank = FAO-56 typical" />
        <label className="grid gap-1 text-[11.5px] text-muted">
          <span>Soil water at the start</span>
          <select value={inputs.initial.kind} onChange={(e) => update({ initial: e.target.value === "depletion" ? { kind: "depletion", date: bishkekDate(new Date(Date.now() - 20 * 864e5)), depletionMm: 0 } : { kind: "unknown" } })} className="border border-line bg-ink px-2 py-1.5 text-[13px] text-fg">
            <option value="unknown">Unknown (show scenarios)</option>
            <option value="depletion">I know it on a date</option>
          </select>
        </label>
        {inputs.initial.kind === "depletion" && (
          <>
            <label className="grid gap-1 text-[11.5px] text-muted"><span>On date</span>
              <input type="date" value={inputs.initial.date} onChange={(e) => update({ initial: { ...(inputs.initial as { kind: "depletion"; date: string; depletionMm: number }), date: e.target.value } })} className="border border-line bg-transparent px-2 py-1.5 text-[13px] text-fg" />
            </label>
            <NumberInput label="Depletion" unit="mm below field capacity" value={inputs.initial.depletionMm} min={0} step="1" onChange={(v) => update({ initial: { ...(inputs.initial as { kind: "depletion"; date: string; depletionMm: number }), depletionMm: v ?? 0 } })} hint="0 = soil at field capacity (e.g. the day after a full watering)" />
          </>
        )}
        <label className="flex items-center gap-2 text-[11.5px] text-muted"><input type="checkbox" checked={inputs.rainFed} onChange={(e) => update(e.target.checked ? { rainFed: true, candidate: null } : { rainFed: false })} />Rain-fed (no irrigation)</label>
        {!inputs.rainFed && (
          <>
            <NumberInput label="Irrigation efficiency" unit="0–1" value={inputs.efficiency} min={0.1} max={1} step="0.05" onChange={(v) => update({ efficiency: v })} hint={`Blank = show net depth only. Field irrigation: ${field.irrigation}.`} />
            <NumberInput label="Flow to this field" unit="L/s" value={inputs.flowLps} min={0} step="1" onChange={(v) => update({ flowLps: v })} hint="Only if measured at the field" />
          </>
        )}
      </div>
      {!inputs.rainFed && (
        <div className="grid gap-2 border-t border-line pt-2">
          <span className="text-[11.5px] text-muted">Irrigation already applied (net mm reaching the root zone)</span>
          {inputs.irrigationLog.map((r, k) => (
            <div key={k} className="flex items-center gap-2 text-[12px]">
              <input type="date" value={r.date} onChange={(e) => update({ irrigationLog: inputs.irrigationLog.map((x, j) => (j === k ? { ...x, date: e.target.value } : x)) })} className="border border-line bg-transparent px-2 py-1" />
              <input type="number" value={r.netMm} min={0} onChange={(e) => update({ irrigationLog: inputs.irrigationLog.map((x, j) => (j === k ? { ...x, netMm: Number(e.target.value) } : x)) })} className="w-20 border border-line bg-transparent px-2 py-1" aria-label="Net depth in mm" />
              <span className="text-faint">mm</span>
              <button type="button" className="text-faint hover:text-fg" onClick={() => update({ irrigationLog: inputs.irrigationLog.filter((_, j) => j !== k) })} aria-label="Remove">×</button>
            </div>
          ))}
          <button type="button" className="w-fit text-[12px] text-agri" onClick={() => update({ irrigationLog: [...inputs.irrigationLog, { date: bishkekDate(new Date()), netMm: 30 }] })}>+ Add a watering</button>
          <span className="text-[11.5px] text-muted">Planned watering to compare (future date)</span>
          <div className="flex items-center gap-2 text-[12px]">
            <input type="date" value={inputs.candidate?.date ?? ""} onChange={(e) => update({ candidate: e.target.value ? { date: e.target.value, netMm: inputs.candidate?.netMm ?? 30 } : null })} className="border border-line bg-transparent px-2 py-1" />
            <input type="number" value={inputs.candidate?.netMm ?? ""} min={0} onChange={(e) => update({ candidate: inputs.candidate ? { ...inputs.candidate, netMm: Number(e.target.value) } : null })} className="w-20 border border-line bg-transparent px-2 py-1" aria-label="Planned net depth in mm" disabled={!inputs.candidate} />
            <span className="text-faint">mm net</span>
          </div>
        </div>
      )}
    </Block>
  );
}

function Results({ r, inputs, partial }: { r: AnalysisResult; inputs: AnalysisInputs; partial?: boolean }) {
  return (
    <div className="grid gap-3" aria-busy={partial || undefined}>
      <p className="text-[11px] text-faint">{partial ? "Partial results, still working" : `Analysed ${new Date(r.createdAt).toLocaleString("en-GB")}`}</p>
      <SatelliteBlock r={r} />
      <HistoryBlock r={r} />
      <WeatherBlock r={r} />
      <SoilBlock r={r} inputs={inputs} />
      <BalanceBlock r={r} inputs={inputs} />
    </div>
  );
}

function SatelliteBlock({ r }: { r: AnalysisResult }) {
  const s = r.observations;
  const [idx, setIdx] = useState<"NDVI" | "NDMI">("NDVI");
  if (s.status !== "ok") return <Block title="Latest clear satellite pass" kind="observation"><SectionError s={s} /></Block>;
  const d = s.data;
  const latest = d.observations.find((o) => o.sceneId === d.latestUsableSceneId);
  const series = [...d.observations].reverse();
  const dates = series.map((o) => o.acquiredAt.slice(0, 10));
  const line = (name: "NDVI" | "NDMI", color: string) => ({ label: name, color, points: series.flatMap((o) => { const i = o.indices.find((x) => x.name === name); return i?.stats ? [{ x: o.acquiredAt.slice(0, 10), y: i.stats.mean * 100 }] : []; }) });
  const shown = latest?.indices.find((i) => i.name === idx);
  return (
    <Block title="Latest clear satellite pass" kind="observation"
      source={<>Contains modified Copernicus Sentinel-2 data {latest?.acquiredAt.slice(0, 4) ?? ""}, Level-2A, via Element 84 Earth Search ({d.search.adapter}). NDVI = (B08 − B04)/(B08 + B04) at 10 m; NDMI = (B8A − B11)/(B8A + B11) at 20 m. Cloud, shadow, snow and water pixels are excluded using the 20 m scene classification.</>}>
      {!latest ? <p className="text-[12.5px] text-warn">{reasonText(d.status)} Searched {d.search.from} to {d.search.to}.</p> : (
        <>
          <p className="text-[12.5px]">{describeObservation(latest)}</p>
          {latest.indices.map((i) => <p key={i.name} className="text-[12.5px] text-muted">{describeIndex(i)}</p>)}
          <div className="grid grid-cols-2 gap-2 text-[11.5px] sm:grid-cols-4">
            {latest.indices.map((i) => (
              <div key={i.name} className="border border-line p-2">
                <div className="text-faint">{i.name} mean</div>
                <div className="text-[18px]">{fmt(i.stats?.mean)}</div>
                <div className="text-faint">P10–P90 {fmt(i.stats?.p10)}–{fmt(i.stats?.p90)}</div>
                <div className="text-faint">{i.support.pixelCount} px · {Math.round(i.support.validAreaFraction * 100)}% visible</div>
              </div>
            ))}
          </div>
          {shown?.layer && (
            <div className="grid gap-1">
              <div className="flex gap-2 text-[11.5px]">
                {(["NDVI", "NDMI"] as const).map((n) => <button key={n} type="button" onClick={() => setIdx(n)} className={idx === n ? "text-agri" : "text-faint"}>{n} map</button>)}
              </div>
              {/* eslint-disable-next-line @next/next/no-img-element -- inline data URL of native pixels */}
              <img src={shown.layer.png} alt={`${idx} pixels over the field on ${latest.acquiredAt.slice(0, 10)}; clouded or invalid pixels are transparent`} className="max-h-[220px] w-auto self-start border border-line" style={{ imageRendering: "pixelated", minWidth: 160 }} />
              <Legend scale={shown.layer.scale} name={idx} />
              <p className="text-[10.5px] text-faint">Each square is one {shown.layer.pixelSizeM} m satellite pixel; pixels at the edge also contain neighbouring land.</p>
            </div>
          )}
        </>
      )}
      {series.length > 1 && <LineChart xs={dates} lines={[line("NDVI", "#a3c98b"), line("NDMI", "#7fb3d5")]} yLabel="Index × 100, scenes in the window (gaps = no clear value)" />}
    </Block>
  );
}

function HistoryBlock({ r }: { r: AnalysisResult }) {
  const s = r.history;
  if (s.status !== "ok") return <Block title="Same window in earlier seasons" kind="observation"><SectionError s={s} /></Block>;
  const d = s.data;
  return (
    <Block title="Same window in earlier seasons" kind="observation" source={d.comparisonNote}>
      <table className="w-full text-[12px]">
        <thead><tr className="text-left text-faint"><th>Season</th><th>NDVI median</th><th>NDMI median</th><th>Scenes</th><th>Note</th></tr></thead>
        <tbody>
          {d.seasons.map((x) => (
            <tr key={x.year} className="border-t border-line">
              <td>{x.year}</td><td>{fmt(x.summary?.NDVI?.median)}</td><td>{fmt(x.summary?.NDMI?.median)}</td>
              <td>{x.summary?.NDVI?.n ?? 0}</td><td className="text-faint">{x.status !== "ok" ? reasonText(x.status) : x.summary.NDVI.n < 2 ? "1 scene: spread unknown" : `MAD ${fmt(x.summary.NDVI.mad, 3)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {d.changesVsCurrent.map((c) => (
        <p key={c.against} className="text-[12px] text-muted">
          {c.status !== "ok" ? `Versus ${c.against}: no like-for-like comparison (${reasonText(c.reason ?? c.status)}).`
            : `Versus ${c.against}, on pixels clear in both images: NDVI ${c.NDVI?.change == null ? "n/a" : (c.NDVI.change >= 0 ? "+" : "") + c.NDVI.change.toFixed(3)}, NDMI ${c.NDMI?.change == null ? "n/a" : (c.NDMI.change >= 0 ? "+" : "") + c.NDMI.change.toFixed(3)}.`}
        </p>
      ))}
      <p className="text-[11.5px] text-faint">Trend: {d.trend.NDVI.slopePerYear == null ? `not shown (${d.trend.NDVI.reason}).` : `${d.trend.NDVI.slopePerYear.toFixed(3)} NDVI per year (Theil–Sen).`}</p>
    </Block>
  );
}

function WeatherBlock({ r }: { r: AnalysisResult }) {
  const s = r.weather;
  if (s.status !== "ok") return <Block title="Weather and dry-period check" kind="estimate"><SectionError s={s} /></Block>;
  const w = s.data;
  const days = w.days.slice(-37);
  return (
    <Block title="Weather and dry-period check" kind="estimate"
      source={<>Weather data by Open-Meteo.com (CC BY 4.0), model grid at {w.grid.gridLatitude}°N {w.grid.gridLongitude}°E, {w.grid.gridElevationM} m. Retrieved {w.retrievedAt ?? "—"}. {w.issueTimeNote} Baseline: ERA5 (Copernicus Climate Change Service). Days are Asia/Bishkek local days.</>}>
      {describeWeather(w).map((t, k) => <p key={k} className={`text-[12.5px] ${w.notice && t === w.notice.text ? "text-warn" : ""}`}>{t}</p>)}
      <Bars unit="mm" items={days.map((d) => ({ x: d.date, y: d.precip_mm, muted: d.kind === "forecast" || d.kind === "today_partial" }))} />
      <LineChart xs={days.map((d) => d.date)} todayX={w.today} yLabel="Reference evapotranspiration ET₀, mm/day"
        lines={[{ label: "DALA FAO-56 (daily)", color: "#a3c98b", points: days.flatMap((d) => (d.et0_mm == null ? [] : [{ x: d.date, y: d.et0_mm }])) },
                { label: "Open-Meteo ET₀ (hourly)", color: "#7fb3d5", dashed: true, points: days.flatMap((d) => (d.et0_provider_mm == null ? [] : [{ x: d.date, y: d.et0_provider_mm }])) }]} />
      <p className="text-[11px] text-faint">Bars: precipitation (pale = forecast or today). Past days are model analyses, not station readings. ET₀ comparison over {w.et0Comparison.n} days: mean difference {fmt(w.et0Comparison.meanDifferenceMm)} mm/day.</p>
    </Block>
  );
}

function SoilBlock({ r, inputs }: { r: AnalysisResult; inputs: AnalysisInputs }) {
  const s = r.soil;
  if (inputs.soilSource === "manual" && inputs.manualSoil) {
    const m = inputs.manualSoil;
    return <Block title="Soil assumptions" kind="input"><p className="text-[12.5px]">Your values: field capacity {m.thetaFc} m³/m³, wilting point {m.thetaWp} m³/m³, soil depth {m.depthM} m. Available water {((m.thetaFc - m.thetaWp) * 1000).toFixed(0)} mm per metre.</p></Block>;
  }
  if (s.status !== "ok") return <Block title="Soil assumptions" kind="estimate"><SectionError s={s} /></Block>;
  const layers = Array.isArray(s.data.layers.fc33) ? s.data.layers.fc33 : [];
  return (
    <Block title="Soil assumptions" kind="estimate" source={`${s.data.source.name}, ~${s.data.source.resolutionM} m, ${s.data.source.licence}.`}>
      <table className="w-full text-[12px]"><thead><tr className="text-left text-faint"><th>Depth</th><th>Field capacity</th><th>Wilting point</th><th>Available</th></tr></thead>
        <tbody>{layers.map((l) => <tr key={l.topM} className="border-t border-line"><td>{Math.round(l.topM * 100)}–{Math.round(l.bottomM * 100)} cm</td><td>{l.thetaFc.toFixed(3)}</td><td>{l.thetaWp.toFixed(3)}</td><td>{((l.thetaFc - l.thetaWp) * 1000).toFixed(0)} mm/m</td></tr>)}</tbody>
      </table>
      <ul className="list-disc pl-5 text-[11.5px] text-faint">{s.data.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
    </Block>
  );
}

const BRANCH_LABEL: Record<string, string> = {
  no_additional_irrigation: "No more water",
  refill_at_raw: "Refill when stress starts",
  refill_at_raw_rain_aware: "Refill when stress starts, counting forecast rain",
  your_plan: "Your planned watering",
  refill_on_rotation_days: "Refill on rotation days",
};
const BRANCH_COLOR: Record<string, string> = { no_additional_irrigation: "#e07a5f", refill_at_raw: "#a3c98b", refill_at_raw_rain_aware: "#6fb38a", your_plan: "#7fb3d5", refill_on_rotation_days: "#c8d48a" };
const BALANCE_TITLE = "Root-zone water, today and the next 7 days";

function BalanceBlock({ r, inputs }: { r: AnalysisResult; inputs: AnalysisInputs }) {
  const s = r.balance;
  if (s.status !== "ok") return <Block title={BALANCE_TITLE} kind="estimate"><SectionError s={s} /></Block>;
  const b = s.data;
  if (b.status === "out_of_season" || !b.initialStates) return <Block title={BALANCE_TITLE} kind="estimate"><p className="text-[12.5px]">{b.reason}</p></Block>;
  const states = b.initialStates;
  const keyState = states.recorded ?? states.intermediate ?? Object.values(states)[0];
  const today = b.window?.today ?? (r.weather.status === "ok" ? r.weather.data.today : undefined);
  const q = b.quality;
  if (b.status === "incomplete_history" || !keyState?.branches?.no_additional_irrigation) {
    return (
      <Block title={BALANCE_TITLE} kind="estimate">
        {describeBalance(b).map((t, k) => <p key={k} role={k === 0 ? "status" : undefined} className={`text-[12.5px] ${k === 0 ? "text-warn" : ""}`}>{t}</p>)}
        {q && q.missingHistoryDates.length > 0 && <p className="text-[11px] text-faint">Missing days: {q.missingHistoryDates.slice(0, 10).join(", ")}{q.missingHistoryCount > 10 ? ` and ${q.missingHistoryCount - 10} more` : ""}.</p>}
      </Block>
    );
  }
  const xs = [...keyState.replay.map((x) => x.date), ...keyState.branches.no_additional_irrigation.rows.map((x) => x.date)];
  const lines = states.recorded
    ? Object.entries(states.recorded.branches).map(([k, br]) => ({ label: BRANCH_LABEL[k] ?? k, color: BRANCH_COLOR[k] ?? "#aaa", dashed: k !== "no_additional_irrigation", points: [...states.recorded.replay, ...br.rows].map((x) => ({ x: x.date, y: x.d_end })) }))
    : Object.entries(states).map(([k, st]) => ({ label: `start ${k}`, color: k === "wet" ? "#7fb3d5" : k === "dry" ? "#e07a5f" : "#c8d48a", points: [...st.replay, ...(st.branches.no_additional_irrigation?.rows ?? [])].map((x) => ({ x: x.date, y: x.d_end })) }));
  const raw = [...keyState.replay, ...keyState.branches.no_additional_irrigation.rows].map((x) => ({ x: x.date, y: x.raw }));
  const withheld = !b.singlePrescriptionAllowed;
  const sens = b.sensitivity;
  return (
    <Block title={BALANCE_TITLE} kind="estimate"
      source={<>FAO-56 single crop coefficient model (ETa ≈ Ks·Kc·ET₀), {b.crop?.label}, Kc mid {fmt(b.crop?.kcMid)} ({b.crop?.sources.join(", ")}; global values, provisional for Kyrgyzstan). Days are Bishkek local days; today&apos;s soil water is the start of today, and today itself is a projected (partial) day. Rain and irrigation count early in the day; snow is not counted as water. Runoff {inputs.runoffFraction * 100}% and capillary rise 0 assumed. Refill rows are benchmark rules, not recommendations.</>}>
      {describeBalance(b).map((t, k) => <p key={k} className={`text-[12.5px] ${b.status === "partial_projection" && k === 0 ? "text-warn" : ""}`} role={b.status === "partial_projection" && k === 0 ? "status" : undefined}>{t}</p>)}
      <LineChart xs={xs} lines={lines} threshold={raw} thresholdLabel="Stress starts (RAW)" todayX={today} yLabel="Root-zone depletion, mm below field capacity (higher = drier)" />
      {states.recorded
        ? <BranchTable branches={states.recorded.branches} rainFed={!!b.rainFed} />
        : <p className="text-[12px] text-faint">No irrigation amount is suggested while today&apos;s soil water is unknown. Measure soil moisture or enter the date of the last full watering to get one.</p>}
      {states.recorded && withheld && !b.rainFed && <p className="text-[12px] text-warn">{b.quality?.reasons?.includes("soil_capacity_implausible") ? "Amounts above are for comparison only: the soil values look wrong (almost no plant-available water), so DALA does not suggest a single amount." : b.quality?.reasons?.includes("scheduled_events_not_simulated") && b.status === "ok" ? "Amounts above are for comparison only: some planned watering falls outside the modelled days (see above), so DALA does not suggest a single amount." : "Amounts above are for comparison only: the weather record or forecast is incomplete, so DALA does not suggest a single amount."}</p>}
      {sens && sens.status !== "unavailable" && sens.ranked.length > 0 && (
        <div className="grid gap-1">
          <Label>What would improve this estimate most</Label>
          <ol className="list-decimal pl-5 text-[12px] text-muted">{sens.ranked.slice(0, 3).map((x) => <li key={x.input}>{x.measurement} <span className="text-faint">({x.input})</span></li>)}</ol>
          {sens.skipped.length > 0 && <p className="text-[10.5px] text-faint">Not tested for this field: {sens.skipped.map((x) => `${x.input} ${x.side} (${reasonText(x.reason)})`).join("; ")}.</p>}
        </div>
      )}
    </Block>
  );
}

function BranchTable({ branches, rainFed }: { branches: Record<string, Branch>; rainFed: boolean }) {
  const rainFail = branches.refill_at_raw_rain_aware?.ifForecastRainFails;
  const base = branches.no_additional_irrigation;
  const applied = base?.totals.recordedToday;
  const excluded = Object.entries(branches).flatMap(([k, br]) => describeExcluded(BRANCH_LABEL[k] ?? k, br));
  const cap = base?.dailyCapacityNetMm;
  const vol = (a?: { volumeM3: number | null }) => (a?.volumeM3 == null ? "—" : `${a.volumeM3.toFixed(0)} m³`);
  return (
    <>
      {applied && applied.netMm > 0 && (
        <p className="text-[12px] text-muted" data-testid="applied-today">
          Already applied today: {applied.netMm.toFixed(1)} mm net{applied.volumeM3 != null ? ` (${applied.volumeM3.toFixed(0)} m³ gross)` : ""}. It is already in the soil-water figures and is not counted again below.
        </p>
      )}
      <table className="w-full text-[12px]">
        <thead><tr className="text-left text-muted"><th>Scenario</th><th>Shortage from</th><th>Net to add</th>{!rainFed && <><th>Gross to add</th><th>Volume to add</th><th>Pump hours to add</th><th>Deliverable</th></>}<th>Stress days</th></tr></thead>
        <tbody>
          {Object.entries(branches).map(([k, br]) => {
            const add = br.totals.additional;
            const addNet = add?.netMm ?? br.totals.additionalNetMm ?? 0;
            return (
              <tr key={k} className="border-t border-line">
                <td>{BRANCH_LABEL[k] ?? k}{br.comparisonComplete === false && (br.excludedEvents?.length ?? 0) > 0 ? " (incomplete)" : ""}</td>
                <td>{br.firstRawCrossing ?? "none in window"}</td>
                <td>{addNet.toFixed(1)} mm{Object.keys(br.events).length ? ` (${Object.entries(br.events).map(([d, v]) => `${d.slice(5)}: ${v.toFixed(1)}`).join(", ")})` : ""}</td>
                {!rainFed && <><td>{add?.grossMm == null ? "efficiency unknown" : `${add.grossMm.toFixed(1)} mm`}</td><td>{vol(add)}</td><td>{add?.pumpHours == null ? "—" : add.pumpHours.toFixed(1)}</td>
                  <td className={br.deliveryFeasible === false ? "text-warn" : undefined}>{k === "no_additional_irrigation" ? "—" : describeDelivery(br)}</td></>}
                <td>{br.totals.stressDays}</td>
              </tr>
            );
          })}
        </tbody>
        <caption className="caption-bottom pt-1 text-left text-[10.5px] text-muted">
          &quot;To add&quot; is water beyond what is already recorded. Volumes are what the field would need, not what the canal can deliver. Gross = net ÷ efficiency; volume = gross mm × area ha × 10.
          {" "}&quot;Deliverable&quot; checks the per-watering cap, rotation days and, when the flow is known, at most 24 pump hours on each calendar day{cap != null ? ` (${floor1(cap).toFixed(1)} mm net a day at the stated flow)` : ""}, counting water already applied that day as the same supply. Hours over several days can add up to more than 24.
          {rainFail ? ` If the forecast rain does not come, the rain-aware plan gives ${rainFail.stressDays} stress day(s) and ends at ${rainFail.endDepletionMm == null ? "—" : rainFail.endDepletionMm.toFixed(0)} mm depletion.` : ""}
        </caption>
      </table>
      {excluded.map((t, i) => <p key={i} className="text-[12px] text-warn" role="status">{t}</p>)}
    </>
  );
}
