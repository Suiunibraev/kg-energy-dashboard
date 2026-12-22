"use client";

import { ChevronDown, Info, LoaderCircle, Search, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Label } from "@/components/ui";
import { fmt, formatArea, formatAreaAuto, formatLength, formatLngLat } from "@/lib/land/format";
import { useI18n, type Messages } from "@/lib/i18n";
import {
  CROP_TYPES,
  IRRIGATION_METHODS,
  LAND_CLASSES,
  type CropType,
  type Farm,
  type FieldMeasurement,
  type IrrigationMethod,
  type LandClass,
  type ValidationIssue,
} from "@/lib/land/types";
import { NOMINATIM_ATTRIBUTION_TEXT, searchPlaces, SearchError, type PlaceResult } from "./map/search";

/* ───────────────────────── small building blocks ───────────────────────── */

export function IconButton({ label, onClick, children, disabled, active, expanded, className = "", size = "md" }: { label: string; onClick?: () => void; children: React.ReactNode; disabled?: boolean; active?: boolean; expanded?: boolean; className?: string; size?: "md" | "lg" }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      aria-pressed={active}
      aria-expanded={expanded}
      className={`land-ctl ${size === "lg" ? "h-11 w-11" : "h-9 w-9"} flex items-center justify-center ${active || expanded ? "text-agri" : "text-muted hover:text-fg"} disabled:cursor-not-allowed disabled:opacity-35 ${className}`}
    >
      {children}
    </button>
  );
}

export function ActionButton({ children, onClick, tone = "default", disabled, type = "button", className = "", title }: { children: React.ReactNode; onClick?: () => void; tone?: "default" | "primary" | "danger" | "ghost"; disabled?: boolean; type?: "button" | "submit"; className?: string; title?: string }) {
  const tones = {
    default: "border-line-strong text-fg hover:border-fg/50 hover:bg-fg/[0.04]",
    primary: "border-agri bg-agri text-ink hover:bg-[#b5d79f]",
    danger: "border-crit/50 text-crit hover:bg-crit/10",
    ghost: "border-transparent text-muted hover:text-fg",
  };
  return (
    <button type={type} onClick={onClick} disabled={disabled} title={title} className={`inline-flex h-10 items-center justify-center gap-2 border px-3.5 text-[13px] transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-40 ${tones[tone]} ${className}`}>
      {children}
    </button>
  );
}

/** Accessible modal dialog: focus moves inside once, Tab stays inside, Escape closes, focus returns. */
export function Dialog({ title, children, onClose, labelledBy }: { title: string; children: React.ReactNode; onClose: () => void; labelledBy?: string }) {
  const { t } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  const autoId = useId();
  const id = labelledBy ?? autoId;
  // Parents pass a new onClose on every render; keep the latest in a ref so the effect below
  // runs once per opening (otherwise focus would jump back to the first control on re-render).
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  });
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const focusables = () =>
      Array.from(ref.current?.querySelectorAll<HTMLElement>("button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href]") ?? []);
    (ref.current?.querySelector<HTMLElement>("[data-autofocus]") ?? focusables()[0])?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        closeRef.current();
      } else if (e.key === "Tab") {
        const els = focusables();
        if (!els.length) return;
        const first = els[0];
        const last = els[els.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      prev?.focus?.();
    };
  }, []);
  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-ink/70 backdrop-blur-sm sm:items-center" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={id} className="panel ticks flex max-h-full w-full max-w-[460px] flex-col bg-surface p-5 land-pop">
        <div className="flex shrink-0 items-start justify-between gap-4">
          <h2 id={id} className="text-[17px] tracking-[-0.01em]">{title}</h2>
          <button type="button" onClick={onClose} className="-mr-1 -mt-1 flex h-8 w-8 items-center justify-center text-muted hover:text-fg" aria-label={t.common.close}>
            <X size={16} />
          </button>
        </div>
        {/* Only this part scrolls when the screen is low, so the title and the close button stay in reach. */}
        <div className="-mx-1 mt-3 min-h-0 overflow-y-auto px-1 pb-1">{children}</div>
      </div>
    </div>
  );
}

