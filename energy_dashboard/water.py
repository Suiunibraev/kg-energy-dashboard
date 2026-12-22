"""Water and agriculture layer: Naryn river flow, irrigation seasons, and Toktogul reports.

River flow comes from the Copernicus GloFAS hydrological model, served by the Open-Meteo
Flood API. It is *modelled* discharge for one grid cell on the Naryn arm of the Toktogul
reservoir, not a gauge measurement. In this cell GloFAS runs well below the reservoir's
published average inflow, so the dashboard shows it relative to the model's own average. It can
also differ from official inflow on whether a season was above or below average, so it is not
used to call a season dry or wet (docs/KNOWN_ISSUES.md HY-01).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from energy_dashboard.data_sources import SourceStatus, _utc_now


ROOT = Path(__file__).resolve().parents[1]
NARYN_SNAPSHOT_PATH = ROOT / "data" / "naryn_glofas_monthly.csv"
TOKTOGUL_REPORTS_PATH = ROOT / "data" / "toktogul_volume_reports.csv"

OPEN_METEO_FLOOD_URL = "https://flood-api.open-meteo.com/v1/flood"
OPEN_METEO_FLOOD_DOCS = "https://open-meteo.com/en/docs/flood-api"
# GloFAS grid cell on the Naryn arm of the Toktogul reservoir (cell centre 41.775 N, 73.025 E).
NARYN_LATITUDE = 41.775
NARYN_LONGITUDE = 73.025
# GloFAS has no values for this cell before 1997.
NARYN_START_DATE = "1997-01-01"
FLOW_BASELINE_YEARS = (1997, 2024)

# Syr Darya basin convention: vegetation (irrigation) season April-September,
# non-vegetation season October-March, when Toktogul releases mainly serve power.
VEGETATION_MONTHS = (4, 5, 6, 7, 8, 9)
SEASON_SOURCE = (
    "Antipova, Zyryanov, McKinney & Savitsky (2002), 'Optimization of Syr Darya Water and Energy Uses', "
    "Water International 27(4)"
)
SEASON_SOURCE_URL = "http://caee.webhost.utexas.edu/prof/mckinney/papers/aral/28-Antipova-WI-02.pdf"
TOKTOGUL_RESTRICTION_URL = "https://en.fergana.agency/news/138144/"
# Shown beside every modelled-flow figure of the Streamlit app.
FLOW_CAVEAT = (
    "This is a model's estimate, not a measurement. It can differ from the official Toktogul inflow, including on "
    "whether a season was above or below average."
)


def season_for_month(month: int) -> str:
    return "Irrigation season" if month in VEGETATION_MONTHS else "Winter power season"


def daily_to_monthly(daily: pd.DataFrame, today: date | None = None) -> pd.DataFrame:
    """Average daily discharge into calendar months, dropping the current incomplete month."""
    today = today or date.today()
    frame = daily.dropna(subset=["river_discharge"]).copy()
    frame["date"] = pd.to_datetime(frame["time"])
    frame = frame[frame["date"].dt.date < today.replace(day=1)]
    frame["month"] = frame["date"].dt.strftime("%Y-%m")
    monthly = (
        frame.groupby("month")["river_discharge"]
        .agg(mean_discharge_m3s="mean", days_with_data="count")
        .reset_index()
    )
    monthly["mean_discharge_m3s"] = monthly["mean_discharge_m3s"].round(2)
    return monthly


def _fetch_naryn_daily(timeout: int) -> pd.DataFrame:
    response = requests.get(
        OPEN_METEO_FLOOD_URL,
        params={
            "latitude": NARYN_LATITUDE,
            "longitude": NARYN_LONGITUDE,
            "daily": "river_discharge",
            "start_date": NARYN_START_DATE,
            "end_date": date.today().isoformat(),
            "cell_selection": "nearest",
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise ValueError(payload.get("reason", "Open-Meteo returned an error"))
    daily = payload["daily"]
    return pd.DataFrame({"time": daily["time"], "river_discharge": daily["river_discharge"]})


def _prepare_monthly(monthly: pd.DataFrame) -> pd.DataFrame:
    monthly = monthly.copy()
    monthly["date"] = pd.to_datetime(monthly["month"])
    monthly["year"] = monthly["date"].dt.year
    monthly["month_num"] = monthly["date"].dt.month
    monthly["season"] = monthly["month_num"].map(season_for_month)
    return monthly.sort_values("date").reset_index(drop=True)


def load_naryn_monthly(timeout: int = 15) -> tuple[pd.DataFrame, SourceStatus]:
    """Load monthly modelled Naryn discharge, live from Open-Meteo with a packaged snapshot fallback."""
    name = "Open-Meteo / GloFAS river flow"
    try:
        monthly = daily_to_monthly(_fetch_naryn_daily(timeout))
        if len(monthly) < 120:
            raise ValueError("Open-Meteo returned fewer than ten years of river flow")
        status = SourceStatus(name, "live", "Loaded modelled daily Naryn discharge.", _utc_now())
    except Exception as exc:  # noqa: BLE001 - app should degrade gracefully.
        monthly = pd.read_csv(NARYN_SNAPSHOT_PATH, dtype={"month": str})
        status = SourceStatus(name, "fallback", f"Using packaged snapshot: {exc}", _utc_now())
    return _prepare_monthly(monthly), status


def add_flow_anomaly(monthly: pd.DataFrame, baseline_years: tuple[int, int] = FLOW_BASELINE_YEARS) -> pd.DataFrame:
    """Compare each month with the same calendar month's average over the baseline years."""
    monthly = monthly.copy()
    baseline = monthly[monthly["year"].between(*baseline_years)]
    climatology = baseline.groupby("month_num")["mean_discharge_m3s"].agg(
        normal_m3s="mean", p10_m3s=lambda s: s.quantile(0.1), p90_m3s=lambda s: s.quantile(0.9)
    )
    monthly = monthly.join(climatology, on="month_num")
    monthly["anomaly_pct"] = (monthly["mean_discharge_m3s"] / monthly["normal_m3s"] - 1) * 100
    return monthly


