"use client";

import { animate, useInView } from "motion/react";
import { ArrowUpRight, Download } from "lucide-react";
import { useEffect, useRef } from "react";
import type { DataKind, Meta } from "@/lib/types";
import { useApp } from "@/lib/store";

export function Label({ children, className = "", as: As = "div" }: { children: React.ReactNode; className?: string; as?: "div" | "span" | "p" | "h2" | "h3" }) {
  return <As className={`t-label ${className}`}>{children}</As>;
}

const KIND: Record<DataKind, { text: string; color: string; title: string }> = {
  measured: { text: "Measured", color: "var(--color-fg)", title: "Published statistics or observations" },
  modelled: { text: "Modelled", color: "var(--color-water)", title: "Output of a physical model (Copernicus GloFAS), not a gauge reading" },
  derived: { text: "Derived", color: "var(--color-hydro)", title: "Calculated on this site from published figures" },
  estimated: { text: "Estimated", color: "var(--color-muted)", title: "Estimated from coarser data" },
  reported: { text: "Reported", color: "var(--color-agri)", title: "Figure quoted by officials in a published source" },
  forecast: { text: "Forecast", color: "var(--color-warn)", title: "Model projection, not an observation" },
  mixed: { text: "Mixed", color: "var(--color-muted)", title: "Combines several kinds of data" },
  illustrative: { text: "Illustrative", color: "var(--color-faint)", title: "Visual explanation, not a measurement" },
};

export function KindBadge({ kind, className = "" }: { kind: DataKind; className?: string }) {
  const k = KIND[kind];
  return (
    <span className={`chip ${className}`} title={k.title}>
      <span className="h-1.5 w-1.5" style={{ background: k.color }} />
      {k.text}
    </span>
  );
}

/** Number that interpolates to its new value. */
export function Num({ value, digits = 1, signed = false, className = "" }: { value: number | null | undefined; digits?: number; signed?: boolean; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const prev = useRef<number | null>(null);
  const inView = useInView(ref, { once: true });
  const reduced = useApp((s) => s.reducedMotion);
  useEffect(() => {
    const el = ref.current;
    if (!el || value === null || value === undefined || !inView) return;
    const f = (v: number) => {
      const r = Number(v.toFixed(digits));
      const s = Math.abs(r).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
      return signed ? (r > 0 ? "+" : r < 0 ? "−" : "") + s : (r < 0 ? "−" : "") + s;
    };
    const from = prev.current ?? 0;
    prev.current = value;
    if (reduced) {
      el.textContent = f(value);
      return;
    }
    const c = animate(from, value, { duration: 0.9, ease: [0.16, 1, 0.3, 1], onUpdate: (v) => (el.textContent = f(v)) });
    return () => c.stop();
  }, [value, digits, signed, inView, reduced]);
  return (
    <span ref={ref} className={`t-num ${className}`}>
      {value === null || value === undefined ? "—" : ""}
    </span>
  );
}

export function SourceLine({ meta, className = "" }: { meta?: Meta; className?: string }) {
  if (!meta) return null;
  return (
    <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px] text-faint ${className}`}>
      <KindBadge kind={meta.kind} />
      <span className="t-num">{meta.reporting_period}</span>
      <span aria-hidden>·</span>
      {meta.sources.map((s, i) => (
        <a key={i} href={s.url ?? undefined} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 underline decoration-line-strong underline-offset-2 hover:text-fg">
          {s.name}
          <ArrowUpRight size={11} />
        </a>
      ))}
      {meta.availability !== "live" && meta.availability !== "packaged" && (
        <span className="chip !border-warn/40 !text-warn">{meta.availability === "snapshot" ? "Packaged snapshot" : meta.availability}</span>
      )}
    </div>
  );
}

export function CsvButton({ href, onClick, label = "CSV" }: { href?: string; onClick?: () => void; label?: string }) {
  const cls = "inline-flex h-7 items-center gap-1.5 border border-line px-2.5 text-[11.5px] text-muted transition-colors hover:border-line-strong hover:text-fg";
  return href ? (
    <a href={href} className={cls} download>
      <Download size={12} /> {label}
    </a>
  ) : (
    <button type="button" onClick={onClick} className={cls}>
      <Download size={12} /> {label}
    </button>
  );
}

export function ErrorNote({ error, what }: { error?: Error; what: string }) {
  if (!error) return null;
  return (
    <div className="border border-crit/30 bg-crit/5 px-3 py-2 text-[12.5px] text-crit">
      {what} could not be loaded ({error.message}). Other sections still work.
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} />;
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
