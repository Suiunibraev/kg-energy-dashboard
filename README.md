# DALA

DALA is an agricultural, water and energy intelligence platform for the Kyrgyz Republic. It began as the
Kyrgyzstan Energy Intelligence Dashboard (a Streamlit app), was rebuilt as a Next.js site with a FastAPI
backend, and now also lets a grower map a field and analyse it with satellite, weather and soil data.
The repository keeps its original name, `kg-energy-dashboard`.

**Nothing in DALA is field-validated.** Field analysis is tested against published FAO-56 examples,
independent calculations and synthetic or recorded data. No comparison with measurements on real farms
exists yet, so no real-world accuracy is claimed. Russian and Kyrgyz interface text is an unreviewed draft.

| Site | Address | Serves |
| --- | --- | --- |
| DALA (Next.js on Vercel, API on Render) | <https://kg-energy-dashboard.vercel.app> | `main` |
| Legacy Streamlit dashboard | <https://kg-energy-dashboard.streamlit.app/> | `app.py` at the repository root |

## What is in the repository

| Part | Folder | What it does |
| --- | --- | --- |
| Web frontend | `frontend/` | Next.js 16 and React 19. Pages `/`, `/dashboard`, `/water`, `/electricity`, `/methodology` and the field workspace `/my-land` (English, Russian, Kyrgyz) |
| API | `backend/` | FastAPI. National electricity and water analytics, field analysis (`/api/v1/fields/analysis/*`) and an optional account store (`/api/v1/land/*`, off by default) |
| Shared analytics | `energy_dashboard/` | Electricity balance, forecast, Energy Security Index and river-flow analysis, used by both the API and the Streamlit app |
| Legacy app | `app.py` | The original Streamlit dashboard, described in the second half of this file |
| Pilot and evaluation tools | `backend/app/pilot/`, `backend/app/evaluation/`, `scripts/pilot/`, `scripts/evaluation/` | Offline capture of pilot records and scoring of forecasts against them. No pilot has been run |
| Engineering tooling | `scripts/dala/`, `.claude/` | Session setup, merge rehearsal, an independent irrigation check, project skills and role files |
| Render Workflows starter | `workflows/` | A separate learning example. It is not part of the product |

Field analysis in `/my-land` (all values are estimates with stated limits):

- Sentinel-2 L2A vegetation and moisture indices for the drawn field, with cloud masking and quality gates.
- The same calendar window in earlier years.
- Weather, FAO-56 reference evapotranspiration and 30-day rain. The comparison with past years is withheld (KNOWN_ISSUES WX-12).
- A SoilGrids soil prior and a root-zone water balance with irrigation scenarios.

Field boundaries stay in the browser. One is sent to the API only when the user agrees to an analysis, and
it is not stored or logged there. Cloud sync and the experimental irrigation optimiser are off by default.

## Quick start

```bash
bash scripts/dala/bootstrap.sh   # backend and frontend packages, test browsers, then a readiness report
npm run dev                      # API on http://localhost:8000/docs, site on http://localhost:3000
```

Tests (CI runs the same on every pull request):

```bash
cd backend && python -m pytest -q         # API, field analysis, pilot, evaluation, tooling
python -m pytest -q tests                 # shared analytics (from the repository root)
cd frontend && npm test && npm run typecheck && npm run lint && npm run build
cd frontend && npm run test:e2e:smoke     # browser suite against a fixture backend
```

No API key or paid service is needed. Configuration names are in `.env.example`.

## Documentation

Start with [docs/README.md](docs/README.md), which lists every document and says which ones describe the
current system and which are dated records. The most used:

