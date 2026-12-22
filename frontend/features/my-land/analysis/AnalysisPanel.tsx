"use client";

import { LoaderCircle, RefreshCw, ShieldCheck, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Label } from "@/components/ui";
import { AnalysisSession } from "@/lib/land/analysis/client";
import { describeBalance, describeDelivery, describeExcluded, describeIndex, describeObservation, describeWeather, et0ComparisonText, floor1, knownText, newerUnreadText, noClearImageText, reasonText, seasonStatusText, pastYearsComparable } from "@/lib/land/analysis/explain";
import { defaultInputs, INPUT_LIMITS, inputLimitProblem, inputsBasis, inputsHash, savedInputs, storedInputs, type InputLimit, MAX_ANALYSIS_AREA_HA, modelCropFor, overwateredDates } from "@/lib/land/analysis/payload";
import { bishkekDate, runAnalysis, type SectionName } from "@/lib/land/analysis/run";
import { answersInTime, getAnalysisStore, hasAnyData, keepsSaved, newWriter, remember, showableResult, type FieldAnalysisRecord } from "@/lib/land/analysis/store";
import { MODEL_CROPS, type AnalysisInputs, type AnalysisResult, type Branch, type ModelCrop, type Section } from "@/lib/land/analysis/types";
import type { Field, FieldMeasurement } from "@/lib/land/types";
import { ActionButton } from "../parts";
import { Bars, Legend, LineChart } from "./charts";
import { openLandChanges } from "@/lib/land/changes";
import { SaveForecast } from "./SaveForecast";
import { formatDate, inputText, parseLocaleNumber, useI18n } from "@/lib/i18n";
import { fmt as fmtN } from "@/lib/land/format";
import { LanguageSwitcher } from "../LanguageSwitcher";
import { usableRanges } from "@/lib/land/analysis/ranges";

type Kind = "observation" | "forecast" | "estimate" | "input";

function Tag({ kind }: { kind: Kind }) {
  const { t } = useI18n();
  return <span className="chip" data-kind={kind}>{t.analysis.kind[kind]}</span>;
}

function Block({ title, kind, children, source }: { title: string; kind: Kind; children: React.ReactNode; source?: React.ReactNode }) {
  return (
    <section className="grid gap-2 border border-line p-3" aria-label={title}>
      <div className="flex items-center justify-between gap-2">
        <Label>{title}</Label>
        <Tag kind={kind} />
      </div>
      {children}
      {source && <p className="text-[10.5px] leading-relaxed text-muted">{source}</p>}
    </section>
  );
}

function SectionError({ s }: { s: Section<unknown> }) {
  const L = useI18n();
  if (s.status === "error") {
    const text = reasonText(s.code, L);
    // The server's own detail is English; show it in English only, where it adds to the reason.
    const detail = L.locale === "en" && s.message && s.message !== text ? `(${s.message})` : "";
    return <p role="status" className="text-[12px] text-warn">{L.t.analysis.unavailable} {text} {detail}</p>;
  }
  if (s.status === "skipped") return <p className="text-[12px] text-muted">{knownText(s.reason, L)}</p>;
  return null;
}

const fmt = (x: number | null | undefined, d = 2) => (x === null || x === undefined || Number.isNaN(x) ? "—" : fmtN(x, d));

