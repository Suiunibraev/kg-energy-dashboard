/**
 * Field analysis contracts (DALA Phases 2-4), mirroring backend/app/api/fields.py.
 *
 * Versioned and independent: satellite observations, history, weather, soil and the water
 * balance each succeed or fail on their own. Every number that can be missing is nullable and
 * comes with a machine-readable reason. Phase 1 `SatelliteObservation` in ../types.ts is kept for
 * compatibility; new code uses `ObservationV2`.
 */
import type { LngLat, PolygonGeometry } from "../types";

export type IndexName = "NDVI" | "NDMI";

export interface IndexStats {
  mean: number;
  variance: number;
  std_dev: number;
  median: number;
  p10: number;
  p90: number;
  min: number;
  max: number;
  pixel_count: number;
  interior_pixel_count: number;
  valid_area_m2: number;
  field_area_m2: number;
  valid_area_fraction: number;
  effective_count: number;
  interior_mean: number | null;
  interior_area_fraction: number;
  shift_spread: number | null;
}

/** One index on one scene. Resolution and quality are per index (NDVI 10 m, NDMI 20 m). */
export interface IndexResult {
  name: IndexName;
  formula: string;
  resolutionM: 10 | 20;
  scale: number;
  offset: number;
  status: "ok" | "unavailable";
  reasons: string[];
  stats: IndexStats | null;
  support: { pixelCount: number; validAreaFraction: number; interiorPixelCount: number; interiorAreaFraction: number; shiftSpread: number | null; interiorMinusAll: number | null };
  layer?: { png: string; coordinates: LngLat[]; scale: [number, number]; pixelSizeM: number; note: string };
}

export interface ObservationV2 {
  schema: "dala.observation.v2";
  sceneId: string;
  collection: string;
  provider: string;
  acquiredAt: string;
  platform: string;
  mgrsTile: string;
  processingBaseline: string | null;
  epsg: number;
  quality: {
    cloudFraction: number;
    snowFraction: number;
    waterFraction: number;
    nodataFraction: number;
    sclAreaFractions: Record<string, number>;
    cloudBufferPx20m: number;
    sclResolutionM: 20;
    maskNote: string;
  };
  flags: string[];
  indices: IndexResult[];
  algorithmVersion: string;
  indexVersion: string;
  engineVersion: string;
}

/** How many passes over the field exist in the window and how many were judged (services from 2026-12-22 on). */
export interface PassCounts { passesFound: number; passesChecked: number; allPassesChecked: boolean }
export type NoClearStatus = "no_clear_scene" | "no_clear_scene_in_checked_passes" | "clear_scene_not_measurable" | "scenes_unreadable" | "unavailable";

export interface ObservationsResponse {
  schema: "dala.observations.v2";
  fieldAreaHa: number;
  observations: ObservationV2[];
  latestUsableSceneId: string | null;
  status: "ok" | "no_scene" | NoClearStatus;
  search: { adapter: string | null; from: string; to: string; found: number; passesAnalysed: number; errors: { adapter: string; code: string }[]; notes?: { reason: string }[]; rejected?: unknown[]; truncated?: boolean; newerPassesUnread?: number } & Partial<PassCounts>;
  engineVersion: string;
}

export interface SeasonEntry {
  year: number;
  from: string;
  to: string;
  status: "ok" | "no_scene" | NoClearStatus;
  passes?: PassCounts;
  reason?: string;
  summary: Record<IndexName, { n: number; median: number | null; mad: number | null; sceneMeans: number[] }>;
}

export interface HistoryResponse {
  schema: "dala.history.v1";
  comparison: "same_land";
  comparisonNote: string;
  seasons: SeasonEntry[];
  changesVsCurrent: ({ against: number; status: string; reason?: string } & Partial<Record<IndexName, { change: number | null; current?: number; previous?: number; commonAreaFraction: number; reason?: string }>>)[];
  trend: Record<IndexName, { slopePerYear: number | null; reason?: string; n?: number }>;
  engineVersion?: string;
}

export type DayKind = "reanalysis" | "model_past" | "today_partial" | "forecast";

