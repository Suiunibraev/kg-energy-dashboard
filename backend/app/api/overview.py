from __future__ import annotations

from fastapi import APIRouter

from app.api.common import GLOFAS, OWID, forecast_period, meta, national_availability, num
from app.calculations import (
    ASSESSMENT_WINDOW_MONTHS,
    calculate_security_index,
    dry_season_streak,
    time_intelligence,
    year_over_year_summary,
)
from app.models.schemas import Metric, Overview, OverviewData
from app.services import datasets
from app.services.datasets import iso

router = APIRouter(tags=["overview"])


@router.get("/overview", response_model=Overview)
def overview() -> Overview:
    nb = datasets.national_bundle()
    wb = datasets.water_bundle()
    national = nb.national
    latest = national.sort_values("year").iloc[-1]
    latest_year = int(latest["year"])
    forecast = datasets.forecast("Normal year", ASSESSMENT_WINDOW_MONTHS)
    security = calculate_security_index(national, forecast)
    _, changes = time_intelligence(national)
    coverage = float(latest["production_twh"]) / float(latest["consumption_twh"]) * 100

    metrics: list[Metric] = []
    streak = None
    if wb.seasons is not None and not wb.seasons.empty:
        season = wb.seasons.iloc[-1]
        streak = dry_season_streak(wb.seasons)
        metrics.append(
            Metric(
                key="season_deviation",
                label="Growing-season river water vs usual",
                value=num(season["anomaly_pct"], 2),
                unit="%",
                period=f"Apr–Sep {int(season['year'])}",
                kind="modelled",
                detail="Naryn modelled flow, April–September mean vs the 1997–2024 average.",
            )
        )
        last = wb.monthly.iloc[-1]
        metrics.append(
            Metric(
                key="latest_month_flow",
                label=f"Naryn flow vs a usual {last['date']:%B}",
                value=num(last["anomaly_pct"], 2),
                unit="%",
                period=f"{last['date']:%B %Y}",
                kind="modelled",
                detail="Latest complete month of modelled discharge vs the same month's 1997–2024 average.",
            )
        )
    metrics += [
        Metric(
            key="domestic_coverage",
            label="Electricity used that was made at home",
            value=num(coverage, 2),
            unit="%",
            period=str(latest_year),
            kind="derived",
            detail="Domestic production divided by national consumption.",
        ),
        Metric(
            key="net_imports",
            label="Net electricity imports",
            value=num(latest["net_imports_twh"], 3),
            unit="TWh",
            period=str(latest_year),
            kind="measured",
            detail="Imports minus exports, annual.",
        ),
        Metric(
            key="security_score",
            label="Energy security score",
            value=num(security["score"], 1),
            unit="/100",
            period=forecast_period(forecast),
            kind="derived",
            detail=f"{security['label']}. Normal-year scenario, next 12 months.",
        ),
    ]
    mode = national_availability(nb.statuses)
    return Overview(
        meta=meta(
            sources=[OWID, GLOFAS],
            units={"season_deviation": "%", "domestic_coverage": "%", "net_imports": "TWh", "security_score": "points"},
            reporting_period=f"Electricity {latest_year}; river flow to {wb.monthly.iloc[-1]['date']:%b %Y}"
            if wb.monthly is not None
            else f"Electricity {latest_year}",
            retrieved_at=iso(nb.loaded_at),
            method="Headline indicators from the same functions as the legacy dashboard Home page.",
            kind="mixed",
            availability=mode,
        ),
        data=OverviewData(
            metrics=metrics,
            security_label=str(security["label"]),
            dry_season_streak=streak,
            year_over_year=year_over_year_summary(changes),
            latest_year=latest_year,
            data_mode=mode,
        ),
    )