export function AnalysisPanel({ field, m, onClose }: { field: Field; m: FieldMeasurement; onClose: () => void }) {
  const { t, locale } = useI18n();
  const store = useMemo(() => getAnalysisStore(), []);
  const session = useRef(new AnalysisSession());
  const [rec, setRec] = useState<FieldAnalysisRecord | null>(null);
  const [inputs, setInputs] = useState<AnalysisInputs>(() => defaultInputs(field));
  const [consentOpen, setConsentOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [live, setLive] = useState<Partial<Record<SectionName, Section<unknown>>>>({});
  const [storageNote, setStorageNote] = useState<"storageRead" | "storageWrite" | "storageRemove" | "storageKept" | "storageConflict" | "inputsNotSaved" | null>(null);
  /** Why a run did not replace the saved result: nothing was fetched, or only a part. */
  const [keptSaved, setKeptSaved] = useState<{ code: string; partial: boolean } | null>(null);
  // the latest of both, for saves made from callbacks that began before the last change
  const latest = useRef<{ inputs: AnalysisInputs; rec: FieldAnalysisRecord }>({ inputs, rec: { fieldId: field.id } });
  const clearGen = useRef(0);
  /** The saved record was read, or the user removed it. Until then nothing is written over it: it may hold waterings that exist nowhere else. */
  const readSaved = useRef(false);
  const touched = useRef(false);
  const runningNow = useRef(false);
  const [interrupted, setInterrupted] = useState(false);
  const changes = useRef<ReturnType<typeof openLandChanges> | null>(null);
  // the field whose saved record was read (or removed) here; readSaved for rendering
  const [readFor, setReadFor] = useState<Field | null>(null);
  /** What this form has seen of the stored record. */
  const writer = useRef(newWriter());
  /** Changes made here, and how many of them are known to be stored. */
  const edits = useRef(0);
  const savedEdits = useRef(0);
  /** Something newer is stored than this form was shown, and it holds changes of its own: it saves nothing more. */
  const conflict = useRef(false);
  /** Tells other tabs, also when the panel has closed before a slow save finished. */
  const announce = useCallback(() => {
    const channel = changes.current ?? openLandChanges("dala-analysis-changes");
    channel.announce();
    if (channel !== changes.current) channel.close();
  }, []);

  /** Forgets what this panel holds of the field's record: stored analysis was cleared, here or in another tab. */
  const reset = useCallback(() => {
    clearGen.current += 1;
    session.current.cancel();
    runningNow.current = false;
    writer.current = newWriter();
    edits.current = 0;
    savedEdits.current = 0;
    conflict.current = false;
    latest.current = { inputs: defaultInputs(field), rec: { fieldId: field.id } };
    setRec(latest.current.rec);
    setInputs(latest.current.inputs);
    setKeptSaved(null);
    setResult(null);
    setRunning(false);
    setLive({});
  }, [field]);

  /**
   * Writes the whole of what this form holds, or refuses when something newer is stored. The warning stays until a
   * write that holds every change has succeeded.
   */
  const write = useCallback((rec: FieldAnalysisRecord, failNote: "storageWrite" | "inputsNotSaved") => {
    if (conflict.current) return;
    const upTo = edits.current;
    const gen = clearGen.current;
    const done = store.putOwn({ ...rec, inputs: rec.inputs && storedInputs(rec.inputs) }, writer.current).then((ok) => {
      if (gen !== clearGen.current) return; // cleared since: the removal asked for then comes after this
      if (!ok) {
        conflict.current = readSaved.current;
        setStorageNote(readSaved.current ? "storageConflict" : "storageKept");
        return;
      }
      readSaved.current = true;
      setReadFor(field);
      savedEdits.current = Math.max(savedEdits.current, upTo);
      if (savedEdits.current === edits.current) setStorageNote((n) => (n === "inputsNotSaved" || n === "storageWrite" || n === "storageRead" ? null : n));
      announce();
    });
    const failed = () => {
      if (gen === clearGen.current && edits.current > savedEdits.current) setStorageNote((n) => (n === "storageKept" || n === "storageConflict" ? n : failNote));
    };
    answersInTime(done).then((inTime) => { if (!inTime) failed(); }, failed);
    done.catch(failed);
  }, [announce, field, store]);

  useEffect(() => {
    let alive = true;
    let late = false;
    const s = session.current;
    readSaved.current = false;
    touched.current = false;
    const show = (r: FieldAnalysisRecord | undefined) => {
      if (conflict.current) return;
      if (edits.current > savedEdits.current) {
        // the boxes hold something that is not stored: keep them, and say so if the record is no longer the one seen
        if (r ? !writer.current.seen.has(r.token ?? "") : writer.current.had) {
          conflict.current = true;
          setStorageNote("storageConflict");
        }
        return;
      }
      remember(writer.current, r);
      const base = savedInputs(field, r);
      latest.current = { inputs: base, rec: r ?? { fieldId: field.id } };
      setRec(latest.current.rec);
      setInputs(base);
      setResult(showableResult(r, field) ?? null);
      if (!r?.result) setKeptSaved(null);
      setStorageNote((n) => (n === "storageRead" || n === "storageWrite" || n === "inputsNotSaved" ? null : n));
    };
    const read = store.get(field.id).then((r) => {
      if (!alive || readSaved.current) return;
      if (late && touched.current) {
        // The form is already in use: keep it, and keep the saved record too.
        if (r) setStorageNote("storageKept");
        else {
          // nothing was saved: what has been typed meanwhile can be saved now
          readSaved.current = true;
          setReadFor(field);
          setStorageNote((n) => (n === "storageRead" ? null : n));
          write(latest.current.rec, "inputsNotSaved");
        }
        return;
      }
      readSaved.current = true;
      setReadFor(field);
      show(r);
    });
    const openUnread = () => {
      if (!alive) return;
      late = true;
      setRec({ fieldId: field.id });
      setStorageNote("storageRead");
    };
    answersInTime(read).then((inTime) => { if (!inTime) openUnread(); }, openUnread);
    // another tab saved, ran or cleared an analysis: show what is stored now
    const channel = openLandChanges("dala-analysis-changes");
    changes.current = channel;
    channel.subscribe(() => {
      if (!readSaved.current) return;
      store.get(field.id).then((r) => {
        if (!alive) return;
        if (!r && writer.current.had) {
          reset();
          setStorageNote(null);
        } else show(r);
      }, () => undefined);
    });
    return () => {
      alive = false;
      channel.close();
      changes.current = null;
      s.cancel();
      // the field was edited in another tab while it was being analyzed: that run is for the old field
      if (runningNow.current) setInterrupted(true);
      runningNow.current = false;
      setRunning(false);
      setLive({});
    };
  }, [field, store, reset, write]);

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
  // A stored result that freshResult refused: from another engine version, or from before the field was edited.
  const outdated = !result && !!rec?.result;

  const body = useRef<HTMLDivElement>(null);
  const [blocked, setBlocked] = useState(false);
  /** A box marked as wrong stops the analysis: text that is not a number leaves the last good value in use unseen. */
  const askConsent = () => {
    const wrong = body.current?.querySelector<HTMLInputElement>('input[aria-invalid="true"]');
    setBlocked(!!wrong);
    if (wrong) wrong.focus();
    else setConsentOpen(true);
  };

  /** Shows ``note`` if the storage work fails or is slow, and takes it back when slow work succeeds after all. */
  const watchStorage = useCallback(async (work: Promise<void>, note: "storageRemove") => {
    const done = work.then(() => setStorageNote((n) => (n === note ? null : n)));
    if (!(await answersInTime(done).catch(() => false))) setStorageNote(note);
    done.catch(() => setStorageNote(note));
  }, []);

  /** What is typed is saved as it is typed, so closing the panel does not lose a watering. */
  const update = (patch: Partial<AnalysisInputs>) => {
    touched.current = true;
    setBlocked(false);
    const next = { ...latest.current.inputs, ...patch };
    const record = { ...latest.current.rec, inputs: next, basis: inputsBasis(field) };
    latest.current = { inputs: next, rec: record };
    setInputs(next);
    setRec(record);
    edits.current += 1;
    if (!readSaved.current) setStorageNote((n) => (n === "storageKept" ? n : "inputsNotSaved"));
    else write(record, "inputsNotSaved");
  };

  const start = useCallback(async () => {
    setConsentOpen(false);
    touched.current = true;
    const consentAt = new Date().toISOString();
    const { token, signal } = session.current.begin(field.id);
    const gen = clearGen.current;
    setRunning(true);
    runningNow.current = true;
    setInterrupted(false);
    setLive({});
    // warnings about what is not saved stay; only one about a removal is over
    setStorageNote((n) => (n === "storageRemove" ? null : n));
    setKeptSaved(null);
    const startedAt = new Date().toISOString();
    try {
      const res = await runAnalysis(field, m, inputs, {
        signal,
        onSection: (name, s) => { if (session.current.isCurrent(token, field.id)) setLive((p) => ({ ...p, [name]: s })); },
      });
      if (!session.current.isCurrent(token, field.id) || gen !== clearGen.current) return; // field switched, edited, cleared or deleted meanwhile
      // what is on the device now, not what this panel remembers: an earlier write may have failed
      let onDevice: AnalysisResult | undefined;
      let known = true;
      if (!hasAnyData(res) || [res.observations, res.history, res.weather, res.soil, res.balance].some((x) => x.status === "error")) {
        const look = store.get(field.id).then((r) => { onDevice = r?.result; });
        known = await answersInTime(look).catch(() => false);
        if (!session.current.isCurrent(token, field.id) || gen !== clearGen.current) return;
        // Storage did not answer: what this panel last saw there counts. Otherwise the next typed value would
        // write this run over the saved result.
        if (!known) onDevice = latest.current.rec.result;
      }
      // another tab may have finished a newer run for the inputs as they are now
      const theirs = latest.current.rec.result;
      const newer = theirs && theirs.createdAt > startedAt && theirs.inputsHash === inputsHash(field, latest.current.inputs) && res.inputsHash !== theirs.inputsHash ? theirs : undefined;
      const keep = newer ?? (keepsSaved(res, onDevice) ? onDevice : undefined);
      // the inputs may have changed while the run was going: save what is in the boxes now
      const next = { ...latest.current.rec, fieldId: field.id, inputs: latest.current.inputs, consentAt, result: keep ?? res, basis: inputsBasis(field) };
      latest.current = { inputs: next.inputs, rec: next };
      setRec(next);
      // a run that brought nothing shows the kept result; one that brought a part shows what it brought
      setResult(newer ?? (keep && !hasAnyData(res) ? showableResult(next, field) ?? res : res));
      if (keep && !newer) {
        const failed = [res.weather, res.observations, res.soil, res.history, res.balance].find((x) => x.status === "error");
        setKeptSaved({ code: failed?.status === "error" ? failed.code : "unknown", partial: hasAnyData(res) });
      }
      edits.current += 1;
      // a run that brought nothing back is not written while what is stored is unknown
      if (known) write(next, "storageWrite");
      else setStorageNote("storageWrite");
    } catch {
      /* cancelled: nothing to show */
    } finally {
      if (session.current.isCurrent(token, field.id)) {
        runningNow.current = false;
        setRunning(false);
      }
      setLive({});
    }
  }, [field, m, inputs, write, store]);

  const clear = async () => {
    reset();
    readSaved.current = true;
    setReadFor(field);
    setStorageNote(null);
    await watchStorage(store.remove(field.id).then(announce), "storageRemove");
  };

  const cropInfo = modelCropFor(field.crop);

  // Portal to <body>: the field panel is inside a transformed (animated) container, which would
  // otherwise trap position:fixed and let the map controls and site header draw over the dialog.
  return createPortal(
    <div className="fixed inset-0 z-[1000] flex justify-end bg-black/40" role="dialog" aria-modal="true" aria-label={t.analysis.dialog(field.name)} lang={locale}>
      <div className="flex h-full w-full max-w-[760px] flex-col overflow-hidden border-l border-line bg-ink shadow-2xl">
        <header className="flex items-start justify-between gap-3 border-b border-line p-4">
          <div className="min-w-0">
            <Label className="text-agri">{t.analysis.kicker}</Label>
            <h2 className="mt-1 truncate text-[20px]">{field.name}</h2>
            <p className="text-[11.5px] text-muted">{t.analysis.header(fmtN(m.areaHa, 2))}</p>
            {locale !== "en" && <p className="text-[10.5px] text-muted">{t.analysis.translatedNote}</p>}
          </div>
          <div className="flex shrink-0 items-start gap-1">
            <LanguageSwitcher compact />
            <button ref={closeRef} type="button" onClick={onClose} aria-label={t.analysis.close} className="flex h-8 w-8 shrink-0 items-center justify-center text-muted hover:text-fg"><X size={16} /></button>
          </div>
        </header>

        <div ref={body} className="grid flex-1 gap-3 overflow-y-auto p-4">
          {/* Locked until the saved inputs are read: they replace the form, so anything typed before would be lost. */}
          <fieldset disabled={!rec} className="min-w-0" onInput={() => { touched.current = true; }}>
            <InputsForm field={field} inputs={inputs} update={update} cropReason={cropInfo.reason} />
          </fieldset>

          <div className="flex flex-wrap items-center gap-2">
            <ActionButton tone="primary" onClick={askConsent} disabled={running || !rec}>
              {running ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />}{result || outdated ? t.analysis.analyzeAgain : t.analysis.analyze}
            </ActionButton>
            {running && <ActionButton tone="ghost" onClick={() => { session.current.cancel(); runningNow.current = false; setRunning(false); setLive({}); }}>{t.analysis.cancel}</ActionButton>}
            {storageNote !== "storageConflict" && (result || rec?.consentAt || (rec?.inputs && readFor === field)) && <ActionButton tone="ghost" onClick={clear}><Trash2 size={13} />{t.analysis.clear}</ActionButton>}
            {stale && !result?.inputs && <span className="chip" role="status">{t.analysis.stale}</span>}
          </div>
          {blocked && <p role="alert" className="text-[12px] text-warn">{t.analysis.fixInputs}</p>}
          {m.areaHa > MAX_ANALYSIS_AREA_HA && <p role="status" className="text-[12px] text-warn">{t.analysis.tooLarge(fmtN(m.areaHa, 0), MAX_ANALYSIS_AREA_HA)}</p>}
          {interrupted && !running && <p role="status" className="text-[12px] text-warn">{t.analysis.interrupted}</p>}
          {keptSaved && <p role="status" className="text-[12px] text-warn">{keptSaved.partial ? t.analysis.keptPartial : t.analysis.keptSaved} {reasonText(keptSaved.code, { t, locale })}</p>}
          {stale && result?.inputs && !running && <p role="status" className="border border-warn p-2 text-[12.5px] text-warn">{t.analysis.staleShown(formatDate(locale, result.createdAt, { dateStyle: "medium", timeStyle: "short" }))}</p>}
          {storageNote && <p role="status" className="text-[12px] text-warn">{t.analysis[storageNote]}</p>}
          {running && <p className="text-[12px] text-muted" role="status" aria-live="polite">{t.analysis.working} {SECTION_ORDER.map((n) => t.analysis.status(t.analysis.sectionName[n], live[n] ? (live[n]!.status === "ok" ? t.analysis.sectionDone : live[n]!.status === "skipped" ? t.analysis.sectionSkipped : t.analysis.sectionFailed) : t.analysis.sectionWaiting)).join(" · ")}</p>}
          {running && Object.keys(live).length > 0 && <Results r={provisional(field.id, hash, live, t.analysis.stillWorking)} inputs={inputs} partial />}

          {!running && result && (!stale || result.inputs) && <Results r={result} inputs={result.inputs ?? inputs} stale={stale} />}
          {rec && !result && !running && <p role={outdated ? "status" : undefined} className="text-[12.5px] text-muted">{outdated ? t.analysis.savedOutdated : t.analysis.nothingYet}</p>}
        </div>
      </div>

      {consentOpen && <ConsentDialog onCancel={() => setConsentOpen(false)} onAccept={start} />}
    </div>,
    document.body,
  );
}

const SECTION_ORDER: SectionName[] = ["weather", "soil", "balance", "observations", "history"];

/** Sections that have arrived so far; the rest show as pending. Never stored. */
function provisional(fieldId: string, hash: string, live: Partial<Record<SectionName, Section<unknown>>>, stillWorking: string): AnalysisResult {
  const pending = { status: "skipped", reason: stillWorking } as const;
  const g = <T,>(n: SectionName) => (live[n] ?? pending) as Section<T>;
  return { fieldId, inputsHash: hash, createdAt: new Date().toISOString(), observations: g("observations"), history: g("history"), weather: g("weather"), soil: g("soil"), balance: g("balance") };
}

function ConsentDialog({ onCancel, onAccept }: { onCancel: () => void; onAccept: () => void }) {
  const { t } = useI18n();
  const [ok, setOk] = useState(false);
  return (
    <div className="fixed inset-0 z-[1010] flex items-center justify-center bg-black/60 p-4" role="alertdialog" aria-modal="true" aria-labelledby="consent-title">
      <div className="grid max-h-full max-w-[520px] gap-3 overflow-y-auto border border-line-strong bg-ink p-5 text-[12.5px] leading-relaxed">
        <h3 id="consent-title" className="flex items-center gap-2 text-[16px]"><ShieldCheck size={16} />{t.consent.title}</h3>
        <p>{t.consent.intro}</p>
        <ul className="list-disc pl-5">
          <li>{t.consent.item1}</li>
          <li>{t.consent.item2}</li>
          <li>{t.consent.item3}</li>
        </ul>
        <p>{t.consent.outro}</p>
        <label className="flex items-start gap-2"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} className="mt-1" />{t.consent.agree}</label>
        <div className="flex justify-end gap-2">
          <ActionButton tone="ghost" onClick={onCancel}>{t.consent.decline}</ActionButton>
          <ActionButton tone="primary" onClick={onAccept} disabled={!ok}>{t.consent.accept}</ActionButton>
        </div>
      </div>
    </div>
  );
}

