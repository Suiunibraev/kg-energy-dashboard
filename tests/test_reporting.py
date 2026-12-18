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
