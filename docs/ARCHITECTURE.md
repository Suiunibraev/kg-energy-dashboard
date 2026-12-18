# Version 2 architecture and migration notes

Version 2 replaces the Streamlit interface with a Next.js frontend and a FastAPI backend.
The analysis itself is unchanged: both the new API and the legacy Streamlit app import the
same `energy_dashboard/` package, so every number comes from the same code.

## 1. Audit of the existing app (Phase 1)

| Area | Module | What it does | Where it lives in v2 |
| --- | --- | --- | --- |
| National electricity | `energy_dashboard/data_sources.py` | Loads OWID (live) with a packaged fallback, merges World Bank access and population, derives gap, residual, hydro share | Unchanged, served by `GET /electricity/balance` |
| Regional electricity | `data_sources.py` + `data/regional_useful_supply_2024.csv` | Official 2024 useful supply by ПЭС, population mapping, per-capita and share | `GET /electricity/regions` |
| Monthly history and forecast | `energy_dashboard/forecasting.py` | Annual → monthly with fixed weights, Holt-Winters, scenario multipliers, `forecast_from_month` | `GET /electricity/forecast` |
| Security index, rules, actions | `energy_dashboard/policy.py` | 35/20/20/25 index, policy thresholds, briefing text, scenario comparison | `GET /electricity/risk` |
| PDF briefing | `energy_dashboard/reporting.py` | ReportLab executive briefing | `GET /electricity/briefing.pdf` (disabled on fallback data, as before) |
| Water | `energy_dashboard/water.py` | GloFAS via Open-Meteo with snapshot fallback, anomalies, growing seasons, carry-over correlation, Toktogul reports | `GET /water/flow`, `/water/seasons`, `/water/carryover`, `/water/reservoirs` |
| Helpers in `app.py` | `ensure_national_metrics`, `dry_season_streak` | Derived columns, dry-season streak | Moved unchanged to `energy_dashboard/derived.py`; `app.py` now imports them |
| Streamlit UI | `app.py`, `ui.py`, `story.py` | Pages, Plotly charts, CSS scroll scene | Legacy only. Replaced by the Next.js frontend |

No formula, threshold, weight or data source was changed. The only code moved is the two
helpers above, verbatim.

## 2. Repository layout

```
/backend            FastAPI service
  /app/api          routes (overview, water, electricity, meta)
  /app/services     dataset loading, caching, memoised forecasts
  /app/models       Pydantic response models (every payload has a `meta` block)
  /app/calculations re-exports the shared energy_dashboard functions
  /app/core         settings, TTL cache
  /tests            contract + parity tests (run offline)
/frontend           Next.js app (see frontend/README.md)
/energy_dashboard   shared analytical core (used by backend and legacy app)
/data               packaged datasets
/tools/geo          geodata preprocessing
/docs               this file, deployment, geodata, verification
app.py              legacy Streamlit app (still deployable, unchanged behaviour)
```

The brief suggested a `/legacy` folder. The Streamlit app stays at the repository root on
purpose: Streamlit Community Cloud runs `app.py` from the root, so moving it would break the
current production deployment when this branch is merged. It can be moved once the new
deployment is verified and the Streamlit app is retired.

## 3. API

All routes are under `/api/v1`. OpenAPI docs at `/docs`.

| Route | Returns |
| --- | --- |
| `GET /overview` | Headline indicators with period and kind |
| `GET /water/flow` | Monthly modelled flow, same-month normal, p10–p90, anomaly |
| `GET /water/seasons` | April–September means, anomaly, dry/wet class, streak |
| `GET /water/reservoirs` | Toktogul volumes quoted by officials, with links |
| `GET /water/carryover` | Previous-summer flow vs hydropower, r, n, fit line |
| `GET /electricity/balance` | Annual production, use, mix, trade, gap, residual |
| `GET /electricity/forecast?scenario=&months=` | Estimated history + forecast with range and peaks |
| `GET /electricity/risk?scenario=` | Index, components, rules, briefing, actions, scenario comparison |
| `GET /electricity/briefing.pdf?scenario=` | Executive PDF (503 while fallback data is in use) |
| `GET /electricity/regions` | 2024 regional supply with derived per-capita and share |
| `GET /geography` | Power plants (WRI GPPD), GloFAS cell, Toktogul summary |
| `GET /status`, `GET /sources` | Per-source state, reporting periods, cache times; source catalogue |
| `GET /exports/{dataset}.csv` | `national`, `regional`, `river-flow`, `growing-seasons`, `toktogul` |

Every analytical response has `meta`: `sources`, `units`, `reporting_period`, `retrieved_at`,
`method`, `kind` (measured / modelled / derived / reported / forecast / mixed) and
`availability` (live / fallback / snapshot / packaged). The UI shows these next to each chart.

Caching: national data for 1 h, river flow for 6 h (configurable), warmed in the background at
startup. Forecasts are memoised per (data version, scenario, months, start month).

## 4. Frontend

**Persistent map.** `components/stage/StageHost.tsx` renders one fixed WebGL canvas for the
whole session. Pages place `<StageSlot preset="…">` elements where the map should appear; the
host tracks the active slot's rectangle every frame and eases between slots, so the map
physically travels from full screen (story) to a grid cell (Overview), an inset (Analytics) or
a page section (Water, Electricity). When no slot is visible the render loop stops.

**Scene.** `scene/` draws the Copernicus DEM as a displaced mesh with a custom shader
(baked hillshade, contour lines from elevation, graticule, glacier/cropland/water masks from a
data texture), a DEM-derived drainage network with animated flow, the Naryn trace (Natural
Earth), Toktogul, WRI power plants, oblast outlines and supply arcs. Every layer is a 0–1
intensity blended per frame.

**Story.** Scroll position maps directly to a continuous progress value between chapter centres
(no scroll hijacking). The camera follows a Catmull-Rom path through seven keyframes and layer
intensities interpolate between chapter states, so scrolling back reverses everything.

**View switching.** Explore, Overview and Analytics are one component tree. Shared elements
(headline metrics, title, chart cards) carry the same `data-flip-id` in every layout; GSAP Flip
records them before the switch and animates them into their new positions, while new elements
stagger in. Scenario, horizon, year range, selected analysis and map selection live in one
store and survive every switch.

**Fallbacks.** No WebGL, or "2D map" in Settings, swaps the canvas for an SVG map drawn from the
same vectors over the same hillshade. Reduced motion (system setting or Settings) removes camera
easing, flowing rivers and number animation. Charts and pages work without the 3D map.

## 5. Changes in behaviour worth knowing

- Nothing in the model changed. The Security Index, thresholds, scenarios and forecast are identical.
- The 3D model and its animations are new. Every visual is labelled as measured, modelled,
  reported, derived, forecast or illustrative (`components/ui` `KindBadge`).
- New derived views, computed in the browser from API data: the seasonal heatmap (same anomaly
  numbers as the flow chart), the Sankey of annual flows, and "Other generation" = production −
  hydro − fossil (labelled derived).