/**
 * Number field that accepts a decimal comma or point ("0,3" or "0.3") whatever the browser
 * language. type="number" follows the browser's locale, not the page's, so a Russian or Kyrgyz
 * grower typing "0,3" in an English browser would silently get an empty value.
 * A wrong entry is explained under the box, in an element that exists only then: a permanent hidden message
 * was read out as part of every box's name (live test of 2026-12-22, finding 8).
 */
function DecimalInput({ value, onChange, className, limit, problem, ...rest }: { value: number | null; onChange: (v: number | null) => void; className: string; limit: InputLimit; problem?: string } & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type">) {
  const { t, locale } = useI18n();
  const messageId = useId();
  const show = (v: number | null) => (v == null ? "" : inputText(locale, v));
  const [text, setText] = useState(() => show(value));
  const [seen, setSeen] = useState<{ value: number | null; locale: string }>({ value, locale });
  const [bad, setBad] = useState(false);
  if (seen.value !== value || seen.locale !== locale) {
    // changed from outside (reset, other control) or language switched: show the stored value
    setSeen({ value, locale });
    if (parseLocaleNumber(text, locale) !== value || seen.locale !== locale) {
      setText(show(value));
      setBad(false);
    }
  }
  const { min, max } = INPUT_LIMITS[limit];
  const message = rest.disabled ? undefined
    : bad ? t.inputs.invalidNumber
    : inputLimitProblem(limit, value) ? t.inputs.outOfRange(inputText(locale, min), inputText(locale, max))
    : problem;
  return (
    <>
    <input {...rest} type="text" inputMode="decimal" autoComplete="off" value={text} aria-invalid={message ? true : undefined} aria-describedby={message ? messageId : undefined}
      onChange={(e) => {
        const raw = e.target.value;
        setText(raw);
        if (!raw.trim()) {
          setBad(false);
          setSeen({ value: null, locale });
          onChange(null);
          return;
        }
        const n = parseLocaleNumber(raw, locale);
        setBad(n === null);
        if (n !== null) {
          setSeen({ value: n, locale });
          onChange(n);
        }
      }}
      className={`${className} ${message ? "!border-warn" : ""}`} />
    {message && <span id={messageId} className="text-[11px] text-warn">{message}</span>}
    </>
  );
}

