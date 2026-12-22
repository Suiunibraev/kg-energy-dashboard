from __future__ import annotations

from html import escape

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio

from energy_dashboard.policy import MODERATE_RISK_THRESHOLD, SECURE_THRESHOLD


PALETTE = {
    "ink": "#1c2430",
    "muted": "#5f6b78",
    "blue": "#1d4e89",
    "teal": "#0e7c86",
    "amber": "#c27c0e",
    "red": "#b5452c",
    "green": "#3f7d4e",
    "violet": "#6b5b95",
    "cyan": "#3a9fc0",
    "panel": "#ffffff",
    "grid": "#ebe7de",
    "zero_line": "#a8b0ba",
}

FONT_FAMILY = "Plex Sans, IBM Plex Sans, Helvetica Neue, Arial, sans-serif"
HEADING_FAMILY = "Source Serif, Source Serif 4, Georgia, serif"

# One shared Plotly look for every chart on the site, so the figures read as a set.
pio.templates["kg"] = go.layout.Template(
    layout=dict(
        font=dict(family=FONT_FAMILY, size=13, color=PALETTE["ink"]),
        title=dict(
            font=dict(family=FONT_FAMILY, size=14, color=PALETTE["muted"]),
            x=0,
            xanchor="left",
            y=0.98,
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=[PALETTE[key] for key in ("blue", "teal", "amber", "red", "violet", "green")],
        xaxis=dict(
            showgrid=False,
            showline=True,
            linecolor="#cfc9bc",
            ticks="outside",
            tickcolor="#cfc9bc",
            ticklen=4,
            tickfont=dict(color=PALETTE["muted"], size=12),
            title=dict(font=dict(color=PALETTE["muted"], size=12), standoff=10),
            zeroline=False,
        ),
        yaxis=dict(
            showgrid=True,
            gridcolor=PALETTE["grid"],
            zeroline=False,
            showline=False,
            tickfont=dict(color=PALETTE["muted"], size=12),
            title=dict(font=dict(color=PALETTE["muted"], size=12), standoff=10),
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
            font=dict(size=12, color=PALETTE["ink"]),
            bgcolor="rgba(0,0,0,0)",
        ),
        hoverlabel=dict(
            bgcolor="#ffffff",
            bordercolor="#d8d2c5",
            font=dict(family=FONT_FAMILY, size=12, color=PALETTE["ink"]),
        ),
        bargap=0.25,
    )
)
pio.templates.default = "plotly_white+kg"


THEME_CSS = """
<style>
/* ---------- page frame ---------- */
.block-container { padding-top: 2.6rem; padding-bottom: 3rem; max-width: 1180px; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMain"] h1 { letter-spacing: -0.01em; line-height: 1.12; }
[data-testid="stMain"] h2, [data-testid="stMain"] h3 { letter-spacing: -0.005em; }
[data-testid="stMain"] h3 { margin-top: 1.6rem; padding-top: 1.1rem; border-top: 1px solid #e2ddd2; }
[data-testid="stMain"] [data-testid="stColumn"] h3,
[data-testid="stMain"] [data-testid="stExpander"] h3,
[data-testid="stMain"] .stTabs h3 { border-top: 0; padding-top: 0; margin-top: 0.6rem; }
[data-testid="stMain"] h4 { margin-top: 1.2rem; }
[data-testid="stMain"] p, [data-testid="stMain"] li { line-height: 1.6; }
[data-testid="stCaptionContainer"], .stCaption { color: #6b7480; line-height: 1.5; }
[data-testid="stMain"] a { text-underline-offset: 2px; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding-top: 0.6rem; }
.kg-brand { display: flex; gap: 0.7rem; align-items: center; margin: 0.2rem 0 1.6rem; }
.kg-brand-mark {
    width: 38px; height: 38px; border-radius: 9px; flex: none;
    background: linear-gradient(160deg, #2f6aa8 0%, #0e7c86 100%);
    display: flex; align-items: center; justify-content: center;
    box-shadow: inset 0 0 0 1px rgba(255,255,255,0.12);
}
.kg-brand-name { font-family: "Source Serif", Georgia, serif; font-size: 1.12rem; font-weight: 600; line-height: 1.15; color: #f4f7fa; }
.kg-brand-sub { font-size: 0.74rem; color: #93a8bd; letter-spacing: 0.04em; margin-top: 2px; }
.kg-side-label {
    color: #8299b0; font-size: 0.7rem; font-weight: 600; letter-spacing: 0.12em;
    text-transform: uppercase; margin: 0 0 0.45rem 0.15rem;
}
[data-testid="stSidebar"] div[role="radiogroup"] { gap: 0.2rem; width: 100%; }
[data-testid="stSidebar"] div[role="radiogroup"] label {
    width: 100%; margin: 0; padding: 0.55rem 0.75rem; border-radius: 8px;
    color: #c9d5e1; cursor: pointer; transition: background 120ms ease, color 120ms ease;
}
[data-testid="stSidebar"] div[role="radiogroup"] label:hover { background: rgba(255,255,255,0.06); color: #ffffff; }
[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {
    background: rgba(255,255,255,0.1); color: #ffffff; box-shadow: inset 3px 0 0 #5fb3c9;
}
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child:not([data-testid]) { display: none; }
[data-testid="stSidebar"] div[role="radiogroup"] label p { font-size: 0.95rem; font-weight: 500; }
[data-testid="stSidebar"] hr { border-color: #2a4562; margin: 1.2rem 0; }
.kg-status { list-style: none; padding: 0; margin: 0; }
.kg-status li { display: flex; align-items: center; gap: 0.5rem; font-size: 0.85rem; color: #c9d5e1; padding: 0.22rem 0.15rem; }
.kg-dot { width: 7px; height: 7px; border-radius: 50%; flex: none; }
.kg-dot.live { background: #5cc48b; box-shadow: 0 0 0 3px rgba(92,196,139,0.18); }
.kg-dot.backup { background: #e0a43a; box-shadow: 0 0 0 3px rgba(224,164,58,0.18); }
.kg-status-tag { margin-left: auto; color: #8299b0; font-size: 0.75rem; }
.kg-side-note { color: #7f94a9; font-size: 0.75rem; margin-top: 0.6rem; padding-left: 0.15rem; }

/* ---------- page header ---------- */
.kg-eyebrow {
    color: #0e7c86; font-size: 0.76rem; font-weight: 600; letter-spacing: 0.14em;
    text-transform: uppercase; margin-bottom: 0.4rem;
}
.kg-lede { font-size: 1.08rem; color: #3b4652; line-height: 1.65; max-width: 46rem; margin: 0.3rem 0 0.6rem; }

/* ---------- metric cards ---------- */
div[data-testid="stMetric"] {
    background: #ffffff; border: 1px solid #e2ddd2; border-radius: 12px;
    padding: 14px 16px 12px; box-shadow: 0 1px 2px rgba(28,36,48,0.04);
}
div[data-testid="stMetric"] [data-testid="stMetricLabel"] p { color: #5f6b78; font-size: 0.84rem; }
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-family: "Source Serif", Georgia, serif; font-weight: 600; letter-spacing: -0.01em; color: #1c2430;
}

/* ---------- Home: water and power panels ---------- */
.kg-kicker { display: flex; align-items: center; gap: 0.55rem; margin: 0.4rem 0 0.7rem; }
.kg-kicker span.bar { width: 22px; height: 4px; border-radius: 2px; }
.kg-kicker span.text { font-size: 0.78rem; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: #3b4652; }
.kg-callout {
    background: #ffffff; border: 1px solid #e2ddd2; border-left: 4px solid #1d4e89;
    border-radius: 10px; padding: 0.75rem 1rem; color: #2e3944; font-size: 0.95rem; line-height: 1.55; margin-top: 0.2rem;
}
.kg-callout.water { border-left-color: #0e7c86; }
.kg-callout.power { border-left-color: #c27c0e; }
.kg-callout strong { color: #1c2430; }

/* ---------- briefing panel (risk tab) ---------- */
.briefing-panel {
    background: #ffffff; border: 1px solid #e2ddd2; border-radius: 12px;
    padding: 18px 20px; margin: 14px 0 18px; box-shadow: 0 1px 2px rgba(28,36,48,0.04);
}
.briefing-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 18px 22px; }
.briefing-grid-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.briefing-item { border-left: 3px solid #1d4e89; padding-left: 12px; min-height: 66px; }
.briefing-label { color: #6b7480; font-size: 0.72rem; letter-spacing: 0.1em; text-transform: uppercase; font-weight: 600; }
.briefing-value { color: #1c2430; font-size: 1rem; line-height: 1.4; margin-top: 5px; font-weight: 600; }
.section-note { color: #5f6b78; font-size: 0.95rem; line-height: 1.5; }
.source-pill {
    display: inline-block; border: 1px solid #d8d2c5; border-radius: 999px; padding: 4px 10px;
    margin: 0 6px 6px 0; background: #fff; color: #3b4652; font-size: 0.82rem;
}

/* ---------- charts, tables, tabs, expanders ---------- */
[data-testid="stPlotlyChart"] {
    background: #ffffff; border: 1px solid #e2ddd2; border-radius: 12px; padding: 10px 8px 4px;
}
[data-testid="stPlotlyChart"] text.number { font-family: "Source Serif", Georgia, serif !important; font-weight: 600 !important; }
[data-testid="stDataFrame"] { border-radius: 10px; }
.stTabs [data-baseweb="tab-list"] { gap: 1.4rem; border-bottom: 1px solid #e2ddd2; }
.stTabs [data-baseweb="tab"] { padding: 0.6rem 0.1rem; }
.stTabs [data-baseweb="tab"] p { font-size: 0.95rem; font-weight: 500; }
[data-testid="stExpander"] details { background: #ffffff; border-color: #e2ddd2; border-radius: 10px; }
[data-testid="stExpander"] summary p { font-weight: 500; }
.stDownloadButton button, .stButton button { border-radius: 8px; font-weight: 500; }

/* ---------- Home: "where to look next" cards ---------- */
.kg-card-title { font-family: "Source Serif", Georgia, serif; font-size: 1.1rem; font-weight: 600; color: #1c2430; margin: 0.15rem 0 0.35rem; }
.kg-card-body { color: #4a5561; font-size: 0.92rem; line-height: 1.5; min-height: 4.2rem; }
[class*="st-key-nextcard"] { background: #ffffff; transition: border-color 120ms ease, box-shadow 120ms ease; }
[class*="st-key-nextcard"]:hover { border-color: #c9c1b1; box-shadow: 0 2px 8px rgba(28,36,48,0.06); }

/* ---------- footer ---------- */
.kg-footer { margin-top: 2.5rem; padding-top: 1rem; border-top: 1px solid #e2ddd2; color: #7a838e; font-size: 0.82rem; line-height: 1.55; }

/* ---------- scroll effects ----------
   Pure CSS scroll-driven animations: no JavaScript, so they work inside Streamlit.
   Browsers without support (or visitors who ask for reduced motion) just see the page as normal. */
.kg-progress { display: none; }
@supports (animation-timeline: view()) {
    @media (prefers-reduced-motion: no-preference) {
        @keyframes kg-rise {
            from { opacity: 0; transform: translateY(28px) scale(0.985); }
            to { opacity: 1; transform: none; }
        }
        @keyframes kg-fade-left {
            from { opacity: 0; transform: translateX(-18px); }
            to { opacity: 1; transform: none; }
        }
        @keyframes kg-grow { from { transform: scaleX(0); } to { transform: scaleX(1); } }
        [data-testid="stMain"] [data-testid="stPlotlyChart"],
        [data-testid="stMain"] div[data-testid="stMetric"],
        [data-testid="stMain"] [data-testid="stDataFrame"],
        [data-testid="stMain"] .kg-callout,
        [data-testid="stMain"] .briefing-panel,
        [class*="st-key-nextcard"] {
            animation: kg-rise linear both;
            animation-timeline: view();
            animation-range: entry 0% entry 70%;
        }
        [data-testid="stMain"] h3, [data-testid="stMain"] .kg-kicker {
            animation: kg-fade-left linear both;
            animation-timeline: view();
            animation-range: entry 0% entry 90%;
        }
        .kg-progress {
            display: block; position: fixed; top: 0; left: 0; right: 0; height: 3px; z-index: 999990;
            background: linear-gradient(90deg, #0e7c86, #1d4e89 60%, #c27c0e);
            transform-origin: 0 50%;
            animation: kg-grow linear both;
            animation-timeline: scroll(nearest block);
        }
    }
}

@media (max-width: 900px) {
    .briefing-grid { grid-template-columns: 1fr; }
    .block-container { padding-top: 1.6rem; }
}
</style>
"""

BRAND_MARK_SVG = (
    '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="M3 15.5c2.2 0 2.2-1.6 4.5-1.6s2.3 1.6 4.5 1.6 2.3-1.6 4.5-1.6 2.3 1.6 4.5 1.6" '
    'stroke="#e6f3f6" stroke-width="1.8" stroke-linecap="round"/>'
    '<path d="M3 19.5c2.2 0 2.2-1.6 4.5-1.6s2.3 1.6 4.5 1.6 2.3-1.6 4.5-1.6 2.3 1.6 4.5 1.6" '
    'stroke="#e6f3f6" stroke-opacity="0.55" stroke-width="1.8" stroke-linecap="round"/>'
    '<path d="M13.2 2.8 8.6 10.2h3.6l-1.1 4.6 4.8-7.6h-3.7l1-4.4Z" fill="#ffd27a"/>'
    "</svg>"
)


def apply_theme() -> None:
    import streamlit as st

    st.markdown(THEME_CSS, unsafe_allow_html=True)
    # Thin reading-progress bar along the top, driven by the page's scroll position.
    st.markdown('<div class="kg-progress"></div>', unsafe_allow_html=True)


def sidebar_brand(title: str, subtitle: str) -> str:
    return (
        f'<div class="kg-brand"><div class="kg-brand-mark">{BRAND_MARK_SVG}</div>'
        f'<div><div class="kg-brand-name">{escape(title)}</div>'
        f'<div class="kg-brand-sub">{escape(subtitle)}</div></div></div>'
    )


def sidebar_status(rows: list[tuple[str, bool]]) -> str:
    items = "".join(
        f'<li><span class="kg-dot {"live" if live else "backup"}"></span>{escape(name)}'
        f'<span class="kg-status-tag">{"Live" if live else "Backup copy"}</span></li>'
        for name, live in rows
    )
    return f'<ul class="kg-status">{items}</ul>'


def page_header(eyebrow: str, title: str, lede: str | None = None) -> None:
    """Small uppercase label, serif title and an optional intro paragraph."""
    import streamlit as st

    st.markdown(f'<div class="kg-eyebrow">{escape(eyebrow)}</div>', unsafe_allow_html=True)
    st.title(title)
    if lede:
        st.markdown(f'<p class="kg-lede">{lede}</p>', unsafe_allow_html=True)


def kicker(text: str, color: str) -> str:
    return (
        f'<div class="kg-kicker"><span class="bar" style="background:{color}"></span>'
        f'<span class="text">{escape(text)}</span></div>'
    )


def line_chart(national: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=national["year"],
            y=national["production_twh"],
            name="Production",
            mode="lines+markers",
            marker=dict(size=5),
            line=dict(color=PALETTE["teal"], width=2.5),
            hovertemplate="<b>Year:</b> %{x}<br><b>Production:</b> %{y:.2f} TWh<extra>Electricity generated domestically in Kyrgyzstan.</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=national["year"],
            y=national["consumption_twh"],
            name="Consumption",
            mode="lines+markers",
            marker=dict(size=5),
            line=dict(color=PALETTE["blue"], width=2.5),
            hovertemplate="<b>Year:</b> %{x}<br><b>Consumption:</b> %{y:.2f} TWh<extra>Total electricity demand or final consumption.</extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=10, r=22, t=44, b=16),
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
        margin=dict(l=10, r=22, t=48, b=16),
        height=420,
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
        margin=dict(l=10, r=22, t=44, b=16),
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
    # Division by a column holding pd.NA leaves object dtype, which makes Plotly draw grouped bars.
    mix["share"] = pd.to_numeric(mix["share"], errors="coerce")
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
        margin=dict(l=10, r=22, t=44, b=16),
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
            marker=dict(size=5),
            line=dict(color=PALETTE["ink"], width=2.5),
            hovertemplate="<b>Year:</b> %{x}<br><b>Net imports:</b> %{y:.2f} TWh<extra>Imports minus exports. Higher values indicate greater import dependence.</extra>",
        )
    )
    fig.add_hline(y=0, line_color=PALETTE["zero_line"], line_width=1)
    fig.update_layout(
        barmode="relative",
        margin=dict(l=10, r=22, t=78, b=16),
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
            marker=dict(size=5),
            line=dict(color=PALETTE["ink"], width=2.5),
            hovertemplate="<b>Year:</b> %{x}<br><b>Trend deviation:</b> %{y:.1f}%<extra>Latest demand compared with the 3-year rolling demand trend.</extra>",
        )
    )
    fig.add_hline(y=0, line_color=PALETTE["zero_line"], line_width=1)
    fig.update_layout(
        barmode="group",
        margin=dict(l=10, r=22, t=78, b=16),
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
    fig.update_traces(line=dict(width=2.5))
    fig.update_traces(
        hovertemplate="<b>Month:</b> %{x|%b %Y}<br><b>Forecast demand:</b> %{y:.2f} TWh<extra>Scenario-based monthly demand forecast.</extra>"
    )
    fig.update_layout(
        margin=dict(l=10, r=22, t=78, b=16),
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
            number={"suffix": "/100", "font": {"family": HEADING_FAMILY, "size": 44, "color": PALETTE["ink"]}},
            title={"text": label, "font": {"size": 15, "color": PALETTE["muted"]}},
            gauge={
                "axis": {"range": [0, 100]},
                "bar": {"color": PALETTE["ink"], "thickness": 0.28},
                "bgcolor": "#ffffff",
                "borderwidth": 0,
                "steps": [
                    {"range": [0, MODERATE_RISK_THRESHOLD], "color": "#f6ddd5"},
                    {"range": [MODERATE_RISK_THRESHOLD, SECURE_THRESHOLD], "color": "#f8ebcf"},
                    {"range": [SECURE_THRESHOLD, 100], "color": "#dcebdc"},
                ],
                "threshold": {"line": {"color": PALETTE["red"], "width": 3}, "value": MODERATE_RISK_THRESHOLD},
            },
        )
    )
    # Wide side margins keep the "0" and "100" axis labels from being clipped.
    fig.update_layout(margin=dict(l=48, r=48, t=40, b=16), height=260)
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
        margin=dict(l=10, r=22, t=16, b=16),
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
                "colorscale": [[0, "#a9c4e2"], [1, PALETTE["blue"]]],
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
            fillcolor="rgba(29, 78, 137, 0.14)",
            line=dict(width=0),
            hovertemplate="<b>Month:</b> %{x|%b %Y}<br><b>Illustrative lower model range:</b> %{y:.2f} TWh<extra>Uncalibrated model range derived from residual variation; not a probabilistic confidence interval.</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=future["date"],
            y=future["forecast_twh"],
            name="Model forecast",
            line=dict(color=PALETTE["blue"], width=2.5),
            hovertemplate="<b>Month:</b> %{x|%b %Y}<br><b>Forecast demand:</b> %{y:.2f} TWh<extra>Scenario-adjusted demand forecast for planning, not dispatch.</extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=10, r=22, t=44, b=16),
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
            fillcolor="rgba(63, 125, 78, 0.08)",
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
            fillcolor="rgba(14, 124, 134, 0.14)",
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
        margin=dict(l=10, r=22, t=44, b=16),
        height=420,
        yaxis_title="Monthly mean flow, m³/s (modelled)",
        xaxis_title="",
        hovermode="x unified",
    )
    return fig


def irrigation_season_chart(season: pd.DataFrame) -> go.Figure:
    """Modelled flow per growing season. One colour: the model cannot say which seasons were dry or wet (HY-01)."""
    fig = go.Figure(
        go.Bar(
            x=season["year"],
            y=season["anomaly_pct"],
            marker_color=PALETTE["blue"],
            hovertemplate="<b>%{x}</b><br>Modelled April–September flow vs average: %{y:+.0f}%<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=PALETTE["zero_line"])
    fig.update_layout(
        margin=dict(l=10, r=22, t=16, b=16),
        height=340,
        yaxis_title="Modelled flow vs 1997–2024 average, %",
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
            hovertemplate="<b>%{text}</b><br>Previous April–September modelled flow: %{x:.0f} m³/s"
            "<br>Hydropower output: %{y:.1f} TWh<extra></extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=10, r=22, t=16, b=16),
        height=420,
        xaxis_title="Previous year's April–September modelled Naryn flow, m³/s",
        yaxis_title="Hydropower output that year, TWh",
        showlegend=False,
    )
    return fig