export interface WeatherDay {
  date: string;
  kind: DayKind;
  tmax: number | null;
  tmin: number | null;
  rh_max: number | null;
  rh_min: number | null;
  wind10: number | null;
  rs_mj: number | null;
  rain_liquid_mm: number | null;
  snow_we_mm: number | null;
  precip_mm: number | null;
  et0_provider_mm: number | null;
  et0_mm: number | null;
  et0_error: string | null;
  /** Wind at 2 m (m/s), converted once on the server from wind10 (FAO-56 eq. 47). */
  u2_ms?: number | null;
  /** ECMWF days only: model run (YYYYMMDDHH UTC), lead at the start of the day, packing uncertainty of precip. */
  run?: string | null;
  lead_start_h?: number | null;
  precip_resolution_mm?: number | null;
}

export interface WeatherResponse {
  schema: "dala.weather.v1";
  point: { lat: number; lon: number; precision: string };
  grid: {
    gridLatitude: number; gridLongitude: number; gridElevationM: number | null;
    /** ECMWF only: height the values were adjusted to, and how (lapse rate 6.5 K/km). */
    fieldElevationM?: number;
    elevationCorrection?: { applied: boolean; fieldElevationSource?: string; dzM?: number; lapseRateKPerKm?: number };
  };
  today: string;
  retrievedAt: string | null;
  /** Model run time (ISO, UTC) for ECMWF tiles; null for Open-Meteo, which does not report it. */
  issueTime: string | null;
  issueTimeNote: string;
  days: WeatherDay[];
  et0Comparison: { n: number; meanDifferenceMm?: number; meanAbsDifferenceMm?: number; maxAbsDifferenceMm?: number; note?: string };
  indicators: { p7Mm: number | null; p30Mm: number | null; cwb30Mm: number | null; windowEnd: string | null; missingDays30: number; cwbEt0?: "provider" | "dala" };
  baseline: { status: "ok" | "unavailable" | "withheld"; reason?: string;
    /** True only when the current rain and the past years come from comparable sources. Nothing is ranked without it (older
        backends and saved results do not send it). "withheld" names both sources. */
    comparable?: boolean; currentSource?: string; baselineSource?: string; years?: string; n?: number; p30Percentile?: number | null; cwb30Percentile?: number | null; cwb30PercentileReason?: string; note?: string;
    /** ERA5 baseline (ECMWF weather): P - ET0 over the window at the grid cell's height, the value ranked by cwb30Percentile. */
    cwb30CompareMm?: number | null; percentileReason?: string; source?: string; attribution?: string; fallbackFrom?: { source: "era5"; reason: string };
    /** Licence of the baseline data, a link to it and (ERA5) the dataset citation. */
    licence?: string; licenceUrl?: string; citation?: string };
  notice: { level: "dry_period"; text: string; percentile: number; n: number } | null;
  flags: string[];
  source: { name: string; url: string; licence: string; attribution?: string; elevationAttribution?: string };
  /** Present when the preferred source (ECMWF tiles) was unavailable and Open-Meteo answered instead. */
  fallbackFrom?: { source: "ecmwf"; reason: string };
}

export interface SoilLayerIn { topM: number; bottomM: number; thetaFc: number; thetaWp: number }

/** One SoilGrids depth as mapped: theta (m3/m3, fine earth) and stone fraction by statistic. */
export type SoilStat = Partial<Record<"mean" | "Q0.05" | "Q0.95", number | null>>;
export interface SoilRow { top_m: number; bottom_m: number; wv0033?: SoilStat; wv1500?: SoilStat; cfvo?: SoilStat }

/** Low, middle and high map value of one layer, as the ranges need them. */
export interface SoilMapLayerIn { topM: number; bottomM: number; fc: number[]; wp: number[]; stones: number[] }

export interface SoilResponse {
  schema: "dala.soil.v1";
  rows?: SoilRow[];
  layers: Record<"fc33" | "fc10", SoilLayerIn[] | { error: string }>;
  default: "fc33";
  source: { name: string; url: string; licence: string; resolutionM: number };
  caveats: string[];
}