function NumberInput({ label, value, onChange, limit, problem, unit, hint }: { label: string; value: number | null; onChange: (v: number | null) => void; limit: InputLimit; problem?: string; unit?: string; hint?: string }) {
  const id = useId();
  return (
    <div className="grid min-w-0 content-start gap-1 text-[11.5px] text-muted">
      <label htmlFor={id}>{label}{unit ? ` (${unit})` : ""}{hint && <span className="sr-only">. {hint}</span>}</label>
      <DecimalInput id={id} value={value} onChange={onChange} limit={limit} problem={problem}
        className="w-full min-w-0 border border-line bg-transparent px-2 py-1.5 text-[13px] text-fg" />
      {hint && <span aria-hidden="true" className="text-[10.5px] text-muted">{hint}</span>}
    </div>
  );
}

function InputsForm({ field, inputs, update, cropReason }: { field: Field; inputs: AnalysisInputs; update: (p: Partial<AnalysisInputs>) => void; cropReason?: string }) {
  const { t, locale } = useI18n();
  const T = t.inputs;
  const overwatered = overwateredDates(inputs.irrigationLog);
  return (
    <Block title={T.title} kind="input" source={T.source}>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <label className="grid min-w-0 gap-1 text-[11.5px] text-muted">
          <span>{T.cropModel}</span>
          <select value={inputs.modelCrop ?? ""} onChange={(e) => update({ modelCrop: (e.target.value || null) as ModelCrop | null })} className="w-full min-w-0 border border-line bg-ink px-2 py-1.5 text-[13px] text-fg">
            <option value="">{T.notModelled}</option>
            {MODEL_CROPS.map((c) => <option key={c} value={c}>{t.labels.modelCrop[c]}</option>)}
          </select>
          {!inputs.modelCrop && cropReason && <span className="text-[10.5px] text-muted">{knownText(cropReason, { t, locale })}</span>}
        </label>
        <label className="grid min-w-0 gap-1 text-[11.5px] text-muted">
          <span>{T.plantingDate}</span>
          <input type="date" value={inputs.plantingDate ?? ""} onChange={(e) => update({ plantingDate: e.target.value || null })} className="border border-line bg-transparent px-2 py-1.5 text-[13px] text-fg" />
        </label>
        <label className="grid min-w-0 gap-1 text-[11.5px] text-muted">
          <span>{T.stageToday}</span>
          <select value={inputs.stageOverride ?? ""} onChange={(e) => update({ stageOverride: (e.target.value || null) as AnalysisInputs["stageOverride"] })} className="w-full min-w-0 border border-line bg-ink px-2 py-1.5 text-[13px] text-fg">
            <option value="">{T.fromPlanting}</option>
            <option value="initial">{T.stage.initial}</option>
            <option value="development">{T.stage.development}</option>
            <option value="mid">{T.stage.mid}</option>
            <option value="late">{T.stage.late}</option>
          </select>
        </label>
        <label className="grid min-w-0 gap-1 text-[11.5px] text-muted">
          <span>{T.soilValues}</span>
          <select value={inputs.soilSource} onChange={(e) => update({ soilSource: e.target.value as AnalysisInputs["soilSource"], manualSoil: e.target.value === "manual" ? inputs.manualSoil ?? { thetaFc: 0.3, thetaWp: 0.15, depthM: 1.0 } : inputs.manualSoil })} className="w-full min-w-0 border border-line bg-ink px-2 py-1.5 text-[13px] text-fg">
            <option value="soilgrids">{T.soilgrids}</option>
            <option value="manual">{T.manual}</option>
          </select>
        </label>
        {inputs.soilSource === "manual" && inputs.manualSoil && (
          <>
            <NumberInput label={T.fieldCapacity} unit="m³/m³" value={inputs.manualSoil.thetaFc} limit="thetaFc" onChange={(v) => update({ manualSoil: { ...inputs.manualSoil!, thetaFc: v ?? 0.3 } })} />
            <NumberInput label={T.wiltingPoint} unit="m³/m³" value={inputs.manualSoil.thetaWp} limit="thetaWp" problem={inputs.manualSoil.thetaWp >= inputs.manualSoil.thetaFc ? T.wiltingTooHigh : undefined} onChange={(v) => update({ manualSoil: { ...inputs.manualSoil!, thetaWp: v ?? 0.15 } })} />
            <NumberInput label={T.soilDepth} unit={t.units.m} value={inputs.manualSoil.depthM} limit="soilDepthM" onChange={(v) => update({ manualSoil: { ...inputs.manualSoil!, depthM: v ?? 1 } })} />
          </>
        )}
        <NumberInput label={T.maxRoot} unit={t.units.m} value={inputs.rootDepthMaxM} limit="rootDepthMaxM" onChange={(v) => update({ rootDepthMaxM: v })} hint={T.maxRootHint} />
        <label className="grid min-w-0 gap-1 text-[11.5px] text-muted">
          <span>{T.startWater}</span>
          <select value={inputs.initial.kind} onChange={(e) => update({ initial: e.target.value === "depletion" ? { kind: "depletion", date: bishkekDate(new Date(Date.now() - 20 * 864e5)), depletionMm: 0 } : { kind: "unknown" } })} className="w-full min-w-0 border border-line bg-ink px-2 py-1.5 text-[13px] text-fg">
            <option value="unknown">{T.startUnknown}</option>
            <option value="depletion">{T.startKnown}</option>
          </select>
        </label>
        {inputs.initial.kind === "depletion" && (
          <>
            <label className="grid min-w-0 gap-1 text-[11.5px] text-muted"><span>{T.onDate}</span>
              <input type="date" value={inputs.initial.date} onChange={(e) => update({ initial: { ...(inputs.initial as { kind: "depletion"; date: string; depletionMm: number }), date: e.target.value } })} className="border border-line bg-transparent px-2 py-1.5 text-[13px] text-fg" />
            </label>
            <NumberInput label={T.depletion} unit={T.depletionUnit} value={inputs.initial.depletionMm} limit="depletionMm" onChange={(v) => update({ initial: { ...(inputs.initial as { kind: "depletion"; date: string; depletionMm: number }), depletionMm: v ?? 0 } })} hint={T.depletionHint} />
          </>
        )}
        <label className="grid gap-0.5 text-[11.5px] text-muted sm:col-span-2">
          <span className="flex items-center gap-2"><input type="checkbox" checked={!!inputs.dataSaver} onChange={(e) => update({ dataSaver: e.target.checked || undefined })} />{T.dataSaver}</span>
          <span className="text-[10.5px] text-muted">{T.dataSaverHint}</span>
        </label>
        <label className="flex items-center gap-2 text-[11.5px] text-muted"><input type="checkbox" checked={inputs.rainFed} onChange={(e) => update(e.target.checked ? { rainFed: true, candidate: null } : { rainFed: false })} />{T.rainFed}</label>
        {!inputs.rainFed && (
          <>
            <NumberInput label={T.efficiency} unit="0–1" value={inputs.efficiency} limit="efficiency" onChange={(v) => update({ efficiency: v })} hint={T.efficiencyHint(t.labels.irrigation[field.irrigation])} />
            <NumberInput label={T.flow} unit={t.units.lps} value={inputs.flowLps} limit="flowLps" onChange={(v) => update({ flowLps: v })} hint={T.flowHint} />
          </>
        )}
      </div>
      {!inputs.rainFed && (
        <div className="grid gap-2 border-t border-line pt-2">
          <span className="text-[11.5px] text-muted">{T.applied}</span>
          {inputs.irrigationLog.map((r, k) => (
            <div key={k} className="flex flex-wrap items-center gap-2 text-[12px]">
              <input type="date" aria-label={`${T.wateringDate} ${k + 1}`} value={r.date} onChange={(e) => update({ irrigationLog: inputs.irrigationLog.map((x, j) => (j === k ? { ...x, date: e.target.value } : x)) })} className="border border-line bg-transparent px-2 py-1" />
              <DecimalInput limit="waterMm" problem={r.netMm === null ? T.depthMissing : overwatered.has(r.date) ? T.dayTooMuch(INPUT_LIMITS.waterMm.max) : undefined} value={r.netMm} onChange={(v) => update({ irrigationLog: inputs.irrigationLog.map((x, j) => (j === k ? { ...x, netMm: v } : x)) })} className="w-20 border border-line bg-transparent px-2 py-1" aria-label={T.netDepth} />
              <span className="text-muted">{t.units.mm}</span>
              <button type="button" className="text-muted hover:text-fg" onClick={() => update({ irrigationLog: inputs.irrigationLog.filter((_, j) => j !== k) })} aria-label={T.remove}>×</button>
            </div>
          ))}
          <button type="button" className="w-fit text-[12px] text-agri" onClick={() => update({ irrigationLog: [...inputs.irrigationLog, { date: bishkekDate(new Date()), netMm: null }] })}>{T.addWatering}</button>
          <span className="text-[11.5px] text-muted">{T.planned}</span>
          <div className="flex flex-wrap items-center gap-2 text-[12px]">
            <input type="date" aria-label={T.plannedDate} value={inputs.candidate?.date ?? ""} onChange={(e) => update({ candidate: e.target.value ? { date: e.target.value, netMm: inputs.candidate?.netMm ?? 30 } : null })} className="border border-line bg-transparent px-2 py-1" />
            <DecimalInput limit="plannedMm" value={inputs.candidate?.netMm ?? null} onChange={(v) => update({ candidate: inputs.candidate ? { ...inputs.candidate, netMm: v ?? 0 } : null })} className="w-20 border border-line bg-transparent px-2 py-1" aria-label={T.plannedDepth} disabled={!inputs.candidate} />
            <span className="text-muted">{T.mmNet}</span>
          </div>
        </div>
      )}
    </Block>
  );
}