| Question | Document |
| --- | --- |
| What state is the project in? | [docs/HANDOFF.md](docs/HANDOFF.md), [docs/DEVELOPMENT_STATUS.md](docs/DEVELOPMENT_STATUS.md) |
| How is it built? | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API_REFERENCE.md](docs/API_REFERENCE.md) |
| What are the formulas? | [docs/MATHEMATICS.md](docs/MATHEMATICS.md) |
| Where does the data come from? | [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) |
| How is it tested and deployed? | [docs/TESTING.md](docs/TESTING.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |
| What is wrong or unfinished? | [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md), [docs/ROADMAP.md](docs/ROADMAP.md) |
| How do contributors and Claude sessions work here? | [CLAUDE.md](CLAUDE.md), [docs/SKILLS.md](docs/SKILLS.md), [docs/TARGET_ENVIRONMENT.md](docs/TARGET_ENVIRONMENT.md) |

Screenshots of the site are in `docs/screenshots/`.

---

# Legacy: Kyrgyzstan Energy Intelligence Dashboard (Streamlit)

Everything below describes the original Streamlit app (`app.py`). It is kept running and shares the
`energy_dashboard/` analytics with the API. The same analysis is shown on the DALA site under `/water`,
`/electricity` and `/methodology`.

**Live dashboard:** <https://kg-energy-dashboard.streamlit.app/>

A Streamlit-based electricity intelligence and policy-support dashboard for the Kyrgyz Republic.

The dashboard brings national electricity monitoring, scenario forecasting, regional planning indicators, explainable policy rules, recommended actions, and a downloadable executive briefing into one interface. It is designed as a transparent planning prototype—not as a real-time dispatch system or an official Ministry methodology.

## Project Purpose

Electricity data is most useful when decision-makers can connect it to practical questions:

- Is domestic generation keeping pace with demand?
- How dependent is the system on electricity imports?
- What changes under dry, normal, and wet hydropower conditions?
- Which regional indicators deserve planning attention?
- Why was a particular action recommended?
- Which results are official, derived, forecast, fallback, or unavailable?

The project aims to make those questions easier to answer while keeping formulas, assumptions, triggers, and data limitations visible.

## Intended Users

The dashboard is intended for:

- Ministry leadership and non-technical policy staff
- Electricity-sector planners and analysts
- Government briefing and coordination teams
- Development partners and energy-policy researchers
- Technical reviewers evaluating data contracts, methods, and deployment readiness

It can support monitoring, scenario discussion, and meeting preparation. It should not be used for dispatch, procurement, investment approval, or binding policy decisions without official operational data and expert validation.

## Key Features

- Executive situation panel with current status, main risk driver, key concern, and outlook
- National production, consumption, trade, generation-mix, and balance monitoring
- Clear distinction between the domestic production gap and the accounting reconciliation residual
- Explainable 0–100 Energy Security Index with a component breakdown
- Auditable policy-rule thresholds and current trigger values
- Recommended actions with the evidence behind each recommendation
- “What Changed Since Last Year?” year-over-year insights
- Dry, Normal, and Wet year Scenario Impact Analysis
- Seasonal demand forecasts with illustrative model ranges and monthly-energy indicators
- Official 2024 useful electricity supply by ПЭС service territory
- Regional population, derived per-capita supply, national-demand share, provenance, and data-quality labels
- Downloadable Executive Energy Briefing PDF
- Live public-data loading with packaged fallback data

## Architecture

```mermaid
flowchart TD
    A["Public sources<br/>Our World in Data, World Bank,<br/>National Statistical Committee"] --> B["energy_dashboard/data_sources.py"]
    C["Packaged data<br/>national fallback and official ПЭС CSV"] --> B
    B --> D["app.py<br/>Streamlit composition and controls"]
    B --> E["energy_dashboard/forecasting.py<br/>Monthly history and scenarios"]
    E --> F["energy_dashboard/policy.py<br/>Security Index, rules, risks,<br/>actions, and briefing text"]
    B --> F
    D --> G["energy_dashboard/ui.py<br/>Plotly charts and theme"]
    F --> D
    D --> H["energy_dashboard/reporting.py<br/>Executive PDF briefing"]
    I["tests/"] --> B
    I --> H
    I --> E
    I --> F
```

## Pages

The app has four pages:

- **Home:** a plain-language answer to "will there be enough water and power this year?", with the latest modelled growing-season flow, the share of electricity made at home, the 12-month risk score, and the growing-season chart.
- **Water & farming:** modelled Naryn river flow against the usual range and by growing season, the link between modelled summer flow and next-year hydropower, and published Toktogul figures.
- **Electricity:** four tabs for production and use, the 12-month risk score (with its breakdown, thresholds, dry/normal/wet comparison, suggested actions and the PDF briefing), monthly demand, and use by region.
- **About the data:** sources, how the score and forecast work, limits, and CSV downloads.

## Module Breakdown

| Module | Responsibility |
| --- | --- |
| `app.py` | Streamlit entry point, controls, page composition, tables, and downloads |
| `energy_dashboard/data_sources.py` | Public data loaders, fallback data, derived national metrics, and regional planning indicators |
| `energy_dashboard/forecasting.py` | Synthetic monthly history, Holt-Winters forecasting, illustrative model ranges, and scenario multipliers |
| `energy_dashboard/policy.py` | Energy Security Index, policy rules, year-over-year insights, scenario impacts, and recommended actions |
| `energy_dashboard/reporting.py` | ReportLab generation of the Executive Energy Briefing PDF |
| `energy_dashboard/ui.py` | Plotly charts, visual definitions, and Streamlit theme helpers |
| `energy_dashboard/water.py` | Naryn river flow (GloFAS via Open-Meteo), irrigation seasons, Toktogul reports, and the flow–hydropower comparison |
| `data/regional_useful_supply_2024.csv` | Official 2024 useful electricity supply by ПЭС service territory |
| `docs/MINISTRY_ONE_PAGER.md` | Non-technical Ministry handoff document |
| `tests/test_data_contract.py` | Data, forecast, policy, and regional contract checks |
| `tests/test_forecasting.py` | Monthly disaggregation, forecast horizon, band ordering, and scenario direction |
| `tests/test_reporting.py` | End-to-end smoke test for the Executive Energy Briefing PDF |
| `tests/test_water.py` | River-flow aggregation, anomalies, seasons, fallback, and Toktogul source checks |

## Data Sources and Data Quality

### National electricity data

The primary live national source is the [Our World in Data energy dataset](https://github.com/owid/energy-data), used for available annual electricity generation, demand, hydropower, fossil generation, net electricity imports, and population fields.

The [World Bank Open Data API](https://data.worldbank.org/country/kyrgyz-republic) supplements population and electricity-access indicators where available.

If the core public national endpoint is unavailable, the application uses packaged starter national data for 2000–2024 so that the interface remains usable. Fallback mode is identified with a prominent page-level warning; Security Index outputs and recommendations are marked provisional, and executive PDF export is disabled.

Displayed “Loaded at” timestamps indicate when the application requested the data. They are not source-publication dates.

### Regional population

Regional population uses [official public estimates from the National Statistical Committee of the Kyrgyz Republic](https://stat.gov.kg/media/files/4c29e08a-580e-42d4-92c6-65cdf5a1554c.pptx). The current mapping represents population as of January 1, 2025, used as the end-2024 population position.

### Data-quality classifications

The Regional View separates metrics into three categories:

| Classification | Meaning |
| --- | --- |
| **Official** | Directly sourced from an official public statistical source |
| **Derived** | Calculated transparently from official useful supply and other identified inputs |
| **Not available** | Not published in the official regional source and not estimated |

ПЭС useful supply is classified as **Official**. Population is classified as **Official source / mapped** because official administrative population is mapped to ПЭС territories whose boundary alignment may be approximate. Per-capita supply and share of national demand are **Derived**. Regional production, losses, balance, status, and risk ranking are **Not available**.

## National Electricity Metrics

The dashboard calculates:

```python
domestic_gap_twh = production_twh - consumption_twh
net_balance_twh = production_twh + imports_twh - consumption_twh - exports_twh
net_imports_twh = imports_twh - exports_twh
hydro_share_pct = hydro_twh / production_twh * 100
```

- **Domestic gap** shows whether domestic production covers consumption before trade.
- **Accounting reconciliation residual** is production plus imports minus consumption and exports. Values near zero are expected under the source accounting identity and do not demonstrate reserve adequacy or reliability.
- **Net imports** measure imports minus exports.
- **Hydropower share** indicates dependence on hydropower within domestic generation.

## Energy Security Index Methodology

The Energy Security Index is an explainable policy prototype scored from 0 to 100:

| Component | Maximum contribution | Interpretation |
| --- | ---: | --- |
| Production coverage | 35 | Rewards domestic production coverage relative to consumption |
| Hydropower dependency | 20 | Reduces the score when hydropower reliance creates dry-year exposure |
| Recent demand growth | 20 | Reduces the score when demand grows quickly |
| Forecast reserve margin | 25 | Rewards a larger supply cushion relative to forecast demand |

Risk bands:

- **Secure:** 75 or higher
- **Moderate Risk:** 50–74.9
- **High Risk:** below 50

The dashboard displays each component’s weight, current indicator, contribution, and explanation. Policy rules separately show the thresholds crossed by domestic deficit, import dependency, hydropower vulnerability, demand growth, and forecast reserve margin.

The reserve-margin component always uses a fixed 12-month demand forecast. Forecast horizon controls chart display only, so selecting a shorter or longer chart horizon does not alter the Security Index.

Production coverage and forecast reserve margin are related energy-coverage measures and together account for 60 of 100 points. The prototype therefore primarily reflects energy coverage, hydropower dependence, and demand pressure rather than every dimension of electricity security. The weights remain unchanged pending expert calibration.

The weights, thresholds, and risk bands have not been formally adopted by the Ministry. They require review and calibration by energy-sector experts before operational use.

## Forecasting Methodology

Forecasting is implemented in `energy_dashboard/forecasting.py`.

Because the available public electricity series is annual, the application creates an estimated monthly history using:

- Winter-weighted monthly electricity demand
- Separate monthly hydropower seasonality weights
- Up to ten years of recent annual observations

The primary forecast uses Holt-Winters exponential smoothing with:

- Additive trend
- Multiplicative seasonality
- A 12-month seasonal period

If model fitting fails, the application falls back to a seasonal average with a simple trend. Illustrative upper and lower model ranges use the fitted residual standard deviation and a `1.64` multiplier. These are uncalibrated sensitivity bands, not probabilistic confidence intervals.

The model is anchored to the latest complete annual data year, but the dashboard shows forecasts starting from the current month (`forecast_from_month`). Model months that have already passed are dropped rather than shown as forecasts, and the Security Index looks at the next 12 months from today. Synthetic monthly values before the forecast are labeled **Estimated past months**, not observed demand.

Planning scenarios apply the existing demand and hydropower multipliers:

| Scenario | Demand multiplier | Hydropower availability index |
| --- | ---: | ---: |
| Normal year | 1.00 | 1.00 |
| Dry year | 1.04 | 0.88 |
| Wet year | 0.98 | 1.08 |

Scenario Impact Analysis compares forecast demand, the fixed-window Security Index, risk level, estimated net balance, and key concern across all three scenarios.

The hydropower availability index is used in the scenario balance estimate, but scenario-adjusted production is not substituted into the Security Index. Differences in the Index across Dry, Normal, and Wet cases therefore come from the demand multipliers. This avoids presenting an unsupported hydrological production model as part of the score.

### Forecast limitations

- Monthly history is estimated from annual data rather than observed monthly demand.
- Illustrative model ranges are uncalibrated sensitivity bands, not probabilistic confidence intervals.
- The model does not currently include reservoir levels, inflows, snowpack, weather, plant availability, outages, fuel constraints, or network constraints.
- Forecasts are planning aids and should not be treated as dispatch instructions.

## Water and Agriculture Layer

The **Water & farming** page links river flow, irrigation timing, and winter hydropower. It is implemented in `energy_dashboard/water.py`.

- **Naryn river flow:** monthly mean discharge for the GloFAS grid cell at 41.775 N, 73.025 E on the Naryn arm of the Toktogul reservoir, from the [Open-Meteo Flood API](https://open-meteo.com/en/docs/flood-api) (Copernicus GloFAS). GloFAS has no values for this cell before 1997. If the API is unavailable, the app uses the packaged snapshot `data/naryn_glofas_monthly.csv` (January 1997 to November 2026).
- **Modelled, not measured:** in this cell GloFAS runs well below the reservoir's published average inflow, so the dashboard reports flow relative to the 1997–2024 average for each calendar month rather than as an exact inflow. Even the relative figure can differ from official inflow, including on whether a season was above or below average, so the site does not call seasons dry or wet (`docs/KNOWN_ISSUES.md` HY-01).
- **Irrigation season:** April–September (vegetation season) and October–March (non-vegetation season, when Toktogul releases mainly serve power), following [Antipova et al. (2002), *Water International* 27(4)](http://caee.webhost.utexas.edu/prof/mckinney/papers/aral/28-Antipova-WI-02.pdf).
- **Toktogul volume:** `data/toktogul_volume_reports.csv` lists only reservoir figures that have a public source link. It is not a full record: the press reported in May 2025 that regular figures were [restricted](https://en.fergana.agency/news/138144/), but the ICWC bulletins still print the volume (`docs/KNOWN_ISSUES.md` HY-02).
- **Carry-over signal:** the section compares each year's hydropower output (Our World in Data) with the previous April–September modelled flow. With the data as of December 2026 the correlation is r = 0.59 over 26 years (2000–2025). This is descriptive only; it does not control for reservoir operation, imports, or demand.

## Regional Planning Layer and Limitations

The Regional View loads the official 2024 Settlement Center schema:

```text
year
region
source_region_label
territory_type
lat
lon
useful_supply_gwh
metric
data_quality
data_provenance
source_organization
source_document
source_url
```

The application adds population and derives:

```python
demand_per_capita_kwh = useful_supply_gwh * 1_000_000 / population
demand_share_pct = useful_supply_gwh / national_demand_gwh * 100
```

Important limitations:

- Values are ПЭС network service-territory figures, not guaranteed strict oblast boundaries.
- Ошское ПЭС is published as one territory; Osh City is not reported separately.
- Production and distribution losses are unavailable and are not estimated.
- Balance, producer/consumer status, and regional risk ranking are disabled.
- Per-capita supply and national-demand share are derived comparisons, not official statistics or an energy-balance reconciliation.
- Map coordinates are demoted reference points only. They are not service-area boundaries, administrative polygons, or network-asset locations.

The useful-supply values are official public data, but the regional layer remains unsuitable for balance, loss, or risk assessment until compatible official production and loss data are available.

## Local Run Instructions

Requirements:

- Python 3.11 or a compatible version
- Internet access for live public sources; fallback data is used when requests fail

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Open the local URL displayed by Streamlit, normally `http://localhost:8501`.

## Deployment Setup

The repository is configured for Streamlit Community Cloud with:

- `app.py`
- `requirements.txt`
- `runtime.txt`
- `.streamlit/config.toml`

Deployment steps:

1. Push the repository to GitHub.
2. Sign in to [Streamlit Community Cloud](https://share.streamlit.io).
3. Create an application from the repository.
4. Set the main file path to `app.py`.
5. Deploy or reboot the application.

If private Ministry APIs or databases are added, store credentials in Streamlit secrets or an approved secret-management system. Do not commit credentials to the repository.

## Testing

Install development dependencies:

```bash
pip install -r requirements-dev.txt
```

Run compilation checks:

```bash
python3 -m compileall app.py energy_dashboard tests
```

Run the full test suite:

```bash
python3 -m pytest -q
```

Some tests use pytest fixtures (`tmp_path`, `monkeypatch`), so install `requirements-dev.txt` rather than calling test functions directly.

## Ministry Handoff Roadmap

### Data readiness

- Extend the official ПЭС useful-supply series and obtain compatible official production and loss data.
- Connect observed monthly demand, generation, imports, exports, and losses.
- Add reservoir levels, inflows, snowpack, weather, outages, maintenance, and plant availability.
- Record source publication dates and revision status, not only application load times.
- Add automated validation, reconciliation, and missing-data alerts.

### Methodology validation

- Review Security Index weights, thresholds, and risk bands with sector experts.
- Define an approved regional-risk methodology.
- Calibrate forecast uncertainty using observed monthly errors.
- Validate recommended actions and escalation rules against Ministry procedures.

### Operational integration

- Add secure database or API connections and access controls.
- Introduce data ownership, approval, and update workflows.
- Add infrastructure, capacity, outage, and project trackers.
- Establish audit logs and versioned methodology documentation.
- Complete security, reliability, and user-acceptance testing before operational adoption.

### Communication and reporting

- Add verified screenshots of the Streamlit app.
- Embed selected charts in the PDF briefing.
- Add Kyrgyz and Russian language support if required.
- Provide user guidance, data dictionaries, and analyst training materials.

## Current Readiness

The dashboard is suitable for strategic monitoring, policy-method discussion, portfolio review, and preparation for Ministry data integration. It is not an official operational energy-management system. Its strongest current value is transparency: data provenance, formulas, fallback state, scenario assumptions, policy thresholds, and limitations are made visible so they can be reviewed and improved.

Version 1 credibility safeguards include a fixed 12-month Security Index assessment window, explicit scenario-method limitations, non-prescriptive recommendations, prominent fallback-mode signaling, disabled PDF export during fallback operation, and strict separation of official versus derived regional outputs.