export interface BalanceRow {
  date: string;
  kind: string;
  d_start: number;
  rain_liquid: number;
  runoff: number;
  irrigation_net: number;
  deep_percolation: number;
  taw: number;
  raw: number;
  ks: number;
  kc: number;
  et0: number;
  etc_potential: number;
  eta: number;
  unmet: number;
  d_end: number;
  snow_we: number;
  residual: number;
  flags: string[];
}

export interface BranchTotals {
  potentialEtcMm: number;
  actualEtaMm: number;
  unmetMm: number;
  netIrrigationMm: number;
  grossIrrigationMm: number | null;
  grossVolumeM3: number | null;
  pumpHours: number | null;
  stressDays: number;
  minKs: number | null;
  maxAbsResidualMm: number;
  endDepletionMm?: number | null;
  additionalNetMm?: number;
  recordedTodayNetMm?: number;
  deepPercolationMm?: number;
  /** Water still to apply (scenario events only). Volume and hours "to apply" come from here. */
  additional?: WaterAmount;
  /** Water already recorded for today (not to apply again). */
  recordedToday?: WaterAmount;
  /** additional + recordedToday. */
  total?: WaterAmount;
}

export interface WaterAmount {
  netMm: number;
  grossMm: number | null;
  volumeM3: number | null;
  pumpHours: number | null;
}

export interface DeliveryDay {
  date: string;
  recordedNetMm: number;
  additionalNetMm: number;
  totalNetMm: number;
  pumpHours: number;
  capacityNetMm: number;
  remainingBeforeNetMm: number;
  fits: boolean;
}

export interface ExcludedEvent {
  date: string;
  netMm: number;
  reason: "after_season_end" | "no_weather_for_date" | string;
  seasonEnd?: string;
}

export interface Branch {
  rows: BalanceRow[];
  firstRawCrossing: string | null;
  totals: BranchTotals;
  events: Record<string, number>;
  feasibleWithoutStress: boolean | null;
  deliveryFeasible?: boolean | null;
  deliveryIssues?: { date: string; issue: string; [k: string]: unknown }[];
  /** Which limits were actually checked: per_event_limit, rotation_days, daily_pump_hours. */
  deliveryChecks?: string[];
  deliveryByDate?: DeliveryDay[];
  deliveryAssumptions?: string[];
  dailyCapacityNetMm?: number | null;
  /** Submitted events that were not simulated (after the crop season, or no weather for that day). */
  excludedEvents?: ExcludedEvent[];
  comparisonComplete?: boolean;
  kind?: "baseline" | "benchmark_rule" | "user_schedule";
  ifForecastRainFails?: { stressDays: number; endDepletionMm: number | null; minKs: number | null; note: string } | null;
}

export interface InitialState {
  initialDepletionMm: number;
  initialDate?: string;
  initialTawMm?: number;
  replay: BalanceRow[];
  /** null when history has a gap: the current state is unknown. */
  currentDepletionMm: number | null;
  currentTawMm: number | null;
  currentRawMm: number | null;
  lastReliableStateDate?: string | null;
  branches: Record<string, Branch>;
}

export interface BalanceQuality {
  historyComplete: boolean;
  missingHistoryDates: string[];
  missingHistoryCount: number;
  firstMissingHistoryDate: string | null;
  projectionDaysExpected: number;
  projectionDaysCovered: number;
  missingProjectionDates: string[];
  horizonDays: number;
  projectionStart: string;
  projectionEnd: string | null;
  todayIsPartial: boolean;
  recommendationWithheld: boolean;
  reasons: string[];
}

export interface SensitivityItem { input: string; measurement: string; spread: number | null; lowRatio: number | null; highRatio: number | null; lowCrossingDay: number | null; highCrossingDay: number | null; notes?: string[] }

export interface Spread { low: number; best: number; high: number }

/**
 * How far the date and amount move when the inputs vary (backend ranges.py). Not accuracy and not calibrated.
 * A date of null means "not within the projected days".
 */
