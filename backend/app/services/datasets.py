"""Loads and caches every dataset the API serves, and memoises derived calculations.

Nothing here changes a formula: each function calls the shared ``energy_dashboard`` code the
same way the legacy Streamlit app does (see ``app.py`` at the repository root).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache

import pandas as pd

from app.calculations import (
    SourceStatus,
    add_flow_anomaly,
    add_regional_planning_metrics,
    ensure_national_metrics,
    forecast_from_month,
    irrigation_season_summary,
    load_energy_dataset,
    load_naryn_monthly,
    load_regional_dataset,
    load_toktogul_reports,
)
from app.core.cache import cache
from app.core.config import settings


@dataclass
class NationalBundle:
    national: pd.DataFrame
    regional: pd.DataFrame
    statuses: list[SourceStatus]
    loaded_at: float
    version: str


@dataclass
class WaterBundle:
    monthly: pd.DataFrame | None
    seasons: pd.DataFrame | None
    status: SourceStatus | None
    error: str | None
    loaded_at: float
    version: str
    reports: pd.DataFrame = field(default_factory=pd.DataFrame)


def iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(timespec="seconds")


def _load_national() -> tuple[pd.DataFrame, pd.DataFrame, list[SourceStatus]]:
    national, statuses = load_energy_dataset()
    national = ensure_national_metrics(national)
    regional = add_regional_planning_metrics(load_regional_dataset(), national)
    return national, regional, statuses


def national_bundle() -> NationalBundle:
    (national, regional, statuses), stored_at, _ = cache.get_or_set(
        "national", settings.national_ttl_seconds, _load_national
    )
    return NationalBundle(national, regional, statuses, stored_at, f"n{int(stored_at)}")


def _load_water() -> tuple[pd.DataFrame | None, pd.DataFrame | None, SourceStatus | None, str | None]:
    try:
        monthly, status = load_naryn_monthly()
        monthly = add_flow_anomaly(monthly)
        return monthly, irrigation_season_summary(monthly), status, None
    except Exception as exc:  # noqa: BLE001 - electricity endpoints still work without water data.
        return None, None, None, str(exc)


def water_bundle() -> WaterBundle:
    (monthly, seasons, status, error), stored_at, _ = cache.get_or_set(
        "water", settings.water_ttl_seconds, _load_water
    )
    return WaterBundle(monthly, seasons, status, error, stored_at, f"w{int(stored_at)}", load_toktogul_reports())


@lru_cache(maxsize=256)
def _forecast_cached(version: str, scenario: str, months: int, start: str) -> pd.DataFrame:
    bundle = national_bundle()
    return forecast_from_month(bundle.national, months=months, scenario=scenario, start=pd.Timestamp(start))


def forecast(scenario: str, months: int, start: pd.Timestamp | None = None) -> pd.DataFrame:
    """Forecast starting at the current month, exactly like the legacy app."""
    bundle = national_bundle()
    start_month = pd.Timestamp(start if start is not None else pd.Timestamp.today()).to_period("M").to_timestamp()
    return _forecast_cached(bundle.version, scenario, months, start_month.isoformat()).copy()


def all_statuses() -> list[dict]:
    """Every source with its state, for the data-status panel."""
    nb = national_bundle()
    wb = water_bundle()
    rows = [
        {
            "name": s.name,
            "state": s.status,
            "detail": s.detail,
            "checked_at": s.last_updated,
        }
        for s in nb.statuses
    ]
    if wb.status is not None:
        rows.append(
            {
                "name": wb.status.name,
                "state": wb.status.status,
                "detail": wb.status.detail,
                "checked_at": wb.status.last_updated,
            }
        )
    elif wb.error:
        rows.append({"name": "Open-Meteo / GloFAS river flow", "state": "error", "detail": wb.error, "checked_at": ""})
    rows.append(
        {
            "name": "Kyrgyz Electricity Settlement Center",
            "state": "packaged",
            "detail": "Official 2024 useful supply by distribution area, packaged CSV.",
            "checked_at": "",
        }
    )
    rows.append(
        {
            "name": "Toktogul reservoir reports",
            "state": "packaged",
            "detail": f"{len(wb.reports)} publicly reported volumes, packaged CSV.",
            "checked_at": "",
        }
    )
    return rows
