from __future__ import annotations

import numpy as np
import pandas as pd


POLICY_RULES = {
    "high_deficit_pct": 15,
    "moderate_deficit_pct": 5,
    "high_import_dependency_pct": 20,
    "moderate_import_dependency_pct": 10,
    "hydro_vulnerability_pct": 75,
    "high_demand_growth_pct": 4,
    "moderate_demand_growth_pct": 2,
    "low_reserve_margin_pct": 5,
}
ASSESSMENT_WINDOW_MONTHS = 12


def _clip(value: float, lower: float, upper: float) -> float:
    return float(max(lower, min(upper, value)))


SECURE_THRESHOLD = 75
MODERATE_RISK_THRESHOLD = 50


def security_band(score: float) -> tuple[str, str]:
    if score >= SECURE_THRESHOLD:
        return "Secure", "green"
    if score >= MODERATE_RISK_THRESHOLD:
        return "Moderate Risk", "amber"
    return "High Risk", "red"


def _security_components(national: pd.DataFrame, forecast: pd.DataFrame) -> dict[str, float]:
    """Compute the raw indicators and weighted scores shared by the index and its breakdown."""
    ordered = national.sort_values("year")
    latest = ordered.iloc[-1]
    recent = ordered.tail(6)
    future = forecast[forecast["period"].eq("Forecast")].head(ASSESSMENT_WINDOW_MONTHS)
    if len(future) < ASSESSMENT_WINDOW_MONTHS:
        raise ValueError(
            f"Security Index requires a fixed {ASSESSMENT_WINDOW_MONTHS}-month forecast assessment window."
        )

    balance_ratio = float(latest["production_twh"]) / float(latest["consumption_twh"])
    hydro_share = float(latest.get("hydro_share_pct", 0))
    if len(recent) >= 2:
        demand_growth = float(recent["consumption_twh"].pct_change().tail(5).mean())
    else:
        demand_growth = 0.0
    forecast_demand = float(future["forecast_twh"].sum())
    reserve_margin = (float(latest["production_twh"]) - forecast_demand) / forecast_demand

    return {
        "balance_ratio": balance_ratio,
        "hydro_share": hydro_share,
        "demand_growth": demand_growth,
        "reserve_margin": reserve_margin,
        "balance_score": _clip(balance_ratio / 1.05, 0, 1) * 35,
        "hydro_score": _clip(1 - max(0, hydro_share - 55) / 40, 0, 1) * 20,
        "growth_score": _clip((0.065 - demand_growth) / 0.055, 0, 1) * 20,
        "reserve_score": _clip((reserve_margin + 0.20) / 0.35, 0, 1) * 25,
    }


def calculate_security_index(national: pd.DataFrame, forecast: pd.DataFrame) -> dict[str, float | str]:
    c = _security_components(national, forecast)
    score = round(c["balance_score"] + c["hydro_score"] + c["growth_score"] + c["reserve_score"], 1)
    label, color = security_band(score)
    return {
        "score": score,
        "label": label,
        "color": color,
        "demand_growth_pct": round(c["demand_growth"] * 100, 1),
        "reserve_margin_pct": round(c["reserve_margin"] * 100, 1),
        "hydro_share_pct": round(c["hydro_share"], 1),
        "production_coverage_pct": round(c["balance_ratio"] * 100, 1),
    }


