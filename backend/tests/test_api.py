"""API contract tests, plus parity checks: each number must equal what the legacy Streamlit
app computes from the same data with the same functions (see app.py at the repo root)."""

import pytest

from energy_dashboard.data_sources import add_regional_planning_metrics, load_energy_dataset, load_regional_dataset
from energy_dashboard.derived import dry_season_streak, ensure_national_metrics
from energy_dashboard.forecasting import SCENARIOS, forecast_from_month
from energy_dashboard.policy import calculate_security_index, scenario_impact_analysis, security_index_breakdown
from energy_dashboard.water import add_flow_anomaly, carryover_link, irrigation_season_summary, load_naryn_monthly

ENDPOINTS = [
    "/api/v1/status",
    "/api/v1/sources",
    "/api/v1/overview",
    "/api/v1/water/flow",
    "/api/v1/water/seasons",
    "/api/v1/water/reservoirs",
    "/api/v1/water/carryover",
    "/api/v1/electricity/balance",
    "/api/v1/electricity/forecast",
    "/api/v1/electricity/risk",
    "/api/v1/electricity/regions",
    "/api/v1/geography",
    "/api/v1/exports",
]


@pytest.fixture(scope="module")
def legacy(offline):
    national, statuses = load_energy_dataset()
    national = ensure_national_metrics(national)
    regional = add_regional_planning_metrics(load_regional_dataset(), national)
    monthly, _ = load_naryn_monthly()
    monthly = add_flow_anomaly(monthly)
    seasons = irrigation_season_summary(monthly)
    return national, regional, monthly, seasons


@pytest.mark.parametrize("path", ENDPOINTS)
def test_endpoints_respond(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
    body = r.json()
    if "meta" in body:
        m = body["meta"]
        for key in ("sources", "reporting_period", "retrieved_at", "method", "kind", "availability"):
            assert m[key] not in (None, "", []), key


def test_offline_mode_is_reported(client):
    status = client.get("/api/v1/status").json()
    assert status["data_mode"] == "fallback"
    assert any(s["state"] == "fallback" for s in status["sources"])
    risk = client.get("/api/v1/electricity/risk").json()
    assert risk["data"]["briefing_pdf_available"] is False
    assert client.get("/api/v1/electricity/briefing.pdf").status_code == 503


def test_security_index_matches_legacy(client, legacy):
    national = legacy[0]
    for scenario in SCENARIOS:
        f = forecast_from_month(national, months=12, scenario=scenario)
        expected = calculate_security_index(national, f)
        got = client.get("/api/v1/electricity/risk", params={"scenario": scenario}).json()["data"]
        assert got["score"] == expected["score"]
        assert got["label"] == expected["label"]
        assert got["reserve_margin_pct"] == expected["reserve_margin_pct"]
        breakdown = security_index_breakdown(national, f)
        assert [round(c["score"], 3) for c in got["components"]] == [round(v, 3) for v in breakdown["score"]]
    impacts, _ = scenario_impact_analysis(national, {n: forecast_from_month(national, 12, n) for n in SCENARIOS})
    got = client.get("/api/v1/electricity/risk").json()["data"]["scenarios"]
    assert [g["security_index"] for g in got] == list(impacts["Security Index"])
    assert [g["net_balance"] for g in got] == list(impacts["Net balance estimate"])


def test_forecast_matches_legacy(client, legacy):
    national = legacy[0]
    expected = forecast_from_month(national, months=18, scenario="Dry year")
    got = client.get("/api/v1/electricity/forecast", params={"scenario": "Dry year", "months": 18}).json()["data"]
    assert len(got["rows"]) == len(expected)
    fut = expected[expected["period"].eq("Forecast")]
    got_future = [r for r in got["rows"] if r["period"] == "Forecast"]
    assert [r["value_twh"] for r in got_future] == pytest.approx(list(fut["forecast_twh"]), abs=1e-4)


def test_overview_matches_legacy(client, legacy):
    national, _, monthly, seasons = legacy
    latest = national.sort_values("year").iloc[-1]
    metrics = {m["key"]: m for m in client.get("/api/v1/overview").json()["data"]["metrics"]}
    assert metrics["domestic_coverage"]["value"] == pytest.approx(latest["production_twh"] / latest["consumption_twh"] * 100, abs=0.01)
    assert metrics["net_imports"]["value"] == pytest.approx(latest["net_imports_twh"], abs=1e-3)
    assert metrics["season_deviation"]["value"] == pytest.approx(seasons.iloc[-1]["anomaly_pct"], abs=0.01)
    data = client.get("/api/v1/overview").json()["data"]
    assert data["dry_season_streak"] == dry_season_streak(seasons)


def test_water_matches_legacy(client, legacy):
    national, _, monthly, seasons = legacy
    flow = client.get("/api/v1/water/flow").json()["data"]["rows"]
    assert len(flow) == len(monthly)
    assert flow[-1]["anomaly_pct"] == pytest.approx(monthly.iloc[-1]["anomaly_pct"], abs=0.01)
    s = client.get("/api/v1/water/seasons").json()["data"]
    assert [r["year"] for r in s["rows"]] == list(seasons["year"])
    for r in s["rows"]:
        expected = "dry" if r["anomaly_pct"] < -20 else "wet" if r["anomaly_pct"] > 20 else "near normal"
        assert r["classification"] == expected
    _, corr, n = carryover_link(seasons, national)
    c = client.get("/api/v1/water/carryover").json()["data"]
    assert c["n"] == n and c["correlation"] == pytest.approx(corr, abs=1e-3)


def test_regions_match_legacy(client, legacy):
    regional = legacy[1]
    d = client.get("/api/v1/electricity/regions").json()["data"]
    assert d["total_gwh"] == pytest.approx(regional["useful_supply_gwh"].sum(), abs=1e-3)
    by = {r["region"]: r for r in d["rows"]}
    for x in regional.itertuples():
        assert by[x.region]["per_capita_kwh"] == pytest.approx(x.demand_per_capita_kwh, abs=0.1)


def test_bad_inputs(client):
    assert client.get("/api/v1/electricity/risk", params={"scenario": "Flood"}).status_code == 422
    assert client.get("/api/v1/electricity/forecast", params={"months": 0}).status_code == 422
    assert client.get("/api/v1/exports/nope.csv").status_code == 404


def test_csv_exports(client):
    for ds in ["national", "regional", "river-flow", "growing-seasons", "toktogul"]:
        r = client.get(f"/api/v1/exports/{ds}.csv")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert len(r.text.splitlines()) > 3




@pytest.mark.parametrize("months", [18, 24, 6])
def test_forecast_peaks_belong_to_the_next_12_months(client, months):
    """The page says "over the next 12 months ... the busiest winter month is ...". With an 18-month forecast it
    named December of the following year, outside those 12 months (live test of 2026-12-22, finding 7)."""
    got = client.get("/api/v1/electricity/forecast", params={"months": months}).json()["data"]
    window = [r for r in got["rows"] if r["period"] == "Forecast"][:12]
    by_month = {r["month"]: r["value_twh"] for r in window}
    winter = {m: v for m, v in by_month.items() if m[5:] in ("12", "01", "02")}
    summer = {m: v for m, v in by_month.items() if m[5:] in ("06", "07", "08")}
    if winter:
        assert got["winter_peak_month"] == max(winter, key=winter.get)
        assert got["winter_peak_twh"] == pytest.approx(max(winter.values()), abs=0.006)
    if summer:
        assert got["summer_peak_month"] == max(summer, key=summer.get)
    assert got["winter_peak_month"] in by_month and got["summer_peak_month"] in by_month
