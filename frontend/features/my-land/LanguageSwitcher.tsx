"use client";

import { Languages } from "lucide-react";
import { useId } from "react";
import { LOCALE_NAME, LOCALE_SHORT, LOCALES, setLocale, TRANSLATION_STATUS, useI18n, type Locale } from "@/lib/i18n";

/**
 * Interface language picker. A native <select> so it works with keyboard, touch and screen
 * readers without custom key handling. The choice is kept on this device (localStorage) and is
 * never sent anywhere. Russian and Kyrgyz are marked as drafts until a native speaker reviews them.
 */
export function LanguageSwitcher({ className = "", compact = false }: { className?: string; compact?: boolean }) {
  const { t, locale } = useI18n();
  const id = useId();
  const draft = TRANSLATION_STATUS[locale] !== "source";
  return (
    <div className={`flex shrink-0 items-center gap-1 ${className}`}>
      <label htmlFor={id} className="sr-only">{t.common.language}</label>
      <Languages size={13} className="text-faint" aria-hidden />
      <select
        id={id}
        data-testid="language-switcher"
        value={locale}
        onChange={(e) => setLocale(e.target.value as Locale)}
        className="land-input !h-7 !w-auto !py-0 !pl-1.5 !pr-1 text-[11.5px]"
        aria-describedby={draft && !compact ? `${id}-draft` : undefined}
        title={draft ? t.common.draftTranslation : undefined}
      >
        {LOCALES.map((l) => (
          <option key={l} value={l} lang={l} label={compact ? LOCALE_SHORT[l] : LOCALE_NAME[l]}>{compact ? LOCALE_SHORT[l] : LOCALE_NAME[l]}</option>
        ))}
      </select>
      {draft && !compact && (
        <span id={`${id}-draft`} className="chip !px-1 !text-[9px]" title={t.common.draftTranslation}>
          <span aria-hidden>{t.common.draft}</span>
          <span className="sr-only">{t.common.draftTranslation}</span>
        </span>
      )}
    </div>
  );
}
