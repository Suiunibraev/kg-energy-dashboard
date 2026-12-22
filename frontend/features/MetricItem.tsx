"use client";

import type { Metric } from "@/lib/types";
import { KindBadge, Num } from "@/components/ui";
import { scoreTone } from "@/lib/format";

const digits: Record<string, number> = { season_deviation: 0, latest_month_flow: 0, domestic_coverage: 0, net_imports: 1, security_score: 0 };
const short: Record<string, string> = {
  season_deviation: "Modelled season flow",
  latest_month_flow: "Modelled monthly flow",
  domestic_coverage: "Made at home",
  net_imports: "Net imports",
  security_score: "Security score",
};

export function metricColor(m: Metric) {
  if (m.key === "security_score" && m.value !== null) return scoreTone(m.value);
  if (m.key === "season_deviation" || m.key === "latest_month_flow") return "var(--color-water)"; // no red or blue by size: HY-01
  if (m.key === "net_imports") return (m.value ?? 0) > 0 ? "var(--color-warn)" : "var(--color-hydro)";
  return "var(--color-fg)";
}

/** One headline number. The same data-flip-id is used in every view so it can travel between layouts. */
export function MetricItem({ m, size = "md", showKind = false, className = "" }: { m: Metric; size?: "sm" | "md" | "lg"; showKind?: boolean; className?: string }) {
  const signed = m.key === "season_deviation" || m.key === "latest_month_flow";
  const fs = size === "lg" ? "text-[44px] md:text-[56px]" : size === "md" ? "text-[30px] md:text-[36px]" : "text-[22px]";
  return (
    <div data-flip-id={`m-${m.key}`} className={`min-w-0 ${className}`} title={m.detail}>
      <div className="flex items-center gap-2">
        <span className="h-[5px] w-[5px] shrink-0" style={{ background: metricColor(m) }} />
        <span className="t-label truncate">{size === "lg" ? m.label : short[m.key] ?? m.label}</span>
      </div>
      <div className={`mt-1.5 flex items-baseline gap-1 font-light ${fs}`}>
        <Num value={m.value} digits={digits[m.key] ?? 1} signed={signed} className="leading-none" />
        <span className="text-[13px] text-muted">{m.unit === "/100" ? "/100" : m.unit}</span>
      </div>
      <div className="mt-1.5 flex items-center gap-2">
        <span className="t-num text-[11px] text-muted">{m.period}</span>
        {showKind && <KindBadge kind={m.kind} />}
      </div>
    </div>
  );
}
