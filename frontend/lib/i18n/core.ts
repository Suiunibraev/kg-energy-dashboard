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

/**
 * Number formats. Kyrgyz uses the Russian pattern (decimal comma, space groups): Chromium ships no
 * Kyrgyz number data and falls back to "12.5", which a Kyrgyz reader would take for another number
 * (found 2026-12-19; same choice as lib/land/format.ts).
 */
export const NUMBER_TAG: Record<Locale, string> = { en: "en-GB", ru: "ru-RU", ky: "ru-RU" };

export function formatNumber(locale: Locale, x: number, maxDecimals = 2, minDecimals = 0): string {
  if (!Number.isFinite(x)) return "—";
  return x.toLocaleString(NUMBER_TAG[locale], { minimumFractionDigits: minDecimals, maximumFractionDigits: maxDecimals });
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

/**
 * Parse a number typed or pasted by a grower; null when it is malformed or ambiguous.
 *
 * Accepted (an optional leading minus):
 *  - plain digits with one decimal separator, point or comma: "12.5", "12,5", "0,300";
 *  - digit groups of three separated by a space, no-break space (U+00A0), narrow no-break space
 *    (U+202F) or thin space, as Russian and Kyrgyz write them: "1 234,5", "1 234.5";
 *  - in English (or with no locale), comma groups with a decimal point: "1,234.56" (what
 *    formatNumber("en", ...) shows).
 * Rejected: malformed groups ("1 2", "1 2,3 4", "12,34,5"), mixed separators, exponents, "NaN",
 * "Infinity", non-finite results, and "1,234" in English or with no locale, because it could mean
 * 1234 or 1.234. In Russian and Kyrgyz a comma is always the decimal separator, so "1,234" is 1.234.
 */
export function parseLocaleNumber(s: string, locale?: Locale): number | null {
  let t = s.trim();
  if (!t) return null;
  let sign = "";
  if (t[0] === "-" || t[0] === "\u2212") {
    sign = "-";
    t = t.slice(1);
  }
  const SP = "[ \u00A0\u202F\u2009]";
  let norm: string | null = null;
  let m: RegExpExecArray | null;
  if ((m = /^(\d+)(?:([.,])(\d+))?$/.exec(t))) {
    const [, int, sep, frac] = m;
    if (!sep) norm = int;
    else if (sep === "." ) norm = `${int}.${frac}`;
    else if (frac.length === 3 && int[0] !== "0" && int.length <= 3 && locale !== "ru" && locale !== "ky") return null; // "1,234": ambiguous
    else norm = `${int}.${frac}`;
  } else if ((m = new RegExp(`^(\\d{1,3}(?:${SP}\\d{3})+)(?:([.,])(\\d+))?$`).exec(t))) {
    norm = m[1].replace(new RegExp(SP, "g"), "") + (m[3] ? `.${m[3]}` : "");
  } else if (locale !== "ru" && locale !== "ky" && (m = /^(\d{1,3}(?:,\d{3})+)(?:\.(\d+))?$/.exec(t))) {
    norm = m[1].replaceAll(",", "") + (m[2] ? `.${m[2]}` : "");
  }
  if (norm === null) return null;
  const n = Number(sign + norm);
  return Number.isFinite(n) ? n : null;
}

/** The text a number input shows for a stored value: no grouping, no exponent, local decimal sign. */
export function inputText(locale: Locale, v: number): string {
  const t = v.toLocaleString("en-US", { useGrouping: false, maximumFractionDigits: 20 });
  return locale === "en" ? t : t.replace(".", ",");
}
