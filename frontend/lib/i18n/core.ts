/**
 * Phase 6: interface language for My Land and field analysis (English, Russian, Kyrgyz).
 *
 * - Typed resources: `en` defines the shape; `ru` and `ky` must provide every key (TypeScript
 *   enforces it). Interpolated strings are functions, so parameters are typed too.
 * - Russian and Kyrgyz texts are DRAFTS written without native review (TRANSLATION_STATUS). They
 *   must be reviewed by native speakers before release; see docs/i18n/GLOSSARY.md.
 * - User data (field and farm names, notes, ids, numbers) is never translated.
 * - Numbers and dates use Intl with the locale (ru/ky: decimal comma, space grouping).
 */
export const LOCALES = ["en", "ru", "ky"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "en";
export const LOCALE_STORAGE_KEY = "dala.locale";

/** Intl locale tags. Kyrgyz data in ICU is thinner; numbers fall back sensibly. */
export const INTL_TAG: Record<Locale, string> = { en: "en-GB", ru: "ru-RU", ky: "ky-KG" };
export const LOCALE_NAME: Record<Locale, string> = { en: "English", ru: "Русский", ky: "Кыргызча" };
/** Short labels for tight phone layouts. */
export const LOCALE_SHORT: Record<Locale, string> = { en: "EN", ru: "Рус", ky: "Кыр" };

export const TRANSLATION_STATUS: Record<Locale, "source" | "draft_needs_native_review"> = {
  en: "source",
  ru: "draft_needs_native_review",
  ky: "draft_needs_native_review",
};

export function isLocale(x: unknown): x is Locale {
  return typeof x === "string" && (LOCALES as readonly string[]).includes(x);
}

/** Pick a plural form with Intl.PluralRules (ru: one/few/many/other; ky and en: one/other). */
export function plural(locale: Locale, n: number, forms: Partial<Record<Intl.LDMLPluralRule, string>> & { other: string }): string {
  const rule = new Intl.PluralRules(INTL_TAG[locale]).select(n);
  return forms[rule] ?? forms.other;
}

export function formatNumber(locale: Locale, x: number, maxDecimals = 2, minDecimals = 0): string {
  if (!Number.isFinite(x)) return "—";
  return x.toLocaleString(INTL_TAG[locale], { minimumFractionDigits: minDecimals, maximumFractionDigits: maxDecimals });
}

/**
 * Dates in the interface language. Calendar dates ("2026-04-15") are shown as that calendar day;
 * timestamps are shown in Bishkek time. Kyrgyz month names are missing from the ICU data of
 * common browsers (Chromium falls back to English), so Kyrgyz uses the numeric day.month.year
 * form used on Kyrgyz documents ("15.04.2026", "16.08.2025, 10:00").
 */
export function formatDate(locale: Locale, iso: string, opts: Intl.DateTimeFormatOptions = { dateStyle: "medium" }): string {
  const calendar = /^\d{4}-\d{2}-\d{2}$/.test(iso);
  const d = calendar ? new Date(iso + "T00:00:00Z") : new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const timeZone = calendar ? "UTC" : "Asia/Bishkek";
  if (locale === "ky") {
    const withTime = !!(opts.timeStyle || opts.hour);
    const p = new Intl.DateTimeFormat("en-GB", { timeZone, day: "2-digit", month: "2-digit", year: "numeric", ...(withTime ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23" } : {}) }).formatToParts(d);
    const g = (t: string) => p.find((x) => x.type === t)?.value ?? "";
    return `${g("day")}.${g("month")}.${g("year")}${withTime ? `, ${g("hour")}:${g("minute")}` : ""}`;
  }
  return d.toLocaleString(INTL_TAG[locale], { timeZone, ...opts });
}

/** Parse a number typed with either a decimal comma or point ("12,5" or "12.5"); null if invalid. */
export function parseLocaleNumber(s: string): number | null {
  const t = s.trim().replace(/\s/g, "").replace(",", ".");
  if (!/^-?\d+(\.\d+)?$/.test(t)) return null;
  return Number(t);
}