export function ConfirmDialog({ title, body, confirmLabel, onConfirm, onClose, busy }: { title: string; body: React.ReactNode; confirmLabel: string; onConfirm: () => void; onClose: () => void; busy?: boolean }) {
  const { t } = useI18n();
  return (
    <Dialog title={title} onClose={onClose}>
      <div className="t-body text-[13.5px]">{body}</div>
      <div className="mt-5 flex justify-end gap-2">
        <ActionButton onClick={onClose} tone="ghost">{t.common.keepIt}</ActionButton>
        <ActionButton onClick={onConfirm} tone="danger" disabled={busy}>{confirmLabel}</ActionButton>
      </div>
    </Dialog>
  );
}

/* ───────────────────────── measurements ───────────────────────── */

export function AreaHeadline({ m, label, pending }: { m: FieldMeasurement | null; label?: string; pending?: string }) {
  const { t } = useI18n();
  return (
    <div>
      <Label>{label ?? t.field.area}</Label>
      <div className="mt-1.5 flex items-baseline gap-1.5">
        <span className="t-num text-[34px] font-light leading-none text-agri">{m && Number.isFinite(m.areaM2) ? fmt(m.areaM2 / 1e4, 2) : "—"}</span>
        <span className="text-[12px] text-muted">{t.units.ha}</span>
      </div>
      {!m && pending && <p className="mt-1 text-[12px] text-faint">{pending}</p>}
    </div>
  );
}

