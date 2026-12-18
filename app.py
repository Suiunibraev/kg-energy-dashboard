from __future__ import annotations

import pandas as pd
import streamlit as st

from energy_dashboard.data_sources import (
    REGIONAL_POPULATION_SOURCE_URL,
    add_regional_planning_metrics,
    load_energy_dataset,
    load_regional_dataset,
    national_data_mode,
)
from energy_dashboard.forecasting import SCENARIOS, forecast_from_month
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
from energy_dashboard.story import Chapter, scene_html
from energy_dashboard.water import (
    OPEN_METEO_FLOOD_DOCS,
    SEASON_SOURCE,
    SEASON_SOURCE_URL,
    TOKTOGUL_RESTRICTION_URL,
    add_flow_anomaly,
    carryover_link,
    irrigation_season_summary,
    load_naryn_monthly,
    load_toktogul_reports,
)
from energy_dashboard.ui import (
    PALETTE,
    apply_theme,
    balance_chart,
    carryover_chart,
    energy_mix_share_chart,
    forecast_chart,
    generation_mix_chart,
    irrigation_season_chart,
    kicker,
    line_chart,
    naryn_flow_chart,
    page_header,
    regional_bar_chart,
    regional_reference_map,
    security_gauge,
    sidebar_brand,
    sidebar_status,
    trade_chart,
)


st.set_page_config(
    page_title="Kyrgyzstan Water & Energy Dashboard",
    page_icon="💧",
    layout="wide",
    initial_sidebar_state="auto",
)
apply_theme()

# The Security Index always looks at the next 12 months, starting from the current month.
ASSESSMENT_MONTHS = 12
DEFAULT_SCENARIO = "Normal year"

# Plain-language names for the four Security Index parts, keyed by the names used in policy.py.
COMPONENT_LABELS = {
    "Balance Score": "Making enough at home",
    "Hydropower Risk Score": "Reliance on hydropower",
    "Demand Growth Score": "How fast demand is growing",
    "Reserve Margin Score": "Cushion for the next 12 months",
}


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


def signed(value: float, digits: int = 1) -> str:
    """Format with an explicit sign, without ever showing "-0.0"."""
    rounded = round(float(value), digits)
    if rounded == 0:
        return f"{0:.{digits}f}"
    return f"{rounded:+.{digits}f}"


def forecast_period(forecast: pd.DataFrame) -> str:
    future = forecast[forecast["period"].eq("Forecast")]
    if future.empty:
        return "not available"
    return f"{pd.Timestamp(future['date'].min()):%B %Y} to {pd.Timestamp(future['date'].max()):%B %Y}"


def dry_season_streak(season: pd.DataFrame) -> int:
    """Count how many of the most recent irrigation seasons in a row were below average."""
    streak = 0
    for value in season.sort_values("year", ascending=False)["anomaly_pct"]:
        if value >= 0:
            break
        streak += 1
    return streak


def stop_with_data_error(exc: Exception) -> None:
    st.error(
        "The dashboard could not load the required energy data. "
        "Please check the data files, required columns, and source connection settings."
    )
    with st.expander("Technical details"):
        st.exception(exc)
    st.stop()


@st.cache_data(ttl=3600)
def get_data() -> tuple[pd.DataFrame, pd.DataFrame, list]:
    national, statuses = load_energy_dataset()
    national = ensure_national_metrics(national)
    regional = add_regional_planning_metrics(load_regional_dataset(), national)
    return national, regional, statuses


@st.cache_data(ttl=21600)
def get_water_data() -> tuple[pd.DataFrame, object]:
    monthly, status = load_naryn_monthly()
    return add_flow_anomaly(monthly), status


try:
    national_df, regional_df, source_statuses = get_data()
except Exception as exc:  # noqa: BLE001 - user-facing dashboard should fail clearly.
    stop_with_data_error(exc)

try:
    water_df, water_status = get_water_data()
    season_df = irrigation_season_summary(water_df)
    water_error: Exception | None = None
