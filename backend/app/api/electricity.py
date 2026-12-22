from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from app.api.common import ESEP, OWID, STAT_KG, WORLD_BANK, check_scenario, forecast_period, meta, national_availability, num
from app.calculations import (
    ASSESSMENT_WINDOW_MONTHS,
    MODERATE_RISK_THRESHOLD,
    POLICY_RULES,
    RANGE_Z,
    SCENARIOS,
    SECURE_THRESHOLD,
    build_ministry_briefing_pdf,
    calculate_security_index,
    evaluate_policy_rules,
    executive_summary,
    peak_demand_summary,
    recommended_actions,
    scenario_impact_analysis,
    security_index_breakdown,
    situation_briefing,
    time_intelligence,
    year_over_year_summary,
)
from app.models.schemas import (
    Action,
    Balance,
    BalanceData,
    BalanceRow,
    Component,
    Forecast,
    ForecastData,
    ForecastRow,
    RegionRow,
    Regions,
    RegionsData,
    Risk,
    RiskData,
    Rule,
    ScenarioRow,
)
from app.services import datasets
from app.services.datasets import iso

router = APIRouter(prefix="/electricity", tags=["electricity"])

COMPONENT_LABELS = {
    "Balance Score": ("balance", "Making enough at home"),
    "Hydropower Risk Score": ("hydro", "Reliance on hydropower"),
    "Demand Growth Score": ("growth", "How fast demand is growing"),
    "Reserve Margin Score": ("reserve", "Cushion for the next 12 months"),
}


@router.get("/balance", response_model=Balance)
def balance() -> Balance:
    nb = datasets.national_bundle()
    n = nb.national
    _, changes = time_intelligence(n)
    rows = []
    for r in n.itertuples():
        other = None
        if pd.notna(r.production_twh) and pd.notna(r.hydro_twh) and pd.notna(r.thermal_twh):
            other = r.production_twh - r.hydro_twh - r.thermal_twh
        rows.append(
            BalanceRow(
                year=int(r.year),
                production_twh=num(r.production_twh),
                consumption_twh=num(r.consumption_twh),
                hydro_twh=num(r.hydro_twh),
                thermal_twh=num(r.thermal_twh),
                other_twh=num(other),
                imports_twh=num(r.imports_twh),
                exports_twh=num(r.exports_twh),
                net_imports_twh=num(r.net_imports_twh),
                domestic_gap_twh=num(r.domestic_gap_twh),
                residual_twh=num(r.net_balance_twh),
                hydro_share_pct=num(r.hydro_share_pct, 3),
                coverage_pct=num(r.production_twh / r.consumption_twh * 100 if r.consumption_twh else None, 3),
                population_m=num(r.population_m),
                electricity_access_pct=num(r.electricity_access_pct, 3),
            )
        )
    latest_year = int(n["year"].max())
    return Balance(
        meta=meta(
            sources=[OWID, WORLD_BANK],
            units={"energy": "TWh", "share": "%", "population": "million"},
            reporting_period=f"{int(n['year'].min())}–{latest_year}, annual",
            retrieved_at=iso(nb.loaded_at),
            method="OWID electricity generation, demand, hydro, fossil and net imports for KGZ. Net imports are split into "
            "imports (positive part) and exports (negative part). Gaps are linearly interpolated. "
            "Residual = production + imports − consumption − exports. 'Other' = production − hydro − fossil (derived).",
            kind="measured",
            availability=national_availability(nb.statuses),
        ),
        data=BalanceData(rows=rows, latest_year=latest_year, changes=changes, summary=year_over_year_summary(changes)),
    )