export function MeasureTable({ m, coords = true }: { m: FieldMeasurement; coords?: boolean }) {
  const { t } = useI18n();
  const rows: [string, string][] = [
    [t.measure.squareMetres, formatArea(m.areaM2, "m2")],
    [t.measure.hectares, formatArea(m.areaM2, "ha")],
    [t.measure.squareKilometres, formatArea(m.areaM2, "km2")],
    [t.measure.acres, formatArea(m.areaM2, "acres")],
    [t.measure.perimeter, formatLength(m.perimeterM)],
    [t.measure.vertices, String(m.vertexCount)],
  ];
  if (coords) {
    rows.push([t.measure.centre, formatLngLat(m.centroid, "decimal")]);
    rows.push([t.measure.centreDms, formatLngLat(m.centroid, "dms")]);
  }
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 text-[12.5px]">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="border-b border-line py-1.5 text-faint">{k}</dt>
          <dd className="t-num border-b border-line py-1.5 text-right text-fg">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** English keeps the detailed geometry message; other languages show the translated text for the code. */
export function IssueList({ issues }: { issues: ValidationIssue[] }) {
  const { t, locale } = useI18n();
  if (!issues.length) return null;
  return (
    <div role="alert" className="border border-warn/40 bg-warn/[0.06] p-3 text-[12.5px] text-warn">
      {issues.map((i) => (
        <p key={i.code}>{locale === "en" ? i.message : t.validation[i.code] ?? i.message}</p>
      ))}
    </div>
  );
}

/* ───────────────────────── registration / details form ───────────────────────── */

export const NEW_FARM = "__new__";

export interface FieldFormValues {
  farmId: string;
  newFarmName: string;
  name: string;
  landClass: LandClass;
  /** "" until the user picks one: no crop is assumed. */
  crop: CropType | "";
  plantingDate: string;
  irrigation: IrrigationMethod;
  notes: string;
}

/** Default names are written in the interface language; once saved they are the user's data. */
export function emptyForm(farms: Farm[], fieldCount: number, t?: Messages): FieldFormValues {
  return {
    farmId: farms[0]?.id ?? NEW_FARM,
    newFarmName: farms.length ? "" : t?.myLand.defaultFarm ?? "My farm",
    name: t ? t.myLand.defaultFieldName(fieldCount + 1) : `Field ${fieldCount + 1}`,
    landClass: "agricultural_field",
    crop: "",
    plantingDate: "",
    irrigation: "unknown",
    notes: "",
  };
}

function Row({ label, htmlFor, children, hint }: { label: string; htmlFor: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="grid gap-1.5">
      <label htmlFor={htmlFor} className="t-label !text-[10px]">{label}</label>
      {children}
      {hint && <span className="text-[11px] text-faint">{hint}</span>}
    </div>
  );
}

export function FieldForm({ initial, farms, onSubmit, onCancel, submitLabel, busy, disabled, error }: { initial: FieldFormValues; farms: Farm[]; onSubmit: (v: FieldFormValues) => void; onCancel: () => void; submitLabel: string; busy?: boolean; disabled?: boolean; error?: string | null }) {
  const { t } = useI18n();
  const [v, setV] = useState(initial);
  const id = useId();
  const set = <K extends keyof FieldFormValues>(k: K, val: FieldFormValues[K]) => setV((s) => ({ ...s, [k]: val }));
  // the chosen farm can be deleted in another tab while the form is open
  const farmId = v.farmId === NEW_FARM || farms.some((f) => f.id === v.farmId) ? v.farmId : farms[0]?.id ?? NEW_FARM;
  const newFarm = farmId === NEW_FARM;
  return (
    <form
      className="grid gap-3.5"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({ ...v, farmId });
      }}
    >
      <Row label={t.form.farm} htmlFor={`${id}-farm`}>
        <div className="relative">
          <select id={`${id}-farm`} className="land-input appearance-none pr-8" value={farmId} onChange={(e) => set("farmId", e.target.value)}>
            {farms.map((f) => (
              <option key={f.id} value={f.id}>{f.name}</option>
            ))}
            <option value={NEW_FARM}>{t.form.newFarmOption}</option>
          </select>
          <ChevronDown size={14} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-faint" />
        </div>
      </Row>
      {newFarm && (
        <Row label={t.form.newFarmName} htmlFor={`${id}-newfarm`}>
          <input id={`${id}-newfarm`} className="land-input" value={v.newFarmName} maxLength={120} required onChange={(e) => set("newFarmName", e.target.value)} placeholder={t.myLand.newFarmPlaceholder} />
        </Row>
      )}
      <Row label={t.form.fieldName} htmlFor={`${id}-name`}>
        <input id={`${id}-name`} data-autofocus className="land-input" value={v.name} maxLength={120} required onChange={(e) => set("name", e.target.value)} />
      </Row>
      <div className="grid grid-cols-2 gap-3">
        <Row label={t.form.landType} htmlFor={`${id}-class`}>
          <Select id={`${id}-class`} value={v.landClass} onChange={(x) => set("landClass", x as LandClass)} options={LAND_CLASSES.map((c) => [c, t.labels.landClass[c]])} />
        </Row>
        <Row label={t.form.crop} htmlFor={`${id}-crop`}>
          <Select id={`${id}-crop`} value={v.crop} required placeholder={t.form.chooseCrop} onChange={(x) => set("crop", x as CropType)} options={CROP_TYPES.map((c) => [c, t.labels.crop[c]])} />
        </Row>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Row label={t.form.irrigation} htmlFor={`${id}-irr`}>
          <Select id={`${id}-irr`} value={v.irrigation} onChange={(x) => set("irrigation", x as IrrigationMethod)} options={IRRIGATION_METHODS.map((c) => [c, t.labels.irrigation[c]])} />
        </Row>
        <Row label={t.form.plantingDate} htmlFor={`${id}-date`} hint={t.common.optional}>
          <input id={`${id}-date`} type="date" className="land-input" value={v.plantingDate} onChange={(e) => set("plantingDate", e.target.value)} />
        </Row>
      </div>
      <Row label={t.form.notes} htmlFor={`${id}-notes`} hint={t.form.notesHint}>
        <textarea id={`${id}-notes`} className="land-input min-h-[64px] py-2" maxLength={2000} value={v.notes} onChange={(e) => set("notes", e.target.value)} />
      </Row>
      {error && <p role="alert" className="text-[12.5px] text-crit">{error}</p>}
      <div className="flex gap-2 pt-1">
        <ActionButton type="submit" tone="primary" disabled={busy || disabled} className="flex-1">{busy ? <LoaderCircle size={14} className="animate-spin" /> : null}{submitLabel}</ActionButton>
        <ActionButton onClick={onCancel} tone="ghost">{t.common.cancel}</ActionButton>
      </div>
    </form>
  );
}

