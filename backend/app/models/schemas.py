"""Pydantic response models. Every payload carries a ``meta`` block that says where the
numbers come from, what period they describe, and whether they are measured, modelled,
derived, estimated, reported or forecast."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DataKind = Literal["measured", "modelled", "derived", "estimated", "reported", "forecast", "mixed"]
Availability = Literal["live", "fallback", "snapshot", "packaged", "unavailable"]


class SourceRef(BaseModel):
    name: str
    url: str | None = None


class Meta(BaseModel):
    sources: list[SourceRef]
    units: dict[str, str] = Field(default_factory=dict)
    reporting_period: str
    retrieved_at: str
    method: str
    kind: DataKind
    availability: Availability
    notes: list[str] = Field(default_factory=list)


class Metric(BaseModel):
    key: str
    label: str
    value: float | None
    unit: str
    period: str
    kind: DataKind
    detail: str = ""


class OverviewData(BaseModel):
    metrics: list[Metric]
    security_label: str
    # Always null since 2026-12-22; pages before that date read it. Remove with the other HY-01 fields.
    dry_season_streak: int | None = Field(default=None, deprecated=True)
    year_over_year: str
    latest_year: int
    data_mode: Literal["live", "fallback"]


class Overview(BaseModel):
    meta: Meta
    data: OverviewData


# ---- water ---------------------------------------------------------------------------------
class FlowRow(BaseModel):
    month: str
    flow_m3s: float
    normal_m3s: float | None
    p10_m3s: float | None
    p90_m3s: float | None
    anomaly_pct: float | None
    season: str
    days_with_data: int | None = None


class Climatology(BaseModel):
    month_num: int
    normal_m3s: float
    p10_m3s: float
    p90_m3s: float


class FlowData(BaseModel):
    rows: list[FlowRow]
    climatology: list[Climatology]
    baseline_years: tuple[int, int]
    gauge: dict


class Flow(BaseModel):
    meta: Meta
    data: FlowData


class SeasonRow(BaseModel):
    year: int
    flow_m3s: float
    anomaly_pct: float
    # Sorts the model's own numbers, not a finding about the river. Kept only for pages before 2026-12-22 (HY-01).
    classification: Literal["dry", "near normal", "wet"] = Field(deprecated=True)


class SeasonsData(BaseModel):
    rows: list[SeasonRow]
    baseline_flow_m3s: float
    dry_season_streak: int | None = Field(default=None, deprecated=True)  # always null (HY-01)
    months: list[int]
    threshold_pct: float = Field(deprecated=True)  # HY-01


class Seasons(BaseModel):
    meta: Meta
    data: SeasonsData


class ReservoirReport(BaseModel):
    date: str
    volume_bcm: float
    reported_by: str
    source_publication: str
    source_url: str
    note: str


class ReservoirData(BaseModel):
    name: str
    lat: float
    lon: float
    reports: list[ReservoirReport]
    restriction_note: str


class Reservoirs(BaseModel):
    meta: Meta
    data: ReservoirData


class CarryoverRow(BaseModel):
    year: int
    previous_summer_flow_m3s: float
    hydro_twh: float


class CarryoverData(BaseModel):
    rows: list[CarryoverRow]
    correlation: float | None
    n: int
    slope: float | None
    intercept: float | None


class Carryover(BaseModel):
    meta: Meta
    data: CarryoverData


# ---- electricity ---------------------------------------------------------------------------
class BalanceRow(BaseModel):
    year: int
    production_twh: float | None
    consumption_twh: float | None
    hydro_twh: float | None
    thermal_twh: float | None
    other_twh: float | None
    imports_twh: float | None
    exports_twh: float | None
    net_imports_twh: float | None
    domestic_gap_twh: float | None
    residual_twh: float | None
    hydro_share_pct: float | None
    coverage_pct: float | None
    population_m: float | None
    electricity_access_pct: float | None


class BalanceData(BaseModel):
    rows: list[BalanceRow]
    latest_year: int
    changes: dict[str, float]
    summary: str


class Balance(BaseModel):
    meta: Meta
    data: BalanceData


class ForecastRow(BaseModel):
    month: str
    value_twh: float
    lower_twh: float | None
    upper_twh: float | None
    period: Literal["Estimated history", "Forecast"]


class ForecastData(BaseModel):
    scenario: str
    months: int
    rows: list[ForecastRow]
    forecast_period: str
    winter_peak_twh: float
    winter_peak_month: str | None
    summer_peak_twh: float
    summer_peak_month: str | None
    next_12_months_twh: float
    range_z: float


class Forecast(BaseModel):
    meta: Meta
    data: ForecastData


class Component(BaseModel):
    key: str
    label: str
    indicator: str
    weight: int
    score: float
    explanation: str


class Rule(BaseModel):
    rule: str
    trigger: str
    value: str
    status: str


class Action(BaseModel):
    priority: str
    action: str
    evidence: str
    reason: str


class ScenarioRow(BaseModel):
    scenario: str
    forecast_demand: str
    security_index: str
    risk_level: str
    net_balance: str
    key_concern: str
    demand_multiplier: float
    hydro_multiplier: float


class RiskData(BaseModel):
    scenario: str
    score: float
    label: str
    production_coverage_pct: float
    hydro_share_pct: float
    demand_growth_pct: float
    reserve_margin_pct: float
    components: list[Component]
    rules: list[Rule]
    briefing: dict[str, str]
    actions: list[Action]
    scenarios: list[ScenarioRow]
    scenario_summary: str
    executive_summary: str
    forecast_period: str
    thresholds: dict[str, float]
    briefing_pdf_available: bool


class Risk(BaseModel):
    meta: Meta
    data: RiskData


class RegionRow(BaseModel):
    region: str
    source_label: str
    lat: float
    lon: float
    useful_supply_gwh: float
    population: int
    demand_share_pct: float
    per_capita_kwh: float
    provenance: str
    source_url: str


class RegionsData(BaseModel):
    year: int
    rows: list[RegionRow]
    total_gwh: float
    share_of_national_pct: float


class Regions(BaseModel):
    meta: Meta
    data: RegionsData


# ---- meta ----------------------------------------------------------------------------------
class SourceState(BaseModel):
    name: str
    state: str
    detail: str
    checked_at: str


class Status(BaseModel):
    api_version: str
    generated_at: str
    national_loaded_at: str
    water_loaded_at: str
    data_mode: Literal["live", "fallback"]
    sources: list[SourceState]
    periods: dict[str, str]


class SourceInfo(BaseModel):
    id: str
    name: str
    url: str
    provides: str
    licence: str
    kind: DataKind
    cadence: str


class Sources(BaseModel):
    sources: list[SourceInfo]