export interface IrrigationRanges {
  schema: "dala.ranges.v1";
  status: "ok" | "unavailable";
  reason?: string;
  runs?: number;
  shortage?: { verdict: "none_in_window" | "open_ended" | "between" | "one_day" | "cannot_tell"; earliest: string | null; latest: string | null; best: string | null; days: number; lean: "earlier" | "later" | null; likelyToday: boolean };
  refill?: { date: string; netMm: Spread; volumeM3: Spread | null; moreThanOneDay: "yes" | "maybe" | "no"; afterRecovery: boolean } | null;
  basis?: { percentiles: number[]; calibrated: boolean; soil: "map" | "own" };
}

export interface WaterBalanceResponse {
  schema: "dala.waterbalance.v2";
  status: "ok" | "out_of_season" | "incomplete_history" | "partial_projection";
  quality?: BalanceQuality;
  window?: { start: string; today: string; horizonEnd: string; seasonEnd: string };
  reason?: string;
  crop?: { key: string; label: string; kcIni: number; kcMid: number; kcEnd: number; pTable: number; stages: number[]; sources: string[]; notes: string[]; provisional: boolean };
  initialStates?: Record<string, InitialState>;
  singlePrescriptionAllowed?: boolean;
  rainFed?: boolean;
  flags: string[];
  assumptions?: Record<string, unknown>;
  sensitivity?: { status: "ok" | "partial" | "unavailable"; reason?: string; ranked: SensitivityItem[]; skipped: { input: string; side: string; reason: string }[]; parameterization?: string };
  /** Present only when asked for, and only from a backend that knows the option. */
  ranges?: IrrigationRanges;
  engineVersion?: string;
}

/** Model crops with FAO-56 parameters on the backend. */
export const MODEL_CROPS = ["maize", "potato", "spring_wheat"] as const;
export type ModelCrop = (typeof MODEL_CROPS)[number];
export const MODEL_CROP_LABEL: Record<ModelCrop, string> = { maize: "Maize (grain)", potato: "Potato", spring_wheat: "Spring wheat" };

/** Grower inputs kept on this device only, per field. */
export interface AnalysisInputs {
  version: 1;
  modelCrop: ModelCrop | null;
  plantingDate: string | null;
  stageOverride: "initial" | "development" | "mid" | "late" | null;
  soilSource: "soilgrids" | "manual";
  manualSoil: { thetaFc: number; thetaWp: number; depthM: number } | null;
  rootDepthMaxM: number | null;
  initial: { kind: "unknown" } | { kind: "depletion"; date: string; depletionMm: number };
  /** A row whose depth is still null is on the screen only: it is not stored, sent or counted. */
  irrigationLog: { date: string; netMm: number | null }[];
  rainLog: { date: string; mm: number }[];
  efficiency: number | null;
  flowLps: number | null;
  rainFed: boolean;
  runoffFraction: number;
  candidate: { date: string; netMm: number } | null;
  satelliteFrom: string | null;
  satelliteTo: string | null;
  /**
   * Low-bandwidth mode (Phase 6). No pixel maps, no earlier-season comparison and no sensitivity
   * ranking: the numbers that are shown are the same as in the full analysis. Absent = off, so
   * records stored before this option keep their hash.
   */
  dataSaver?: boolean;
}

/** Body of POST /water-balance, as built by waterBalanceRequest(), with the ranges option when it was sent. */
export type WaterBalanceRequest = ReturnType<typeof import("./payload").waterBalanceRequest> & { ranges?: { soilMap: SoilMapLayerIn[] | null } };

export interface AnalysisResult {
  fieldId: string;
  inputsHash: string;
  createdAt: string;
  /** What this result was computed from; with it an older result can still be shown, marked with its date. */
  inputs?: AnalysisInputs;
  observations: Section<ObservationsResponse>;
  history: Section<HistoryResponse>;
  weather: Section<WeatherResponse>;
  soil: Section<SoilResponse>;
  balance: Section<WaterBalanceResponse>;
  /** The exact water-balance request and when its answer arrived, for "Save forecast file". Absent in results saved before this was added. */
  balanceSent?: { issuedAt: string; request: WaterBalanceRequest };
}

export type Section<T> = { status: "ok"; data: T } | { status: "error"; code: string; message: string } | { status: "skipped"; reason: string };

export interface ObservationRequest { schema: "dala.analysis.request.v1"; boundary: PolygonGeometry; from: string; to: string; maxScenes: number; layers: boolean }