function Select({ id, value, onChange, options, required, placeholder }: { id: string; value: string; onChange: (v: string) => void; options: [string, string][]; required?: boolean; placeholder?: string }) {
  return (
    <div className="relative">
      <select id={id} className="land-input appearance-none pr-8" value={value} required={required} onChange={(e) => onChange(e.target.value)}>
        {placeholder && (
          <option value="" disabled>
            {placeholder}
          </option>
        )}
        {options.map(([k, l]) => (
          <option key={k} value={k}>{l}</option>
        ))}
      </select>
      <ChevronDown size={14} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-faint" />
    </div>
  );
}

/* ───────────────────────── place search ───────────────────────── */

export function PlaceSearch({ onPick }: { onPick: (r: PlaceResult) => void }) {
  const { t, locale } = useI18n();
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<PlaceResult[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ctrl = useRef<AbortController | null>(null);
  const id = useId();

  useEffect(() => () => ctrl.current?.abort(), []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!q.trim()) return;
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    setBusy(true);
    setError(null);
    try {
      const r = await searchPlaces(q, { signal: c.signal });
      setResults(r);
      if (r.length === 1 && r[0].source === "coordinates") {
        onPick(r[0]);
      }
    } catch (err) {
      if (err instanceof SearchError && err.code === "aborted") return;
      setResults(null);
      setError(err instanceof SearchError && err.code === "network" ? t.search.offline : err instanceof SearchError && err.code === "rate_limited" ? t.search.rateLimited : err instanceof Error && locale === "en" ? err.message : t.search.failed);
    } finally {
      if (ctrl.current === c) setBusy(false);
    }
  };

  return (
    <div>
      <form onSubmit={submit} role="search" className="relative">
        <label htmlFor={`${id}-q`} className="sr-only">{t.search.label}</label>
        <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint" />
        <input
          id={`${id}-q`}
          className="land-input pl-9 pr-9"
          placeholder={t.search.placeholder}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          enterKeyHint="search"
          autoComplete="off"
        />
        {busy ? (
          <LoaderCircle size={14} className="absolute right-3 top-1/2 -translate-y-1/2 animate-spin text-faint" />
        ) : q ? (
          <button type="button" className="absolute right-2 top-1/2 flex h-6 w-6 -translate-y-1/2 items-center justify-center text-faint hover:text-fg" aria-label={t.search.clear} onClick={() => { setQ(""); setResults(null); setError(null); }}>
            <X size={13} />
          </button>
        ) : null}
      </form>
      {error && <p role="alert" className="mt-2 text-[12px] text-warn">{error}</p>}
      {results && (
        <div className="mt-2 border border-line bg-ink/60" aria-live="polite">
          {results.length === 0 ? (
            <p className="p-3 text-[12px] text-muted">{t.search.none}</p>
          ) : (
            <ul>
              {results.map((r) => (
                <li key={r.id}>
                  <button type="button" onClick={() => onPick(r)} className="block w-full border-b border-line px-3 py-2 text-left last:border-b-0 hover:bg-fg/[0.04]">
                    <span className="block text-[13px] text-fg">{r.name}</span>
                    <span className="block truncate text-[11px] text-faint">{r.displayName}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {results.some((r) => r.source === "nominatim") || results.length === 0 ? (
            <p className="border-t border-line px-3 py-1.5 font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">{NOMINATIM_ATTRIBUTION_TEXT}</p>
          ) : null}
        </div>
      )}
    </div>
  );
}

/* ───────────────────────── notices ───────────────────────── */

export function DeviceNotice({ persistent }: { persistent: boolean }) {
  const { t } = useI18n();
  return persistent ? (
    <p className="flex gap-2 text-[11.5px] leading-relaxed text-faint">
      <Info size={13} className="mt-0.5 shrink-0" />
      <span>{t.notice.device}</span>
    </p>
  ) : (
    <p role="alert" className="flex gap-2 border border-warn/40 p-2 text-[11.5px] leading-relaxed text-warn">
      <Info size={13} className="mt-0.5 shrink-0" />
      <span>{t.notice.noStorage}</span>
    </p>
  );
}

export const totalArea = (areas: (FieldMeasurement | undefined)[]) => areas.reduce((s, m) => s + (m?.areaM2 ?? 0), 0);
export { formatAreaAuto };
