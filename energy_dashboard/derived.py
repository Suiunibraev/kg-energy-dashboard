"""Derived national metrics shared by the Streamlit app (legacy) and the FastAPI backend.

These helpers used to live in ``app.py``. They were moved here unchanged so both front ends
compute exactly the same numbers from the same code.
"""

from __future__ import annotations

import pandas as pd


def ensure_national_metrics(national: pd.DataFrame) -> pd.DataFrame:
    national = national.copy()
    national["imports_twh"] = national.get("imports_twh", 0)
    national["exports_twh"] = national.get("exports_twh", 0)
    national["solar_twh"] = national.get("solar_twh", 0)
    national["wind_twh"] = national.get("wind_twh", 0)

    if "domestic_gap_twh" not in national:
        national["domestic_gap_twh"] = national["production_twh"] - national["consumption_twh"]
    if "net_balance_twh" not in national:
        national["net_balance_twh"] = (
            national["production_twh"] + national["imports_twh"] - national["consumption_twh"] - national["exports_twh"]
        )
    if "surplus_deficit_twh" not in national:
        # Match data_sources.load_energy_dataset: surplus/deficit is the post-trade net balance.
        national["surplus_deficit_twh"] = national["net_balance_twh"]
    if "hydro_share_pct" not in national:
        national["hydro_share_pct"] = (
            national["hydro_twh"] / national["production_twh"].where(national["production_twh"].gt(0)) * 100
        )
    national["net_imports_twh"] = national["imports_twh"] - national["exports_twh"]

    return national


def dry_season_streak(season: pd.DataFrame) -> int:
    """Count how many of the most recent irrigation seasons in a row were below average."""
    streak = 0
    for value in season.sort_values("year", ascending=False)["anomaly_pct"]:
        if value >= 0:
            break
        streak += 1
    return streak
