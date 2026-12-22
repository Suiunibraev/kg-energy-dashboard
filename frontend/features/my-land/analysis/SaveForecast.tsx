"use client";

import { useI18n } from "@/lib/i18n";
import { forecastFile, forecastFileName } from "@/lib/land/analysis/forecast-file";
import type { AnalysisResult } from "@/lib/land/analysis/types";
import { downloadText } from "@/lib/land/geojson";
import { ActionButton } from "../parts";

/** Saves the forecast and the exact numbers sent for it, so a field trial can later compare it with measurements. */
export function SaveForecast({ r }: { r: AnalysisResult }) {
  const { t } = useI18n();
  const file = forecastFile(r);
  if (!file) return null;
  return (
    <details className="border-t border-line pt-2 text-[12px]">
      <summary className="cursor-pointer text-muted hover:text-fg">{t.forecastFile.title}</summary>
      <div className="mt-2 grid justify-items-start gap-2">
        <p className="text-muted">{t.forecastFile.note}</p>
        <ActionButton onClick={() => downloadText(forecastFileName(file), JSON.stringify(file), "application/json")}>{t.forecastFile.button}</ActionButton>
      </div>
    </details>
  );
}