except Exception as exc:  # noqa: BLE001 - the electricity pages still work without water data.
    water_df, water_status, season_df, water_error = None, None, None, exc

PAGES = ["Home", "Water & farming", "Electricity", "About the data"]


def go_to(target: str) -> None:
    st.session_state["page"] = target


st.sidebar.markdown(sidebar_brand("Kyrgyzstan Water & Energy", "Rivers, farms and the power grid"), unsafe_allow_html=True)
st.sidebar.markdown('<div class="kg-side-label">Pages</div>', unsafe_allow_html=True)
page = st.sidebar.radio("Choose a page", PAGES, key="page", label_visibility="collapsed")
st.sidebar.divider()
st.sidebar.markdown('<div class="kg-side-label">Data status</div>', unsafe_allow_html=True)
status_rows = [(status.name, status.status == "live") for status in source_statuses]
if water_status is not None:
    status_rows.append(("River flow", water_status.status == "live"))
st.sidebar.markdown(sidebar_status(status_rows), unsafe_allow_html=True)
loaded_times = [status.last_updated for status in source_statuses if status.last_updated]
if loaded_times:
    st.sidebar.markdown(f'<div class="kg-side-note">Loaded {loaded_times[0]}</div>', unsafe_allow_html=True)

latest = national_df.sort_values("year").iloc[-1]
latest_year = int(latest["year"])
fallback_mode = national_data_mode(source_statuses) == "fallback"

baseline_forecast = forecast_from_month(national_df, months=ASSESSMENT_MONTHS, scenario=DEFAULT_SCENARIO)
baseline_security = calculate_security_index(national_df, baseline_forecast)
time_df, changes = time_intelligence(national_df)
changes_summary = year_over_year_summary(changes)
production_coverage = float(latest["production_twh"]) / float(latest["consumption_twh"]) * 100

if fallback_mode:
    st.error(
        "The live national electricity source is unavailable, so this page is using a packaged backup copy of the "
        "data. Scores and suggestions are provisional, and the PDF briefing is turned off until live data returns."
    )