@router.get("/forecast", response_model=Forecast)
def forecast(scenario: str = Query("Normal year"), months: int = Query(18, ge=1, le=60)) -> Forecast:
    check_scenario(scenario)
    nb = datasets.national_bundle()
    f = datasets.forecast(scenario, months)
    future = f[f["period"].eq("Forecast")]
    # Shown beside the 12-month total, so the busiest months come from the same 12 months.
    peaks = peak_demand_summary(future.head(ASSESSMENT_WINDOW_MONTHS))
    latest_year = int(nb.national["year"].max())
    return Forecast(
        meta=meta(
            sources=[OWID],
            units={"energy": "TWh per month"},
            reporting_period=forecast_period(f),
            retrieved_at=iso(nb.loaded_at),
            method="Annual totals spread across months with fixed winter-heavy weights (estimated history), then "
            "Holt-Winters exponential smoothing (additive trend, multiplicative 12-month season), times the scenario "
            f"demand multiplier. Range = forecast ± {RANGE_Z} × residual standard deviation (illustrative, not a probability).",
            kind="forecast",
            availability=national_availability(nb.statuses),
            notes=[
                "Past months are estimated from annual totals, not measured monthly demand.",
                f"The model starts after {latest_year}; months that have already passed are dropped.",
            ],
        ),
        data=ForecastData(
            scenario=scenario,
            months=months,
            rows=[
                ForecastRow(
                    month=f"{r.date:%Y-%m}",
                    value_twh=num(r.forecast_twh, 4),
                    lower_twh=num(r.lower_twh, 4),
                    upper_twh=num(r.upper_twh, 4),
                    period=r.period,
                )
                for r in f.itertuples()
            ],
            forecast_period=forecast_period(f),
            winter_peak_twh=float(peaks["winter_peak_twh"]),
            winter_peak_month=f"{peaks['winter_peak_date']:%Y-%m}" if pd.notna(peaks["winter_peak_date"]) else None,
            summer_peak_twh=float(peaks["summer_peak_twh"]),
            summer_peak_month=f"{peaks['summer_peak_date']:%Y-%m}" if pd.notna(peaks["summer_peak_date"]) else None,
            next_12_months_twh=num(future.head(ASSESSMENT_WINDOW_MONTHS)["forecast_twh"].sum(), 3),
            range_z=RANGE_Z,
        ),
    )


def _risk_inputs(scenario: str):
    nb = datasets.national_bundle()
    national = nb.national
    f = datasets.forecast(scenario, ASSESSMENT_WINDOW_MONTHS)
    security = calculate_security_index(national, f)
    breakdown = security_index_breakdown(national, f)
    rules = evaluate_policy_rules(national, security)
    _, changes = time_intelligence(national)
    briefing = situation_briefing(security, rules, changes)
    peaks = peak_demand_summary(f)
    actions = recommended_actions(national, rules, peaks, security)
    summary = executive_summary(national, f, scenario, security)
    outputs = {name: datasets.forecast(name, ASSESSMENT_WINDOW_MONTHS) for name in SCENARIOS}
    impacts, impact_summary = scenario_impact_analysis(national, outputs)
    return nb, f, security, breakdown, rules, changes, briefing, actions, summary, impacts, impact_summary


