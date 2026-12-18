// Mirrors backend/app/models/schemas.py
export type DataKind = "measured" | "modelled" | "derived" | "estimated" | "reported" | "forecast" | "mixed" | "illustrative";
export type Availability = "live" | "fallback" | "snapshot" | "packaged" | "unavailable";

export interface SourceRef { name: string; url?: string | null }
export interface Meta {
  sources: SourceRef[];
  units: Record<string, string>;
  reporting_period: string;
  retrieved_at: string;
  method: string;
  kind: DataKind;
  availability: Availability;
  notes: string[];
}
export interface Envelope<T> { meta: Meta; data: T }

export interface Metric { key: string; label: string; value: number | null; unit: string; period: string; kind: DataKind; detail: string }
export interface OverviewData { metrics: Metric[]; security_label: string; dry_season_streak: number | null; year_over_year: string; latest_year: number; data_mode: "live" | "fallback" }

export interface FlowRow { month: string; flow_m3s: number; normal_m3s: number | null; p10_m3s: number | null; p90_m3s: number | null; anomaly_pct: number | null; season: string; days_with_data: number | null }
export interface FlowData { rows: FlowRow[]; climatology: { month_num: number; normal_m3s: number; p10_m3s: number; p90_m3s: number }[]; baseline_years: [number, number]; gauge: { lat: number; lon: number; label: string } }
export interface SeasonRow { year: number; flow_m3s: number; anomaly_pct: number; classification: "dry" | "near normal" | "wet" }
export interface SeasonsData { rows: SeasonRow[]; baseline_flow_m3s: number; dry_season_streak: number; months: number[]; threshold_pct: number }
export interface ReservoirReport { date: string; volume_bcm: number; reported_by: string; source_publication: string; source_url: string; note: string }
export interface ReservoirData { name: string; lat: number; lon: number; reports: ReservoirReport[]; restriction_note: string }
export interface CarryoverData { rows: { year: number; previous_summer_flow_m3s: number; hydro_twh: number }[]; correlation: number | null; n: number; slope: number | null; intercept: number | null }

export interface BalanceRow { year: number; production_twh: number | null; consumption_twh: number | null; hydro_twh: number | null; thermal_twh: number | null; other_twh: number | null; imports_twh: number | null; exports_twh: number | null; net_imports_twh: number | null; domestic_gap_twh: number | null; residual_twh: number | null; hydro_share_pct: number | null; coverage_pct: number | null; population_m: number | null; electricity_access_pct: number | null }
export interface BalanceData { rows: BalanceRow[]; latest_year: number; changes: Record<string, number>; summary: string }
export interface ForecastRow { month: string; value_twh: number; lower_twh: number | null; upper_twh: number | null; period: "Estimated history" | "Forecast" }
export interface ForecastData { scenario: string; months: number; rows: ForecastRow[]; forecast_period: string; winter_peak_twh: number; winter_peak_month: string | null; summer_peak_twh: number; summer_peak_month: string | null; next_12_months_twh: number; range_z: number }
export interface Component { key: string; label: string; indicator: string; weight: number; score: number; explanation: string }
export interface RiskData {
  scenario: string; score: number; label: string; production_coverage_pct: number; hydro_share_pct: number; demand_growth_pct: number; reserve_margin_pct: number;
  components: Component[]; rules: { rule: string; trigger: string; value: string; status: string }[]; briefing: Record<string, string>;
  actions: { priority: string; action: string; evidence: string; reason: string }[];
  scenarios: { scenario: string; forecast_demand: string; security_index: string; risk_level: string; net_balance: string; key_concern: string; demand_multiplier: number; hydro_multiplier: number }[];
  scenario_summary: string; executive_summary: string; forecast_period: string; thresholds: Record<string, number>; briefing_pdf_available: boolean;
}
export interface RegionRow { region: string; source_label: string; lat: number; lon: number; useful_supply_gwh: number; population: number; demand_share_pct: number; per_capita_kwh: number; provenance: string; source_url: string }
export interface RegionsData { year: number; rows: RegionRow[]; total_gwh: number; share_of_national_pct: number }

export interface Plant { id: string; name: string; source_name: string; capacity_mw: number; fuel: string; lat: number; lon: number; on_naryn: boolean }
export interface Geography { plants: Plant[]; plants_source: { name: string; url: string; licence: string }; gauge: { lat: number; lon: number; name: string }; toktogul: { name: string; latest_volume_bcm: number | null; latest_date: string | null } }

export interface Status { api_version: string; generated_at: string; national_loaded_at: string; water_loaded_at: string; data_mode: "live" | "fallback"; sources: { name: string; state: string; detail: string; checked_at: string }[]; periods: Record<string, string> }
export interface SourceInfo { id: string; name: string; url: string; provides: string; licence: string; kind: DataKind; cadence: string }

export type Scenario = "Dry year" | "Normal year" | "Wet year";
export const SCENARIOS: Scenario[] = ["Dry year", "Normal year", "Wet year"];