def irrigation_season_summary(monthly: pd.DataFrame, baseline_years: tuple[int, int] = FLOW_BASELINE_YEARS) -> pd.DataFrame:
    """Average flow over each complete April-September irrigation season."""
    season = monthly[monthly["month_num"].isin(VEGETATION_MONTHS)]
    counts = season.groupby("year")["month_num"].nunique()
    complete_years = counts[counts.eq(len(VEGETATION_MONTHS))].index
    summary = (
        season[season["year"].isin(complete_years)]
        .groupby("year")["mean_discharge_m3s"]
        .mean()
        .rename("irrigation_season_flow_m3s")
        .reset_index()
    )
    baseline = summary[summary["year"].between(*baseline_years)]["irrigation_season_flow_m3s"].mean()
    summary["anomaly_pct"] = (summary["irrigation_season_flow_m3s"] / baseline - 1) * 100
    return summary


def carryover_link(season_summary: pd.DataFrame, national: pd.DataFrame) -> tuple[pd.DataFrame, float, int]:
    """Pair each year's hydropower output with the previous summer's irrigation-season flow.

    Returns the paired table, the Pearson correlation, and the number of years paired.
    """
    previous = season_summary[["year", "irrigation_season_flow_m3s"]].copy()
    previous["year"] = previous["year"] + 1
    previous = previous.rename(columns={"irrigation_season_flow_m3s": "previous_summer_flow_m3s"})
    paired = national[["year", "hydro_twh"]].dropna().merge(previous, on="year", how="inner")
    if len(paired) < 3:
        return paired, float("nan"), len(paired)
    correlation = float(np.corrcoef(paired["previous_summer_flow_m3s"], paired["hydro_twh"])[0, 1])
    return paired, correlation, len(paired)


def load_toktogul_reports() -> pd.DataFrame:
    reports = pd.read_csv(TOKTOGUL_REPORTS_PATH, parse_dates=["date"])
    missing = {"date", "volume_bcm", "source_url"} - set(reports.columns)
    if missing:
        raise ValueError(f"Toktogul reports file is missing columns: {sorted(missing)}")
    return reports.sort_values("date").reset_index(drop=True)
