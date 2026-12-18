"use client";

/* Small dependency-free SVG charts. Arithmetic stays in the backend; these only draw numbers.
   Each chart carries a text summary (aria-label) so screen-reader users get the same facts. */
import { useI18n } from "@/lib/i18n";
import { fmt } from "@/lib/land/format";

export interface Line { label: string; color: string; points: { x: string; y: number }[]; dashed?: boolean }

export function LineChart({ lines, xs, threshold, thresholdLabel, yLabel, height = 170, todayX, summary }: {
  lines: Line[]; xs: string[]; threshold?: { x: string; y: number }[]; thresholdLabel?: string; yLabel: string; height?: number; todayX?: string; summary?: string;
}) {
  const { t } = useI18n();
  const W = 640, H = height, L = 40, R = 10, T = 10, B = 22;
  const all = lines.flatMap((l) => l.points.map((p) => p.y)).concat(threshold?.map((p) => p.y) ?? []);
  if (!xs.length || !all.length) return <p className="text-[12px] text-faint">{t.charts.noData}</p>;
  const ymax = Math.max(1, ...all) * 1.08;
  const ymin = Math.min(0, ...all);
  const xi = (x: string) => L + (xs.indexOf(x) / Math.max(1, xs.length - 1)) * (W - L - R);
  const yi = (y: number) => T + (1 - (y - ymin) / (ymax - ymin)) * (H - T - B);
  const path = (pts: { x: string; y: number }[]) => pts.filter((p) => xs.includes(p.x)).map((p, i) => `${i ? "L" : "M"}${xi(p.x).toFixed(1)},${yi(p.y).toFixed(1)}`).join("");
  const ticks = [ymin, (ymin + ymax) / 2, ymax];
  return (
    <figure className="m-0">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={summary ?? t.charts.lineSummary(yLabel, xs[0], xs[xs.length - 1], fmt(Math.min(...all), 1), fmt(Math.max(...all), 1))}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={yi(v)} y2={yi(v)} stroke="currentColor" strokeOpacity={0.12} />
            <text x={L - 4} y={yi(v) + 3} textAnchor="end" fontSize="9" fill="currentColor" fillOpacity={0.6}>{fmt(v, 0)}</text>
          </g>
        ))}
        {todayX && xs.includes(todayX) && <line x1={xi(todayX)} x2={xi(todayX)} y1={T} y2={H - B} stroke="currentColor" strokeOpacity={0.4} strokeDasharray="2 3" />}
        {threshold && <path d={path(threshold)} fill="none" stroke="#f5b942" strokeWidth={1.5} strokeDasharray="5 3" />}
        {lines.map((l) => <path key={l.label} d={path(l.points)} fill="none" stroke={l.color} strokeWidth={2} strokeDasharray={l.dashed ? "4 3" : undefined} />)}
        <text x={L} y={H - 6} fontSize="9" fill="currentColor" fillOpacity={0.6}>{xs[0]}</text>
        <text x={W - R} y={H - 6} fontSize="9" textAnchor="end" fill="currentColor" fillOpacity={0.6}>{xs[xs.length - 1]}</text>
      </svg>
      <figcaption className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted">
        <span className="text-faint">{yLabel}</span>
        {lines.map((l) => <span key={l.label} className="inline-flex items-center gap-1"><i className="inline-block h-[2px] w-3" style={{ background: l.color }} />{l.label}</span>)}
        {threshold && <span className="inline-flex items-center gap-1"><i className="inline-block h-[2px] w-3 bg-warn" />{thresholdLabel}</span>}
        {todayX && <span className="text-faint">{t.charts.todayLine}</span>}
      </figcaption>
    </figure>
  );
}

export function Bars({ items, height = 90, unit, color = "#7fb3d5" }: { items: { x: string; y: number | null; muted?: boolean }[]; height?: number; unit: string; color?: string }) {
  const { t } = useI18n();
  const W = 640, H = height, B = 16;
  const max = Math.max(1, ...items.map((i) => i.y ?? 0));
  const realMax = Math.max(0, ...items.map((i) => i.y ?? 0));
  const missing = items.filter((i) => i.y === null).length;
  const bw = (W - 10) / Math.max(1, items.length);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={t.charts.daily(unit, items[0]?.x ?? "—", items[items.length - 1]?.x ?? "—", fmt(realMax, 1), missing)}>
      {items.map((it, k) => it.y === null
        ? <text key={it.x} x={5 + k * bw + bw / 2} y={H - B - 2} fontSize="8" textAnchor="middle" fill="currentColor" fillOpacity={0.5}>?</text>
        : <rect key={it.x} x={5 + k * bw + 1} width={Math.max(1, bw - 2)} y={H - B - (it.y / max) * (H - B - 6)} height={(it.y / max) * (H - B - 6)} fill={color} fillOpacity={it.muted ? 0.45 : 0.9}><title>{`${it.x}: ${fmt(it.y, 1)} ${unit}`}</title></rect>)}
      <text x={5} y={H - 3} fontSize="9" fill="currentColor" fillOpacity={0.6}>{items[0]?.x}</text>
      <text x={W - 5} y={H - 3} fontSize="9" textAnchor="end" fill="currentColor" fillOpacity={0.6}>{items[items.length - 1]?.x} · {t.charts.max(fmt(max, 0), unit)}</text>
    </svg>
  );
}

export function Legend({ scale, name }: { scale: [number, number]; name: "NDVI" | "NDMI" }) {
  const { t } = useI18n();
  const g = name === "NDVI" ? "linear-gradient(90deg,#8c510a,#d8b365,#f6e8c3,#5aae61,#1b7837)" : "linear-gradient(90deg,#a6611a,#dfc27d,#f5f5f5,#80cdc1,#018571)";
  return (
    <div className="grid gap-1 text-[10.5px] text-faint">
      <div className="h-2 w-full" style={{ background: g }} />
      <div className="flex justify-between"><span>{scale[0]}</span><span>{t.charts.sameScale(name)}</span><span>{scale[1]}</span></div>
    </div>
  );
}