function Results({ r, inputs, partial, stale }: { r: AnalysisResult; inputs: AnalysisInputs; partial?: boolean; stale?: boolean }) {
  const { t, locale } = useI18n();
  return (
    <div className="grid gap-3" aria-busy={partial || undefined}>
      <p className="text-[11px] text-muted">{partial ? t.analysis.partial : t.analysis.analysed(formatDate(locale, r.createdAt, { dateStyle: "medium", timeStyle: "short" }))}</p>
      <SatelliteBlock r={r} />
      <HistoryBlock r={r} />
      <WeatherBlock r={r} />
      <SoilBlock r={r} inputs={inputs} />
      <BalanceBlock r={r} inputs={inputs} stale={stale} />
    </div>
  );
}

function SatelliteBlock({ r }: { r: AnalysisResult }) {
  const L = useI18n();
  const { t } = L;
  const s = r.observations;
  const [idx, setIdx] = useState<"NDVI" | "NDMI">("NDVI");
  if (s.status !== "ok") return <Block title={t.results.satelliteTitle} kind="observation"><SectionError s={s} /></Block>;
  const d = s.data;
  const latest = d.observations.find((o) => o.sceneId === d.latestUsableSceneId);
  const series = [...d.observations].reverse();
  const dates = series.map((o) => o.acquiredAt.slice(0, 10));
  const line = (name: "NDVI" | "NDMI", color: string) => ({ label: name, color, points: series.flatMap((o) => { const i = o.indices.find((x) => x.name === name); return i?.stats ? [{ x: o.acquiredAt.slice(0, 10), y: i.stats.mean * 100 }] : []; }) });
  const shown = latest?.indices.find((i) => i.name === idx);
  return (
    <Block title={t.results.satelliteTitle} kind="observation"
      source={<>Contains modified Copernicus Sentinel-2 data {latest?.acquiredAt.slice(0, 4) ?? ""}, Level-2A, via Element 84 Earth Search ({d.search.adapter}). NDVI = (B08 − B04)/(B08 + B04) at 10 m; NDMI = (B8A − B11)/(B8A + B11) at 20 m. Cloud, shadow, snow and water pixels are excluded using the 20 m scene classification.</>}>
      {!latest ? <p className="text-[12.5px] text-warn">{noClearImageText(d, L)} {t.results.searched(d.search.from, d.search.to)}</p> : (
        <>
          <p className="text-[12.5px]">{describeObservation(latest, L)}</p>
          {newerUnreadText(d, L) && <p className="text-[12.5px] text-warn">{newerUnreadText(d, L)}</p>}
          {latest.indices.map((i) => <p key={i.name} className="text-[12.5px] text-muted">{describeIndex(i, L)}</p>)}
          <div className="grid grid-cols-2 gap-2 text-[11.5px] sm:grid-cols-4">
            {latest.indices.map((i) => (
              <div key={i.name} className="border border-line p-2">
                <div className="text-muted">{t.results.indexMean(i.name)}</div>
                <div className="text-[18px]">{fmt(i.stats?.mean)}</div>
                <div className="text-muted">P10–P90 {fmt(i.stats?.p10)}–{fmt(i.stats?.p90)}</div>
                <div className="text-muted">{t.results.visible(i.support.pixelCount, Math.round(i.support.validAreaFraction * 100))}</div>
              </div>
            ))}
          </div>
          {shown?.layer && (
            <div className="grid gap-1">
              <div className="flex gap-2 text-[11.5px]">
                {(["NDVI", "NDMI"] as const).map((n) => <button key={n} type="button" onClick={() => setIdx(n)} className={idx === n ? "text-agri" : "text-muted"} aria-pressed={idx === n}>{t.results.indexMap(n)}</button>)}
              </div>
              {/* eslint-disable-next-line @next/next/no-img-element -- inline data URL of native pixels */}
              <img src={shown.layer.png} alt={t.results.pixelAlt(idx, latest.acquiredAt.slice(0, 10))} className="max-h-[220px] w-auto self-start border border-line" style={{ imageRendering: "pixelated", minWidth: 160 }} />
              <Legend scale={shown.layer.scale} name={idx} />
              <p className="text-[10.5px] text-muted">{t.results.pixelNote(shown.layer.pixelSizeM)}</p>
            </div>
          )}
        </>
      )}
      {series.length > 1 && <LineChart xs={dates} lines={[line("NDVI", "#a3c98b"), line("NDMI", "#7fb3d5")]} yLabel={t.results.indexAxis} />}
    </Block>
  );
}