@router.get("/risk", response_model=Risk)
def risk(scenario: str = Query("Normal year")) -> Risk:
    check_scenario(scenario)
    nb, f, security, breakdown, rules, changes, briefing, actions, summary, impacts, impact_summary = _risk_inputs(scenario)
    mode = national_availability(nb.statuses)
    latest_year = int(nb.national["year"].max())
    return Risk(
        meta=meta(
            sources=[OWID],
            units={"score": "points out of 100"},
            reporting_period=forecast_period(f),
            retrieved_at=iso(nb.loaded_at),
            method=f"Energy Security Index: four weighted parts (35/20/20/25) using {latest_year} production and a "
            "12-month demand forecast starting this month. Weights are planning assumptions, not an official method.",
            kind="derived",
            availability=mode,
        ),
        data=RiskData(
            scenario=scenario,
            score=float(security["score"]),
            label=str(security["label"]),
            production_coverage_pct=float(security["production_coverage_pct"]),
            hydro_share_pct=float(security["hydro_share_pct"]),
            demand_growth_pct=float(security["demand_growth_pct"]),
            reserve_margin_pct=float(security["reserve_margin_pct"]),
            components=[
                Component(
                    key=COMPONENT_LABELS[c["Component"]][0],
                    label=COMPONENT_LABELS[c["Component"]][1],
                    indicator=c["Current indicator"],
                    weight=int(c["weight"]),
                    score=round(float(c["score"]), 3),
                    explanation=c["explanation"],
                )
                for _, c in breakdown.iterrows()
            ],
            rules=[Rule(rule=r["Policy rule"], trigger=r["Trigger"], value=r["Current value"], status=r["Status"]) for _, r in rules.iterrows()],
            briefing=briefing,
            actions=[
                Action(priority=a["Priority"], action=a["Recommended action"], evidence=a["Trigger / evidence"], reason=a["Reason"])
                for _, a in actions.iterrows()
            ],
            scenarios=[
                ScenarioRow(
                    scenario=s["Scenario"],
                    forecast_demand=s["Forecast demand"],
                    security_index=s["Security Index"],
                    risk_level=s["Risk level"],
                    net_balance=s["Net balance estimate"],
                    key_concern=s["Key concern"],
                    demand_multiplier=SCENARIOS[s["Scenario"]]["demand_multiplier"],
                    hydro_multiplier=SCENARIOS[s["Scenario"]]["hydro_multiplier"],
                )
                for _, s in impacts.iterrows()
            ],
            scenario_summary=impact_summary,
            executive_summary=summary,
            forecast_period=forecast_period(f),
            thresholds={"secure": SECURE_THRESHOLD, "moderate": MODERATE_RISK_THRESHOLD, **POLICY_RULES},
            briefing_pdf_available=mode == "live",
        ),
    )


@router.get("/briefing.pdf", response_class=Response)
def briefing_pdf(scenario: str = Query("Normal year")) -> Response:
    check_scenario(scenario)
    nb, f, security, breakdown, rules, changes, briefing, actions, summary, impacts, impact_summary = _risk_inputs(scenario)
    if national_availability(nb.statuses) != "live":
        raise HTTPException(status_code=503, detail="The briefing is turned off while backup national data is in use.")
    latest = nb.national.sort_values("year").iloc[-1]
    pdf = build_ministry_briefing_pdf(
        latest, security, briefing, summary, actions, rules, impacts, impact_summary, breakdown, changes, year_over_year_summary(changes)
    )
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="kyrgyzstan_energy_situation_briefing.pdf"'},
    )


@router.get("/regions", response_model=Regions)
def regions() -> Regions:
    nb = datasets.national_bundle()
    r = nb.regional
    year = int(r["year"].max())
    return Regions(
        meta=meta(
            sources=[ESEP, STAT_KG, OWID],
            units={"supply": "GWh", "per_capita": "kWh per person", "share": "% of national consumption"},
            reporting_period=str(year),
            retrieved_at=iso(nb.loaded_at),
            method="Useful supply is official (thousand kWh converted to GWh). Per person = supply ÷ 1 Jan 2025 population "
            "mapped to the distribution area. Share = supply ÷ national consumption in the same year. Both derived.",
            kind="mixed",
            availability="packaged",
            notes=[
                "Distribution areas (ПЭС) are network areas, not exact oblast borders. Osh combines Osh oblast and Osh city.",
                "Regional production, losses, balance and risk are not published, so they are not estimated.",
            ],
        ),
        data=RegionsData(
            year=year,
            rows=[
                RegionRow(
                    region=x.region,
                    source_label=x.source_region_label,
                    lat=float(x.lat),
                    lon=float(x.lon),
                    useful_supply_gwh=num(x.useful_supply_gwh, 3),
                    population=int(x.population),
                    demand_share_pct=num(x.demand_share_pct, 3),
                    per_capita_kwh=num(x.demand_per_capita_kwh, 1),
                    provenance=x.data_provenance,
                    source_url=x.source_url,
                )
                for x in r.sort_values("useful_supply_gwh", ascending=False).itertuples()
            ],
            total_gwh=num(r["useful_supply_gwh"].sum(), 3),
            share_of_national_pct=num(r["demand_share_pct"].sum(), 3),
        ),
    )