def security_index_breakdown(national: pd.DataFrame, forecast: pd.DataFrame) -> pd.DataFrame:
    """Return an auditable breakdown using the fixed 12-month assessment window."""
    c = _security_components(national, forecast)
    balance_ratio, hydro_share = c["balance_ratio"], c["hydro_share"]
    demand_growth, reserve_margin = c["demand_growth"], c["reserve_margin"]
    balance_score, hydro_score = c["balance_score"], c["hydro_score"]
    growth_score, reserve_score = c["growth_score"], c["reserve_score"]

    rows = [
        {
            "Component": "Balance Score",
            "Current indicator": f"{balance_ratio * 100:.1f}% production coverage",
            "Weight": "35%",
            "Contribution": f"{balance_score:.1f} / 35",
            "Why it changed the score": (
                "Higher domestic production coverage increases the score; full points require production equal to 105% of consumption."
            ),
        },
        {
            "Component": "Hydropower Risk Score",
            "Current indicator": f"{hydro_share:.1f}% hydropower share",
            "Weight": "20%",
            "Contribution": f"{hydro_score:.1f} / 20",
            "Why it changed the score": (
                "Hydropower shares up to 55% receive full points; heavier reliance reduces the score because dry-year exposure increases."
            ),
        },
        {
            "Component": "Demand Growth Score",
            "Current indicator": f"{demand_growth * 100:.1f}% average annual growth",
            "Weight": "20%",
            "Contribution": f"{growth_score:.1f} / 20",
            "Why it changed the score": (
                "Slower demand growth increases the score; faster growth reduces it because supply and network capacity must expand more quickly."
            ),
        },
        {
            "Component": "Reserve Margin Score",
            "Current indicator": f"{reserve_margin * 100:.1f}% forecast reserve margin",
            "Weight": "25%",
            "Contribution": f"{reserve_score:.1f} / 25",
            "Why it changed the score": (
                "A larger forecast supply cushion increases the score; a negative margin reduces it because projected demand exceeds current production."
            ),
        },
    ]
    breakdown = pd.DataFrame(rows)
    breakdown["component"] = breakdown["Component"]
    breakdown["weight"] = [35, 20, 20, 25]
    breakdown["score"] = [balance_score, hydro_score, growth_score, reserve_score]
    breakdown["explanation"] = breakdown["Why it changed the score"]
    return breakdown


def evaluate_policy_rules(national: pd.DataFrame, security: dict) -> pd.DataFrame:
    latest = national.sort_values("year").iloc[-1]
    demand = float(latest["consumption_twh"])
    deficit_pct = max(0, -float(latest["domestic_gap_twh"]) / demand * 100)
    import_dependency_pct = max(0, float(latest["net_imports_twh"]) / demand * 100)
    hydro_share = float(latest["hydro_share_pct"])
    demand_growth = float(security["demand_growth_pct"])
    reserve_margin = float(security["reserve_margin_pct"])

    rows = [
        {
            "Policy rule": "Domestic deficit",
            "Trigger": f"High > {POLICY_RULES['high_deficit_pct']}%, Moderate > {POLICY_RULES['moderate_deficit_pct']}%",
            "Current value": f"{deficit_pct:.1f}%",
            "Status": _risk_label(deficit_pct, POLICY_RULES["high_deficit_pct"], POLICY_RULES["moderate_deficit_pct"]),
        },
        {
            "Policy rule": "Import dependency",
            "Trigger": f"High > {POLICY_RULES['high_import_dependency_pct']}%, Moderate > {POLICY_RULES['moderate_import_dependency_pct']}%",
            "Current value": f"{import_dependency_pct:.1f}%",
            "Status": _risk_label(
                import_dependency_pct,
                POLICY_RULES["high_import_dependency_pct"],
                POLICY_RULES["moderate_import_dependency_pct"],
            ),
        },
        {
            "Policy rule": "Hydropower seasonal vulnerability",
            "Trigger": f"Flag if hydro share > {POLICY_RULES['hydro_vulnerability_pct']}%",
            "Current value": f"{hydro_share:.1f}%",
            "Status": "Flagged" if hydro_share > POLICY_RULES["hydro_vulnerability_pct"] else "Normal",
        },
        {
            "Policy rule": "Demand growth pressure",
            "Trigger": f"High > {POLICY_RULES['high_demand_growth_pct']}%, Moderate > {POLICY_RULES['moderate_demand_growth_pct']}%",
            "Current value": f"{demand_growth:.1f}%",
            "Status": _risk_label(
                demand_growth,
                POLICY_RULES["high_demand_growth_pct"],
                POLICY_RULES["moderate_demand_growth_pct"],
            ),
        },
        {
            "Policy rule": "Forecast reserve margin",
            "Trigger": f"Flag if reserve margin < {POLICY_RULES['low_reserve_margin_pct']}%",
            "Current value": f"{reserve_margin:.1f}%",
            "Status": "Flagged" if reserve_margin < POLICY_RULES["low_reserve_margin_pct"] else "Normal",
        },
    ]
    return pd.DataFrame(rows)


def _risk_label(value: float, high: float, moderate: float) -> str:
    if value > high:
        return "High"
    if value > moderate:
        return "Moderate"
    return "Normal"


