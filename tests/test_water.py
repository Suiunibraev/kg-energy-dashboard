from datetime import date

import pandas as pd

from energy_dashboard import water
from energy_dashboard.water import (
    NARYN_SNAPSHOT_PATH,
    _prepare_monthly,
    add_flow_anomaly,
    carryover_link,
    daily_to_monthly,
    irrigation_season_summary,
    load_naryn_monthly,
    load_toktogul_reports,
    season_for_month,
)


def snapshot_monthly() -> pd.DataFrame:
    return add_flow_anomaly(_prepare_monthly(pd.read_csv(NARYN_SNAPSHOT_PATH, dtype={"month": str})))


def test_snapshot_is_complete_and_positive():
    monthly = pd.read_csv(NARYN_SNAPSHOT_PATH, dtype={"month": str})
    months = pd.to_datetime(monthly["month"])
    assert months.is_monotonic_increasing
    assert months.diff().dropna().dt.days.between(28, 31).all()
    assert (monthly["mean_discharge_m3s"] > 0).all()
    assert monthly["days_with_data"].between(28, 31).all()


def test_daily_to_monthly_drops_current_month():
    daily = pd.DataFrame(
        {
            "time": ["2026-10-30", "2026-10-31", "2026-11-01", "2026-11-02"],
            "river_discharge": [10.0, 20.0, 30.0, None],
        }
    )
    monthly = daily_to_monthly(daily, today=date(2026, 11, 15))
    assert monthly.to_dict("records") == [{"month": "2026-10", "mean_discharge_m3s": 15.0, "days_with_data": 2}]


def test_seasons_follow_april_to_september_convention():
    assert [season_for_month(m) for m in (3, 4, 9, 10)] == [
        "Winter power season",
        "Irrigation season",
        "Irrigation season",
        "Winter power season",
    ]


def test_anomaly_is_zero_on_average_over_baseline():
    monthly = snapshot_monthly()
    baseline = monthly[monthly["year"].between(*water.FLOW_BASELINE_YEARS)]
    mean_ratio = (baseline["mean_discharge_m3s"] / baseline["normal_m3s"]).groupby(baseline["month_num"]).mean()
    assert ((mean_ratio - 1).abs() < 1e-9).all()
    assert (monthly["p10_m3s"] <= monthly["normal_m3s"]).all()
    assert (monthly["normal_m3s"] <= monthly["p90_m3s"]).all()


def test_irrigation_season_summary_uses_complete_seasons_only():
    monthly = snapshot_monthly()
    partial = monthly[~((monthly["year"] == 2026) & (monthly["month_num"] > 6))]
    summary = irrigation_season_summary(partial)
    assert 2026 not in summary["year"].values
    assert summary["year"].min() == 1997


def test_carryover_link_pairs_previous_summer():
    season = pd.DataFrame({"year": [2000, 2001, 2002, 2003], "irrigation_season_flow_m3s": [100.0, 200.0, 300.0, 400.0]})
    national = pd.DataFrame({"year": [2001, 2002, 2003, 2004], "hydro_twh": [10.0, 11.0, 12.0, 13.0]})
    paired, correlation, n = carryover_link(season, national)
    assert n == 4
    assert paired.set_index("year").loc[2001, "previous_summer_flow_m3s"] == 100.0
    assert abs(correlation - 1.0) < 1e-12


def test_live_failure_falls_back_to_snapshot(monkeypatch):
    def fail(timeout):
        raise ConnectionError("offline")

    monkeypatch.setattr(water, "_fetch_naryn_daily", fail)
    monthly, status = load_naryn_monthly()
    assert status.status == "fallback"
    assert len(monthly) >= 120
    assert {"date", "year", "month_num", "season"} <= set(monthly.columns)


def test_toktogul_reports_are_sourced():
    reports = load_toktogul_reports()
    assert reports["source_url"].str.startswith("https://").all()
    assert reports["volume_bcm"].between(0, 19.5).all()
