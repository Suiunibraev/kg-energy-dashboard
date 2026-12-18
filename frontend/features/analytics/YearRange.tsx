"use client";

import { store, useApp } from "@/lib/store";

export function YearRange({ min, max }: { min: number; max: number }) {
  const range = useApp((s) => s.yearRange) ?? [min, max];
  const [a, b] = [Math.max(min, range[0]), Math.min(max, range[1])];
  const set = (lo: number, hi: number) => store.set({ yearRange: lo <= min && hi >= max ? null : [lo, hi] });
  return (
    <div className="flex items-center gap-3">
      <span className="t-label !text-[9.5px]">Years</span>
      <span className="t-num w-9 text-[12px]">{a}</span>
      <div className="relative h-5 w-40">
        <div className="absolute top-1/2 h-px w-full bg-line-strong" />
        <div className="absolute top-1/2 h-px bg-fg" style={{ left: `${((a - min) / (max - min)) * 100}%`, right: `${100 - ((b - min) / (max - min)) * 100}%` }} />
        <input aria-label="Start year" type="range" className="range pointer-events-none absolute inset-0 w-full bg-transparent [&::-webkit-slider-thumb]:pointer-events-auto [&::-moz-range-thumb]:pointer-events-auto" style={{ background: "transparent" }} min={min} max={max} value={a} onChange={(e) => set(Math.min(Number(e.target.value), b - 1), b)} />
        <input aria-label="End year" type="range" className="range pointer-events-none absolute inset-0 w-full bg-transparent [&::-webkit-slider-thumb]:pointer-events-auto [&::-moz-range-thumb]:pointer-events-auto" style={{ background: "transparent" }} min={min} max={max} value={b} onChange={(e) => set(a, Math.max(Number(e.target.value), a + 1))} />
      </div>
      <span className="t-num w-9 text-[12px]">{b}</span>
    </div>
  );
}