def time_intelligence(national: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, float]]:
    out = national.sort_values("year").copy()
    out["demand_yoy_pct"] = out["consumption_twh"].pct_change() * 100
    out["production_yoy_pct"] = out["production_twh"].pct_change() * 100
    out["demand_3yr_avg_twh"] = out["consumption_twh"].rolling(3, min_periods=1).mean()
    out["production_3yr_avg_twh"] = out["production_twh"].rolling(3, min_periods=1).mean()
    out["seasonal_deviation_index"] = (
        (out["consumption_twh"] - out["demand_3yr_avg_twh"]) / out["demand_3yr_avg_twh"] * 100
    ).fillna(0)
    latest = out.iloc[-1]
    previous = out.iloc[-2] if len(out) > 1 else latest
    demand_change_twh = float(latest["consumption_twh"] - previous["consumption_twh"])
    production_change_twh = float(latest["production_twh"] - previous["production_twh"])
    net_imports_change_twh = float(latest["net_imports_twh"] - previous["net_imports_twh"])
    changes = {
        "demand_yoy_pct": round(float(latest["demand_yoy_pct"] if pd.notna(latest["demand_yoy_pct"]) else 0), 1),
        "production_yoy_pct": round(
            float(latest["production_yoy_pct"] if pd.notna(latest["production_yoy_pct"]) else 0), 1
        ),
        "imports_yoy_pct": round(_pct_change(float(previous["net_imports_twh"]), float(latest["net_imports_twh"])), 1),
        "hydro_share_change_pct": round(float(latest["hydro_share_pct"] - previous["hydro_share_pct"]), 1),
        "domestic_gap_change_twh": round(
            float(latest["domestic_gap_twh"] - previous["domestic_gap_twh"]),
            1,
        ),
        "demand_change_twh": round(demand_change_twh, 1),
        "production_change_twh": round(production_change_twh, 1),
        "net_imports_change_twh": round(net_imports_change_twh, 1),
        "seasonal_deviation_index": round(float(latest["seasonal_deviation_index"]), 1),
    }
    return out, changes


def year_over_year_summary(changes: dict[str, float]) -> str:
    """Describe the latest year-over-year movement in plain words.

    Changes smaller than the 0.1 TWh display precision are reported as "about the same"
    rather than as a 0.0 TWh change.
    """
    gap_change = float(changes["domestic_gap_change_twh"])
    if abs(gap_change) < 0.05:
        gap_sentence = "The shortfall between what Kyrgyzstan produces and what it uses stayed about the same as last year."
    else:
        direction = "shrank" if gap_change > 0 else "grew"
        gap_sentence = (
            f"The shortfall between what Kyrgyzstan produces and what it uses {direction} by "
            f"{abs(gap_change):.1f} TWh compared with last year."
        )
    drivers = {
        "production": float(changes["production_change_twh"]),
        "demand": float(changes["demand_change_twh"]),
        "net imports": float(changes["net_imports_change_twh"]),
    }
    main_driver = max(drivers, key=lambda name: abs(drivers[name]))
    driver_change = drivers[main_driver]
    if abs(driver_change) < 0.05:
        return f"{gap_sentence} Production, demand and net imports all moved by less than 0.1 TWh."
    movement = "rose" if driver_change > 0 else "fell"
    return f"{gap_sentence} The biggest change was in {main_driver}, which {movement} by {abs(driver_change):.1f} TWh."


def _pct_change(previous: float, current: float) -> float:
    if abs(previous) < 1e-9:
        return 0.0
    return (current / previous - 1) * 100


def situation_briefing(security: dict, rules: pd.DataFrame, changes: dict) -> dict[str, str]:
    flagged = rules[rules["Status"].isin(["High", "Flagged"])]["Policy rule"].tolist()
    main_driver = flagged[0] if flagged else "System balance"
    if changes["demand_yoy_pct"] > POLICY_RULES["moderate_demand_growth_pct"]:
        main_driver = "Rising demand"
    key_concern = "Hydropower variability" if "Hydropower seasonal vulnerability" in flagged else main_driver
    outlook = "Stable in normal conditions, risk increases under dry hydropower conditions"
    if security["label"] == "Secure":
        outlook = "Stable under current assumptions"
    elif security["label"] == "High Risk":
        outlook = "Elevated risk without imports, demand response, or additional dispatchable supply"

    return {
        "status": str(security["label"]),
        "main_driver": main_driver,
        "key_concern": key_concern,
        "outlook": outlook,
    }