# --------------------------------------------------------------------------------------------
# Home
# --------------------------------------------------------------------------------------------
if page == "Home":
    scene_stats: list[tuple[str, str]] = []
    if season_df is not None and not season_df.empty:
        opening_season = season_df.iloc[-1]
        scene_stats.append(
            (
                f"{signed(opening_season['anomaly_pct'], 0)}%",
                f"river water in the {int(opening_season['year'])} growing season vs usual",
            )
        )
        opening_streak = dry_season_streak(season_df)
        if opening_streak >= 2:
            scene_stats.append((str(opening_streak), "below-average growing seasons in a row"))
    scene_stats.append((f"{production_coverage:.0f}%", f"of electricity used in {latest_year} was made at home"))
    st.markdown(
        scene_html(
            [
                Chapter(
                    "Kyrgyzstan · water and power",
                    "Will Kyrgyzstan have enough water and power this year?",
                    "Almost all of Kyrgyzstan's electricity comes from rivers, most of it from the Naryn and "
                    "the Toktogul reservoir.",
                ),
                Chapter(
                    "Spring",
                    "Snow melts and the Naryn rises",
                    "Meltwater from the mountains runs down the Naryn river and fills the Toktogul reservoir.",
                ),
                Chapter(
                    "Summer",
                    "The water goes to the fields",
                    "The same water is released in summer for irrigation on farms downstream.",
                ),
                Chapter(
                    "Winter",
                    "Then it turns the turbines",
                    "In winter the water is held back for hydropower, so a dry summer can mean less water "
                    "for both.",
                ),
                Chapter(
                    "This year",
                    "So how does this year look?",
                    "From the latest data on this site. The details are below.",
                ),
            ],
            scene_stats,
        ),
        unsafe_allow_html=True,
    )

    water_col, power_col = st.columns(2, gap="large")
    with water_col:
        st.markdown(kicker("Water", PALETTE["teal"]), unsafe_allow_html=True)
        if season_df is not None and not season_df.empty:
            last_season = season_df.iloc[-1]
            latest_flow = water_df.iloc[-1]
            streak = dry_season_streak(season_df)
            st.metric(
                f"River water in the {int(last_season['year'])} growing season (Apr–Sep), vs usual",
                f"{signed(last_season['anomaly_pct'], 0)}%",
                help="Compared with the 1997–2024 average for the same months. Modelled flow, see the Water & farming page.",
            )
            st.metric(
                f"Naryn river in {latest_flow['date']:%B %Y}, vs a usual {latest_flow['date']:%B}",
                f"{signed(latest_flow['anomaly_pct'], 0)}%",
            )
            if streak >= 2:
                st.markdown(
                    f'<div class="kg-callout water">The last <strong>{streak} growing seasons in a row</strong> '
                    "brought less river water than the 1997–2024 average.</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.info("River-flow data could not be loaded right now.")

    with power_col:
        st.markdown(kicker("Power", PALETTE["amber"]), unsafe_allow_html=True)
        st.metric(
            f"Share of electricity used in {latest_year} that was made at home",
            f"{production_coverage:.0f}%",
            help="Domestic production divided by national consumption. The rest was imported.",
        )
        st.metric(
            f"Imported (net) in {latest_year}",
            f"{latest['net_imports_twh']:.1f} TWh",
            help="Imports minus exports.",
        )
        st.markdown(
            f'<div class="kg-callout power">The risk score for the next 12 months is '
            f"<strong>{baseline_security['score']:.0f} out of 100 ({baseline_security['label'].lower()})</strong>. "
            "See the Electricity page for what drives it.</div>",
            unsafe_allow_html=True,
        )

    if season_df is not None and not season_df.empty:
        st.markdown("### How much water did each growing season bring?")
        st.plotly_chart(irrigation_season_chart(season_df), width="stretch", theme=None)
        st.caption(
            "April–September river flow in each year compared with the 1997–2024 average. Red bars are more than "
            "20% below average, teal bars more than 20% above. Flow is modelled by Copernicus GloFAS, not measured "
            "at a gauge."
        )

    st.markdown("### Where to look next")
    next_pages = [
        ("Water & farming", "River flow month by month, dry and wet seasons, and the Toktogul reservoir."),
        ("Electricity", "Production and use, the 12-month risk score, monthly demand, and use by region."),
        ("About the data", "Where every number comes from and what this site should not be used for."),
    ]
    for column, (target, blurb) in zip(st.columns(3), next_pages):
        with column.container(border=True, key=f"nextcard-{target.split()[0].lower()}"):
            st.markdown(
                f'<div class="kg-card-title">{target}</div><div class="kg-card-body">{blurb}</div>',
                unsafe_allow_html=True,
            )
            st.button(f"Open {target} →", key=f"go-{target}", on_click=go_to, args=(target,), type="tertiary")


# --------------------------------------------------------------------------------------------
# Water & farming
# --------------------------------------------------------------------------------------------
elif page == "Water & farming":
    page_header(
        "Naryn river · Toktogul reservoir",
        "Water & farming",
        "The Naryn river fills the Toktogul reservoir. The same water is released in summer for irrigation "
        "downstream and held back for hydropower in winter, so a dry summer can mean less water for both.",
    )
    if water_df is None:
        st.error(f"Water data could not be loaded: {water_error}")
        st.stop()
    toktogul_reports = load_toktogul_reports()

    latest_flow = water_df.iloc[-1]
    latest_season = season_df.iloc[-1]
    latest_report = toktogul_reports.iloc[-1]

    if water_status.status != "live":
        st.warning(
            "Live river-flow data was unavailable, so this page uses the packaged snapshot "
            f"(monthly values to {latest_flow['date']:%B %Y})."
        )

    flow_col, season_col, reservoir_col = st.columns(3)
    flow_col.metric(
        f"Naryn flow, {latest_flow['date']:%B %Y}",
        f"{latest_flow['mean_discharge_m3s']:.0f} m³/s",
        f"{signed(latest_flow['anomaly_pct'], 0)}% vs usual for {latest_flow['date']:%B}",
        delta_color="normal",
    )
    season_col.metric(
        f"{int(latest_season['year'])} growing season (Apr–Sep)",
        f"{latest_season['irrigation_season_flow_m3s']:.0f} m³/s",
        f"{signed(latest_season['anomaly_pct'], 0)}% vs 1997–2024 average",
        delta_color="normal",
    )
    reservoir_col.metric(
        f"Toktogul volume, {latest_report['date']:%d %b %Y}",
        f"{latest_report['volume_bcm']:.2f} bn m³",
        help="Latest publicly reported figure. Sources are listed in the table at the bottom of this page.",
    )

    st.markdown("### Is the Naryn running higher or lower than usual?")
    st.plotly_chart(naryn_flow_chart(water_df), width="stretch", theme=None)
    st.caption(
        "Green shading marks the April–September growing season. Flow is modelled by Copernicus GloFAS "
        f"for the Naryn arm of the reservoir and served by the [Open-Meteo Flood API]({OPEN_METEO_FLOOD_DOCS}). "
        "It is not a gauge measurement and runs below published reservoir inflow, so read it as wetter or drier "
        "than usual rather than as an exact inflow."
    )

    st.markdown("### Which growing seasons were dry?")
    st.plotly_chart(irrigation_season_chart(season_df), width="stretch", theme=None)
    st.caption(
        "Red bars are more than 20% below the 1997–2024 average; teal bars are more than 20% above it. "
        f"Season months follow the Syr Darya basin convention described in [{SEASON_SOURCE}]({SEASON_SOURCE_URL})."
    )

    st.markdown("### Does a dry summer show up in next year's hydropower?")
    paired, correlation, paired_years = carryover_link(season_df, national_df)
    if paired_years >= 3:
        st.plotly_chart(carryover_chart(paired), width="stretch", theme=None)
        st.caption(
            f"Across {paired_years} years ({int(paired['year'].min())}–{int(paired['year'].max())}), the correlation "
            f"between the previous summer's modelled flow and annual hydropower output is r = {correlation:.2f}. "
            "This is an early, descriptive signal from public data. It does not control for reservoir operating "
            "decisions, imports, or demand, and modelled flow is not measured inflow."
        )
    else:
        st.info("Not enough overlapping years of hydropower and river-flow data to compare.")

    st.markdown("### What do we know about the Toktogul reservoir?")
    st.dataframe(
        toktogul_reports.assign(date=toktogul_reports["date"].dt.date)[
            ["date", "volume_bcm", "reported_by", "source_publication", "note"]
        ].rename(
            columns={
                "date": "Date",
                "volume_bcm": "Volume, bn m³",
                "reported_by": "Reported by",
                "source_publication": "Published in",
                "note": "Note",
            }
        ),
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Only figures with a public source are listed; see `data/toktogul_volume_reports.csv` for links. "
        f"Since May 2025, regular reservoir figures are [no longer published]({TOKTOGUL_RESTRICTION_URL}), "
        "which is one reason this page relies on modelled river flow."
    )


# --------------------------------------------------------------------------------------------
# Electricity
# --------------------------------------------------------------------------------------------
elif page == "Electricity":
    page_header("National grid", "Electricity")
    use_tab, risk_tab, monthly_tab, region_tab = st.tabs(
        ["Production and use", "Risk for the next 12 months", "Monthly demand", "By region"]
    )

    with use_tab:
        st.markdown(f"### Is Kyrgyzstan making enough electricity? ({latest_year})")
        metric_cols = st.columns(4)
        metric_cols[0].metric(
            "Produced",
            f"{latest['production_twh']:.1f} TWh",
            f"{signed(changes['production_yoy_pct'])}% vs last year",
            delta_color="off",
        )
        metric_cols[1].metric(
            "Used",
            f"{latest['consumption_twh']:.1f} TWh",
            f"{signed(changes['demand_yoy_pct'])}% vs last year",
            delta_color="off",
        )
        metric_cols[2].metric(
            "Shortfall before imports",
            f"{signed(latest['domestic_gap_twh'])} TWh",
            help="Production minus consumption, before any electricity is bought or sold abroad.",
        )
        metric_cols[3].metric("Imported (net)", f"{latest['net_imports_twh']:.1f} TWh", help="Imports minus exports.")
        st.info(changes_summary)

        year_min = int(national_df["year"].min())
        year_max = int(national_df["year"].max())
        selected_years = st.slider(
            "Years shown",
            year_min,
            year_max,
            (max(year_min, year_max - 12), year_max),
        )
        filtered = national_df[national_df["year"].between(selected_years[0], selected_years[1])].copy()
        left, right = st.columns([1.35, 1])
        left.plotly_chart(line_chart(filtered), width="stretch", theme=None)
        right.plotly_chart(balance_chart(filtered), width="stretch", theme=None)
        mix_left, mix_right = st.columns(2)
        mix_left.plotly_chart(generation_mix_chart(filtered), width="stretch", theme=None)
        mix_right.plotly_chart(energy_mix_share_chart(filtered), width="stretch", theme=None)
        st.plotly_chart(trade_chart(filtered), width="stretch", theme=None)

        with st.expander("Show the numbers"):
            national_table = filtered[
                [
                    "year",
                    "production_twh",
                    "consumption_twh",
                    "hydro_twh",
                    "thermal_twh",
                    "imports_twh",
                    "exports_twh",
                    "net_imports_twh",
                    "domestic_gap_twh",
                    "net_balance_twh",
                    "hydro_share_pct",
                ]
            ].rename(columns={"net_balance_twh": "accounting_reconciliation_residual_twh"})
            st.dataframe(national_table.round(2), width="stretch", hide_index=True)
            st.caption(
                "Accounting reconciliation residual = production + imports − consumption − exports. Values near zero "
                "are expected under the source accounting identity and do not indicate reserve adequacy or reliability."
            )

    with risk_tab:
        st.markdown("### How exposed is the next year?")
        scenario = st.selectbox(
            "Kind of year to assume",
            list(SCENARIOS.keys()),
            index=list(SCENARIOS.keys()).index(DEFAULT_SCENARIO),
        )
        index_forecast = forecast_from_month(national_df, months=ASSESSMENT_MONTHS, scenario=scenario)
        security = calculate_security_index(national_df, index_forecast)
        breakdown = security_index_breakdown(national_df, index_forecast)
        rules = evaluate_policy_rules(national_df, security)
        briefing = situation_briefing(security, rules, changes)
        peaks = peak_demand_summary(index_forecast)
        actions = recommended_actions(national_df, rules, peaks, security)
        summary_text = executive_summary(national_df, index_forecast, scenario, security)
        scenario_outputs = {
            name: forecast_from_month(national_df, months=ASSESSMENT_MONTHS, scenario=name) for name in SCENARIOS
        }
        scenario_impacts, scenario_impact_summary = scenario_impact_analysis(national_df, scenario_outputs)

        st.caption(
            f"The score looks at {forecast_period(index_forecast)}, using {latest_year} production and a demand "
            "forecast for those months."
        )
        gauge_col, briefing_col = st.columns([0.9, 1.4])
        gauge_col.plotly_chart(security_gauge(security["score"], security["label"]), width="stretch", theme=None)
        briefing_col.markdown(
            f"""
            <div class="briefing-panel">
                <div class="briefing-grid briefing-grid-2">
                    <div class="briefing-item">
                        <div class="briefing-label">Risk level</div>
                        <div class="briefing-value">{briefing["status"]}</div>
                    </div>
                    <div class="briefing-item">
                        <div class="briefing-label">Main driver</div>
                        <div class="briefing-value">{briefing["main_driver"]}</div>
                    </div>
                    <div class="briefing-item">
                        <div class="briefing-label">Key concern</div>
                        <div class="briefing-value">{briefing["key_concern"]}</div>
                    </div>
                    <div class="briefing-item">
                        <div class="briefing-label">Outlook</div>
                        <div class="briefing-value">{briefing["outlook"]}</div>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("#### What makes up the score")
        breakdown_cols = st.columns(4)
        for column, (_, component) in zip(breakdown_cols, breakdown.iterrows()):
            column.metric(COMPONENT_LABELS.get(component["Component"], component["Component"]), component["Contribution"])
            column.caption(component["Current indicator"])
            column.write(component["Why it changed the score"])
        st.caption(
            f"Total: {security['score']:.1f}/100 = "
            + " + ".join(breakdown["Contribution"].str.split(" / ").str[0])
        )
        with st.expander("Warning thresholds behind the score"):
            st.dataframe(rules, width="stretch", hide_index=True)

        st.markdown("#### Dry, normal and wet years")
        st.dataframe(scenario_impacts, width="stretch", hide_index=True)
        dry, wet = SCENARIOS["Dry year"], SCENARIOS["Wet year"]
        st.caption(
            f"For now, a dry year is a simple fixed adjustment (demand {(dry['demand_multiplier'] - 1) * 100:+.0f}%, "
            f"hydropower {(dry['hydro_multiplier'] - 1) * 100:+.0f}%) and so is a wet year (demand "
            f"{(wet['demand_multiplier'] - 1) * 100:+.0f}%, hydropower {(wet['hydro_multiplier'] - 1) * 100:+.0f}%). "
            "They are not built from real river data yet. The score only uses the demand change, which is why it "
            "barely moves; the estimated balance column shows the bigger difference."
        )

        st.markdown("#### Suggested actions")
        st.dataframe(actions, width="stretch", hide_index=True)

        briefing_pdf = build_ministry_briefing_pdf(
            latest,
            security,
            briefing,
            summary_text,
            actions,
            rules,
            scenario_impacts,
            scenario_impact_summary,
            breakdown,
            changes,
            changes_summary,
        )
        st.download_button(
            "Download the briefing (PDF)",
            briefing_pdf,
            file_name="kyrgyzstan_energy_situation_briefing.pdf",
            mime="application/pdf",
            disabled=fallback_mode,
            help="Turned off while backup national data is in use." if fallback_mode else None,
        )

    with monthly_tab:
        st.markdown("### What does demand look like month by month?")
        horizon = st.slider("Months ahead", 6, 36, 18, step=6)
        chart_forecast = forecast_from_month(national_df, months=horizon, scenario=DEFAULT_SCENARIO)
        next_year = chart_forecast[chart_forecast["period"].eq("Forecast")].head(ASSESSMENT_MONTHS)
        chart_peaks = peak_demand_summary(chart_forecast)
        peak_cols = st.columns(3)
        peak_cols[0].metric("Busiest winter month", f"{chart_peaks['winter_peak_twh']:.2f} TWh")
        peak_cols[1].metric("Busiest summer month", f"{chart_peaks['summer_peak_twh']:.2f} TWh")
        peak_cols[2].metric("Demand over the next 12 months", f"{next_year['forecast_twh'].sum():.1f} TWh")
        st.plotly_chart(forecast_chart(chart_forecast), width="stretch", theme=None)
        st.caption(
            f"Forecast for {forecast_period(chart_forecast)}. Public electricity data is yearly, so the past months "
            f"shown here are each year's total spread across the months with fixed seasonal weights, not measured "
            f"monthly demand. The model starts after {latest_year}, the latest full year of data; months that have "
            "already passed are left out. The shaded band is a rough range, not a probability."
        )
        with st.expander("Show the forecast numbers"):
            st.dataframe(
                chart_forecast[chart_forecast["period"].eq("Forecast")][
                    ["date", "forecast_twh", "lower_twh", "upper_twh"]
                ]
                .assign(date=lambda frame: frame["date"].dt.strftime("%b %Y"))
                .round(2)
                .rename(
                    columns={
                        "date": "Month",
                        "forecast_twh": "Forecast, TWh",
                        "lower_twh": "Low, TWh",
                        "upper_twh": "High, TWh",
                    }
                ),
                width="stretch",
                hide_index=True,
            )

    with region_tab:
        st.markdown("### Where is electricity used?")
        st.markdown(
            "Kyrgyzstan's grid is split into eight regional power distribution areas (ПЭС). These are network areas, not exact oblast borders, and the official source "
            "reports Osh city and Osh oblast together."
        )
        st.plotly_chart(regional_bar_chart(regional_df), width="stretch", theme=None)
        regional_table = (
            regional_df[["region", "useful_supply_gwh", "demand_share_pct", "demand_per_capita_kwh", "population"]]
            .sort_values("useful_supply_gwh", ascending=False)
            .assign(
                useful_supply_gwh=lambda frame: frame["useful_supply_gwh"].round(0).astype(int),
                demand_share_pct=lambda frame: frame["demand_share_pct"].round(1),
                demand_per_capita_kwh=lambda frame: frame["demand_per_capita_kwh"].round(0).astype(int),
            )
            .rename(
                columns={
                    "region": "Distribution area",
                    "useful_supply_gwh": "Delivered in 2024, GWh (official)",
                    "demand_share_pct": "Share of national use, % (derived)",
                    "demand_per_capita_kwh": "Per person, kWh (derived)",
                    "population": "Population",
                }
            )
        )
        st.dataframe(regional_table, width="stretch", hide_index=True)
        st.caption(
            f"The eight areas delivered {regional_df['useful_supply_gwh'].sum():,.0f} GWh in 2024, about "
            f"{regional_df['demand_share_pct'].sum():.0f}% of national use. The two figures are counted differently, "
            "so the share is a rough comparison, not a reconciliation."
        )

        with st.expander("Sources and how the derived columns are calculated"):
            st.markdown(
                f"""
                - **Delivered (official):** Kyrgyz Electricity Settlement Center, *Brief electricity balance for the
                  Kyrgyz power system for 2024*, section 6.3. Converted from thousand kWh to GWh, nothing estimated.
                - **Population:** [National Statistical Committee]({REGIONAL_POPULATION_SOURCE_URL}), 1 January 2025.
                  Oblast population is matched to each distribution area, so borders may not line up exactly.
                  Osh combines Osh oblast and Osh city.
                - **Per person** divides delivered electricity by population. **Share of national use** divides it
                  by national consumption. Both are derived comparisons, not official statistics.
                - **Not available:** regional production, losses, balance and risk ranking are not published, so they
                  are not estimated here.
                """
            )
            st.dataframe(
                regional_df[
                    ["region", "source_region_label", "useful_supply_gwh", "data_provenance", "source_url"]
                ].rename(
                    columns={
                        "region": "Distribution area",
                        "source_region_label": "Name in source",
                        "useful_supply_gwh": "Delivered, GWh",
                        "data_provenance": "Where the figure is in the source",
                        "source_url": "Source URL",
                    }
                ),
                width="stretch",
                hide_index=True,
            )
        with st.expander("Map"):
            st.caption("Reference points only, not area boundaries.")
            st.plotly_chart(regional_reference_map(regional_df), width="stretch", theme=None)


# --------------------------------------------------------------------------------------------
# About the data
# --------------------------------------------------------------------------------------------
elif page == "About the data":
    page_header(
        "Sources and methods",
        "About the data",
        "Every number on this site comes from a public source. Where something is modelled, estimated, or derived "
        "rather than published, the page says so next to it.",
    )

    st.markdown("### Where the numbers come from")
    st.markdown(
        f"""
        - **National electricity** (production, use, hydropower, trade): [Our World in Data](https://ourworldindata.org/energy),
          yearly, loaded live with a packaged backup copy if the source is down.
        - **Population and access:** World Bank and the [National Statistical Committee]({REGIONAL_POPULATION_SOURCE_URL}).
        - **Regional electricity:** Kyrgyz Electricity Settlement Center, official 2024 balance.
        - **River flow:** Copernicus GloFAS model via the [Open-Meteo Flood API]({OPEN_METEO_FLOOD_DOCS}), monthly
          from 1997. Modelled, not gauge measurements.
        - **Toktogul reservoir:** individual figures from officials quoted in the press; regular figures
          [stopped being published]({TOKTOGUL_RESTRICTION_URL}) in May 2025.
        - **Growing season (April–September):** [{SEASON_SOURCE}]({SEASON_SOURCE_URL}).
        """
    )
    status_lines = [
        f"{status.name}: {'live' if status.status == 'live' else 'backup copy'}"
        + (f", loaded {status.last_updated}" if status.last_updated else "")
        for status in source_statuses
    ]
    if water_status is not None:
        status_lines.append(f"River flow: {'live' if water_status.status == 'live' else 'backup copy'}")
    st.caption("Right now: " + "; ".join(status_lines) + ".")

    st.markdown("### How the risk score works")
    st.markdown(
        """
        The score runs from 0 to 100 and adds up four parts. Higher is safer.

        - **Making enough at home (35 points):** production compared with consumption. Full points need production at 105% of use.
        - **Reliance on hydropower (20 points):** full points up to a 55% hydro share, fewer above that, because dry years hit harder.
        - **How fast demand is growing (20 points):** average growth over recent years. Faster growth lowers the score.
        - **Cushion for the next 12 months (25 points):** this year's production compared with forecast demand for the next 12 months.

        75 or more is *Secure*, 50 to 75 is *Moderate Risk*, and below 50 is *High Risk*. The first and last parts both
        measure whether there is enough electricity, so together they make up 60 of the 100 points. The weights are my
        own planning assumptions, not an official method.
        """
    )

    st.markdown("### How the forecast works")
    st.markdown(
        """
        - Public electricity data is yearly. To get months, each year's total is spread across the months using fixed
          winter-heavy weights. **This is an estimate, not measured monthly data**, so the forecast mostly repeats that
          seasonal shape with a trend.
        - The model is Holt-Winters exponential smoothing (trend plus a 12-month season). If it cannot be fitted, a
          seasonal average with a simple trend is used instead.
        - Dry and wet years are fixed adjustments (see the table below), not built from river data yet.
        - The shaded range around the forecast comes from how far the model missed in the past. It is a rough guide,
          not a probability.
        """
    )
    st.dataframe(
        pd.DataFrame(
            [
                [name, f"{parameters['demand_multiplier']:.2f}", f"{parameters['hydro_multiplier']:.2f}"]
                for name, parameters in SCENARIOS.items()
            ],
            columns=["Kind of year", "Demand multiplier", "Hydropower multiplier"],
        ),
        width="stretch",
        hide_index=True,
    )

    use_col, limit_col = st.columns(2)
    with use_col:
        st.markdown("### Good for")
        st.markdown(
            """
            - Seeing whether water and power are tighter than usual
            - Starting conversations with farmers, students and planners
            - Comparing years and regions using public data
            """
        )
    with limit_col:
        st.markdown("### Not for")
        st.markdown(
            """
            - Running the grid or scheduling power plants
            - Official forecasts, budgets or binding decisions
            - Exact reservoir or river volumes
            """
        )

    st.markdown("### Download the data")
    download_cols = st.columns(2)
    download_cols[0].download_button(
        "National electricity data (CSV)",
        national_df.to_csv(index=False).encode("utf-8"),
        file_name="kyrgyzstan_energy_national.csv",
        mime="text/csv",
    )
    download_cols[1].download_button(
        "Regional 2024 electricity data (CSV)",
        regional_df.to_csv(index=False).encode("utf-8"),
        file_name="kyrgyzstan_pes_useful_supply_2024.csv",
        mime="text/csv",
    )
    st.caption(
        "Code and data files: [github.com/Suiunibraev/kg-energy-dashboard](https://github.com/Suiunibraev/kg-energy-dashboard). "
        "Built with Streamlit, Plotly, pandas and statsmodels."
    )

st.markdown(
    '<div class="kg-footer">Sources: Our World in Data, World Bank, National Statistical Committee, Kyrgyz Electricity '
    "Settlement Center, Copernicus GloFAS via Open-Meteo. Details on the About the data page.</div>",
    unsafe_allow_html=True,
)