function HistoryBlock({ r }: { r: AnalysisResult }) {
  const L = useI18n();
  const { t } = L;
  const s = r.history;
  if (s.status !== "ok") return <Block title={t.results.historyTitle} kind="observation"><SectionError s={s} /></Block>;
  const d = s.data;
  const signed = (v: number | null | undefined) => (v == null ? "n/a" : (v >= 0 ? "+" : "") + fmtN(v, 3));
  return (
    <Block title={t.results.historyTitle} kind="observation" source={d.comparisonNote}>
      <table className="w-full text-[12px]">
        <thead><tr className="text-left text-muted"><th scope="col">{t.results.season}</th><th scope="col">{t.results.ndviMedian}</th><th scope="col">{t.results.ndmiMedian}</th><th scope="col">{t.results.scenes}</th><th scope="col">{t.results.note}</th></tr></thead>
        <tbody>
          {d.seasons.map((x) => (
            <tr key={x.year} className="border-t border-line">
              <td>{x.year}</td><td>{fmt(x.summary?.NDVI?.median)}</td><td>{fmt(x.summary?.NDMI?.median)}</td>
              <td>{x.summary?.NDVI?.n ?? 0}</td><td className="text-muted">{x.status !== "ok" ? seasonStatusText(x, L) : x.summary.NDVI.n < 2 ? t.results.oneScene : `MAD ${fmt(x.summary.NDVI.mad, 3)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {d.changesVsCurrent.map((c) => (
        <p key={c.against} className="text-[12px] text-muted">
          {c.status !== "ok" ? t.results.versusNone(String(c.against), reasonText(c.reason ?? c.status, L))
            : t.results.versusChange(String(c.against), signed(c.NDVI?.change), signed(c.NDMI?.change))}
        </p>
      ))}
      <p className="text-[11.5px] text-muted">{d.trend.NDVI.slopePerYear == null ? t.results.trendNone(reasonText(String(d.trend.NDVI.reason ?? ""), L)) : t.results.trendSlope(fmtN(d.trend.NDVI.slopePerYear, 3))}</p>
    </Block>
  );
}

function WeatherBlock({ r }: { r: AnalysisResult }) {
  const L = useI18n();
  const { t } = L;
  const s = r.weather;
  if (s.status !== "ok") return <Block title={t.results.weatherTitle} kind="estimate"><SectionError s={s} /></Block>;
  const w = s.data;
  const days = w.days.slice(-37);
  // Only Open-Meteo sends its own ET₀; with ECMWF tiles there is no second line and nothing to compare.
  const provider = days.flatMap((d) => (d.et0_provider_mm == null ? [] : [{ x: d.date, y: d.et0_provider_mm }]));
  return (
    <Block title={t.results.weatherTitle} kind="estimate"
      source={<>{w.source?.attribution ?? "Weather data by Open-Meteo.com"} ({w.source?.licence ?? "CC BY 4.0"}), model grid at {w.grid.gridLatitude}°N {w.grid.gridLongitude}°E, {w.grid.gridElevationM} m.{w.grid.elevationCorrection?.applied && w.grid.fieldElevationM != null ? ` Adjusted to the field's height (${Math.round(w.grid.fieldElevationM)} m) at ${w.grid.elevationCorrection.lapseRateKPerKm} °C per km.` : ""}{w.source?.elevationAttribution ? ` Terrain: ${w.source.elevationAttribution}.` : ""}{w.issueTime ? ` Model run ${w.issueTime}.` : ""}{w.fallbackFrom ? ` ECMWF tiles were unavailable (${w.fallbackFrom.reason}), so Open-Meteo was used.` : ""} Retrieved {w.retrievedAt ?? "—"}. {w.issueTimeNote}{pastYearsComparable(w) ? <> Baseline: {w.baseline.attribution ?? (w.baseline.source?.includes("Open-Meteo") ? "ERA5 via Open-Meteo.com" : "ERA5 (Copernicus Climate Change Service)")}{w.baseline.licence ? <> ({w.baseline.licenceUrl?.startsWith("https://") ? <a className="underline" href={w.baseline.licenceUrl} target="_blank" rel="noopener noreferrer">{w.baseline.licence}</a> : w.baseline.licence})</> : null}.{w.baseline.citation ? ` ${w.baseline.citation}.` : ""}</> : null} Days are Asia/Bishkek local days.</>}>
      {describeWeather(w, L).map((line, k) => <p key={k} className={`text-[12.5px] ${w.notice && line === w.notice.text ? "text-warn" : ""}`}>{line}</p>)}
      <Bars unit={t.units.mm} items={days.map((d) => ({ x: d.date, y: d.precip_mm, muted: d.kind === "forecast" || d.kind === "today_partial" }))} />
      <LineChart xs={days.map((d) => d.date)} todayX={w.today} yLabel={t.results.et0Axis}
        lines={[{ label: t.results.et0Dala, color: "#a3c98b", points: days.flatMap((d) => (d.et0_mm == null ? [] : [{ x: d.date, y: d.et0_mm }])) },
                ...(provider.length ? [{ label: t.results.et0Provider, color: "#7fb3d5", dashed: true, points: provider }] : [])]} />
      <p className="text-[11px] text-muted">{t.results.weatherNote} {et0ComparisonText(w.et0Comparison, L)}</p>
    </Block>
  );
}

function SoilBlock({ r, inputs }: { r: AnalysisResult; inputs: AnalysisInputs }) {
  const { t } = useI18n();
  const s = r.soil;
  if (inputs.soilSource === "manual" && inputs.manualSoil) {
    const m = inputs.manualSoil;
    return <Block title={t.results.soilTitle} kind="input"><p className="text-[12.5px]">{t.results.manualSoil(fmtN(m.thetaFc, 3, 0), fmtN(m.thetaWp, 3, 0), fmtN(m.depthM, 2, 0), fmtN((m.thetaFc - m.thetaWp) * 1000, 0))}</p></Block>;
  }
  if (s.status !== "ok") return <Block title={t.results.soilTitle} kind="estimate"><SectionError s={s} /></Block>;
  const layers = Array.isArray(s.data.layers.fc33) ? s.data.layers.fc33 : [];
  return (
    <Block title={t.results.soilTitle} kind="estimate" source={`${s.data.source.name}, ~${s.data.source.resolutionM} m, ${s.data.source.licence}.`}>
      <table className="w-full text-[12px]"><thead><tr className="text-left text-muted"><th scope="col">{t.results.depth}</th><th scope="col">{t.results.fieldCapacity}</th><th scope="col">{t.results.wiltingPoint}</th><th scope="col">{t.results.available}</th></tr></thead>
        <tbody>{layers.map((l) => <tr key={l.topM} className="border-t border-line"><td>{Math.round(l.topM * 100)}–{Math.round(l.bottomM * 100)} cm</td><td>{fmtN(l.thetaFc, 3)}</td><td>{fmtN(l.thetaWp, 3)}</td><td>{fmtN((l.thetaFc - l.thetaWp) * 1000, 0)} {t.units.mm}/{t.units.m}</td></tr>)}</tbody>
      </table>
      <ul className="list-disc pl-5 text-[11.5px] text-muted">{s.data.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
    </Block>
  );
}

const BRANCH_COLOR: Record<string, string> = { no_additional_irrigation: "#e07a5f", refill_at_raw: "#a3c98b", refill_at_raw_rain_aware: "#6fb38a", your_plan: "#7fb3d5", refill_on_rotation_days: "#c8d48a" };

function BalanceBlock({ r, inputs, stale }: { r: AnalysisResult; inputs: AnalysisInputs; stale?: boolean }) {
  const L = useI18n();
  const { t } = L;
  const BALANCE_TITLE = t.results.balanceTitle;
  const branchLabel = (k: string) => (t.results.branch as Record<string, string>)[k] ?? k;
  const s = r.balance;
  // the banner at the top is a screen away on a phone, so the water figures carry their own mark
  const note = stale ? <p className="text-[12px] text-warn" data-testid="stale-water">{t.results.staleWater}</p> : null;
  if (s.status !== "ok") return <Block title={BALANCE_TITLE} kind="estimate">{note}<SectionError s={s} /></Block>;
  const b = s.data;
  if (b.status === "out_of_season" || !b.initialStates) return <Block title={BALANCE_TITLE} kind="estimate">{note}<p className="text-[12.5px]">{b.reason}</p></Block>;
  const states = b.initialStates;
  const keyState = states.recorded ?? states.intermediate ?? Object.values(states)[0];
  const today = b.window?.today ?? (r.weather.status === "ok" ? r.weather.data.today : undefined);
  const q = b.quality;
  if (b.status === "incomplete_history" || !keyState?.branches?.no_additional_irrigation) {
    return (
      <Block title={BALANCE_TITLE} kind="estimate">{note}
        {describeBalance(b, L).map((line, k) => <p key={k} role={k === 0 ? "status" : undefined} className={`text-[12.5px] ${k === 0 ? "text-warn" : ""}`}>{line}</p>)}
        {q && q.missingHistoryDates.length > 0 && <p className="text-[11px] text-muted">{t.results.missingDays(q.missingHistoryDates.slice(0, 10).join(", "), q.missingHistoryCount - 10)}</p>}
      </Block>
    );
  }
  const xs = [...keyState.replay.map((x) => x.date), ...keyState.branches.no_additional_irrigation.rows.map((x) => x.date)];
  const lines = states.recorded
    ? Object.entries(states.recorded.branches).map(([k, br]) => ({ label: branchLabel(k), color: BRANCH_COLOR[k] ?? "#aaa", dashed: k !== "no_additional_irrigation", points: [...states.recorded.replay, ...br.rows].map((x) => ({ x: x.date, y: x.d_end })) }))
    : Object.entries(states).map(([k, st]) => ({ label: (t.results.startScenario as Record<string, string>)[k] ?? k, color: k === "wet" ? "#7fb3d5" : k === "dry" ? "#e07a5f" : "#c8d48a", points: [...st.replay, ...(st.branches.no_additional_irrigation?.rows ?? [])].map((x) => ({ x: x.date, y: x.d_end })) }));
  const raw = [...keyState.replay, ...keyState.branches.no_additional_irrigation.rows].map((x) => ({ x: x.date, y: x.raw }));
  const withheld = !b.singlePrescriptionAllowed;
  const sens = b.sensitivity;
  const ranges = usableRanges(b);
  const unsure = ranges?.shortage.verdict === "cannot_tell";
  const table = states.recorded && <BranchTable branches={states.recorded.branches} rainFed={!!b.rainFed} label={branchLabel} fold={unsure ? t.results.rangeTableOpen : undefined} />;
  return (
    <Block title={BALANCE_TITLE} kind="estimate"
      source={<>FAO-56 single crop coefficient model (ETa ≈ Ks·Kc·ET₀), {b.crop?.label}, Kc mid {fmt(b.crop?.kcMid)} ({b.crop?.sources.join(", ")}; global values, provisional for Kyrgyzstan). Days are Bishkek local days; today&apos;s soil water is the start of today, and today itself is a projected (partial) day. Rain and irrigation count early in the day; snow is not counted as water. Runoff {inputs.runoffFraction * 100}% and capillary rise 0 assumed. Refill rows are benchmark rules, not recommendations.</>}>
      {note}
      {describeBalance(b, L).map((line, k) => <p key={k} className={`text-[12.5px] ${b.status === "partial_projection" && k === 0 ? "text-warn" : ""}`} role={b.status === "partial_projection" && k === 0 ? "status" : undefined}>{line}</p>)}
      <LineChart xs={xs} lines={lines} threshold={raw} thresholdLabel={t.results.stressLine} todayX={today} yLabel={t.results.depletionAxis}
        summary={t.results.chartSummary(xs[0], xs[xs.length - 1], fmtN(Math.max(...lines.flatMap((l) => l.points.map((p) => p.y))), 0), ranges ? undefined : keyState.branches.no_additional_irrigation.firstRawCrossing ?? null)} />
      {ranges && <p className="text-[11.5px] text-muted">{unsure ? t.results.rangeChartNote : t.results.rangeTableNote}</p>}
      {table
        ? table
        : <p className="text-[12px] text-muted">{t.results.noAmountUnknown}</p>}
      {states.recorded && withheld && !b.rainFed && <p className="text-[12px] text-warn">{b.quality?.reasons?.includes("soil_capacity_implausible") ? t.results.comparisonOnlySoil : b.quality?.reasons?.includes("scheduled_events_not_simulated") && b.status === "ok" ? t.results.comparisonOnlyExcluded : t.results.comparisonOnly}</p>}
      {sens && !unsure && sens.status !== "unavailable" && sens.ranked.length > 0 && (
        <div className="grid gap-1">
          <Label>{t.results.improveMost}</Label>
          <ol className="list-decimal pl-5 text-[12px] text-muted">{sens.ranked.slice(0, 3).map((x) => <li key={x.input}>{x.measurement} <span className="text-muted">({x.input})</span></li>)}</ol>
          {sens.skipped.length > 0 && <p className="text-[10.5px] text-muted">{t.results.notTested} {sens.skipped.map((x) => `${x.input} ${x.side} (${reasonText(x.reason, L)})`).join("; ")}.</p>}
        </div>
      )}
      <SaveForecast r={r} />
    </Block>
  );
}

function Folded({ title, children }: { title?: string; children: React.ReactNode }) {
  if (!title) return children;
  return <details className="grid gap-1"><summary className="cursor-pointer text-[12px] text-muted hover:text-fg">{title}</summary>{children}</details>;
}

/** ``fold``: title under which the table is closed. Water already applied and events not counted stay visible. */
function BranchTable({ branches, rainFed, label, fold }: { branches: Record<string, Branch>; rainFed: boolean; label: (k: string) => string; fold?: string }) {
  const L = useI18n();
  const { t } = L;
  const R = t.results;
  const mm = t.units.mm;
  const rainFail = branches.refill_at_raw_rain_aware?.ifForecastRainFails;
  const base = branches.no_additional_irrigation;
  const applied = base?.totals.recordedToday;
  const excluded = Object.entries(branches).flatMap(([k, br]) => describeExcluded(label(k), br, L));
  const cap = base?.dailyCapacityNetMm;
  return (
    <>
      {applied && applied.netMm > 0 && (
        <p className="text-[12px] text-muted" data-testid="applied-today">
          {R.appliedToday(fmtN(applied.netMm, 1), applied.volumeM3 != null ? fmtN(applied.volumeM3, 0) : null)}
        </p>
      )}
      <Folded title={fold}>
      <table className="w-full text-[12px]">
        <thead><tr className="text-left text-muted"><th scope="col">{R.scenario}</th><th scope="col">{R.shortageFrom}</th><th scope="col">{R.netToAdd}</th>{!rainFed && <><th scope="col">{R.grossToAdd}</th><th scope="col">{R.volumeToAdd}</th><th scope="col">{R.hoursToAdd}</th><th scope="col">{R.deliverable}</th></>}<th scope="col">{R.stressDays}</th></tr></thead>
        <tbody>
          {Object.entries(branches).map(([k, br]) => {
            const add = br.totals.additional;
            const addNet = add?.netMm ?? br.totals.additionalNetMm ?? 0;
            return (
              <tr key={k} className="border-t border-line">
                <th scope="row" className="font-normal">{label(k)}{br.comparisonComplete === false && (br.excludedEvents?.length ?? 0) > 0 ? R.incomplete : ""}</th>
                <td>{br.firstRawCrossing ?? R.noneInWindow}</td>
                <td>{fmtN(addNet, 1)} {mm}{Object.keys(br.events).length ? ` (${Object.entries(br.events).map(([d, v]) => `${d.slice(5)}: ${fmtN(v, 1)}`).join("; ")})` : ""}</td>
                {!rainFed && <><td>{add?.grossMm == null ? R.efficiencyUnknown : `${fmtN(add.grossMm, 1)} ${mm}`}</td><td>{add?.volumeM3 == null ? "—" : `${fmtN(add.volumeM3, 0)} ${t.units.m3}`}</td><td>{add?.pumpHours == null ? "—" : fmtN(add.pumpHours, 1)}</td>
                  <td className={br.deliveryFeasible === false ? "text-warn" : undefined}>{k === "no_additional_irrigation" ? "—" : describeDelivery(br, L)}</td></>}
                <td>{br.totals.stressDays}</td>
              </tr>
            );
          })}
        </tbody>
        <caption className="caption-bottom pt-1 text-left text-[10.5px] text-muted">
          {R.tableCaptionDaily(cap != null ? fmtN(floor1(cap), 1) : null)}
          {rainFail ? R.rainFails(rainFail.stressDays, rainFail.endDepletionMm == null ? "—" : fmtN(rainFail.endDepletionMm, 0)) : ""}
        </caption>
      </table>
      </Folded>
      {excluded.map((line, i) => <p key={i} className="text-[12px] text-warn" role="status">{line}</p>)}
    </>
  );
}