def recommended_actions(
    national: pd.DataFrame,
    rules: pd.DataFrame,
    peaks: dict,
    security: dict,
) -> pd.DataFrame:
    latest = national.sort_values("year").iloc[-1]
    demand = float(latest["consumption_twh"])
    deficit = max(0, -float(latest["domestic_gap_twh"]))
    winter_monthly_max = float(peaks["winter_peak_twh"])
    actions = []
    if deficit > 0:
        actions.append(
            {
                "Priority": "High",
                "Recommended action": "Review winter import, reserve, and contingency options against the domestic supply gap.",
                "Trigger / evidence": f"Domestic deficit is {deficit:.1f} TWh before electricity trade.",
                "Reason": "Domestic generation is below current consumption before trade; any procurement quantity requires an approved operational methodology.",
            }
        )
    if float(security["hydro_share_pct"]) > POLICY_RULES["hydro_vulnerability_pct"]:
        actions.append(
            {
                "Priority": "High",
                "Recommended action": "Prepare dry-year hydropower contingency dispatch and maintenance schedule.",
                "Trigger / evidence": (
                    f"Hydropower share is {float(security['hydro_share_pct']):.1f}%, "
                    f"above the {POLICY_RULES['hydro_vulnerability_pct']}% vulnerability threshold."
                ),
                "Reason": "Hydropower dependency creates seasonal and climate vulnerability.",
            }
        )
    if winter_monthly_max > demand / 12 * 1.15:
        actions.append(
            {
                "Priority": "Medium",
                "Recommended action": "Review winter demand-response readiness for the highest-energy forecast months.",
                "Trigger / evidence": (
                    f"Highest forecast winter-month energy is {winter_monthly_max:.2f} TWh, above the "
                    f"{demand / 12 * 1.15:.2f} TWh monthly planning threshold."
                ),
                "Reason": "Monthly energy pressure is concentrated in winter rather than evenly distributed across the year.",
            }
        )
    flagged_rules = rules[rules["Status"].isin(["High", "Flagged"])]
    if not flagged_rules.empty:
        evidence = "; ".join(
            f"{row['Policy rule']}: {row['Current value']} ({row['Status']}; {row['Trigger']})"
            for _, row in flagged_rules.iterrows()
        )
        actions.append(
            {
                "Priority": "Medium",
                "Recommended action": "Review flagged policy rules in the weekly system planning meeting.",
                "Trigger / evidence": evidence,
                "Reason": "Auditable thresholds show which risks crossed predefined limits.",
            }
        )
    return pd.DataFrame(actions)


def executive_summary(national: pd.DataFrame, forecast: pd.DataFrame, scenario: str, security: dict) -> str:
    latest = national.sort_values("year").iloc[-1]
    future = forecast[forecast["period"].eq("Forecast")].head(12)
    next_year_demand = float(future["forecast_twh"].sum()) if not future.empty else float(latest["consumption_twh"])
    demand_change = (next_year_demand / latest["consumption_twh"] - 1) * 100
    forecast_start = future["date"].min()
    forecast_end = future["date"].max()
    forecast_period = (
        f"{forecast_start:%B %Y} to {forecast_end:%B %Y}"
        if pd.notna(forecast_start) and pd.notna(forecast_end)
        else "the 12-month model period following the latest annual data year"
    )
    deficit = float(latest["domestic_gap_twh"])
    direction = "above" if deficit >= 0 else "below"
    risk_phrase = "elevated winter supply risk" if security["label"] != "Secure" else "manageable near-term supply risk"
    return (
        f"National electricity demand is projected to change by {demand_change:.1f}% over the model period "
        f"{forecast_period}. "
        f"Domestic production is {abs(deficit):.1f} TWh {direction} current consumption before trade. "
        f"Under the {scenario.lower()} scenario, the energy security index is {security['score']:.1f}/100, "
        f"indicating {risk_phrase}."
    )


