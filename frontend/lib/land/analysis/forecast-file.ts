/**
 * "Save forecast file": the exact water-balance request and response of one run, for
 * scripts/pilot/pilot.py snapshot --forecast. Built on the device and saved by the browser; nothing is
 * sent. It holds no field name, note, id, boundary or point, only what the water-balance request holds.
 */
import type { AnalysisResult, WaterBalanceRequest, WaterBalanceResponse } from "./types";

/** Must equal FORECAST_EXPORT_SCHEMA in backend/app/pilot/snapshot.py (backend/tests/test_schema_contract.py). */
export const FORECAST_EXPORT_SCHEMA = "dala.forecast.export.v1";

/** Answers worth keeping; must equal FREEZABLE_STATUS in backend/app/pilot/snapshot.py (same test). */
export const FREEZABLE_STATUS: readonly string[] = ["ok", "partial_projection"];

export interface ForecastFile {
  schema: typeof FORECAST_EXPORT_SCHEMA;
  /** When the forecast arrived, by this device's clock (UTC). */
  issuedAt: string;
  request: WaterBalanceRequest;
  response: WaterBalanceResponse;
}

/** Null when there is no forecast to keep, or the result was saved before requests were kept. */
export function forecastFile(r: AnalysisResult): ForecastFile | null {
  if (r.balance.status !== "ok" || !r.balanceSent || !FREEZABLE_STATUS.includes(r.balance.data.status)) return null;
  const states = r.balance.data.initialStates;
  const st = states?.recorded ?? states?.intermediate;
  if (!st?.branches?.no_additional_irrigation?.rows?.length) return null;
  return { schema: FORECAST_EXPORT_SCHEMA, issuedAt: r.balanceSent.issuedAt, request: r.balanceSent.request, response: r.balance.data };
}

/** Crop and area tell files of different fields apart without naming the field. */
export function forecastFileName(f: ForecastFile): string {
  return `dala-forecast-${f.request.today}-${f.request.crop}-${f.request.areaHa.toFixed(2)}ha.json`;
}
