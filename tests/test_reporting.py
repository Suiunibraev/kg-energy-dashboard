from energy_dashboard.data_sources import _fallback_national_data
from energy_dashboard.forecasting import SCENARIOS, forecast_demand
from energy_dashboard.policy import (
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
import pandas as pd
import pytest

from energy_dashboard.reporting import build_ministry_briefing_pdf


def test_briefing_pdf_builds_with_metadata():
    national = _fallback_national_data()
    national["domestic_gap_twh"] = national["production_twh"] - national["consumption_twh"]
    national["hydro_share_pct"] = national["hydro_twh"] / national["production_twh"] * 100
    national["net_imports_twh"] = national["imports_twh"] - national["exports_twh"]

    forecasts = {name: forecast_demand(national, months=12, scenario=name) for name in SCENARIOS}
    forecast = forecasts["Normal year"]
    security = calculate_security_index(national, forecast)
    rules = evaluate_policy_rules(national, security)
    national, changes = time_intelligence(national)
    impacts, impact_summary = scenario_impact_analysis(national, forecasts)

    pdf = build_ministry_briefing_pdf(
        national.iloc[-1],
        security,
        situation_briefing(security, rules, changes),
        executive_summary(national, forecast, "Normal year", security),
        recommended_actions(national, rules, peak_demand_summary(forecast), security),
        rules,
        impacts,
        impact_summary,
        security_index_breakdown(national, forecast),
        changes,
        year_over_year_summary(changes),
    )

    assert pdf.startswith(b"%PDF")
    assert b"Kyrgyzstan Energy Situation Briefing 2024" in pdf


def test_year_over_year_summary_avoids_zero_change_wording():
    changes = {
        "domestic_gap_change_twh": -0.0,
        "production_change_twh": 0.0,
        "demand_change_twh": 0.1,
        "net_imports_change_twh": 0.0,
    }
    text = year_over_year_summary(changes)
    assert "stayed about the same" in text
    assert "0.0 TWh" not in text
    assert "demand, which rose by 0.1 TWh" in text


def test_year_over_year_summary_reports_direction():
    changes = {
        "domestic_gap_change_twh": -0.6,
        "production_change_twh": -0.4,
        "demand_change_twh": 0.2,
        "net_imports_change_twh": 0.5,
    }
    text = year_over_year_summary(changes)
    assert "grew by 0.6 TWh" in text
    assert "net imports, which rose by 0.5 TWh" in text


def _scenario_case(demand_by_scenario: dict[str, float], production: float = 15.0):
    """Invented national figures: 80% hydropower, ``demand`` TWh over the 12 forecast months."""
    national = pd.DataFrame({
        "year": [2024, 2025], "production_twh": [production] * 2, "consumption_twh": [18.0, 18.5],
        "hydro_twh": [production * 0.8] * 2, "imports_twh": [3.5] * 2, "exports_twh": [0.0] * 2, "hydro_share_pct": [80.0] * 2,
    })
    hydro = {"Dry year": 0.88, "Normal year": 1.0, "Wet year": 1.08}
    forecasts = {
        name: pd.DataFrame({
            "date": pd.date_range("2026-01-01", periods=12, freq="MS"), "period": "Forecast",
            "forecast_twh": demand / 12, "hydro_availability_index": hydro[name],
        }) for name, demand in demand_by_scenario.items()
    }
    return scenario_impact_analysis(national, forecasts)


def test_scenario_text_does_not_claim_an_improvement_when_the_scores_are_equal():
    """Live test of 2026-12-22, finding 4: all three scored 39.0, and the briefing said the wet year "improves the
    index to 39.0/100". Demand is over 25% above production here, so the reserve part is 0 points in every case."""
    table, text = _scenario_case({"Dry year": 21.5, "Normal year": 20.6, "Wet year": 20.2})
    assert table["Security Index"].nunique() == 1 and table["Net balance estimate"].nunique() == 3
    assert "improves the index" not in text and "index differences" not in text
    assert f"the same in all three cases ({table['Security Index'].iloc[0]})" in text
    assert "below -20%" in text and "0 of 25 points" in text
    for value in table["Net balance estimate"]:
        assert value in text


def test_scenario_text_at_the_top_of_the_reserve_range():
    table, text = _scenario_case({"Dry year": 12.0, "Normal year": 11.5, "Wet year": 11.0})
    assert table["Security Index"].nunique() == 1
    assert "0 of 25 points" not in text and "improves the index" not in text


@pytest.mark.parametrize("demand", [
    {"Dry year": 17.0, "Normal year": 16.4, "Wet year": 16.1},  # all three differ
    {"Dry year": 19.5, "Normal year": 18.7, "Wet year": 18.3},  # the dry year alone is at 0 reserve points
])
def test_scenario_text_describes_the_difference_when_there_is_one(demand):
    table, text = _scenario_case(demand)
    score = dict(zip(table["Scenario"], table["Security Index"]))
    assert float(score["Wet year"].split("/")[0]) > float(score["Dry year"].split("/")[0])
    assert f"improves the index to {score['Wet year']}" in text and "scenario demand multipliers" in text
    assert "the same in all three cases" not in text