def scenario_impact_analysis(
    national: pd.DataFrame,
    scenario_forecasts: dict[str, pd.DataFrame],
) -> tuple[pd.DataFrame, str]:
    """Compare existing scenario outputs without changing forecast or index formulas."""
    latest = national.sort_values("year").iloc[-1]
    non_hydro_production = (
        float(latest["production_twh"])
        - float(latest.get("hydro_twh", 0))
    )
    net_trade = float(latest.get("imports_twh", 0)) - float(latest.get("exports_twh", 0))
    rows = []
    reserve_scores = []

    for scenario_name in ["Dry year", "Normal year", "Wet year"]:
        forecast = scenario_forecasts[scenario_name]
        future = forecast[forecast["period"].eq("Forecast")].head(ASSESSMENT_WINDOW_MONTHS)
        if len(future) < ASSESSMENT_WINDOW_MONTHS:
            raise ValueError(
                f"Scenario assessment requires {ASSESSMENT_WINDOW_MONTHS} forecast months."
            )
        forecast_demand = float(future["forecast_twh"].sum())
        hydro_index = float(future["hydro_availability_index"].iloc[0])
        period_fraction = len(future) / 12
        estimated_supply = (
            non_hydro_production + float(latest.get("hydro_twh", 0)) * hydro_index
        ) * period_fraction
        net_balance = estimated_supply + net_trade * period_fraction - forecast_demand
        security = calculate_security_index(national, forecast)
        reserve_scores.append(_security_components(national, forecast)["reserve_score"])

        if hydro_index < 1:
            key_concern = "Reduced hydropower availability"
        elif net_balance < 0:
            key_concern = "Estimated supply deficit"
        elif security["label"] != "Secure":
            key_concern = "Limited forecast reserve margin"
        else:
            key_concern = "Continued hydropower dependence"

        rows.append(
            {
                "Scenario": scenario_name,
                "Forecast demand": f"{forecast_demand:.1f} TWh",
                "Security Index": f"{security['score']:.1f}/100",
                "Risk level": security["label"],
                "Net balance estimate": f"{net_balance:+.1f} TWh",
                "Key concern": key_concern,
            }
        )

    comparison = pd.DataFrame(rows)
    dry = comparison.loc[comparison["Scenario"].eq("Dry year")].iloc[0]
    wet = comparison.loc[comparison["Scenario"].eq("Wet year")].iloc[0]
    supply_note = "Scenario-adjusted hydropower affects the balance estimate, but not the Security Index production input"
    if comparison["Security Index"].nunique() == 1:
        reason = ""
        if max(reserve_scores) == 0:
            reason = (
                " because the forecast reserve margin is below -20% in every case, "
                "where that part of the index gives 0 of 25 points"
            )
        balances = ", ".join(
            f"{row['Net balance estimate']} in the {row['Scenario'].lower()}" for row in comparison.to_dict("records")
        )
        summary = (
            f"The Security Index is the same in all three cases ({dry['Security Index']}){reason}. "
            f"The cases differ in the estimated net balance: {balances}. {supply_note}."
        )
    else:
        summary = (
            f"The dry-year case is the most constrained, with a {dry['Security Index']} Security Index "
            f"and an estimated net balance of {dry['Net balance estimate']}. "
            f"The wet-year case improves the index to {wet['Security Index']} and the estimated balance to "
            f"{wet['Net balance estimate']}. {supply_note}; index differences come from the scenario demand multipliers."
        )
    return comparison, summary


def peak_demand_summary(forecast: pd.DataFrame) -> dict[str, float | pd.Timestamp]:
    future = forecast[forecast["period"].eq("Forecast")].copy()
    if future.empty:
        return {"winter_peak_twh": 0.0, "summer_peak_twh": 0.0, "winter_peak_date": pd.NaT, "summer_peak_date": pd.NaT}

    winter = future[future["date"].dt.month.isin([12, 1, 2])]
    summer = future[future["date"].dt.month.isin([6, 7, 8])]
    winter_row = winter.loc[winter["forecast_twh"].idxmax()] if not winter.empty else future.loc[future["forecast_twh"].idxmax()]
    summer_row = summer.loc[summer["forecast_twh"].idxmax()] if not summer.empty else future.loc[future["forecast_twh"].idxmin()]
    return {
        "winter_peak_twh": round(float(winter_row["forecast_twh"]), 2),
        "summer_peak_twh": round(float(summer_row["forecast_twh"]), 2),
        "winter_peak_date": winter_row["date"],
        "summer_peak_date": summer_row["date"],
    }
