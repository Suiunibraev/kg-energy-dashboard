"""Analytical core.

The calculations are not copied here: they live in the repository-level ``energy_dashboard``
package, which the legacy Streamlit app also imports. Keeping one copy means the new interface
and the legacy app always produce identical numbers. This module re-exports what the API uses.
"""

from energy_dashboard.data_sources import (  # noqa: F401
    REGIONAL_POPULATION_2025,
    REGIONAL_POPULATION_SOURCE_LABEL,
    REGIONAL_POPULATION_SOURCE_URL,
    SourceStatus,
    add_regional_planning_metrics,
    load_energy_dataset,
    load_regional_dataset,
    national_data_mode,
)
from energy_dashboard.derived import dry_season_streak, ensure_national_metrics  # noqa: F401
from energy_dashboard.forecasting import RANGE_Z, SCENARIOS, forecast_from_month  # noqa: F401
from energy_dashboard.policy import (  # noqa: F401
    ASSESSMENT_WINDOW_MONTHS,
    MODERATE_RISK_THRESHOLD,
    POLICY_RULES,
    SECURE_THRESHOLD,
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
from energy_dashboard.reporting import build_ministry_briefing_pdf  # noqa: F401
from energy_dashboard.water import (  # noqa: F401
    FLOW_BASELINE_YEARS,
    NARYN_LATITUDE,
    NARYN_LONGITUDE,
    OPEN_METEO_FLOOD_DOCS,
    SEASON_SOURCE,
    SEASON_SOURCE_URL,
    TOKTOGUL_RESTRICTION_URL,
    VEGETATION_MONTHS,
    add_flow_anomaly,
    carryover_link,
    irrigation_season_summary,
    load_naryn_monthly,
    load_toktogul_reports,
)
