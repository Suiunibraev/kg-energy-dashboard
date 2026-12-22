# Mathematics

Every calculation in DALA, with formulas, assumptions, validation and the implementing files.
Sections 1–10 describe the existing water and electricity analytics (unchanged by My Land).
Section 11 describes the agricultural area calculations added in Phase 1 (My Land).
Sections 12–14 cover display formatting, coordinate parsing, and the validation procedure for future changes.
Section 15 (added 2026-12-18, merged as PRs #11 and #12) covers field analysis, Phases 2–4:
Sentinel-2 indices, zonal statistics, quality gates, history, weather, drought percentiles, FAO-56 and the
root-zone water balance. Section 15 is IMPLEMENTED and TESTED against published examples and synthetic
and recorded data; it is NOT field-validated. Section 16 covers number entry and display in other
languages, §17 the pilot unit conversions and §18 forecast evaluation (the sections appear in the order
15, 17, 18, 16 because each was appended by a separate pull request; the numbers are kept so that
references elsewhere stay valid). §19 (2026-12-20) records an independent verification of §11 and
§15–§18 against FAO-56 and separate reference code, the corrections it made, and where the models are
simpler than the science allows.

Status: everything in this document is IMPLEMENTED. Numbers quoted as "observed" come from test runs or
from the specialist and review notes of 2026-12-18; none are estimates.

## Implementation files

| Topic | Files |
| --- | --- |
| National balance, regional shares | `energy_dashboard/data_sources.py`, `energy_dashboard/derived.py`, `backend/app/api/electricity.py` |
| Monthly disaggregation, forecast, scenarios | `energy_dashboard/forecasting.py`, `backend/app/services/datasets.py` |
| Security Index, rules, briefing | `energy_dashboard/policy.py` |
| River flow, seasons, carry-over | `energy_dashboard/water.py`, `backend/app/api/water.py` |
| Field area, perimeter, centroid, validation | `frontend/lib/land/geometry.ts` |
| Unit formatting | `frontend/lib/land/format.ts` |
| Coordinate parsing | `frontend/lib/land/coords.ts` |
| Reference fixtures for tests | `tools/land/make_geodesic_fixtures.py` → `frontend/lib/land/__tests__/fixtures/geodesic-reference.json` |
| Tests | `tests/`, `backend/tests/test_api.py`, `frontend/lib/land/__tests__/*.test.ts` |
| Field analysis (§15) | `backend/app/fieldanalysis/*.py`; tests `backend/tests/test_fa_*.py`; audits `scripts/fieldanalysis/` |

---

All calculations live in the shared package `energy_dashboard/` and are re-exported to the API by `backend/app/calculations/__init__.py` (the docstring states the formulas are *not* copied, so the legacy Streamlit app `app.py` and the API compute identical numbers). A few small computations happen in API route functions; these are flagged. Constants are quoted from code.

Notation: $y$ = calendar year, $Y$ = latest year in the national table, $m\in\{1..12\}$ = calendar month. Energy in TWh unless stated. "pandas std" = sample standard deviation ($n-1$ denominator).

---

## 1. National energy balance

**Implementation:** `energy_dashboard/data_sources.py::load_energy_dataset`, repeated defensively in `energy_dashboard/derived.py::ensure_national_metrics`; `other_twh` and `coverage_pct` in `backend/app/api/electricity.py::balance`.

Inputs per year: production $P_y$, consumption $D_y$, hydro $H_y$, fossil/thermal $T_y$, imports $I_y$, exports $E_y$ (TWh).

Import/export split from OWID net imports $N^{\text{OWID}}_y$ (`_read_owid_energy`):
$$I_y=\max(0,N^{\text{OWID}}_y),\qquad E_y=\max(0,-N^{\text{OWID}}_y)$$

| Quantity | Formula | Column | Unit |
| --- | --- | --- | --- |
| Domestic gap (before trade) | $G_y = P_y - D_y$ | `domestic_gap_twh` | TWh |
| Accounting residual | $R_y = P_y + I_y - D_y - E_y$ | `net_balance_twh` (= `surplus_deficit_twh`; API `residual_twh`) | TWh |
| Net imports | $N_y = I_y - E_y$ | `net_imports_twh` (`ensure_national_metrics`) | TWh |
| Hydro share | $h_y = 100\,H_y/P_y$ if $P_y>0$ else NaN | `hydro_share_pct` | % |
| Other generation (API only) | $O_y = P_y - H_y - T_y$ | `other_twh` | TWh |
| Domestic coverage | $c_y = 100\,P_y/D_y$ (null if $D_y=0$) | `coverage_pct`; Overview metric `domestic_coverage` | % |

Assumptions / limitations:
- Because $I,E$ are the positive/negative parts of a single *net* figure, $R_y = P_y + N^{\text{OWID}}_y - D_y$; it measures how well OWID's own series reconcile, not reserve adequacy (README "National Electricity Metrics").
- Missing values are filled by linear interpolation (`interpolate(limit_direction="both")`), including end-point extrapolation by constant fill; interpolated points are not flagged.
- In the synthetic fallback series $P = H + T$ exactly, so $O_y = 0$ (observed as `-0.0`).

Validation: `tests/test_data_contract.py::test_national_data_contract` (columns exist, ≥10 rows). No test asserts the arithmetic identity itself; API parity tests compare the overview coverage/net imports to the same formulas (`backend/tests/test_api.py::test_overview_matches_legacy`).

---

## 2. Per-capita and regional shares

**Implementation:** `energy_dashboard/data_sources.py::add_regional_planning_metrics`.

For ПЭС territory $r$ with useful supply $S_r$ (GWh, 2024) and mapped population $\text{Pop}_r$ (1 Jan 2025):
$$\text{pc}_r = \frac{S_r\times 10^6}{\text{Pop}_r}\ \ [\text{kWh/person}],\qquad \text{share}_r = 100\cdot\frac{S_r}{1000\,D_{y^*}}\ \ [\%]$$
where $y^*$ = the regional year (2024) if present in the national table, otherwise the latest national year (silent substitution). $10^6$ converts GWh→kWh; $1000$ converts TWh→GWh.

API aggregates (`backend/app/api/electricity.py::regions`): `total_gwh` $=\sum_r S_r$; `share_of_national_pct` $=\sum_r \text{share}_r$.

Limitation: useful supply (after network losses, distribution-level) vs national consumption (OWID demand) are different concepts, so $\sum \text{share}_r$ < 100 % is expected (76.7 % in the fallback example). Validated by `tests/test_data_contract.py::test_regional_data_contract` (sum of supply = 12 597.767126 GWh, quality labels) and `backend/tests/test_api.py::test_regions_match_legacy`.

---

## 3. Annual → monthly disaggregation

**Implementation:** `energy_dashboard/forecasting.py::build_monthly_history`.

Window: years $\max(y_{\min}, Y-9)\ldots Y$ (≤ 10 years → ≤ 120 months).
Raw weights (code literals) are normalised to sum to 1: $\tilde w_m = w_m/\sum_k w_k$.
$$\hat D_{y,m} = D_y\,\tilde w^{D}_m,\qquad \hat H_{y,m} = H_y\,\tilde w^{H}_m$$

| Month | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| $w^D$ (winter_weights, sum 11.6) | 1.22 | 1.15 | 1.04 | 0.92 | 0.82 | 0.75 | 0.72 | 0.74 | 0.86 | 0.98 | 1.12 | 1.28 |
| $\tilde w^D$ | .1052 | .0991 | .0897 | .0793 | .0707 | .0647 | .0621 | .0638 | .0741 | .0845 | .0966 | .1103 |
| $w^H=\tilde w^H$ (hydro_weights, sum 1.0) | .055 | .052 | .061 | .078 | .102 | .122 | .126 | .118 | .098 | .076 | .060 | .052 |

Properties: $\sum_m \hat D_{y,m} = D_y$ exactly (tested). The monthly *shape* is identical every year — it is an assumption, not data ("Monthly shapes come from fixed seasonal weights, not observed monthly data" — docstring). The hydro monthly series is computed but **not used** by the forecast or the API (only `consumption_twh` feeds `forecast_demand`).

Validation: `tests/test_forecasting.py::test_monthly_history_preserves_annual_totals` (annual sums preserved to 1e-9, 12 rows/year, ≤10 years).

---

## 4. Holt-Winters demand forecast and scenarios

**Implementation:** `energy_dashboard/forecasting.py::forecast_demand`, `forecast_from_month`; API memoisation in `backend/app/services/datasets.py::forecast`.

### 4.1 Model
Series $x_t = \hat D_t$ (monthly, freq `MS`, length ≤ 120). `statsmodels.tsa.holtwinters.ExponentialSmoothing(series, trend="add", seasonal="mul", seasonal_periods=12, initialization_method="estimated").fit(optimized=True)` — additive (undamped) trend, multiplicative seasonality, period $L=12$. Standard recursions (smoothing parameters $\alpha,\beta,\gamma\in[0,1]$ and initial states estimated by statsmodels' optimiser):
$$\ell_t=\alpha\frac{x_t}{s_{t-L}}+(1-\alpha)(\ell_{t-1}+b_{t-1}),\quad b_t=\beta(\ell_t-\ell_{t-1})+(1-\beta)b_{t-1},\quad s_t=\gamma\frac{x_t}{\ell_{t-1}+b_{t-1}}+(1-\gamma)s_{t-L}$$
$$\hat x_{T+k}=(\ell_T+k\,b_T)\,s_{T+k-L\lceil k/L\rceil}$$
(Exact parameterisation is statsmodels' internal one; not re-derived in repo code.)

### 4.2 Scenario multiplier
`SCENARIOS` (`forecasting.py`):

| Scenario | demand_multiplier $\mu_D$ | hydro_multiplier $\mu_H$ |
| --- | --- | --- |
| Normal year | 1.00 | 1.00 |
| Dry year | 1.04 | 0.88 |
| Wet year | 0.98 | 1.08 |

$F_{T+k} = \mu_D\,\hat x_{T+k}$. $\mu_H$ is only stored as `hydro_availability_index` and used in the scenario balance (§6.6). Unknown scenario names silently fall back to Normal inside `forecast_demand` (tested); the API rejects them with 422.

### 4.3 Illustrative range
`RANGE_Z = 1.64` ("~90% two-sided under a normal-residual assumption … uncalibrated sensitivity range, not a probabilistic confidence interval" — comment in `forecasting.py`).
$$\sigma=\operatorname{std}\big(x_t-\hat x^{\text{fit}}_t\big),\qquad L_{T+k}=\max\!\big(0,\,F_{T+k}-1.64\,\sigma\big),\qquad U_{T+k}=F_{T+k}+1.64\,\sigma$$
Notes: the band has constant width for all $k$ (does not widen with horizon); $\sigma$ is not multiplied by $\mu_D$; residuals are in-sample on synthetic monthly data whose seasonality is perfectly regular, so $\sigma$ mainly reflects year-to-year level changes.

### 4.4 Fallback when fitting raises
Seasonal mean $\bar x_m$ over the history × linear ramp `np.linspace(1.0, 1.04, months)`; $\sigma$ = std of 12-month differences, or `last_value * 0.08` if that is 0/NaN. Not exercised by tests.

### 4.5 Anchoring to "today" (`forecast_from_month`)
The model's first forecast month is $M_0=$ January of $Y+1$. With start month $M_s$ (default current month), elapsed $e=\max(0,12(\text{yr}(M_s)-\text{yr}(M_0))+\text{mo}(M_s)-\text{mo}(M_0))$. It forecasts $e+n$ months and drops forecast rows before $\max(M_s,M_0)$. Example: $Y=2024$, today = Dec 2026 → $e=23$, so the first shown month is 24 steps ahead of the last data point (long extrapolation of the trend term).

### 4.6 Peaks (`policy.py::peak_demand_summary`)
Winter peak = max $F$ over months {12,1,2}; summer peak = max $F$ over {6,7,8}; if no such month in the horizon, winter falls back to the overall max and summer to the overall **min**. Values rounded to 2 d.p.

### 4.7 API aggregate
`next_12_months_twh` $=\sum_{k=1}^{\min(12,n)} F_k$ (`electricity.py::forecast`) — fewer than 12 months are summed when `months<12`.

Validation: `tests/test_forecasting.py` (18-step shape, monthly spacing, $0\le L\le F\le U$; dry > normal demand and $\mu_H<1$; unknown → Normal; months ≤ 0 rejected; `forecast_from_month` drops passed months and never starts before $M_0$); `tests/test_data_contract.py::test_forecast_credibility_labels_preserve_numeric_output` pins the Normal 12-month sum on fallback data to 16.491413435686457 and first month to 1.7356400545579889 (regression pin, statsmodels-version dependent); `backend/tests/test_api.py::test_forecast_matches_legacy` (API = function, 1e-4).

---

## 5. Energy Security Index (0–100)

**Implementation:** `energy_dashboard/policy.py::_security_components`, `calculate_security_index`, `security_index_breakdown`, `security_band`. Weights 35/20/20/25.

Inputs: latest national row ($P_Y, D_Y, h_Y$), the last 6 years of $D$, and the first `ASSESSMENT_WINDOW_MONTHS = 12` forecast months $F_1..F_{12}$ (raises `ValueError("…fixed 12-month…")` if fewer).

Raw indicators:
$$\rho=\frac{P_Y}{D_Y}\ \text{(coverage ratio)},\qquad h=h_Y\ (\%),\qquad g=\frac{1}{5}\sum_{y=Y-4}^{Y}\frac{D_y-D_{y-1}}{D_{y-1}}\ \text{(mean of last 5 YoY growth rates; }0\text{ if <2 years)}$$
$$F_{12}=\sum_{k=1}^{12}F_k,\qquad r=\frac{P_Y-F_{12}}{F_{12}}\ \text{(forecast reserve margin)}$$
(`g` uses `recent = tail(6)`, `pct_change().tail(5).mean()`; NaN-skipping mean.)

With $\operatorname{clip}(x)=\min(1,\max(0,x))$:

| Component | Score | Full points when | Zero when |
| --- | --- | --- | --- |
| Balance | $S_B = 35\,\operatorname{clip}(\rho/1.05)$ | $\rho\ge1.05$ | $\rho\le0$ |
| Hydropower | $S_H = 20\,\operatorname{clip}\!\big(1-\max(0,h-55)/40\big)$ | $h\le55\%$ | $h\ge95\%$ |
| Demand growth | $S_G = 20\,\operatorname{clip}\!\big((0.065-g)/0.055\big)$ | $g\le1\%$ | $g\ge6.5\%$ |
| Reserve margin | $S_R = 25\,\operatorname{clip}\!\big((r+0.20)/0.35\big)$ | $r\ge15\%$ | $r\le-20\%$ |

$$\text{Score}=\operatorname{round}(S_B+S_H+S_G+S_R,\,1)$$
Bands (`SECURE_THRESHOLD = 75`, `MODERATE_RISK_THRESHOLD = 50`): Secure if ≥ 75; Moderate Risk if ≥ 50; else High Risk.
Reported: `production_coverage_pct` $=100\rho$, `hydro_share_pct` $=h$, `demand_growth_pct` $=100g$, `reserve_margin_pct` $=100r$ (each rounded to 1 d.p.).

Assumptions / limitations (README "Energy Security Index Methodology" and code):
- Weights/thresholds are planning assumptions, "not an official method"; not calibrated.
- $\rho$ and $r$ both measure production vs demand (60 of 100 points), so they are correlated.
- $P_Y$ is an *annual* figure for the last data year (possibly 1–2 years old) compared with a forward 12-month demand.
- Scenarios change the score only through $\mu_D$ in $F_{12}$; $\mu_H$ does not enter the index. When $r\le-20\%$ in all scenarios, $S_R=0$ and the three scenario scores are identical (observed in fallback example: Dry and Normal both 51.6).
- The breakdown's `score` column is unrounded; the index is rounded once.

Validation: `tests/test_data_contract.py::test_security_index_contract` (0–100, valid label), `::test_security_index_uses_fixed_twelve_month_window` (12- and 18-month inputs give identical results; breakdown sums to score; weights [35,20,20,25]; 6-month input raises); `backend/tests/test_api.py::test_security_index_matches_legacy` (all scenarios, components to 3 d.p.). No test checks the individual clip break-points.

---

## 6. Policy thresholds, YoY, briefing and scenario balance

**Implementation:** `energy_dashboard/policy.py`.

### 6.1 Policy rules (`evaluate_policy_rules`, `POLICY_RULES`)
$$\text{deficit\%}=\max\!\Big(0,\frac{-G_Y}{D_Y}100\Big),\qquad \text{import\%}=\max\!\Big(0,\frac{N_Y}{D_Y}100\Big)$$

| Rule | Value | High | Moderate / Flag |
| --- | --- | --- | --- |
| Domestic deficit | deficit% | > 15 (`high_deficit_pct`) | > 5 (`moderate_deficit_pct`) |
| Import dependency | import% | > 20 | > 10 |
| Hydropower seasonal vulnerability | $h_Y$ | — | Flagged if > 75 (`hydro_vulnerability_pct`) |
| Demand growth pressure | `demand_growth_pct` (=100g) | > 4 | > 2 |
| Forecast reserve margin | `reserve_margin_pct` | — | Flagged if < 5 (`low_reserve_margin_pct`) |
Comparisons are strict (`_risk_label`: `value > high` → High, `value > moderate` → Moderate, else Normal).

### 6.2 Year-over-year (`time_intelligence`)
`demand_yoy_pct` $=100(D_Y/D_{Y-1}-1)$; same for production; `imports_yoy_pct` $=100(N_Y/N_{Y-1}-1)$ (0 if $|N_{Y-1}|<10^{-9}$, `_pct_change`; sign-unstable when $N$ changes sign); `hydro_share_change_pct` $=h_Y-h_{Y-1}$ (percentage points); TWh deltas for gap, demand, production, net imports; `seasonal_deviation_index` $=100(D_Y-\bar D^{(3)}_Y)/\bar D^{(3)}_Y$ with $\bar D^{(3)}$ a trailing 3-year mean (min_periods 1). All rounded to 1 d.p.
`year_over_year_summary`: gap change $|\Delta G|<0.05$ → "about the same"; main driver = argmax $|\Delta|$ of production/demand/net imports; $<0.05$ → "less than 0.1 TWh". Tested in `tests/test_reporting.py::test_year_over_year_summary_*`.

### 6.3 Situation briefing (`situation_briefing`)
Main driver = first High/Flagged rule (else "System balance"), overridden by "Rising demand" if `demand_yoy_pct` > 2; key concern = "Hydropower variability" if the hydro rule is flagged; outlook text by band.

### 6.4 Recommended actions (`recommended_actions`)
High: deficit $\max(0,-G_Y)>0$; High: $h>75$; Medium: winter peak $>1.15\,D_Y/12$; Medium: any High/Flagged rule. Test `tests/test_data_contract.py::test_actions_do_not_use_unavailable_regional_risk`.

### 6.5 Executive summary (`executive_summary`)
Demand change $=100(F_{12}/D_Y-1)$ over the exact model period (tested: `test_executive_summary_uses_exact_model_period`).

### 6.6 Scenario net balance (`scenario_impact_analysis`)
For each scenario with first-12 forecast months ($n=12$, $\phi=n/12=1$):
$$\hat S = \big[(P_Y-H_Y)+H_Y\,\mu_H\big]\phi,\qquad \text{NB}=\hat S+(I_Y-E_Y)\phi-F_{12}$$
Key concern: $\mu_H<1$ → "Reduced hydropower availability"; else NB < 0 → "Estimated supply deficit"; else not Secure → "Limited forecast reserve margin"; else "Continued hydropower dependence". Outputs are pre-formatted strings (`"+0.6 TWh"`, `"51.6/100"`). Validated against the API in `test_security_index_matches_legacy`.

---

## 7. River-flow anomaly and climatology

**Implementation:** `energy_dashboard/water.py::daily_to_monthly`, `add_flow_anomaly`; constants `FLOW_BASELINE_YEARS = (1997, 2024)`.

Monthly mean of daily discharge $q_d$ (m³/s) over days with data in month $(y,m)$, excluding the current incomplete month:
$$Q_{y,m}=\frac{1}{n_{y,m}}\sum_{d\in(y,m)} q_d\quad(\text{rounded to 2 d.p.}),\qquad n_{y,m}=\texttt{days\_with\_data}$$
Climatology per calendar month over baseline years $B=\{1997..2024\}$ (all months present in $B$):
$$\bar Q_m=\operatorname{mean}_{y\in B}Q_{y,m},\quad Q^{p10}_m=\operatorname{quantile}_{0.1},\quad Q^{p90}_m=\operatorname{quantile}_{0.9}$$
(pandas `Series.quantile`, default linear interpolation; with 28 baseline years.)
$$A_{y,m}=100\Big(\frac{Q_{y,m}}{\bar Q_m}-1\Big)\ [\%]$$
Season label: months 4–9 "Irrigation season", else "Winter power season" (`season_for_month`, `VEGETATION_MONTHS = (4,5,6,7,8,9)`).

Limitations: modelled single cell (see DATA_SOURCES.md); baseline includes the evaluation years (not out-of-sample); months with partial daily coverage are averaged without weighting; the API exposes p10–p90 only (no p25/p50/p75).
Validation: `tests/test_water.py::test_daily_to_monthly_drops_current_month`, `::test_anomaly_is_zero_on_average_over_baseline` (mean ratio $Q/\bar Q=1$ per month over $B$ to 1e-9; $p10\le\bar Q\le p90$), `::test_snapshot_is_complete_and_positive`, `::test_seasons_follow_april_to_september_convention`; `backend/tests/test_api.py::test_water_matches_legacy`.

---

## 8. Growing-season means

**Implementation:** `energy_dashboard/water.py::irrigation_season_summary`.

Only *complete* seasons (all 6 months Apr–Sep present) are kept:
$$\bar Q^{\text{veg}}_y=\frac{1}{6}\sum_{m=4}^{9}Q_{y,m},\qquad \bar Q^{\text{veg}}_B=\operatorname{mean}_{y\in B}\bar Q^{\text{veg}}_y,\qquad A^{\text{veg}}_y=100\Big(\frac{\bar Q^{\text{veg}}_y}{\bar Q^{\text{veg}}_B}-1\Big)$$
(unweighted mean of monthly means, not day-weighted.)
$A^{\text{veg}}$ compares the model with its own average. It does not show whether a season was dry or wet: the former ±20 % classes were wrong for 8 of 29 seasons against official inflow (KNOWN_ISSUES HY-01), so no page shows a class and the count of below-average seasons is removed. The API still sends `classification` (dry if $A<-20$, wet if $A>20$, else near normal; `SEASON_THRESHOLD_PCT` in `backend/app/api/water.py`) as a deprecated field for older pages.
Overview metric `season_deviation` = $A^{\text{veg}}$ of the latest complete season.

Validation: `tests/test_water.py::test_irrigation_season_summary_uses_complete_seasons_only`; `backend/tests/test_api.py::test_water_matches_legacy` (anomalies); `backend/tests/test_flow_claims.py` (deprecated fields, no claims in the text).

---

## 9. Carry-over correlation and regression

**Implementation:** `energy_dashboard/water.py::carryover_link`; fit in `backend/app/api/water.py::carryover`.

Pairs $(x_y, z_y)$ with $x_y=\bar Q^{\text{veg}}_{y-1}$ (previous summer, m³/s) and $z_y=H_y$ (hydropower, TWh), inner-joined on $y$, NaN hydro dropped.
$$r=\frac{\sum (x_y-\bar x)(z_y-\bar z)}{\sqrt{\sum (x_y-\bar x)^2}\sqrt{\sum (z_y-\bar z)^2}}\quad(\texttt{np.corrcoef}),\qquad n=\#\text{pairs};\ r=\text{NaN if }n<3$$
Least squares (`np.polyfit(x, z, 1)`, only if $n\ge3$): $\hat z = a x + b$, reported as `slope` (5 d.p.) and `intercept` (4 d.p.).

Limitations: descriptive only — "does not control for reservoir operation, imports or demand" (API note); no p-value/CI; $n\approx25$; $H_y$ may be interpolated; uses the modelled single-cell flow. README value with live data: r = 0.59, n = 26 (2000–2025); offline fallback gives r = 0.176, n = 25 (synthetic hydro).
Validation: `tests/test_water.py::test_carryover_link_pairs_previous_summer` (lag alignment; r = 1 on linear data); API parity of r and n in `test_water_matches_legacy`. Slope/intercept untested.

---

## 10. Numerical notes
- `backend/app/api/common.py::num` converts NaN/±inf to `null` and rounds (default 4 d.p.); several response fields are typed non-nullable `float` (e.g. `FlowRow.flow_m3s`, `SeasonRow.anomaly_pct`), so a NaN there would fail Pydantic validation (500) — not observed with packaged data.
- Floating noise is visible in exports (e.g. `3.3499999999999996` in `national.csv`) because CSV exports are unrounded.
- Holt-Winters output depends on the statsmodels optimiser; tests pin exact numbers (passes with statsmodels 0.15.0 installed here).

---

## 11. Agricultural area calculations (My Land, Phase 1)

A field boundary is stored as a GeoJSON polygon whose vertices are longitude/latitude pairs on the WGS 84
ellipsoid (semi-major axis $a = 6\,378\,137$ m, flattening $f = 1/298.257223563$). Degrees are angles,
not lengths. One degree of longitude is 111.3 km at the equator and 81.8 km at 42.8° N (Bishkek), so
applying the planar "shoelace" formula to raw degrees gives meaningless numbers. Every area and length
in My Land is therefore computed **on the ellipsoid**. Polygon edges are taken to be **geodesics**
(shortest paths on the ellipsoid).

### Ellipsoid quantities

$$
e^2 = f(2-f),\qquad b = a\sqrt{1-e^2},\qquad
N(\varphi)=\frac{a}{\sqrt{1-e^2\sin^2\varphi}},\qquad
M(\varphi)=\frac{a(1-e^2)}{(1-e^2\sin^2\varphi)^{3/2}}
$$

$N$ and $M$ are the principal radii of curvature (prime vertical and meridian). A small patch
$d\varphi\,d\lambda$ has area $dA = M(\varphi)\,N(\varphi)\cos\varphi\,d\varphi\,d\lambda$.

### Geodesic polygon area (method used by GeographicLib)

We use GeographicLib (JavaScript port, `geographiclib-geodesic` 2.2.0), which implements
C. F. F. Karney, "Algorithms for geodesics", *Journal of Geodesy* 87, 43–55 (2013),
doi:10.1007/s00190-012-0578-z. At the level we can state accurately:

1. **Edges.** For each pair of consecutive vertices the *inverse geodesic problem* is solved: find the
   geodesic distance $s_{12}$ and the azimuths $\alpha_1,\alpha_2$ at the two ends. Karney maps the
   ellipsoid onto an auxiliary sphere (using the reduced latitude). On that sphere the geodesic becomes a
   great circle, and distance and longitude are recovered from integrals that are evaluated as
   series in the small parameter $n = f/(2-f)$, the third flattening. The inverse problem is solved by
   Newton's method on the auxiliary sphere, and Karney shows that it converges for all pairs of points.
2. **Area of one edge.** For each edge GeographicLib computes $S_{12}$: the area of the region bounded by
   the geodesic edge, the equator, and the two meridians through its endpoints. This is the ellipsoidal
   counterpart of the trapezoids in the shoelace formula. Karney writes it as
   $$
   S_{12} = c^2(\alpha_2-\alpha_1) + e^2 a^2 \cos\alpha_0 \sin\alpha_0 \, (I_4(\sigma_2)-I_4(\sigma_1)),
   $$
   where $c$ is the authalic radius ($c^2 = R_q^2$, see below), $\alpha_0$ is the azimuth where the
   geodesic crosses the equator, $\sigma$ is arc length on the auxiliary sphere, and $I_4$ is an integral
   evaluated as a trigonometric (Fourier) series. The first term is the spherical-excess part. The second
   term corrects it for the ellipsoid.
3. **Polygon.** The polygon area is the sum of the $S_{12}$ over all edges. To get the correct region
   for polygons that wrap around a pole, the number of times the ring crosses the prime meridian is
   tracked. The result is signed: counter-clockwise rings are positive. Sums are accumulated with
   compensated (error-free) addition.

We call `Geodesic.WGS84.Polygon(false)`, add each vertex, and call `Compute(reverse=false, sign=true)`.
We report $|A|$, so ring orientation does not matter. The **perimeter** is $\sum s_{12}$ over the edges
of the closed ring. `measureLine` (used while a field is being drawn) sums $s_{12}$ over an open polyline.

### Independent check: the latitude–longitude quadrangle (authalic latitude)

The region between two parallels $\varphi_1<\varphi_2$ and two meridians $\lambda_1<\lambda_2$ has a
closed-form area. Integrate $dA$ above:
$$
A = (\lambda_2-\lambda_1)\int_{\varphi_1}^{\varphi_2} M N\cos\varphi\,d\varphi
  = (\lambda_2-\lambda_1)\,\frac{b^2}{2}\Big[Q(\varphi)\Big]_{\varphi_1}^{\varphi_2},
$$
$$
Q(\varphi) = \frac{\sin\varphi}{1-e^2\sin^2\varphi} + \frac{1}{2e}\ln\frac{1+e\sin\varphi}{1-e\sin\varphi}
$$
(λ in radians). Up to the factor $(1-e^2)$, this $Q$ is Snyder's $q(\varphi)$ (USGS Professional Paper
1395, eq. 3-12): $q = (1-e^2)Q$, so $A = \Delta\lambda\,\tfrac{a^2}{2}\,[q]$. The **authalic latitude**
$\beta = \arcsin(q(\varphi)/q_p)$, with $q_p = q(90^\circ)$, maps the ellipsoid onto a sphere of equal
total area with the **authalic radius**
$$
R_q = a\sqrt{q_p/2} = 6\,371\,007.1809\ \text{m (WGS 84)},
$$
the "radius of sphere of equal area" tabulated among the derived constants of NIMA TR8350.2 (3rd ed., 2000; the exact table number was not re-checked for this document). Our tests check that
$2\pi\cdot\tfrac{b^2}{2}[Q(90^\circ)-Q(-90^\circ)] = 4\pi R_q^2$ with the published $R_q$ to a relative
error below $10^{-10}$.

The parallels are *not* geodesics: a geodesic between two points on the same parallel bulges toward the
pole. To compare with GeographicLib, we split each parallel edge into $k$ short geodesic segments. The
difference shrinks like $1/k^2$ (measured for a 1° × 1° cell at 42–43° N):

| $k$ (segments per parallel) | relative difference |
|---|---|
| 1 | −9.32 × 10⁻⁶ |
| 10 | −9.32 × 10⁻⁸ |
| 100 | −9.32 × 10⁻¹⁰ |
| 2000 | −2.3 × 10⁻¹² |

For a field-sized 0.01° × 0.01° cell at 42.8° N, even $k=1$ differs by only 9.7 × 10⁻¹⁰ (0.0009 m²).
At field scale, "straight line on the map" and "geodesic" are the same thing for practical purposes.

### Centroid

A centroid on a curved surface is not uniquely defined. We use the **planar area-weighted centroid in a
local equal-area projection**. Vertices are projected with the *ellipsoidal* Lambert azimuthal equal-area
projection (Snyder 1987, §24) centred on the bounding-box centre $(\lambda_0,\varphi_0)$:
$$
B = R_q\sqrt{\frac{2}{1+\sin\beta_1\sin\beta+\cos\beta_1\cos\beta\cos(\lambda-\lambda_0)}},\quad
D = \frac{a\,m_1}{R_q\cos\beta_1},\ m_1=\frac{\cos\varphi_0}{\sqrt{1-e^2\sin^2\varphi_0}},
$$
$$
x = BD\cos\beta\sin(\lambda-\lambda_0),\qquad
y = \frac{B}{D}\big(\cos\beta_1\sin\beta-\sin\beta_1\cos\beta\cos(\lambda-\lambda_0)\big).
$$
Then the standard polygon centroid is applied:
$$
A_p=\tfrac12\sum_i (x_iy_{i+1}-x_{i+1}y_i),\quad
C_x=\frac{1}{6A_p}\sum_i (x_i+x_{i+1})(x_iy_{i+1}-x_{i+1}y_i),\quad
C_y=\frac{1}{6A_p}\sum_i (y_i+y_{i+1})(x_iy_{i+1}-x_{i+1}y_i).
$$
$(C_x,C_y)$ is projected back. For the inverse latitude we use Snyder's iteration (eq. 3-16).

The projection is chosen because it is **equal-area on the ellipsoid**: every piece of the field keeps
its true weight. A spherical LAEA applied to geodetic latitudes would not be exactly equal-area. Azimuthal
centring keeps shape distortion negligible over a field. As a check, the projected planar area matches
the geodesic area to ≤ 2.7 × 10⁻⁸ relative for all fixtures. The remaining difference comes from treating
edges as straight in the projection. For a symmetric 0.01° quadrangle at 42.8° N, the centroid lies on the
central meridian and slightly *south* of the middle latitude (42.80499998°), because the southern half is
wider. That is expected. The centroid of a concave field may lie outside it (documented in `types.ts`).

### Unit conversions (exact)
$$
1\ \text{ha} = 10^4\ \text{m}^2,\quad 1\ \text{km}^2 = 10^6\ \text{m}^2,\quad
1\ \text{acre (international)} = 4046.8564224\ \text{m}^2\ (=66\times660\ \text{ft}^2,\ 1\ \text{ft}=0.3048\ \text{m}).
$$
So 1 ha = 2.4710538146716535 acres.

### Worked example (values from the test fixtures)

Irregular 7-vertex field in the Chuy valley (≈ 42.80° N, 74.60° E), `irregular_100ha_chuy`:

| quantity | My Land (GeographicLib JS) | pyproj 3.8.0 / PROJ 9.8.1 | Turf (sphere) |
|---|---|---|---|
| area | 1 130 921.8962 m² = 113.09 ha = 279.46 acres | 1 130 921.8962 m² (rel. diff 1.3 × 10⁻¹¹) | −0.170 % |
| perimeter | 4004.1855 m | 4004.1855 m (rel. diff 1.3 × 10⁻¹³) | −0.090 % |
| centroid | 42.80379° N, 74.59712° E | | |

A 100 m × 100 m "square" built with the direct geodesic problem from 42.85° N, 74.6° E (east 100 m, then
north 100 m, and north 100 m from the start) measures 9 999.9913 m² = 0.99999913 ha. The 0.009 m²
shortfall is real: the two "north" sides converge toward the pole, so the closing side is slightly shorter
than 100 m. For a 1 km square the top side is 999.855 m.

A 0.01° × 0.01° cell at 42.80–42.81° N, 74.60–74.61° E: closed form 908 689.1880 m² (90.87 ha), geodesic
polygon 908 689.1871 m², perimeter 3857.746 m.

### Why Turf (spherical) differs, and by how much

Turf uses a sphere of radius $R = 6\,371\,008.8$ m (the mean radius $R_1$). Locally, the ellipsoid's area
element is $MN\cos\varphi$ and the sphere's is $R^2\cos\varphi$ (in geodetic latitude), so the expected
relative difference is about $R^2/(MN)-1$:

| latitude | predicted $R^2/(MN)-1$ | measured Turf area difference | measured Turf perimeter difference |
|---|---|---|---|
| 0° (Kenya) | +0.45 % | +0.449 % | +0.215 % |
| 34.6° S (Argentina) | ≈ 0 % | +0.016 % | +0.008 % |
| 40.5° N (Osh) | −0.12 % | −0.117 % | −0.063 % |
| 42.8° N (Chuy) | −0.17 % | −0.170 … −0.172 % | −0.086 … −0.265 % |
| 69.6° N | −0.73 % | −0.729 % | −0.365 % |

(The −0.265 % perimeter value is for the east–west thin strip: east–west lengths scale with $N/R$.)
Turf is fine for a rough display, but not for reporting areas.

### Validation procedure (`validateBoundary`)

Order of checks. The first group stops at the first failure:
1. `null`/`undefined`, Feature with null geometry, missing/empty coordinates → **empty**.
2. Not an object, or `type` other than `Polygon` (a `Feature` wrapping a Polygon is unwrapped) → **not_polygon**.
3. More than one ring → **holes_not_supported**.
4. A position that is not an array of at least two finite JS numbers (NaN, ±Infinity, strings, null) → **invalid_coordinate**. Strings are *not* coerced.
5. lon ∉ [−180, 180] or lat ∉ [−90, 90] → **out_of_range** (the message names the point and values).
6. Normalise: drop altitude, round to 8 dp (1e-8° ≈ 1.1 mm), remove consecutive duplicates, drop the closing point (an open ring is accepted and closed later).
7. Fewer than 3 distinct vertices → **too_few_vertices**.
7a. More than `MAX_FIELD_VERTICES` = 5 000 vertices → **too_large** (added after the independent review; the self-intersection test is O(n²) in the worst case).
8. Any edge with |Δλ| > 180° (crosses the antimeridian) → **out_of_range**. A longitude span > 180° → **too_large**.

Second group (may accumulate):

9. A non-consecutive repeated vertex (figure-of-eight) → **duplicate_points**.
10. All vertices collinear → **zero_area**. Otherwise, if there are no issues yet, a planar self-intersection test → **self_intersection**. It catches proper crossings (bow-ties, including the symmetric bow-tie whose net signed area is 0), a vertex touching a non-adjacent edge, overlapping collinear edges, and a "spike" where an edge folds back over the previous one. Collinearity uses a relative tolerance: $|u\times v| \le 10^{-10}|u||v|$. Self-intersection is checked before area because the signed area of a self-intersecting ring is meaningless.
11. If there are still no issues: geodesic area < 1 m² → **zero_area**; > 10 000 km² → **too_large**.
12. Success: the exterior is made counter-clockwise (RFC 7946 §3.1.6) and the ring is closed.

The intersection test runs on raw lon/lat. This is a topological test, not a measurement, and it is
reliable at field scale. It is not valid across the antimeridian, so such rings are rejected (step 8). The
test treats edges as straight in lon/lat, while measurements treat them as geodesics. For edges of a few km
the two differ by millimetres, so only pathological near-touching rings could be classified differently.

### Numerical tolerances (all measured, not assumed)

| comparison | test tolerance | observed (worst case over fixtures) |
|---|---|---|
| area vs pyproj (Reference A) | 1e-9 relative | 1.3e-11 |
| perimeter vs pyproj | 1e-9 relative | 4.4e-13 |
| line length vs pyproj | 1e-9 relative | 1.1e-13 |
| densified quadrangle vs closed form (Reference B) | 1e-9 relative | 5e-12 |
| ellipsoid total area vs $4\pi R_q^2$ (published $R_q$) | 1e-10 relative | passes |
| LAEA planar area vs geodesic area | 1e-6 relative | 2.7e-8 |
| vs Turf spherical (Reference C) | 1 % | 0.73 % (69.6° N), ≈ 0.17 % at 42.8° N |
| 100 m geodesic square | ±5e-5 ha | 0.99999913 ha |
| orientation / start-vertex rotation | 1e-12 relative | passes |

Reference A note: `pyproj.Geod` wraps PROJ's `geodesic.c`, which is Karney's own C implementation of the
same GeographicLib algorithms. Agreement with pyproj therefore shows that the JavaScript port is used
correctly (argument order, units, orientation, closing). It is an independent implementation, not an
independent algorithm. Reference B (closed-form authalic integral) is the independent method.

### Limitations
- Polygons crossing the antimeridian or containing a pole are rejected. They are not field-shaped anyway.
- Holes and multi-polygons are not supported in Phase 1.
- Coordinates are rounded to 1e-8° (≈ 1.1 mm). The area change from this rounding is far below 1 m² for any field.
- Accuracy is bounded by the boundary itself (GPS/imagery error of metres), not by the arithmetic. A 1 m error along a 4 km perimeter is about ±0.4 ha on a 113 ha field.
- WGS 84 heights are ignored: areas are on the ellipsoid surface, not on sloping terrain. On a 10° slope the true surface area is about 1.5 % larger ($1/\cos 10° - 1$).
### Additional observed results (2026-12-18)

| Check | Result | Source |
| --- | --- | --- |
| Independent re-computation with pyproj 3.8 / PROJ, 7-vertex 113 ha field | area agrees to 1.5e-8 m² (1.3e-14 relative), perimeter to 5e-10 m | independent review |
| Ellipsoidal LAEA forward vs PROJ `+proj=laea +ellps=WGS84` | < 1e-9 m at 42.8° N and 60° N | independent review |
| Centroid vs a PROJ-LAEA shoelace centroid | 5e-9° | independent review |
| End-to-end, pentagon drawn in the browser (synthetic, near 42.80° N 74.40° E) | UI 115,682 m²; GeographicLib WGS 84 in the test script 115,681.8 m² (0.0001 %); @turf/area (sphere) 115,484.2 m² (+0.171 % for the UI, inside the 0.5 % test tolerance); exported `area_ha` 11.5682 | QA run on commit 8f72ee4 |
| Worst-case rounding effect of 8-decimal coordinates | ≤ 0.56 mm N–S, ≤ 0.41 mm E–W at 42° N; ≤ 0.2 m² for a 1 ha field | independent review |
| Validation time, circles of 1,000 / 2,500 / 5,000 points | 19 / 23 / 14 ms | lead, after adding `MAX_FIELD_VERTICES` |
| Validation time before the vertex cap, valid 20,002-vertex comb polygon | 29.7 s on the main thread (the reason for the cap) | independent review |

## 12. Display formatting (`frontend/lib/land/format.ts`)

| Function | Rule | Examples |
| --- | --- | --- |
| `formatArea(m2, "ha")` | m²/10⁴, 2 decimals | `"12.35 ha"` |
| `formatArea(m2, "m2")` | whole m², en-US grouping | `"1,234 m²"` |
| `formatArea(m2, "km2")` | m²/10⁶, 2 decimals, about 3 significant digits below 1 km² | `"0.0123 km²"`, `"0.272 km²"` |
| `formatArea(m2, "acres")` | m²/4046.8564224, 2 decimals | `"279.46 acres"` |
| `formatAreaAuto(m2)` | m² below 10 000 m², hectares otherwise | |
| `formatLength(m)` | 1 decimal below 10 m; whole metres below 1 km; km with 2 decimals otherwise (rounds first: 999.6 m → `"1.00 km"`) | `"4.3 m"`, `"400 m"`, `"13.41 km"` |
| `formatLngLat([lon,lat])` | latitude first, 5 decimals (≈ 1 m) or DMS to 0.1″ | `"42.87461° N, 74.59012° E"`, `"42°52′12.0″ N, 74°35′24.0″ E"` |

Non-finite input gives `"—"`. Areas are always computed in m² and converted only for display.

## 13. Coordinate parsing (`frontend/lib/land/coords.ts`)

`parseCoordinateQuery(text)` returns `{ lngLat, note? }` or `null`. It is the only coordinate parser in
the app (`search.ts parseCoordinates` delegates to it), and a recognised coordinate never reaches the
geocoder. Accepted forms: decimal pairs (`42.87, 74.59`, `42.87 74.59`), hemisphere letters before or after
(`42.87N 74.59E`, `N42.87 E74.59`, `74.59E 42.87N`), degrees–minutes–seconds with symbols or spaces,
degrees + decimal minutes, negative values or the Unicode minus for S/W, and both output styles of
`formatLngLat`. Rejected: one number, three or more components, two latitudes or two longitudes, minutes
or seconds ≥ 60, fractional degrees followed by minutes, a sign together with a hemisphere letter,
|lat| > 90, |lon| > 180, any word. With no letters, if |first| > 90 and |second| ≤ 90, the pair is read
as (longitude, latitude) and a note explains this. Tests: `frontend/lib/land/__tests__/coords.test.ts` (26).

## 14. Validation procedure for future changes

1. Any change to `geometry.ts` must keep `npx vitest run lib/land/__tests__/geometry.test.ts` green at the
   tolerances in §11 (do not loosen a tolerance to make a test pass; record the new observed value here).
2. New reference geometries: add them to `tools/land/make_geodesic_fixtures.py`, run it with pyproj
   (`pip install pyproj && python3 tools/land/make_geodesic_fixtures.py` from the repo root), commit the
   regenerated JSON, and note the pyproj/PROJ versions it records.
3. Keep three kinds of reference: an independent implementation (pyproj, Reference A), an independent
   method (closed-form authalic quadrangle, Reference B), and a coarse sanity bound (Turf spherical,
   Reference C).
4. Changes to the existing analytics must keep `backend/tests/test_api.py` parity tests and `tests/`
   green; the Holt-Winters regression pin depends on the statsmodels version.
5. Any future server-side area (e.g. PostGIS `ST_Area(geography)`, PROPOSED) should be compared against
   the same fixtures before it is trusted; PostGIS geography area also uses GeographicLib on the ellipsoid.


## 15. Field analysis (Phases 2–4)

Status: IMPLEMENTED, TESTED (unit, known-answer, synthetic, recorded-fixture, live container read of
real Sentinel-2 COGs). NOT field-validated: no measured soil moisture, flow or yield has been compared.
Engine version `dala-fa-0.1.0` (`backend/app/fieldanalysis/__init__.py`); algorithm `s2-field-1`.

### 15.1 Reflectance and indices (`indices.py`)

Sentinel-2 L2A Collection 1 (Earth Search `sentinel-2-c1-l2a`) stores digital numbers (DN, uint16).
Surface reflectance ρ = DN · scale + offset with scale and offset read from each asset's
`raster:bands` (observed 0.0001 and −0.1 for baseline ≥ 04.00). DN = 0 is nodata and is masked
**before** scaling. Scale/offset are applied exactly once; an asset with baseline ≥ 04 and no offset
is rejected (`MetadataError missing_offset`) rather than guessed.

- NDVI = (ρ_B08 − ρ_B04) / (ρ_B08 + ρ_B04), 10 m grid.
- NDMI = (ρ_B8A − ρ_B11) / (ρ_B8A + ρ_B11), 20 m grid (B8A and B11 are both native 20 m; nothing is resampled).
- A pixel is invalid if the denominator (sum of the two reflectances) is below 0.02 (`DENOMINATOR_MIN`),
  including any negative sum. Values < −0.05 or > 1.5 in either
  reflectance are flagged as suspect and excluded.
- Scene classification (SCL, 20 m): valid = {4 vegetation, 5 not vegetated}. Cloud/shadow
  {3, 8, 9, 10} are excluded and dilated by one 20 m pixel (`scl_valid_mask(buffer=1)`); water (6) and
  snow (11) are excluded and reported separately. For NDVI the SCL mask is upsampled to 10 m by nearest
  neighbour (each 20 m cell covers exactly 2×2 10 m cells; grids co-registered, checked).

Units: dimensionless. NDMI is a canopy-water index; it is never presented as soil moisture.

### 15.2 Field–pixel overlap and zonal statistics (`zonal.py`)

The field polygon is projected to the scene's UTM CRS (pyproj, always_xy). For each pixel *i* the
weight w_i = area(pixel_i ∩ field) in m² is summed along the outline; weights below 10⁻⁶ of a pixel's area are zeroed.

Derivation: in pixel units (column x to the right, row y down), cut every edge where it crosses a grid line. By Green's
theorem, the part of a pixel (row r, column c) covered by a region equals Σ Δy · (c + 1 − x̄) over the outline pieces inside
the pixel, plus Σ Δy over the pieces in the same row further left. Δy is the signed height of a piece (positive when it descends, with
the field's inside on its left on the map) and x̄ the column of its midpoint; the formula is exact because a piece is straight. Holes
count with the opposite sign. The share times the pixel area gives w_i. Shares within
10⁻⁹ of 1 are set to 1, which is the largest error of a pixel that is kept; rounding alone stays near 10⁻¹¹ for UTM coordinates. Over valid pixels *V*:

- mean = Σ w_i x_i / Σ w_i; variance = Σ w_i (x_i − mean)² / Σ w_i; std = √variance.
- Weighted quantile (median, P10, P90): lower weighted quantile, the smallest x with cumulative weight
  ≥ q · Σw (no interpolation; matches the independent audit implementation exactly).
- Effective sample size n_eff = (Σw)² / Σw² (Kish).
- valid_area_fraction = Σ_{i∈V} w_i / field area. Interior pixels: pixel wholly inside the field
  (w_i ≥ (1 − PIXEL_FULL_TOL) · pixel area); interior mean = plain mean of interior pixels (equal weights). interior_area_fraction = interior valid area / field area.
- shift_spread: the weighted mean recomputed with the polygon moved by ± half a pixel in x and in y
  (weights only, no new reads); spread = max − min over the five means (original included). A measure of how much the value depends on exact registration.

### 15.3 Quality gates (blocking)

An index is shown as a value only if **all** hold; otherwise status `unavailable` with every failing
reason code:

| Gate | Threshold | Reason code |
| --- | --- | --- |
| any valid pixel | > 0 | `no_valid_pixels` |
| valid_area_fraction | ≥ 0.60 | `low_valid_area_fraction` |
| pixel count | ≥ 8 (10 m) / ≥ 4 (20 m) | `too_few_pixels` |
| interior pixels | ≥ 1 | `no_interior_pixels` |
| interior_area_fraction | ≥ 0.30 | `mixed_edge_pixels` |
| boundary-shift effect | \|interior mean − all mean\| ≤ 0.05 | `boundary_sensitive` |
| shift_spread | ≤ 0.05 | `shift_sensitive` |

Thresholds are engineering choices, not published standards. Evidence: `docs/reports/fieldanalysis/gate_sensitivity.json`
(real scene window, 25 random squares per size): P90 shift spread 0.054 (15 m squares), 0.070 (20 m),
0.064 (30 m), 0.054 (40 m), 0.037 (50 m), 0.022 (70 m), 0.019 (100 m), ≤ 0.012 (≥ 150 m). Fields
smaller than about 50 × 50 m therefore often fail; this is intended.

### 15.4 History (`history.py`, `stats.py`)

Same calendar window (Feb 29 → Feb 28) in up to 6 earlier years. Per season: median of scene means
and MAD over usable scenes. Change vs the current season: both representative scenes on the same tile
and grid, then the weighted mean over pixels valid **in both** scenes (common mask); reported with
common-area fraction. Trend: Theil–Sen slope of season medians, only with ≥ 5 seasons, else a reason.
The comparison is "same land, same window", not "same crop" (prior crops unknown).

**Looking further back (2026-12-22).** If no index of the newest passes passes §15.3, older passes are judged from the 20 m scene
classification alone, with the same weights, mask and cloud buffer as §15.2. The valid share there must reach the
`low_valid_area_fraction` gate (0.60) before the pass is analysed in full. This only selects passes; every shown
value still comes from the full analysis and all its gates.

**Which images a season uses (2026-12-22).** When the first tile of a pass misses the field, or shows only part of it, the pass is now read from
its next tile, and passes beside the field no longer use up the images of a season. The formulas are unchanged, but at such places a season's
median, the change and the trend can differ from earlier results. At two places compared by the reviewer they were identical.

### 15.5 Weather and ET₀ (`fao56.py`, `weather.py`)

Daily FAO-56 Penman–Monteith (eq. 6), G = 0:

ET₀ = [0.408 Δ (Rn − G) + γ (900 / (T + 273)) u₂ (es − ea)] / [Δ + γ (1 + 0.34 u₂)]   (mm/day)

with P from elevation (eq. 7) or measured surface pressure (hPa ÷ 10 → kPa), γ (eq. 8), es from Tmax/Tmin
(eq. 11, 12), Δ at Tmean (eq. 13), ea by preference RHmax & RHmin (eq. 17) → dew point (eq. 14) → RHmax
(eq. 18), Ra (eq. 21–25), Rso (eq. 37), Rns = 0.77 Rs (eq. 38), Rnl (eq. 39, σT⁴ with K = °C + 273.16,
Rs/Rso limited to 0.3–1.0: FAO-56 states the upper limit, the lower one is ASCE-EWRI 2005 eq. 18, added
2026-12-20, §19.2),
u₂ = u_z · 4.87 / ln(67.8 z − 5.42) (eq. 47) with z = 10 m for Open-Meteo, clamped at ≥ 0.5 m/s (flag).
Units: Open-Meteo shortwave sum is MJ/m²/day (checked from `daily_units`); wind requested in m/s.
Range checks raise `wind_range`, `radiation_units`, `pressure_units` (40–110 kPa), `rh_range`, `tmax_lt_tmin`.

Validation: FAO-56 Example 18 (Uccle, 6 July) ET₀ = 3.8803 vs published 3.88 (tolerance ±0.05;
every intermediate matches to printed precision). Recorded ERA5 Jun–Aug 2025 at the demo point (92 days):
DALA daily ET₀ minus Open-Meteo hourly-based ET₀: mean −0.11, MAE 0.14, max |Δ| 0.40 mm/day
(expected: daily vs hourly aggregation).

### 15.6 Dry-period percentile (`drought.py`)

P7, P30 = rainfall sums ending yesterday (Asia/Bishkek), CWB30 = Σ(P − ET₀_provider) over 30 days.
Any missing day ⇒ the sum is unknown (never a partial sum). Baseline: same 30-day window ending on the
same calendar day in each year 1991..(Y−1), ERA5 via Open-Meteo archive. Empirical percentile =
100 · #{baseline ≤ current} / n. A "drier than usual" notice is shown only if percentile ≤ 20 and n ≥ 20.
**Comparability (2026-12-22, KNOWN_ISSUES WX-12).** The rank is meaningful only if the current sum X and the baseline
sums X_y measure the same quantity. If the two sources relate to the true rain T as X = a·T and X_y = b·T_y, the rule
X_y ≤ X becomes T_y ≤ (a/b)·T: with a/b < 1 an ordinary month ranks as dry. The rank and the notice are therefore
given only for the same source or a pair in `drought.COMPARABLE_PRECIP`, which is empty (DALA's ERA5 tiles and Open-Meteo's ERA5
archive are listed separately: they can use different cells). a and b were estimated as
Σ model / Σ gauge over the days with a gauge report (24-hour totals in station SYNOP reports, 03–03 UTC, explicit
zeros included, days ≥ 100 mm left out as likely typing errors), 3 February 2024 to 15 December 2026, nearest 0.25°
cell, ECMWF at leads of 6–30 h:

| Station | Days | Gauge mm | a, ECMWF | b, ERA5 | a/b |
| --- | --- | --- | --- | --- | --- |
| Bishkek | 969 | 994 | 1.58 | 3.22 | 0.49 |
| Talas | 971 | 671 | 1.65 | 2.96 | 0.56 |
| Toktogul | 1002 | 1064 | 1.40 | 3.73 | 0.38 |
| Jalal-Abad | 962 | 1243 | 1.33 | 1.41 | 0.94 |
| Kara-Suu | 986 | 894 | 1.47 | 1.81 | 0.81 |
| Naryn | 989 | 886 | 1.78 | 1.30 | 1.37 |
| Cholpon-Ata (lake shore) | 1002 | 754 | 4.02 | 5.02 | 0.80 |
| Kyzyl-Suu (lake shore) | 992 | 1088 | 2.54 | 4.40 | 0.58 |
| Tien-Shan (3639 m) | 351 | 495 | 0.99 | 2.07 | 0.48 |

a/b runs from 0.38 to 1.37 over these nine stations, so one national factor cannot repair the rank. Effect at Talas, 134 dates from February
2024 to December 2025: rank ≤ 20 on 59 % of dates with ECMWF against ERA5, 23 % with ERA5 against itself. Limits: gauges
undercatch, mostly snow, so a and b are somewhat too high (a/b is not affected); both models assimilate station
reports; under three years. Open-Meteo's forecast against ERA5 was not measured and is withheld because it was not
shown to be comparable. The water-balance rank uses the same rain and is withheld with it.

### 15.7 Crop water use (`crops.py`)

Single crop coefficient, FAO-56 Table 11/12 lengths and Kc for maize (grain), potato, spring wheat.
Kc curve: Kc_ini flat, linear to Kc_mid over development, flat mid, linear to Kc_end over late season.
Kc_mid and Kc_end (if ≥ 0.45) climate-adjusted with eq. 62:
Kc = Kc_tab + [0.04 (u₂ − 2) − 0.004 (RHmin − 45)] (h/3)^0.3, with window means of u₂ and RHmin clamped
to 1–6 m/s and 20–80 %. Root depth grows linearly from 0.15 m at planting to Zr_max at the end of
development (simplification of Annex 8), capped at the soil profile bottom (flag). Depletion fraction
p = p_tab + 0.04 (5 − ETc), clamped 0.1–0.8 (Table 22 footnote). Rice, alfalfa, orchards, pasture and greenhouse crops are refused with a reason
(`unsupported_crop`); so is winter wheat unless the experimental model of §15.7a is switched on.

### 15.7a Winter wheat stages (`winter_wheat.py`, added 2026-12-22, EXPERIMENTAL, off by default)

Status: IMPLEMENTED, TESTED. Not FIELD VALIDATED. **No parameter comes from a Kyrgyz variety or field.**

**Why not days after planting.** FAO-56 Table 11 (footnote 2) says winter wheat stage lengths grow with the days of
zero growth and dormancy, so a fixed calendar does not transfer between a valley and a mountain basin.

**Development stage** DVS (–): −0.1 at sowing, 0 at emergence, 1 at flowering, 2 at maturity. T = daily mean air
temperature (°C), one step per day *d*:

| Phase | Daily change of DVS | Response |
| --- | --- | --- |
| sowing → emergence | 0.1 · g(T) / S_E | S_E = 1 + 40 + 1.5 · z °C d, z = sowing depth in mm [A]; g = T for 0–26 °C, falling to 0 at 34 °C [A] |
| emergence → flowering | h(T) · f_P · f_V / S_1 | h = T − 1 for 1–32 °C, falling to 0 at 40 °C [R] |
| flowering → maturity | min(max(T, 0), 30) / S_2 | [B] |

- Day-length factor f_P = clamp((L − 7) / 10, 0, 1), L = day length in hours [R]:
  L = (24/π) acos[(sin a − sin φ sin δ) / (cos φ cos δ)], φ = latitude, δ = FAO-56 eq. 24, a = sun elevation at which
  the day starts. a = −6° is civil twilight [A]; a = −0.833° is sunrise to sunset.
- Vernalisation days V (d) add v(T) each day from emergence: v = 0 at −4 °C, 1 from 4 to 10 °C, 0 at 17 °C, linear
  between [R]. f_V = clamp((V − V_b) / (V_s − V_b), 0, 1), with V at the start of the day.
- Every response is 0 outside the range given (g below 0 and above 34 °C, h below 1 and above 40 °C, v outside −4 to 17 °C).
  The sowing day's temperature counts. An event is dated on the day DVS reaches its value; vernalisation adds up from the next day.
- Heat beyond the end of a phase is not carried over (WOFOST convention, at most one day).

| Set | S_1 (°C d) | S_2 (°C d) | V_b, V_s (d) | a |
| --- | --- | --- | --- | --- |
| central | 661, the middle of 554–768 [R] | 1000 [B] | 0, 30 [R] | −6° |
| early | 554 [R] | 950 [B] | 0, 30 [R] | −6° |
| late | 768 [R] | 1000 [B] | 14, 70 [V] | −0.833° |

"Early" and "late" are the ends of published ranges, not a probability interval. [R] does not say which day length it
used, so both definitions are inside the range.

**Winter rest and spring growth** [E]. Dormancy starts with the first run of six days with T < 5 °C after sowing. Spring
growth starts on the first day of the first run of six days with T > 5 °C from 1 January (a run already under way counts from
1 January; exactly 5 °C is neither warm nor cold). [E] keeps that run whatever comes after. DALA adds: if a run of six days
below 5 °C follows and begins while DVS < 0.5, the crop is back in its winter rest, dated from that run, until the next warm run.
From DVS 0.5 on, a cold week does not end growth. The limit 0.5 (half way from emergence to flowering) is DALA's choice without a
source, and it is a sharp switch: a cold week just before it and just after it give different answers.
On the test temperatures DVS 0.5 comes on 11 April – 3 May in Chuy and Osh but on 28–31 May in Naryn (central set; the late set is later). A
cold week in early May in Naryn therefore still ends the season's balance until a new observation is given after it. DVS is that of the chosen set. If the crop flowers after a return to rest without a new
warm run, spring growth is dated on the flowering day. Runs are looked for up to yesterday or the flowering day, so a run is known
on the day after it ends and a forecast cannot start spring. If no winter rest came before spring growth (a mild
winter without six cold days in a row), the balance is not interrupted and can start at sowing.

**Second winter.** A six-day run below 5 °C from 1 August of the harvest year on that finds the crop unripe on its last day ends the season:
`out_of_season` with `did_not_ripen`. Sary-Tash (3,180 m) is such a place with ERA5. The date is DALA's choice without a source.

No balance is given in the winter rest: FAO-56 chapter 11 calls ET₀ "of limited
value" under snow and frozen soil, and snow storage and melt are not modelled. The answer is then `out_of_season` with
`reasonCode: "winter_dormancy"` and a list of the supplied events it did not use; a soil-water observation from before spring
growth is refused (`initial_before_spring_growth`). Freezes shorter than six days after spring growth stay inside the balance and
set the flag `freezing_days_after_spring_growth`; frost from today on sets `freezing_days_in_projection`. Temperatures that bring flowering before any spring growth are refused
(`winter_wheat_no_winter`).

**Crop coefficient** (FAO-56 Table 12, winter wheat with frozen soils): 0.4 from sowing to spring growth; then
Kc = 0.4 + (Kc_mid − 0.4)(DVS − DVS_g) / (1 − DVS_g) to flowering, where DVS_g is DVS when spring growth *first* started (so Kc does not fall back after a return to winter rest), or 0 if emergence comes later (chapter 5
ends the development stage at "heading (flowering)" for cereals); Kc_mid = 1.15 until DVS 1.75; then linear to Kc_end =
0.25 at DVS 2. The 0.75 is mid/(mid + late) of the Idaho row of Table 11 (75 and 25 days), a share of days used as a share
of heat. Eq. 62 applies to Kc_mid as for the other crops (trailing mean, §15.8a). **Roots:** Zr = 0.15 + (Zr_max − 0.15) · clamp(DVS, 0, 1), the
Annex 8 eq. 8-3 form with DVS in place of days; Zr_max = 1.65 m (midpoint of 1.5–1.8 m, Table 22); p = 0.55. Kc uses DVS at the end of the day, roots DVS at its start (as §15.7 does with days).

**Soil below the roots.** Roots deepen by about 1 m between spring growth and flowering, so the water in that soil matters.
From a recorded observation it is taken at field capacity, as for the other crops (flag `subsoil_assumed_at_field_capacity`),
which can make depletion too small after a dry autumn. From an unknown start each scenario applies to the subsoil too
(f_sub of §15.8 = 0, 0.5, 0.9); with a full subsoil the three scenarios met within 1 mm by mid May.

**Inputs.** Every daily mean temperature from sowing to yesterday is required; a missing day is refused
(`temperature_history_incomplete`), never read as zero heat. If the grower gives an observed flowering date, DVS = 1 there,
heat counts from the next day and only later temperatures are needed. A date before 1 April, or one that the supplied
temperatures contradict (no spring growth yet), is refused; 1 April is an input check, not a prediction. The balance then starts
at flowering, so an older observation is refused (`initial_before_flowering`) and older watering or rain is listed as not used. The check against
temperature runs only if every day from sowing to flowering is supplied.

**Start of the balance.** Sowing before any winter rest, then spring growth, or the observed flowering date. An unknown start takes the
later of that date and the first weather day. A day without a temperature has the roots of the end of the last known day. Every supplied
event is either in a calculated day or in `eventsNotUsed` with its reason. Winter wheat never gets a single prescription (`experimental_crop_model`).

**Sources.** [R] Rezaei et al. 2018, Sci. Rep. 8:4891 (German varieties, two seasons). [A] APSIM-Wheat 7.5 R3008.
[B] Boons-Prins et al. 1993, edepot.wur.nl/308997. [V] van Bussel et al. 2015 (upper requirement 70 days, base one
fifth). [E] ETCCDI growing season length. FAO-56 chapters 6, 8, 11 and Annex 8 were read directly; the others through a
page-to-text tool on 2026-12-22, and the table in [B] came out partly garbled. The 50 mm default sowing depth is an
assumption. A separate review confirmed most values the same way but not the 1 °C d for germination in [A] or the 30 °C cap in [B]; in [V] the
plateau starts at 3 °C, not 4.

**Independent check.** Wageningen's own code (PCSE 6.1.1, `DVS_Phenology` with `Vernalisation`) was run with the same
parameters on Open-Meteo's default model mix (ERA5-Land or ECMWF IFS, not ERA5) for 7 place-seasons (Chuy, Osh, Naryn) and 3 sets
(`scripts/fieldanalysis/independent/pcse_phenology.py`): every emergence, vernalisation, flowering and maturity date agrees
within one day, and DVS before flowering within 0.01. The remaining difference is the declination formula. PCSE has no
separate temperature response after flowering, so the script supplies that rate itself; Kc and roots are checked by hand
calculation from PCSE's DVS in `backend/tests/test_fa_winter_wheat.py`.

**Plausibility, not validation.** Sown 1 October, ten seasons (harvests 2015–2024), daily means from the Open-Meteo archive with the
model named in the request, fetched 2026-12-22:

| Place | Temperatures | Spring growth starts | Flowering, central (early … late) | Maturity, central |
| --- | --- | --- | --- | --- |
| Chuy valley | ERA5 | 22 Feb – 31 Mar | 7–20 May (28 Apr … 3 June) | 24 June – 3 July |
| | ERA5-Land | 24 Feb – 5 Apr | 17–28 May (8 May … 12 June) | 7–13 July |
| Osh | ERA5 | 20 Feb – 17 Mar | 2–16 May (25 Apr … 31 May) | 19–29 June |
| | ERA5-Land | 22 Feb – 20 Mar | 13–24 May (5 May … 10 June) | 1–10 July |
| Naryn | ERA5 | 24 Mar – 9 May | 7–20 June (29 May … 11 July) | 1–14 Aug |
| | ERA5-Land | 6 Apr – 9 May | 15 June – 3 July (7 June … 15 Aug) | 10–26 Aug, one season not ripe by 31 Aug |

So the choice of temperature source alone matters, with the same crop parameters. Season by season ERA5-Land is later than ERA5 by 8–12
days for central flowering in Chuy and Osh and 8–17 in Naryn, 9–16 for maturity, and up to 40 for late flowering in Naryn. Neither source was
compared with a thermometer here.

FAO GIEWS gives the national harvest as June to August, which does not contradict this and is far too coarse to confirm it.

**Limits.** With ERA5, early and late flowering are 21–28 days apart in Chuy, 25–36 in Naryn; with the central set, sunrise-to-sunset
day length alone moves Chuy flowering 5–8 days later, V_b, V_s = 14, 70 d 1–5 days, sowing depth 30–80 mm at most 1 day. Kc 0.4 is
used in autumn too, although Table 12 gives 0.7 where soils do not freeze; demand is then too low, and the flag
`autumn_kc_assumes_frozen_soil` says so. The share 0.75 is the Idaho row; the Mediterranean row of Table 11 gives 0.57. A crop sown into
frozen ground still gets a balance for its first six days, because cold is counted from sowing. Air temperature stands in for crown temperature under snow. A return to the winter rest discards
the water history, so the new start is an observation or the named scenarios. Frost broken by a day of 5 °C or more every few days is never a
six-day run: the balance then runs through it and only the flag `freezing_days_after_sowing` or `freezing_days_after_spring_growth` says so. Winterkill, drought effects on development and wet or dry
seedbeds are not modelled. Sommer et al. 2013 (Agric. Ecosyst. Environ. 178) calibrated another model, CropSyst, for wheat
at four Kyrgyz sites (Adyr, Asyl, Intensivnaya, Kyal). Its parameter table could not be read reliably here and belongs to
different equations, so no value was used; its observed flowering dates would be the first real test of this model.

### 15.8 Root-zone water balance (`waterbalance.py`, `planner.py`)

Depletion D (mm below field capacity) for each day, in this order:

1. Root growth: TAW grows with Zr; newly rooted soil enters at depletion fraction f_sub
   (default 0 = at field capacity), D += 1000 (θFC − θWP) f_sub ΔZr; D ≤ TAW.
2. Inputs: RO = runoff_fraction · P (default 0); D' = D − (P − RO) − I_net − CR.
3. Drainage: DP = max(0, −D'); D' = max(D', 0).
4. Stress: TAW = Σ 1000 (θFC,l − θWP,l) · thickness of layer *l* within Zr; RAW = p · TAW;
   Ks = 1 if D' ≤ RAW else (TAW − D') / (TAW − RAW) (eq. 84).
5. ETc = Kc · ET₀; ETa = Ks · ETc, capped at TAW − D' (flag).
6. D_end = D' + ETa, i.e. D_end = D_start + G − (P − RO) − I − CR + ETa + DP, where G is the
   root-growth term of step 1 (0 with the default f_sub = 0).

Every day the residual of step 6 is checked at 10⁻⁶ mm. A day with unknown ET₀ or rain stops the run
(no invented states). Snow water equivalent is not counted as liquid input (flag). Validation: FAO-56
Example 38 reproduced to ≤ 0.75 mm per day (table rounds to whole mm); 3000 seeded random sequences hold
the residual < 10⁻⁶ mm and 0 ≤ D ≤ TAW (`test_fa_stress.py`).

Initial state: if the user gives D on a date, one run. Otherwise three named scenarios (wet D=0,
intermediate 0.5 TAW, dry 0.9 TAW at the start of the weather record) and **no single irrigation
prescription** is shown.

Irrigation arithmetic: gross depth = net / η; volume (m³) = gross (mm) · area (ha) · 10;
hours = volume / (3.6 · flow L/s). Volumes are shown only when η is given; hours only when a field flow
is given. Branches: no additional irrigation; the user's planned watering; refill to field capacity
when D crosses RAW; refill on a fixed rotation.

#### 15.8a Time convention v2 and completeness (audit 2, D-FA-09)

Days are Asia/Bishkek local dates. With *t* = today: the replay runs over complete days
start … t−1 and gives D at the **start** of *t*; the projection runs over *t* (partial, projected) …
*t*+7. Missing history → status `incomplete_history`, no current D, no branches. Missing projection
day → `partial_projection`, rows stop at the first gap, no single amount. Kc climate adjustment
(eq. 62/65) uses the mean u₂ and RHmin of days from the start up to the day itself (at most 30), so
later rows never change earlier states. Root growth integrates each layer's slice:
ΔD = f_sub · Σ_l 1000 (θFC,l − θWP,l) · |[Zr_prev, Zr_new] ∩ layer l|. Initial D must satisfy
0 ≤ D ≤ TAW(Zr at its date); theta readings are paired with their layers and checked against WP.

Delivery feasibility per event: net ≤ cap; date is a rotation day (when given);
hours = net/η · A · 10 / (3.6 · Q) ≤ 24.

Daily delivery limit (2026-12-19, D-FA-12). For calendar date d with recorded net water R_d and additional
net water a_d: hours_d = (R_d + a_d)/η · A · 10 / (3.6 · Q) ≤ 24, i.e. a_d ≤ C − R_d with the daily net
capacity C = 24 · 3.6 · Q · η / (10 · A) mm. Worked example (reviewer): Q = 10 L/s (36 m³/h), η = 0.8,
A = 2 ha: C = 24 × 36 × 0.8 / 20 = 34.56 mm; after R = 25 mm, 9.56 mm fit (9.57 mm would need 24.007 h).
The per-event cap applies to a_d alone. The scheduler grid on date d is {0, s, …} ∩ [0, min(cap, C − R_d)];
the brute-force validator builds its grid without C and filters each candidate by the hours sum, so the two
do not share the daily-limit code. Amounts are reported as additional (a), recorded today (R) and total;
volume and hours "to add" use a only.

Rain-aware refill: on a day starting above RAW, apply max(0, D − ((P − RO) + I_rec + CR) − target)
instead of max(0, D − target); "if forecast rain fails" replays the same events with projected rain 0.

Constrained scheduler (experimental): min Σ a_t/η over a_t ∈ {0, s, 2s, …} subject to Ks_t = 1,
access, cap, pump hours and D_end ≤ min(max(D₀, Kc·ET₀ on the last day), RAW_last). On the feasible
set the one-day map is non-decreasing in D, so Pareto pruning on (D, cost) is exact on the grid.

Audit-2 validation: independent oracle (`scripts/fieldanalysis/audit/oracle.py`) agrees with the
engine to < 3e-14 mm on 3000 random sequences; Example 38 differences −0.51…+0.75 mm are **not**
explained by round-and-carry (correction to the paragraph above). The 0.75 mm day-10 gap comes from
the table's full-refill irrigation (27.46 mm applied, printed 27); with it every day is within
0.505 mm (FA-13, resolved).

Plausibility guard (added 2026-12-18 after the boundary-case matrix): if any layer starting above the
maximum root depth has θFC − θWP < 0.02 m³/m³ (20 mm of available water per metre), the balance still
runs but the response carries `implausibly_low_water_holding_capacity` and no single prescription. FAO-56
Table 19 gives 0.05–0.11 m³/m³ for sand; 0.02 leaves room for very stony layers after the gravel
reduction (§15.10). The threshold is a judgement, not a published value.

### 15.9 Uncertainty and sensitivity

`scripts/fieldanalysis/uncertainty.py` (seed 20261218): 1000 and 4000 parameter draws (start D, root
depth, θFC, ET₀/Kc scale, rain scale) on the recorded ERA5 July 2025 weather, fictional maize field.
Day-7 depletion P10/P50/P90 = 82/130/194 mm (1000) vs 81/131/197 mm (4000); 97 % of draws cross RAW.
These are scenario spreads, not calibrated probabilities. Audit 2 adds a 10 000-draw, 3-seed run with
joint FC/WP and nested 1k/4k/10k checkpoints (`scripts/fieldanalysis/audit/monte_carlo.py`, all cases
converged; ranges and results in `docs/reports/fieldanalysis/audit2/README.md` §2). Sensitivity output
is now `{status, ranked, skipped, parameterization}`; variants impossible for their own soil are
skipped with a reason, and a failure never removes the base result. One-at-a-time sensitivity ranks starting soil
water (spread 0.42 in D/RAW) > root depth (0.29) ≈ field capacity (0.29) ≈ ET₀/Kc (0.29) > rain (0.27);
the panel names the top measurement (e.g. "measure soil moisture now").

Since 2026-12-22 a response can also carry ranges for the date and the amount, computed per request: §15.13.

### 15.10 Soil prior (`soil.py`)

ISRIC SoilGrids v2.0 at the ~1 km rounded point: wv0033 (FC proxy, 33 kPa), wv0010 (shown for
comparison), wv1500 (WP), cfvo. Mapped values ÷ 1000 → m³/m³ (wv) and cm³/cm³ (cfvo). θ is reduced by
(1 − cfvo) assuming retention refers to fine earth (ASSUMPTION, not verified against the product
definition). Layers 0–5, 5–15, 15–30, 30–60, 60–100, 100–200 cm. The user can replace them with own values.

### 15.11 Daily weather from ECMWF forecast steps (`ecmwf_daily.py`, added 2026-12-20)

Source: ECMWF IFS HRES open data, 0.25° regular grid, one 12 UTC run per day. Variables: `tp`, `sf`
(m of water, accumulated from the run start), `ssrd` (J m⁻², accumulated), `2t`, `2d` (K, instantaneous),
`10u`, `10v` (m s⁻¹, instantaneous), `sp` (Pa, instantaneous), `mx2t3`/`mn2t3` (K, extremes over the 3 h
before each step to 144 h), `mx2t6`/`mn2t6` (over the 6 h before each later step), `z` (m² s⁻², step 0).

- **Window.** Local day L (Asia/Bishkek, UTC+6, no daylight saving) = [L−1 18:00, L 18:00) UTC. For a run
  at 12:00 UTC on D−1 the window of day D+k starts at lead a = 6 + 24k h. All window ends (6, 30, …, 198)
  are on the open-data step grid (3 h to 144 h, 6 h after).
- **Accumulated amounts.** P = 1000 (tp(a+24) − tp(a)) mm; snow water equivalent S = min(1000 (sf(a+24) −
  sf(a)), P) mm (sf is part of tp; separate packing can put it a fraction of a millimetre above);
  liquid = P − S; Rs = (ssrd(a+24) − ssrd(a)) / 10⁶ MJ m⁻² day⁻¹.
- **Temperature extremes.** Tmax = max of mx2t3/mx2t6 over the steps in (a, a+24], Tmin likewise; the
  3 h and 6 h periods tile the window exactly. −273.15 for °C.
- **Means.** Tdew, surface pressure (÷1000 → kPa) and wind speed √(u² + v²) are trapezoidal time means of the
  instants in [a, a+24] (weights Δt/2 at each end of each interval, divided by 24 h). The mean of hourly
  speeds is not the speed of the mean vector; DALA uses the former, as FAO-56 expects a mean speed.
- **Humidity.** RH = 100 e°(Td)/e°(T) (FAO-56 eq. 11) at each instant; RHmax/RHmin are the extremes of the
  3-hourly (6-hourly after 144 h) samples, which understate the true range, so ET₀ for this source uses the
  mean dew point first (eq. 14), then RH extremes (eq. 17), then RHmax (eq. 18).
- **Elevation.** Grid height = z / 9.80665 m (model orography). The backend then adjusts each day to the
  field's height (`downscale.py`; fresh-thread review F1): field height from the request or the Copernicus
  DEM GLO-90 mean over a 0.01° box; Δz = field − grid; Tmax, Tmin −= 0.0065 Δz (standard-atmosphere lapse
  rate 6.5 K/km, as in the NLDAS terrain adjustment, Cosgrove et al. 2003); p = p_grid exp(−g Δz /(R_d T̄))
  with T̄ the mean of the two daily mean temperatures; relative humidity held constant (ea scaled by es_f/es_g,
  eq. 12, then Td by inverting eq. 11; DALA's choice); wind, Rs and precipitation unchanged. Rso uses the field
  height. Example (hand-checked in `test_downscale_hand_values_for_a_valley_403_m_below_its_cell`): Δz = −403 m
  warms Tmax and Tmin by 2.62 K and raises p by about 4.6 %; FAO-56 eq. 7 gives the same pressure ratio within
  0.3 %. A fixed lapse rate is wrong under valley inversions (KNOWN_ISSUES WX-05); |Δz| > 300 m is flagged
  `large_elevation_correction`; without a field height the values stay at grid height, flagged
  `elevation_correction_unavailable`.
- **Packing.** Accumulated fields are packed with as few as 12 bits; the packing step is q = 2^E · 10^−D
  (binary and decimal scale factors). A day's amount is uncertain by up to q(a) + q(a+24), stored per day as
  `resolution` and returned as `precip_resolution_mm` (median 0.18 mm, maximum 0.98 mm on the 2026-12-20 run).
  A negative difference within that bound is set to 0; a larger negative difference is missing, never zero.
- **Kinds.** Days before today are `model_past` (6–30 h forecasts, not observations; when a daily run was
  missed and the ingest could not read the right run later, a longer-lead forecast stays and the response
  is flagged `past_days_from_longer_leads`), today is
  `today_partial`, later days `forecast`. A date the store lacks is returned with every value missing, so
  7- and 30-day windows report it instead of shifting.
- **Water balance indicator.** CWB30 = Σ(P − ET₀) with DALA's own ET₀ (no provider ET₀ exists); its
  percentile against the Open-Meteo ERA5 baseline is withheld, because that baseline uses Open-Meteo's ET₀
  (§15.6; KNOWN_ISSUES WX-02).
- **Checks.** `backend/tests/test_fa_ecmwf.py` (hand-calculated windows, means, extremes, packing, missing
  data), `backend/tests/test_weather_ingest.py` (GRIB cropping on a synthetic global field, merge rules, an
  offline end-to-end run). One real point-day (42.75 N 74.5 E, 2026-12-21, run 2026121912) was recomputed with
  eccodes' own nearest-point lookup and written-out window arithmetic: P 3.174 mm, Rs 3.736 MJ, Tmax −4.31 °C,
  Tmin −10.60 °C, p 88.613 kPa, equal to the stored values within their rounding.
- **Update (ERA5 baseline, §15.12):** with the ERA5 tiles available, the CWB30 percentile has a baseline
  on the grid-height basis described there. Since 2026-12-22 it is withheld again, with the rain rank, because the
  rain on the two sides is not comparable (§15.6).

### 15.12 Past-years baseline from ERA5 (`era5_daily.py`, added 2026-12-20)

Source: ERA5 hourly time series on single levels (CDS dataset `reanalysis-era5-single-levels-timeseries`;
Hersbach et al. 2020, doi:10.1002/qj.3803), 0.25° grid, nearest grid point, CC BY 4.0. Variables per hour:
`t2m`, `d2m` (K), `u10`, `v10` (m s⁻¹), `sp` (Pa), instantaneous at the valid time; `tp` (m) and `ssrd`
(J m⁻²), accumulated over the hour ending at the valid time.

- **Local day L** = [L−1 18:00, L 18:00) UTC as in §15.11: a fixed UTC+6 for every year (Asia/Bishkek's offset
  since 2005; the zone itself was UTC+5 in some winters before), so each year's day is the same 24 UTC hours. P = 1000 Σ tp and Rs = Σ ssrd / 10⁶ over the 24
  values valid at L−1 19:00 … L 18:00. Tmax and Tmin are the extremes of the 25 instantaneous values valid at
  L−1 18:00 … L 18:00 (hourly samples, so slightly narrower than period extremes; KNOWN_ISSUES WX-06); Td, p
  and wind speed √(u² + v²) are trapezoidal means of the same 25 values (end weights ½, divided by 24).
  Any missing hour makes the values that need it missing, never zero. A value outside its physical range
  (e.g. a temperature in °C or a pressure in hPa, or more than 0.1 m of precipitation in one hour) refuses the
  whole series.
- **Plausibility of the converted series** (fresh-thread review of 92523a1, M1; `era5_daily.check_plausible`).
  A mean flux in W m⁻² read as J m⁻² per hour gives Rs 3600× too small, and precipitation accumulated from the
  forecast start gives P several times too large; both pass the per-hour ranges. The series is refused when
  (a) any day's Rs > 1.1 Rso, Rso = (0.75 + 2·10⁻⁵ z) Ra (eqs. 21, 37, z from eq. 7); (b) the mean Rs/Ra over
  at least 30 complete days lies outside 0.3–0.85 (FAO-56 gives 0.25–0.75 for overcast to clear days; the
  limits leave room for clear high-altitude days and rule out a 3600× error); (c) the mean annual P over at
  least 365 complete days, Σ P / n · 365.25, lies outside 30–3000 mm. Margins measured on one real
  ERA5 point (Open-Meteo's ERA5, 1991–2025, 39.25 N 79.5 E in the Taklamakan edge, grid 1130 m; pre-check of
  d8f0eb6): max Rs/Rso 1.045, mean Rs/Ra 0.659, mean annual P 49.6 mm (single years 9–159 mm). Deeper desert
  cells may be drier, and high mountain cells (most likely to approach 1.1 Rso) were not checked; a tile that
  fails a limit is not built and the page shows the Open-Meteo fallback with its reason. The P limits refuse
  run-accumulated precipitation only where the true P exceeds about 400 mm a year, which is why the
  cross-check below is required. Tests: `test_fa_era5.py` (the reviewer's ÷3600 reproduction, the Rso limit at
  ±0.001 Ra, the P limits on both sides), which fail on 92523a1.
- **Cross-check with the same reanalysis** (`scripts/weather/era5_baseline.py` `crosscheck`). Each run compares
  the first built tile's south-west point over the last baseline year with Open-Meteo's ERA5
  (`models=era5`, `timezone=Asia/Bishkek`, `elevation=nan`, daily `precipitation_sum` and
  `et0_fao_evapotranspiration`). It fails when annual P differs by more than 10 % and more than 10 mm, when
  the mean ET₀ ratio is outside 0.8–1.25 (Open-Meteo sums hourly FAO-56, DALA uses daily aggregates, a few
  tenths of a mm per day apart), or when the mean absolute daily P difference exceeds 1 mm (catches the right
  total on the wrong days). A failure publishes nothing from the run. With `--crosscheck auto` (the workflow)
  it is required until one has passed for the build's last year, and that record is kept as `crossCheck` in the
  release manifest; a build for a new year range is checked again.
  Not yet run on real data (KNOWN_ISSUES WX-08).
- **ET₀** is `weather.compute_et0` (FAO-56 eq. 6) with the dew point (eq. 14), the day's mean surface
  pressure for γ, and the grid height for Rso (eq. 37) only. That height is z = (293 / 0.0065)(1 −
  (p̄ / 101.3)^(1/5.26)) m, FAO-56 eq. 7 solved for z, with p̄ the series' mean pressure in kPa. Stored to
  0.01 mm per day, so a 30-day P sum is within 0.15 mm of the unrounded value and a 30-day P − ET₀ sum within
  0.30 mm (two rounded values a day).
- **Windows.** For reference day R (the last complete local day) and each year y from 1991 to R's year − 1
  that the tile covers: P30_y = Σ P and CWB30_y = Σ(P − ET₀) over the 30 days ending on R's calendar day in y
  (29 February → 28 February). A year with any missing day is left out; n is the number of years used.
  Only years before R's year are used, so no value from after the reference day enters the baseline. This is
  enforced in the backend (`service._baseline_era5`), not only by the builder's default years:
  `test_service_never_ranks_the_reference_year_against_itself` uses a tile that covers the reference year and
  fails if that year is used (review of 92523a1, m2).
- **Used only for a listed pair of sources (§15.6); none is listed, so the ranks below are not computed today.**
- **Current value compared** (ECMWF weather): P30 as shown, and CWB30* = Σ(P − ET₀,grid) over the same 30
  days, where ET₀,grid is DALA's ET₀ from the ECMWF day at the ECMWF grid point's latitude and height, dew point
  only (as the builder), before the field-height adjustment (§15.11), returned as `baseline.cwb30CompareMm`.
  The field-height CWB30 stays the value shown. Without an ECMWF grid height the CWB30 percentile is withheld
  (`grid_elevation_missing`); a day without dew point makes CWB30* missing (`current_window_incomplete`).
  Percentile = 100 · #{y : X_y ≤ X} / n (§15.6); on every path (ERA5 tiles, archive fallback, Open-Meteo
  weather) percentiles are given only for n ≥ 20 (`insufficient_baseline_years` below). The two sides' grid heights come from different model terrains
  (ECMWF orography vs. ERA5 mean pressure); they enter only Rso, about 0.006 mm/day per 100 m in July and
  0.002 in December (pre-check estimate, not measured on real cells).
- **Checks.** `backend/tests/test_fa_era5.py`: window boundaries, trapezoid mean and missing hours by hand;
  eq. 7 inversion against `fao56.atmospheric_pressure`; one day's ET₀ against a direct `fao56` call;
  windows (incomplete years, years after the reference, 29 February); the comparison value is unchanged by
  the field-height adjustment and equals the shown CWB30 when the field is at grid height.
  An independent stdlib reference (pre-check of 00d24a7, written from the specification and FAO-56 without
  importing DALA) matched `daily_values`, `point_series` and `windows` to within 1e-13 on 1965 synthetic days,
  including leap years, boundary hours and missing values.
  `backend/tests/test_weather_baseline.py`: an offline build from synthetic hourly files (2.4 mm a day by hand →
  72 mm over 30 days) read back by the backend's window function. No real ERA5 series has been processed yet.

### 15.13 Ranges for the watering date and amount (`ranges.py`, added 2026-12-22)

The planner's daily balance (§15.8, no added irrigation) is repeated N = 4000 times with inputs drawn together from
the ranges below (fixed seed, so equal requests give equal answers). **This carries input spread through the model.
It is not accuracy, not a calibrated probability, and not field-validated.**

Per run, for each day: z and Kc from the drawn root depth and stage lengths; new root depth arrives with the drawn
dryness; D ← max(0, D − rain − I − CR); RAW = clip(p + 0.04 (5 − ETc), 0.1, 0.8) TAW with ETc = Kc ET₀;
Ks = clip((TAW − D)/(TAW − RAW), 0, 1); D ← D + min(Ks ETc, TAW − D). All depths in mm.

- **First short day** = first day from today with D_end > RAW. Lowest and highest day reported: the 10th and 90th
  percentiles (inverted CDF), where "not within the projected days" is one day after the last. The planner's own day is
  the best estimate; the range is widened to contain it if needed.
- **Verdict:** `none_in_window` (both ends beyond the window), `one_day`, `between`, `open_ended` (only the late end
  beyond), `cannot_tell` (today is possible and so is the last projected day or later, near the season end, with 1 to 3 projected days: only when
  "no shortage" is possible too and at least 2 days are left (J), so "today or tomorrow" stays an answer).
- **Lean:** `earlier` or `later` when more than half of the runs fell before or after the best estimate, else null. `likelyToday`: more
  than half of the runs are short today; the page then says "check the field now", also with `cannot_tell`.
- **Amount** = max(0, D_start − f RAW) on the first projected day that is short from start to end in the planner's balance
  without added water and has no recorded water, f the requested target. "Short at the start" is D_start > RAW, or a short end of
  the day before (RAW moves with ETc and root growth, so comparing D_start alone could pass over a field that stays short); 10th–90th percentile; volume = 10 A · net / efficiency (m³, A in ha). It is the need before any pump or
  per-watering limit. A day that starts short and does not end short is passed over: its rain is enough. (The rule
  `refill_at_raw` ignores that rain, so the single-estimate table can show an earlier watering.) Withheld for
  `cannot_tell`, rain-fed fields and when there is no such day. `afterRecovery` is true when
  the first shortage ends before that day; the page then says not to wait for it. `moreThanOneDay`: `yes` when the stated flow (24 h a day)
  or per-watering limit cannot give even the low end in one day, `maybe` when only the high end does not fit, else `no`.

| Input | Drawn from | Basis |
| --- | --- | --- |
| Field capacity, wilting point, stones (map) | two-piece normal through SoilGrids Q0.05, mean, Q0.95; one score for all depths; correlation 0.8 between the two water contents (J); draws with 0–1 m fine-earth capacity outside 0.05–0.20 m³/m³ (widened to include the map's own middle) rejected, as are layers holding 0.02 m³/m³ or less; stones limited to 0–0.8 | SoilGrids v2.0; FAO-56 Table 19 |
| Soil capacity (grower's own values) | × 0.84–1.16, uniform, wilting point kept | FAO-56 Table 19, spread inside one class (loam) |
| Maximum root depth | uniform over the crop's published range, or stated value × 0.8–1.2 | FAO-56 Table 22; J for a stated value |
| Kc,ini | w [(1−u) K₂₉ + u K₃₀ᵦ]: Annex 7 eq. 7-3/7-4 for light (Figure 29) and heavy (Figure 30b) wettings, one interval of 4–14 days (J) for both, u uniform 0–1 (J), wetted share w 0.6–1.0, at the mean ET₀ of the whole window (at least 0.5 mm/d); then × the crop's Table 12 value / 0.30 (J: a crop with a higher table value is wetted more often), at most 1.15 | FAO-56 Annex 7, Tables 12, 20 |
| Kc,mid | triangular: maize 0.95–1.20–1.28, wheat 1.00–1.15–1.36, potato ± 15 % (J), as factors of the climate-adjusted value | [review of field studies](https://repositorio.ulisboa.pt/server/api/core/bitstreams/bc169874-aa8a-4d56-9a74-f0f0d7725267/content); its wheat rows are winter wheat. These are observed values, multiplied into a climate-adjusted Kc, so climate spread is partly counted twice |
| Stage lengths | one factor for all stages, triangular: maize 0.79–1–1.14, potato 0.90 (J)–1–1.36, spring wheat 0.89–1–1.56; a stage named by the grower: anywhere inside that stage | FAO-56 Table 11, days from planting to full cover relative to the default (55–80 of 70, 55–75 of 55, 40–70 of 45) |
| p | × 0.9–1.1, uniform | FAO-56 ch. 8, texture effect |
| ET₀ | standing error 9 % (normal) and daily error 10.7 % (lognormal, mean 1); forecast days 1–7 also a lognormal error of 8.5, 10, 11.6, 14.3, 17.1, 19 and 21 %, its score 0.7 × one shared by all days + 0.714 × the day's own (J) | ERA5-Land against [38 stations in Sicily](https://www.iris.unisa.it/bitstream/11386/4773823/2/Pelosi%20and%20Chirico%202021_post-print.pdf): 14 % in all, the split into two parts is DALA's; days 1, 3, 5 measured on ECMWF runs, the rest interpolated or extrapolated (J) |
| Rain | standing lognormal factor 0.316, median 1 (also on redrawn days); runoff up to 0.2 on top of the stated share (J); days ahead redrawn, each on its own, from what followed forecasts of that size and lead (`data/forecast_rain_misses.json`; from 10 mm up as a share of the forecast); the grower's own gauge readings kept | [ERA5-Land against gauges in Central Asia](https://www.mdpi.com/2072-4292/14/23/6039); ECMWF open data, 8 valley cells, May–August 2026 |
| Recorded irrigation, efficiency | stated × 0.67–1.25, uniform, one factor for the net depth already applied and for the volume; efficiency at most 1 | [FAO](https://www.fao.org/4/t7202e/t7202e08.htm) 60 % for surface irrigation; limits J |
| Start: "refilled" | 0–25 % of TAW short of full (J) | judgement; it can only move the date earlier |
| Start: a stated shortage or moisture reading | ± 0.03 m³/m³ (standard deviation); runs whose soil cannot hold the stated shortage are dropped | illustrative sensor error (J) |
| Dryness of soil that new roots reach | 0–50 % of its capacity, uniform (the planner assumes 0) | J |

J = judgement, not a published range. Fewer than 200 distinct possible draws: no range (`too_few_possible_cases`); `runs` counts distinct draws.

**Checks** (`backend/tests/test_fa_ranges.py`): with nothing varied the repeated balance equals the planner within
1e-9 mm in all tested cases; the bare-soil Kc equals `scripts/fieldanalysis/independent/reference.py`; hand values
for stage length, p and new root depth; the percentile step on known outcomes. Against the separate vector model of the
22 December study (not in this repository; 20 000 runs, 10 cases) the share of runs short by each day differed by at most 0.012 and both ends of
every range fell on the same day. Dates can still move by up to about 3 days between seeds at a late end that few
runs reach, and a verdict at the limit can change to or from `cannot_tell` (3 of 45 cases over 12 seeds); the shares move by less than 0.04.
In the pre-check of `4ba7104` a loop written from this section agreed in 13 cases (shares within 0.0063 at 200 000 runs) once choices
missing here were filled in; they are now stated above. The factors for Kc,ini, stage length, heavy rain and efficiency changed after it.

**Limits.** A bias of the rain is **not** in the ranges: ECMWF rain was 1.3–1.8 times the gauges at valley stations (station
check of 22 December), and the Central Asia study cited above also finds its model too wet at 93 % of stations. With rain
divided by 1.58 the share of runs short today rose from 0.60 to 0.78 for one maize case and ranges ended 2 to 3 days earlier. Three draws can only move
dates earlier than the planner (refill short of full, extra runoff, dry subsoil), and on the test soil the middle of the
drawn capacities is about 20 % below the mean the planner uses, so the best estimate is often later than most runs; the page then says so. Capillary rise, Kc,end, today's
own forecast error, stage shifts from heat and salinity are not varied. The rain table comes from one season and compares the model with itself, not with gauges.

## 17. Pilot unit conversions (Phase 8, `backend/app/pilot/units.py`)

IMPLEMENTED and unit-tested. Applied only on explicit request; unknown units raise.

| Quantity | Conversion |
| --- | --- |
| Depth | 1 cm = 10 mm; 1 in = 25.4 mm (exact) |
| Area | 1 m² = 10⁻⁴ ha; 1 sotka (сотка) = 100 m² = 0.01 ha; 1 acre = 0.40468564224 ha (exact, international acre) |
| Volume → depth | d [mm] = V [m³] / (A [ha] × 10), because 1 mm over 10 000 m² = 10 m³ |
| Flow × time → depth | V = Q [L/s] × t [min] × 60 / 1000 m³, then as above. Example: 25 L/s × 90 min on 1.512 ha = 135 m³ → 8.93 mm (gross, before application losses) |
| Moisture | vol% / 100 → m³/m³. Gravimetric w is refused: θ_v = w × ρ_b / ρ_w needs a measured bulk density |
| Soil core (`records.CoreSample`) | m_wet, m_dry, m_tare [g], V [cm³], ρ_w = 1 g/cm³. w = (m_wet − m_dry) / (m_dry − m_tare); ρ_b = (m_dry − m_tare) / V; θ = w × ρ_b / ρ_w = (m_wet − m_dry) / V for a core of known volume |
| Site calibration | θ = a + b × raw, coefficients from a gravimetric calibration on the site |
| Location | round to 0.01°: ≈1.11 km north–south; ≈0.83 km east–west at 42° N (111.32 km × cos 42°) |

**Soil core, worked example (fictional).** Container 50 g, wet 380 g, dry 320 g, V = 200 cm³: water 60 g, so
θ = 60 / 200 = 0.300 m³/m³; ρ_b = 270 / 200 = 1.35 g/cm³; w = 60 / 270 = 0.222. Limits: ρ_b < 2.65 g/cm³ (density of
quartz-dominated minerals) is required, and θ above the porosity 1 − ρ_b / 2.65 by more than 0.03 (about twice the error
below, a judgement) gives a warning and keeps the core out of scoring, but is not refused,
because the particle density of a given soil is not measured. Taking ρ_w as 1 is within 0.8 % up to 40 °C. Method:
oven-dry at 105 °C, FAO field exercise P06b ([S1] in `docs/pilot/PILOT_PLAN.md`; it covers drying and mass-based water
content; the step to volume is the definition of ρ_b). For a core of known volume the container weight cancels in θ;
for a disturbed sample it does not, and a forgotten 50 g container turns 0.300 into 0.253. Error, for one core of
known volume,
u(θ)² ≈ 2 (u_m / V)² + (θ u_V / V)²; with u_m = 0.1 g, V = 206 cm³, u_V / V = 5 % (ILLUSTRATIVE) and θ = 0.25,
u(θ) ≈ 0.013 m³/m³, almost all from the volume. Spatial variation in the field is not included and is usually
what limits a single core. A disturbed sample adds the relative error of ρ_b: 5 % of it gives about 0.013 and 10 %
about 0.025 at the same θ.

Phase 7 will convert a moisture reading to observed depletion with D_obs = (θ_FC − θ_obs) × Z_r × 1000
(mm, Z_r in m), using the same θ_FC as the prediction's soil profile. Sensor error scales with root depth: an
ILLUSTRATIVE error of ±0.03 m³/m³ (not a measured figure for any sensor; confirm for the chosen one)
would give 0.03 × 0.6 × 1000 = ±18 mm at Z_r = 0.6 m, so calibration uncertainty must be carried into
any comparison.

## 18. Forecast evaluation (Phase 7, `backend/app/evaluation/`)

IMPLEMENTED and tested on synthetic data; no real data.

- Observed depletion: f_obs = (θ_FC − θ_obs)/(θ_FC − θ_WP) at the sensor layer; D_obs = f_obs·TAW(date) [mm].
- Lead L = comparison date − issue date (Asia/Bishkek), L ∈ {1,…,7}; readings before 12:00 compare with the previous day's end-of-day state.
- Errors e = pred − obs. bias = Σe/n; MAE = Σ|e|/n; RMSE = √(Σe²/n). Skill = 1 − MAE/MAE_persistence.
- Interval: [pred + q_{0.1}, pred + q_{0.9}] of training residuals r = obs − pred (Hyndman–Fan type 7 quantile: h = (n−1)q, x_⌊h⌋ + (h−⌊h⌋)(x_⌊h⌋+1 − x_⌊h⌋)); coverage = share of test outcomes inside.
- Synthetic check: with e = b₀ + b₁L + ε_m − ε_s, E[bias | L] = b₀ + b₁L and E[RMSE² | L] = (b₀ + b₁L)² + σ_m² + σ_s².
- Availability rule (2026-12-19): each observation o has versions v_k with availability times t_k (entry, then each correction's recording time). The value known at time t is v_k with the largest t_k ≤ t. Persistence for a snapshot issued at t_i uses values known at t_i; training pairs use outcomes known at `train_end`; the scored outcome is the latest version, and its index is recorded.
- Persistence age (2026-12-19): a reading observed at t_o is usable for a forecast issued at t_i iff 0 ≤ t_i − t_o ≤ 240 h (elapsed time on the absolute timeline, inclusive), and its version was recorded by t_i.
- Comparison set (2026-12-19): C = {test pairs where every model returns a prediction}. Status: |C| < 10 → insufficient_data; else |C| ≥ 30 and ≥ 5 distinct issue dates (Asia/Bishkek) in C → eligible; otherwise descriptive_only. Dropped = |test| − |C|.
- Irrigation window (2026-12-20, P7-11): for a snapshot issued at t_i and a reading observed at t_o, the pair is kept only if no effective irrigation event (s, e) on the field with depth > 0 satisfies e > t_i and s ≤ t_o (e = s when no end time is recorded; after a correction moves s by Δ, e moves by Δ). It is also dropped (`irrigation_unknown_at_issue`) if an event with s ≤ t_o was not known with its current start at t_i. Since P7-13, when the snapshot's request has `irrigationLog` L: an event with e ≤ t_i, s ≤ t_o and local date d(s) ≥ replay start, is dropped (`irrigation_not_in_forecast_inputs`) if L[d(s)] is absent or ≤ 0 (replay start as in METHOD §3 rule 10); and any irrigation record with depth I₀ at t_i (with a log: its first version if it was written after t_i) whose latest depth I (0 if retracted) satisfies |I − I₀| > max(5 mm, 0.2·I₀) is dropped (`irrigation_corrected_after_issue`). Since the review of #31: on each logged date d ≥ replay start with store events before t_i, the store's net depth N_d = Σ I (current versions; gross × request `efficiency`) must satisfy |N_d − L[d]| ≤ max(5 mm, 0.2·L[d]), else the pair is dropped (`irrigation_depth_differs_from_forecast_inputs`; a gross record without `efficiency` gives `irrigation_depth_unverifiable`); a request with no `irrigationLog` drops every reading after recorded water (`irrigation_log_missing_from_inputs`), replacing `irrigation_unknown_at_issue`. Reason: the frozen prediction is the no-additional-irrigation branch, so water applied in (t_i, t_o] is outside the forecast's scenario and its effect on D_obs is not a forecast error.
- Groups with n < 10 report no bias/MAE/RMSE/coverage (status `insufficient`); no standard error is reported for them.

## 16. Number entry and display in other languages (Phase 6, 2026-12-18)

No equation changed. Two conversions were added at the edge of the interface:

- **Parsing** (`parseLocaleNumber`): strip spaces, replace one comma with a point, then accept only
  `-?\d+(\.\d+)?`. So `"1 234,5"` → 1234.5, `"0,65"` → 0.65; `"12,5,1"`, `"abc"` and `""` are
  rejected (not sent). Values cross the API as JSON numbers, never as locale strings.
- **Display**: `Intl.NumberFormat` with `ru-RU` rules for ru and ky (decimal comma, no-break space
  grouping) and `en-US`/`en-GB` for en. Rounding is `Intl`'s half-expand on the decimal value, which
  can differ from `Number.prototype.toFixed` at exact binary .5 ties (for example 1.005); display only.
- **Data saver** changes which optional outputs are requested (pixel layers, history, sensitivity),
  not the water balance: the e2e run shows the same current-depletion sentence with and without it.


## 19. Independent verification (2026-12-20)

Status: TESTED. Numerical correctness only: every result below says the code computes what the cited
equations say. None of it is evidence that the model matches a real field (nothing is FIELD VALIDATED).

### 19.1 Method

`scripts/fieldanalysis/independent/reference.py` re-implements each quantity from the cited source with
the Python standard library and imports no production code (nor the earlier audit oracle). Where a second
method exists it is used instead of repeating the production formula: Ra is integrated numerically over
the day (86 400 steps) instead of using the sunset hour angle; Δ is a finite difference; the root-zone
balance is written in stored water W = TAW − D instead of depletion; irrigation arithmetic uses exact
fractions in SI base units; pixel overlaps are clipped with Sutherland–Hodgman instead of shapely; quantiles,
Theil–Sen and the weighted statistics are written from their definitions. Published values were read from
FAO-56 on fao.org on 2026-12-20 (chapters 3, 4, 6, 8, Annexes 7 and 8).
`scripts/fieldanalysis/independent/verify.py` compares the two and writes the full table
(`docs/reports/math-verification-2026-12-20/results.md`, 278 rows: quantity, source, inputs, reference,
computed, difference, tolerance with its reason). `backend/tests/test_fa_math_verification.py` runs it on
every test run (quick mode: 300 random sequences and 8 640 integration steps).

Two kinds of reference are used and kept apart. **Independent methods** compute the same quantity another
way (numerical Ra, finite-difference Δ, steam-table saturation pressure, the hydrostatic formula, the storage-form
balance, exhaustive schedule search, Sutherland–Hodgman overlaps, statistics from their definitions).
**Re-typed equations** (eq. 39, 62, 66 and the irrigation arithmetic) only show that the code implements the
equation as written here; their independent support is the published FAO-56 examples.

| Area | References | Worst difference against published values | Worst difference against reference code | Tolerance and reason |
| --- | --- | --- | --- | --- |
| ET₀ chain (eq. 6–47) | FAO-56 Examples 2, 8, 9, 11, 14, 17, 18; numerical Ra; finite-difference Δ; IAPWS-95; hydrostatic pressure; physical γ; log wind profile | 0.044 kPa (Example 2 P, printed 81.8); ET₀ 3.8803 vs 3.88 and 5.716 vs 5.72 | Ra 1.5e-8 MJ m⁻²; ET₀ 4.6e-5 mm/d | printed precision; ET₀, Rs, Rnl, Rn 0.01 |
| Overcast days (M1-03) | eq. 39 with the ASCE-EWRI limit at Rs/Rso 0.05–0.9; recorded fixtures | — | Rnl ≤ 1e-6 MJ m⁻²; ET₀ 4.0e-5 mm/d | 1e-6 / 1e-4 (numerical Ra) |
| Crop coefficient (eq. 62, 65, 66, Tables 11, 12, 22) | Example 27 (1.07, 1.30), Example 28 (0.15, 0.77, 1.19, 0.56), every season day of the three crops, table constants re-read | 0.0044 (Example 27 Mocha, printed 1.30) | 0 | 0.005 (printed 2 decimals) |
| Root-zone balance (eq. 82–85) | Examples 36, 37 (with closed-form decay), 38; 3 000 seeded random sequences in storage form with layered soil, root growth, runoff, capillary rise and a dry subsoil | 0.749 mm (Example 38 day 10; the table prints whole mm and applies 27 mm where the exact refill is 27.46) | 8.9e-14 mm; season water budget 4.7e-13 mm | 0.8 mm for Example 38, otherwise printed precision; floating point |
| Irrigation and pump capacity | 5 cases in exact SI fractions; 34.56 mm reviewer case; 9.56 mm fits and 9.57 mm needs 24.007 h | 0 | 2.3e-16 relative | floating point |
| Scheduler | exhaustive search over every grid schedule, 60 seeded problems (43 feasible) | — | 0 mm; infeasible sets identical | same grid |
| Satellite | hand NDVI; DN scaling; cloud buffer; overlaps of two polygons on 100 pixels; weighted mean, variance, n_eff, P10/P50/P90 | 0 | 8.8e-9 m² per pixel; statistics ≤ 4e-15 | floating point (UTM-sized coordinates) |
| Statistics and evaluation | Theil–Sen, MAD, empirical percentile, bias/MAE/RMSE, RMSE² = bias² + variance, type-7 quantile from plotting positions, 240 h inclusive limit, noon rule | 0 | ≤ 3.6e-15 | floating point |
| Constants printed in this document | authalic radius, degree lengths, acre, slope factor, demand weights, security break-points | see 19.2 | — | printed precision |

The existing audits still pass on the changed code: `run_audit.py` (no failures), `boundary_matrix.py`
(343 cases, 0 invariant failures), `reviewer_cases.py`, `irrigation_check.py` (100/125 m³, 12.5 h; 1 L/s
infeasible at 34.72 h).

### 19.2 Findings and corrections

| Id | Where | Finding | Action |
| --- | --- | --- | --- |
| M1-01 | §11 | One degree of longitude at 42.8° N was given as 81.7 km; on the WGS 84 ellipsoid it is 81.80 km (81.7 is the equatorial length times cos φ). | Doc corrected. |
| M1-02 | §15.1 | The doc said `|denominator| < 0.02`; the code drops any sum below 0.02, negative sums included. | Doc corrected to the code (the code's rule is the safer one). |
| M1-03 | §15.5, `fao56.net_longwave` | FAO-56 eq. 39 limits Rs/Rso ≤ 1 only. Below Rs/Rso = 0.26 its empirical cloud factor 1.35 Rs/Rso − 0.35 is negative, so Rnl < 0 and ET₀ rises: the equation was being used outside the range it was fitted for. Example, 42.8° N, day 100, 12/5 °C, RH 95/70 %, u₂ 2 m/s, 800 m, Rs/Rso 0.1: Rnl −1.37 → +0.35 MJ m⁻² d⁻¹, ET₀ 1.08 → 0.78 mm/d (0.15–0.30 mm/d on the synthetic overcast days tried). | Code fixed: ratio limited to 0.3–1.0 as in ASCE-EWRI (2005) eq. 18 (so fcd ≥ 1.35 × 0.3 − 0.35 = 0.055; ASCE also states a separate floor fcd ≥ 0.05, which the ratio floor already exceeds), flag `rs_rso_below_0.3_limited`. Failing test first; the reference code applies the same limit from the standard and `verify.py` has 24 overcast checks, 12 of which fail on the old code. No day in the recorded fixtures (92 ERA5 summer days, 14 forecast days) reaches the limit (counted by `verify.py`), so their results are unchanged. Engine `dala-fa-0.2.1`. |
| M1-04 | §15.8 step 6 | The identity omitted the root-growth term G. | Doc corrected. |
| M1-05 | `scheduler.SchedulerConfig` comment | Said the default terminal limit is min(d0, RAW); the code (and §15.8a) use min(max(d0, Kc·ET₀ last day), RAW). | Comment corrected; behaviour unchanged. |
| M1-06 | `waterbalance.daily_net_capacity_mm` | A stated flow or efficiency of 0 returned None, the value that means "unknown, no limit", so a supply that can deliver nothing was treated as unchecked. Not reachable through the API (it rejects 0) but reachable for direct callers such as the scheduler. Found by the separate-context review. | Code fixed: non-positive or non-finite inputs raise `InputError`; None still means unknown. Failing tests first. Second fresh-thread review (L1, L2): the exhaustive check `scheduler.enumerate_all` still read flow 0 as "no limit" (returned 30 mm where `optimise` raised), and pump hours 0, a valid "pump unavailable" day, had become an error. Both now go through `waterbalance.validate_supply` (hours ≥ 0; 0 gives capacity 0), so the two solvers refuse and accept the same inputs; the capacity arithmetic stays separate. Failing tests first. |

Rounded constants used on purpose. FAO-56 prints rounded coefficients and the code follows the printed
equation, not the unrounded physics: 4098 for 17.27 × 237.3 = 4098.17 (Δ 4.2e-5 relative), exponent 5.26
for g/(L R) = 5.257 (P −0.02 % at 3 000 m), 0.665e-3 for c_p/(ελ) = 0.6647e-3, 900 for 86 400 ε/(1.01 R 208)
= 891, 0.34 for 70/208 = 0.337, and 4.87/ln(67.8 z − 5.42) for the log profile (+0.03 %). These are the
standard's definition of ET₀; changing them would make DALA's ET₀ differ from every other FAO-56 ET₀.

Slips in the source, recorded so nobody "fixes" the code to match them: Example 18 prints N = 16.1 h and then
"n/N = 9.25/16.3"; its printed Rs 22.07 follows from 16.1, so the 16.3 is a typo that does not reach the
result. Example 17 prints the factor (0.34 − 0.14√ea) as 0.10 but its printed Rnl 3.11 is computed with the
unrounded 0.1037. Annex 7 Example 7-1 prints K_c,ini = 0.57 for Figure 29, while its own printed expression
evaluates to 0.533 (its Figure 30a value 0.75 is reproduced exactly), so its interpolated 0.63 should be 0.61.

### 19.3 Where the models are simpler than the science allows

Each item says what the simplification is, how large it can be (model-to-model numbers, not field
evidence) and what would justify changing it. Only M1-03 was changed now: it keeps an empirical equation inside its fitted
range at no cost in complexity. The rest are PROPOSED; none can be shown to improve accuracy
without field observations, and the project rule is to add complexity only for a measurable benefit.

| Id | Simplification | Size of the effect (computed) | Proposal and the evidence needed |
| --- | --- | --- | --- |
| M1-P1 | K_c,ini is the Table 12 value (0.30 maize and wheat, 0.50 potato) whatever the wetting frequency. FAO-56 Table 12 footnote 1 and Annex 7 make it a function of ET₀ and the wetting interval. | Annex 7 eq. 7-3, medium soil, large wettings (Figure 30b): ET₀ 4 mm/d gives 1.01, 0.77, 0.60, 0.45, 0.32 for wettings every 4, 7, 10, 14, 20 days. A maize field furrow-irrigated every 10 days (f_w 0.8) at ET₀ 4 mm/d is ≈ 0.48 instead of 0.30: (0.48 − 0.30) × 4 × 30 ≈ 22 mm more ET over the 30-day initial stage. | Compute K_c,ini from the recorded wetting interval (eq. 7-3 with f_w, eq. 60), or the dual K_cb + K_e method of chapter 7. Needs early-season soil-moisture readings from the pilot to show it reduces error. Highest expected value of the list. |
| M1-P2 | Uncertainty reaches the user only as three named starting states and one-at-a-time sensitivity; the Monte Carlo (§15.9) is an offline script. SoilGrids Q0.05/Q0.95 are already fetched and unused. | §15.9: day-7 depletion P10–P90 spans 81–197 mm for the fictional field, wider than RAW. | Propagate soil (Q0.05–Q0.95), ET₀ and K_c and starting-state uncertainty through the balance in the response (ensemble of ~200 runs; 7-day runs are cheap) and show a range for "days until irrigation". Calibration of that range is checkable with the Phase 7 coverage metric once pilot data exist. |
| M1-P3 | Runoff is a fixed fraction (default 0). | Not quantified here (needs rain intensity and soil infiltration data). | USDA-NRCS curve number on daily rain, if pilot fields show runoff. |
| M1-P4 | p is not adjusted for soil texture (FAO-56 ch. 8: −5 to −10 % on clay, +5 to +10 % on sand). | RAW changes by the same 5–10 %. | Small; add with the texture class from SoilGrids if pilot readings show stress earlier or later than predicted. |
| M1-P5 | The current depletion is never updated from measurements after the start. | — | Sequential data assimilation (for example a scalar Kalman update of D with the sensor error of §17) once sensors report regularly. |
| M1-P6 | The evaluation converts one sensor layer to whole-root-zone depletion with the same fraction (§18). | A 10 cm sensor in a 1 m root zone is not representative after a light rain. | Several depths, depth-weighted, before any accuracy claim. |

**Update 2026-12-22 (M1-P2).** IMPLEMENTED as §15.13, with 4000 runs instead of about 200: at 200 the ends of the date range
moved by up to 2 days between repeats. The ranges are uncalibrated until pilot readings exist. They use the
SoilGrids Q0.05 and Q0.95 values, so `/soil` must go on requesting them.
