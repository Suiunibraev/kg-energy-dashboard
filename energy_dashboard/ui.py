from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from energy_dashboard.policy import MODERATE_RISK_THRESHOLD, SECURE_THRESHOLD


PALETTE = {
    "ink": "#1f2933",
    "muted": "#5b6673",
    "blue": "#2563eb",
    "teal": "#0f766e",
    "amber": "#b7791f",
    "red": "#b42318",
    "green": "#15803d",
    "violet": "#7c3aed",
    "cyan": "#0891b2",
    "panel": "#f6f8fb",
    "zero_line": "#94a3b8",
}


def apply_theme() -> None:
    import streamlit as st

    st.markdown(
        """
        <style>
        .stApp { background: #f7f9fc; color: #1f2933; }
        .block-container { padding-top: 2rem; padding-bottom: 2.5rem; }
        [data-testid="stSidebar"] { background: #eef3f8; border-right: 1px solid #d9e2ec; }
        [data-testid="stSidebar"] [data-testid="stSidebarContent"] {
            padding-top: 1.25rem;
        }
        [data-testid="stSidebar"] h1 {
            font-size: 1.35rem;
            line-height: 1.25;
            margin: 0 0 0.2rem;
        }
        [data-testid="stSidebar"] h3 {
            color: #52606d;
            font-size: 0.76rem;
            font-weight: 750;
            letter-spacing: 0.06em;
            line-height: 1.2;
            margin: 0.65rem 0 0.4rem;
            text-transform: uppercase;
        }
        [data-testid="stSidebar"] div[role="radiogroup"] {
            gap: 0.35rem;
        }
        [data-testid="stSidebar"] div[role="radiogroup"] label {
            align-items: center;
            background: rgba(255, 255, 255, 0.56);
            border: 1px solid transparent;
            border-radius: 8px;
            color: #334155;
            cursor: pointer;
            min-height: 2.55rem;
            padding: 0.48rem 0.7rem;
            transition: background 120ms ease, border-color 120ms ease, box-shadow 120ms ease;
            width: 100%;
        }
        [data-testid="stSidebar"] div[role="radiogroup"] label:hover {
            background: #ffffff;
            border-color: #cbd5e1;
        }
        [data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {
            background: #ffffff;
            border-color: #93b4db;
            box-shadow: inset 3px 0 0 #2563eb, 0 1px 2px rgba(31, 41, 51, 0.06);
            color: #173b68;
            font-weight: 700;
        }
        [data-testid="stSidebar"] div[role="radiogroup"] label > div:first-child {
            height: 0.55rem;
            margin-right: 0.15rem;
            opacity: 0.22;
            transform: scale(0.62);
            width: 0.55rem;
        }
        [data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) > div:first-child {
            opacity: 0;
            width: 0;
            margin-right: 0;
        }
        [data-testid="stSidebar"] div[role="radiogroup"] label p {
            font-size: 0.92rem;
            line-height: 1.2;
        }
        [data-testid="stSidebar"] hr {
            margin: 0.8rem 0;
        }
        h1, h2, h3 { letter-spacing: 0; color: #17212b; }
        div[data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid #d9e2ec;
            border-radius: 8px;
            padding: 12px 14px;
            box-shadow: 0 1px 2px rgba(31, 41, 51, 0.05);
        }
        div[data-testid="stMetric"] label { color: #52606d; }
        .briefing-panel {
            background: #ffffff;
            border: 1px solid #d9e2ec;
            border-radius: 8px;
            padding: 18px 20px;
            margin: 14px 0 18px;
            box-shadow: 0 1px 3px rgba(31, 41, 51, 0.05);
        }
        .briefing-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 14px;
        }
        .briefing-grid-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .briefing-item {
            border-left: 3px solid #2563eb;
            padding-left: 10px;
            min-height: 66px;
        }
        .briefing-label {
            color: #52606d;
            font-size: 0.78rem;
            text-transform: uppercase;
            font-weight: 700;
        }
        .briefing-value {
            color: #17212b;
            font-size: 1rem;
            line-height: 1.35;
            margin-top: 4px;
            font-weight: 650;
        }
        .section-note {
            color: #52606d;
            font-size: 0.95rem;
            line-height: 1.45;
        }
        .source-pill {
            display: inline-block;
            border: 1px solid #cbd5e1;
            border-radius: 999px;
            padding: 4px 10px;
            margin: 0 6px 6px 0;
            background: #fff;
            color: #334155;
            font-size: 0.82rem;
        }
        @media (max-width: 900px) {
            .briefing-grid { grid-template-columns: 1fr; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def line_chart(national: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=national["year"],
            y=national["production_twh"],
            name="Production",
            mode="lines+markers",
            line=dict(color=PALETTE["teal"], width=3),
            hovertemplate="<b>Year:</b> %{x}<br><b>Production:</b> %{y:.2f} TWh<extra>Electricity generated domestically in Kyrgyzstan.</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=national["year"],
            y=national["consumption_twh"],
            name="Consumption",
            mode="lines+markers",
            line=dict(color=PALETTE["blue"], width=3),
            hovertemplate="<b>Year:</b> %{x}<br><b>Consumption:</b> %{y:.2f} TWh<extra>Total electricity demand or final consumption.</extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=420,
        yaxis_title="TWh",
        xaxis_title="Year",
        legend_title_text="",
        hovermode="x unified",
    )
    return fig


def balance_chart(national: pd.DataFrame) -> go.Figure:
    colors = [PALETTE["green"] if value >= 0 else PALETTE["red"] for value in national["domestic_gap_twh"]]
    fig = go.Figure(
        go.Bar(
            x=national["year"],
            y=national["domestic_gap_twh"],
            marker_color=colors,
            name="Domestic production gap",
            hovertemplate="<b>Year:</b> %{x}<br><b>Domestic gap:</b> %{y:.2f} TWh<extra>Production minus consumption before imports and exports.</extra>",
        )
    )
    fig.add_hline(y=0, line_color=PALETTE["zero_line"], line_width=1)
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=320,
        yaxis_title="TWh",
        xaxis_title="Year",
        title="Shortfall before imports (production minus use)",
        showlegend=False,
    )
    return fig


def generation_mix_chart(national: pd.DataFrame) -> go.Figure:
    mix_columns = [column for column in ["hydro_twh", "thermal_twh", "solar_twh", "wind_twh"] if column in national]
    mix = national[["year", *mix_columns]].melt("year", var_name="source", value_name="twh")
    labels = {
        "hydro_twh": "Hydropower",
        "thermal_twh": "Fossil / thermal",
        "solar_twh": "Solar",
        "wind_twh": "Wind",
    }
    mix["source"] = mix["source"].map(labels)
    fig = px.area(
        mix,
        x="year",
        y="twh",
        color="source",
        color_discrete_map={
            "Hydropower": PALETTE["teal"],
            "Fossil / thermal": PALETTE["amber"],
            "Solar": PALETTE["cyan"],
            "Wind": PALETTE["violet"],
        },
    )
    fig.update_traces(
        hovertemplate="<b>Year:</b> %{x}<br><b>Generation:</b> %{y:.2f} TWh<extra>Annual electricity generation by source.</extra>"
    )
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=340,
        yaxis_title="TWh",
        xaxis_title="Year",
        legend_title_text="",
    )
    return fig


def energy_mix_share_chart(national: pd.DataFrame) -> go.Figure:
    mix_columns = [column for column in ["hydro_twh", "thermal_twh", "solar_twh", "wind_twh"] if column in national]
    mix = national[["year", *mix_columns]].copy()
    total = mix[mix_columns].sum(axis=1).replace(0, pd.NA)
    for column in mix_columns:
        mix[column] = mix[column] / total * 100
    mix = mix.melt("year", var_name="source", value_name="share")
    labels = {
        "hydro_twh": "Hydropower",
        "thermal_twh": "Fossil / thermal",
        "solar_twh": "Solar",
        "wind_twh": "Wind",
    }
    mix["source"] = mix["source"].map(labels)
    fig = px.bar(
        mix,
        x="year",
        y="share",
        color="source",
        color_discrete_map={
            "Hydropower": PALETTE["teal"],
            "Fossil / thermal": PALETTE["amber"],
            "Solar": PALETTE["cyan"],
            "Wind": PALETTE["violet"],
        },
    )
    fig.update_traces(
        hovertemplate="<b>Year:</b> %{x}<br><b>Share:</b> %{y:.1f}%<extra>Share of annual electricity generation by source.</extra>"
    )
    fig.update_layout(
        barmode="stack",
        margin=dict(l=20, r=20, t=30, b=20),
        height=340,
        yaxis_title="Generation mix, %",
        xaxis_title="Year",
        legend_title_text="",
    )
    return fig


def trade_chart(national: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=national["year"],
            y=national["imports_twh"],
            name="Imports",
            marker_color=PALETTE["blue"],
            hovertemplate="<b>Year:</b> %{x}<br><b>Imports:</b> %{y:.2f} TWh<extra>Electricity brought into Kyrgyzstan from other systems.</extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            x=national["year"],
            y=-national["exports_twh"],
            name="Exports",
            marker_color=PALETTE["green"],
            hovertemplate="<b>Year:</b> %{x}<br><b>Exports:</b> %{customdata:.2f} TWh<extra>Electricity sent from Kyrgyzstan to other systems.</extra>",
            customdata=national["exports_twh"],
        )
    )
    fig.add_trace(
        go.Scatter(
            x=national["year"],
            y=national["imports_twh"] - national["exports_twh"],
            name="Net imports",
            mode="lines+markers",
            line=dict(color=PALETTE["ink"], width=3),
            hovertemplate="<b>Year:</b> %{x}<br><b>Net imports:</b> %{y:.2f} TWh<extra>Imports minus exports. Higher values indicate greater import dependence.</extra>",
        )
    )
    fig.add_hline(y=0, line_color=PALETTE["zero_line"], line_width=1)
    fig.update_layout(
        barmode="relative",
        margin=dict(l=20, r=20, t=30, b=20),
        height=340,
        yaxis_title="TWh",
        xaxis_title="Year",
        title="Electricity bought from and sold to neighbours",
        legend_title_text="",
        hovermode="x unified",
    )
    return fig


def time_intelligence_chart(national: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=national["year"],
            y=national["demand_yoy_pct"],
            name="Demand YoY",
            marker_color=PALETTE["blue"],
            hovertemplate="<b>Year:</b> %{x}<br><b>Demand YoY:</b> %{y:.1f}%<extra>Year-on-year growth in electricity consumption.</extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            x=national["year"],
            y=national["production_yoy_pct"],
            name="Production YoY",
            marker_color=PALETTE["teal"],
            hovertemplate="<b>Year:</b> %{x}<br><b>Production YoY:</b> %{y:.1f}%<extra>Year-on-year growth in domestic electricity generation.</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=national["year"],
            y=national["seasonal_deviation_index"],
            name="Deviation from 3-year demand trend",
            mode="lines+markers",
            line=dict(color=PALETTE["ink"], width=3),
            hovertemplate="<b>Year:</b> %{x}<br><b>Trend deviation:</b> %{y:.1f}%<extra>Latest demand compared with the 3-year rolling demand trend.</extra>",
        )
    )
    fig.add_hline(y=0, line_color=PALETTE["zero_line"], line_width=1)
    fig.update_layout(
        barmode="group",
        margin=dict(l=20, r=20, t=30, b=20),
        height=360,
        yaxis_title="Percent",
        xaxis_title="Year",
        title="Year-on-year change and trend deviation",
        legend_title_text="",
        hovermode="x unified",
    )
    return fig


def scenario_spread_chart(scenarios: pd.DataFrame) -> go.Figure:
    fig = px.line(
        scenarios,
        x="date",
        y="forecast_twh",
        color="scenario",
        color_discrete_map={
            "Dry year": PALETTE["red"],
            "Normal year": PALETTE["blue"],
            "Wet year": PALETTE["teal"],
        },
    )
    fig.update_traces(line=dict(width=3))
    fig.update_traces(
        hovertemplate="<b>Month:</b> %{x|%b %Y}<br><b>Forecast demand:</b> %{y:.2f} TWh<extra>Scenario-based monthly demand forecast.</extra>"
    )
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=360,
        yaxis_title="Monthly demand, TWh",
        xaxis_title="",
        title="Scenario spread",
        legend_title_text="",
        hovermode="x unified",
    )
    return fig


def security_gauge(score: float, label: str) -> go.Figure:
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=score,
            number={"suffix": "/100"},
            title={"text": label},
            gauge={
                "axis": {"range": [0, 100]},
                "bar": {"color": PALETTE["ink"]},
                "steps": [
                    {"range": [0, MODERATE_RISK_THRESHOLD], "color": "#fee2e2"},
                    {"range": [MODERATE_RISK_THRESHOLD, SECURE_THRESHOLD], "color": "#fef3c7"},
                    {"range": [SECURE_THRESHOLD, 100], "color": "#dcfce7"},
                ],
                "threshold": {"line": {"color": PALETTE["red"], "width": 3}, "value": MODERATE_RISK_THRESHOLD},
            },
        )
    )
    # Wide side margins keep the "0" and "100" axis labels from being clipped.
    fig.update_layout(margin=dict(l=40, r=40, t=40, b=10), height=260)
    return fig


def regional_bar_chart(regional: pd.DataFrame) -> go.Figure:
    ordered = regional.sort_values("useful_supply_gwh", ascending=True)
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=ordered["region"],
            x=ordered["useful_supply_gwh"],
            orientation="h",
            name="Useful supply",
            marker_color=PALETTE["blue"],
            hovertemplate="<b>%{y}</b><br>Electricity delivered: %{x:,.0f} GWh<extra>Official 2024 useful supply through this distribution area (ПЭС).</extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=430,
        xaxis_title="Electricity delivered in 2024, GWh",
        yaxis_title="",
        legend_title_text="",
    )
    return fig


def regional_reference_map(regional: pd.DataFrame) -> go.Figure:
    """Map official ПЭС useful-supply reference points with auditable hover detail."""
    mapped = regional.copy()
    reported_total = float(mapped["useful_supply_gwh"].sum())
    mapped["reported_supply_share_pct"] = (
        mapped["useful_supply_gwh"] / reported_total * 100 if reported_total > 0 else 0
    )
    mapped["population_display"] = mapped["population"].map(
        lambda value: f"{value:,.0f}" if pd.notna(value) else "Not available"
    )
    mapped["per_capita_display"] = mapped["demand_per_capita_kwh"].map(
        lambda value: f"{value:,.0f} kWh" if pd.notna(value) else "Not available"
    )
    mapped["supply_share_display"] = mapped["reported_supply_share_pct"].map(
        lambda value: f"{value:.1f}%" if pd.notna(value) else "Not available"
    )
    mapped["quality_provenance"] = (
        mapped["useful_supply_data_quality"].fillna(mapped["data_quality"]).fillna("Not available")
        + " — "
        + mapped["data_provenance"].fillna("Provenance not available")
    )

    maximum = float(mapped["useful_supply_gwh"].max())
    marker_sizes = mapped["useful_supply_gwh"] / maximum * 34 + 10 if maximum > 0 else 14
    customdata = mapped[
        [
            "source_region_label",
            "region",
            "population_display",
            "population_data_quality",
            "per_capita_display",
            "supply_share_display",
            "quality_provenance",
            "population_alignment_note",
        ]
    ].to_numpy()

    fig = go.Figure(
        go.Scattermapbox(
            lat=mapped["lat"],
            lon=mapped["lon"],
            mode="markers",
            marker={
                "size": marker_sizes,
                "color": mapped["useful_supply_gwh"],
                "colorscale": [[0, "#93c5fd"], [1, PALETTE["blue"]]],
                "showscale": True,
                "colorbar": {"title": "GWh", "thickness": 12},
                "opacity": 0.82,
                "sizemode": "diameter",
            },
            customdata=customdata,
            hovertemplate=(
                "<b>ПЭС service territory:</b> %{customdata[0]}<br>"
                "<b>Dashboard region:</b> %{customdata[1]}<br>"
                "<b>Official useful supply:</b> %{marker.color:,.1f} GWh<br>"
                "<b>Population:</b> %{customdata[2]}<br>"
                "<b>Population quality:</b> %{customdata[3]}<br>"
                "<b>Useful supply per capita:</b> %{customdata[4]}<br>"
                "<b>Share of reported national ПЭС useful supply:</b> %{customdata[5]}<br>"
                "<b>Supply quality / provenance:</b> %{customdata[6]}<br>"
                "<b>Population alignment:</b> %{customdata[7]}"
                "<extra></extra>"
            ),
        )
    )
    fig.update_layout(
        mapbox={"style": "open-street-map", "center": {"lat": 41.4, "lon": 74.6}, "zoom": 5.2},
        margin={"l": 0, "r": 0, "t": 10, "b": 0},
        height=470,
        showlegend=False,
    )
    return fig


def forecast_chart(forecast: pd.DataFrame) -> go.Figure:
    estimated_history = forecast[forecast["period"].eq("Estimated history")]
    future = forecast[forecast["period"].eq("Forecast")]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=estimated_history["date"],
            y=estimated_history["forecast_twh"],
            name="Estimated past months (yearly totals spread by month)",
            line=dict(color=PALETTE["ink"], width=2),
            hovertemplate="<b>Month:</b> %{x|%b %Y}<br><b>Estimated:</b> %{y:.2f} TWh<extra>Annual total spread across months with fixed seasonal weights; not measured monthly data.</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=future["date"],
            y=future["upper_twh"],
            name="Illustrative upper model range",
            mode="lines",
            line=dict(width=0),
            showlegend=False,
            hovertemplate="<b>Month:</b> %{x|%b %Y}<br><b>Illustrative upper model range:</b> %{y:.2f} TWh<extra>Uncalibrated model range derived from residual variation; not a probabilistic confidence interval.</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=future["date"],
            y=future["lower_twh"],
            name="Illustrative lower model range",
            mode="lines",
            fill="tonexty",
            fillcolor="rgba(37, 99, 235, 0.16)",
            line=dict(width=0),
            hovertemplate="<b>Month:</b> %{x|%b %Y}<br><b>Illustrative lower model range:</b> %{y:.2f} TWh<extra>Uncalibrated model range derived from residual variation; not a probabilistic confidence interval.</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=future["date"],
            y=future["forecast_twh"],
            name="Model forecast",
            line=dict(color=PALETTE["blue"], width=3),
            hovertemplate="<b>Month:</b> %{x|%b %Y}<br><b>Forecast demand:</b> %{y:.2f} TWh<extra>Scenario-adjusted demand forecast for planning, not dispatch.</extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=460,
        yaxis_title="Monthly demand, TWh",
        xaxis_title="",
        hovermode="x unified",
        legend_title_text="",
    )
    return fig


def naryn_flow_chart(monthly: pd.DataFrame, years: int = 6) -> go.Figure:
    """Recent monthly modelled flow against the usual range for each calendar month."""
    recent = monthly[monthly["date"] >= monthly["date"].max() - pd.DateOffset(years=years)]
    fig = go.Figure()
    for start in recent.loc[recent["month_num"].eq(4), "date"]:
        fig.add_vrect(
            x0=start,
            x1=start + pd.DateOffset(months=6),
            fillcolor="rgba(21, 128, 61, 0.07)",
            line_width=0,
            layer="below",
        )
    fig.add_trace(
        go.Scatter(
            x=recent["date"],
            y=recent["p90_m3s"],
            mode="lines",
            line=dict(width=0),
            showlegend=False,
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=recent["date"],
            y=recent["p10_m3s"],
            name="Usual range (10th–90th percentile, 1997–2024)",
            mode="lines",
            fill="tonexty",
            fillcolor="rgba(8, 145, 178, 0.15)",
            line=dict(width=0),
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=recent["date"],
            y=recent["normal_m3s"],
            name="Average for that month",
            line=dict(color=PALETTE["muted"], width=1.5, dash="dot"),
            hovertemplate="<b>%{x|%b %Y}</b><br>Average: %{y:.0f} m³/s<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=recent["date"],
            y=recent["mean_discharge_m3s"],
            name="Modelled Naryn flow",
            line=dict(color=PALETTE["blue"], width=2.5),
            customdata=recent[["anomaly_pct", "season"]],
            hovertemplate="<b>%{x|%b %Y}</b><br>Flow: %{y:.0f} m³/s<br>vs average: %{customdata[0]:+.0f}%"
            "<br>%{customdata[1]}<extra></extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=420,
        yaxis_title="Monthly mean flow, m³/s (modelled)",
        xaxis_title="",
        hovermode="x unified",
        legend=dict(orientation="h", y=-0.15),
    )
    return fig


def irrigation_season_chart(season: pd.DataFrame) -> go.Figure:
    colors = [PALETTE["red"] if value < -20 else PALETTE["teal"] if value > 20 else PALETTE["zero_line"] for value in season["anomaly_pct"]]
    fig = go.Figure(
        go.Bar(
            x=season["year"],
            y=season["anomaly_pct"],
            marker_color=colors,
            hovertemplate="<b>%{x}</b><br>April–September flow vs average: %{y:+.0f}%<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=PALETTE["zero_line"])
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=340,
        yaxis_title="vs 1997–2024 average, %",
        xaxis_title="",
        showlegend=False,
    )
    return fig


def carryover_chart(paired: pd.DataFrame) -> go.Figure:
    fig = go.Figure(
        go.Scatter(
            x=paired["previous_summer_flow_m3s"],
            y=paired["hydro_twh"],
            mode="markers+text",
            text=paired["year"],
            textposition="top center",
            textfont=dict(size=10, color=PALETTE["muted"]),
            marker=dict(size=9, color=PALETTE["blue"]),
            hovertemplate="<b>%{text}</b><br>Previous April–September flow: %{x:.0f} m³/s"
            "<br>Hydropower output: %{y:.1f} TWh<extra></extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=20, r=20, t=30, b=20),
        height=420,
        xaxis_title="Previous year's April–September modelled Naryn flow, m³/s",
        yaxis_title="Hydropower output that year, TWh",
        showlegend=False,
    )
    return fig
