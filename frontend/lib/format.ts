export const fmt = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** Signed, never "-0". */
export const signed = (v: number | null | undefined, digits = 0) => {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const r = Number(v.toFixed(digits));
  if (r === 0) return (0).toFixed(digits);
  return (r > 0 ? "+" : "−") + Math.abs(r).toFixed(digits);
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const monthLabel = (ym: string) => {
  const [y, m] = ym.split("-");
  return `${MONTHS[Number(m) - 1]} ${y}`;
};
export const MONTH_NAMES = MONTHS;

export const timeAgo = (iso: string) => {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return iso;
  const s = Math.round((Date.now() - t) / 1000);
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
};

export const toneFor = (anomaly: number | null | undefined, threshold = 20) =>
  anomaly === null || anomaly === undefined ? "var(--color-muted)" : anomaly < -threshold ? "var(--color-crit)" : anomaly > threshold ? "var(--color-water)" : "var(--color-muted)";

export const scoreTone = (score: number) => (score >= 75 ? "var(--color-hydro)" : score >= 50 ? "var(--color-warn)" : "var(--color-crit)");
