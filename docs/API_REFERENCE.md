# API reference

Scope: the FastAPI service in `backend/app/`. *Updated 2026-12-20 against `main` at `e49a6f6`*: the route
list was compared with the service's generated OpenAPI document (36 path and method pairs), and all are
described here. All facts are from code unless stated.

Sections 1–4 describe the national analytics endpoints (GET, written 2026-12-18, still accurate apart
from the corrected rows in §1). Section 5 states what field mapping does instead of calling the API.
Section 6.1 describes the field-analysis endpoints, which are IMPLEMENTED and deployed. Section 6.2 keeps
the original proposal for accounts, and §6.2a describes what is IMPLEMENTED behind a development flag
(every `/land` route answers 503 unless the server is configured; it is not configured in production).


## 1. Service basics

| Item | Value | Source |
| --- | --- | --- |
| App object | `app = FastAPI(title="Kyrgyzstan Water & Energy Intelligence API, by DALA", version=meta.API_VERSION, lifespan=lifespan)` | `backend/app/main.py` |
| API version string | `"2.0.0"` (`API_VERSION`) | `backend/app/api/meta.py` |
| Prefix | `/api/v1` (`Settings.api_prefix`) for routers `overview`, `water`, `electricity`, `meta`, `fields`, `land`; `/health` is unprefixed | `backend/app/core/config.py`, `backend/app/main.py` |
| OpenAPI / Swagger | FastAPI defaults: `/openapi.json`, `/docs`, `/redoc` (not disabled; `/docs` returned 200 in a TestClient check) | `backend/app/main.py` |
| HTTP methods | GET for the national analytics. Field analysis uses POST (plus one GET status route). The account store uses GET, POST, PATCH and DELETE. CORS `allow_methods=["GET", "POST"]`, so PATCH and DELETE work only same-origin through the Next.js rewrite | `backend/app/api/*.py`, `backend/app/main.py` |
| Authentication / authorisation | **None** for national analytics and field analysis. The account store requires an OpenID Connect bearer token verified in `backend/app/land/auth.py` (§6.2a) | — |
| Rate limiting | None found | — |
| Middleware | `GZipMiddleware(minimum_size=1024)`; `CORSMiddleware` (below) | `backend/app/main.py` |
| Startup | `lifespan`: if `WARM_CACHE_ON_STARTUP` is true, a daemon thread runs `_warm()` → `datasets.national_bundle()` and `datasets.water_bundle()`; failures only logged | `backend/app/main.py` |
| Server | `uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers` | `backend/Dockerfile` |

### CORS

`CORSMiddleware(allow_origins=settings.cors_origins, allow_origin_regex=settings.cors_origin_regex or None, allow_methods=["GET", "POST"], allow_headers=["*"])` (`backend/app/main.py`).

| Env var | Default in code (`backend/app/core/config.py`) | Effect |
| --- | --- | --- |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` (comma-split by `_list`) | Exact allowed origins. `capacitor://localhost`, the farmer app's origin, is always added (`docs/MOBILE_APP.md`) |
| `CORS_ORIGIN_REGEX` | `https://.*\.vercel\.app` | Any `*.vercel.app` origin is allowed (checked: `Origin: https://foo.vercel.app` gets `access-control-allow-origin`; `https://evil.example` gets none) |

A preflight for `PATCH` or `DELETE` returns 400 "Disallowed CORS method". In production the browser normally calls the API same-origin via the Next.js rewrite (`frontend/next.config.ts`), so CORS only matters if `NEXT_PUBLIC_API_URL` is set, as it always is in the farmer app.

### Caching (server side)

| Layer | Behaviour | Source |
| --- | --- | --- |
| `TTLCache` (`cache`) | Thread-safe in-process dict; per-key lock; `get_or_set(key, ttl, factory)` recomputes synchronously on expiry (the request that hits an expired key blocks while upstream reloads). Not shared across processes/instances. | `backend/app/core/cache.py` |
| `"national"` key | `_load_national()` → OWID + World Bank + regional CSV; TTL `NATIONAL_CACHE_TTL` (default 3600 s) | `backend/app/services/datasets.py` |
| `"water"` key | `_load_water()` → Open-Meteo GloFAS (or snapshot), anomalies, seasons; TTL `WATER_CACHE_TTL` (default 21600 s). Exceptions are caught and cached as `error` (monthly=None) for the full TTL | same |
| Toktogul reports | `load_toktogul_reports()` re-reads `data/toktogul_volume_reports.csv` on **every** `water_bundle()` call (not cached) | same |
| Forecasts | `functools.lru_cache(maxsize=256)` on `_forecast_cached(version, scenario, months, start_month)`; `version = f"n{int(stored_at)}"` so a reload invalidates | same |
| `ResponseCache` | Finished 200 answers of the public dashboard GET endpoints, kept per path and query for up to 10 minutes or until a dataset reloads; at most 64. Exports, the PDF, field analysis and account routes are never kept (2026-12-22) | `backend/app/core/response_cache.py` |
| Fallback results | Fallback/snapshot results are cached for the full TTL like live ones (no shorter retry) | inferred from `get_or_set` |
| HTTP cache headers | None set by the API (no `Cache-Control`/`ETag`). Next.js adds `Cache-Control: public, max-age=604800, stale-while-revalidate=86400` only for `/geo/:file*` static assets | `frontend/next.config.ts` |
| Client cache | `frontend/lib/api.ts` `fetchJson`: in-memory `Map` keyed by path, TTL 5 min, errors not cached | `frontend/lib/api.ts` |

### Common `meta` block (`Meta`, `backend/app/models/schemas.py`)

Every analytical response (`overview`, `water/*`, `electricity/*` except the PDF) is `{ "meta": Meta, "data": ... }`.

| Field | Type | Notes |
| --- | --- | --- |
| `sources` | `list[SourceRef{name: str, url: str \| null}]` | |
| `units` | `dict[str, str]` | default `{}` |
| `reporting_period` | `str` | human-readable |
| `retrieved_at` | `str` (ISO-8601 UTC, seconds) | time the cached bundle was loaded (`iso(loaded_at)`), not source publication date |
| `method` | `str` | prose |
| `kind` | `Literal["measured","modelled","derived","estimated","reported","forecast","mixed"]` | |
| `availability` | `Literal["live","fallback","snapshot","packaged","unavailable"]` | national endpoints: `national_availability()` = `live` only if OWID status is `live`; water: `live` or `snapshot` (`water._availability`); regions/reservoirs: hard-coded `packaged` |
| `notes` | `list[str]` | default `[]` |

### Error responses produced

| Status | When | Body | Source |
| --- | --- | --- | --- |
| 422 | `scenario` not in `SCENARIOS` (risk, forecast, briefing.pdf) | `{"detail": "Unknown scenario. Choose one of: Normal year, Dry year, Wet year"}` | `common.check_scenario` |
| 422 | `months` < 1 or > 60, or non-integer | FastAPI validation error list | `electricity.forecast` `Query(18, ge=1, le=60)` |
| 503 | PDF requested while national data mode ≠ `live` | `{"detail": "The briefing is turned off while backup national data is in use."}` | `electricity.briefing_pdf` |
| 503 | River-flow data unavailable (water loader raised AND snapshot failed) on `/water/flow`, `/water/seasons`, `/water/carryover`, `/exports/river-flow.csv`, `/exports/growing-seasons.csv` | `{"detail": "River-flow data unavailable: <error>"}` / `"River-flow data unavailable"` | `water._water`, `meta._water_frame` |
| 404 | Unknown export id | `{"detail": "Unknown dataset. Available: national, regional, river-flow, growing-seasons, toktogul"}` | `meta.export_csv` |
| 500 | Not handled explicitly: e.g. `_security_components` raises `ValueError` if fewer than 12 forecast months; `/geography` reads CSV with no try; `/overview` if water bundle has seasons but a missing column. Not determined from tests whether reachable in practice. | FastAPI default | — |

## 2. Endpoints

Frontend usage was found by grepping `frontend/` (excluding My Land files). Hooks live in `frontend/features/data.ts` (`useApi(path)` from `frontend/lib/api.ts`).

### GET `/health`
- Purpose: liveness probe (Render `healthCheckPath: /health`, `render.yaml`).
- Params: none. Response: `{"ok": true}` (untyped dict). Does not touch data.
- Frontend: not used.

### GET `/api/v1/overview` → `Overview` (`backend/app/api/overview.py::overview`)
- Purpose: headline indicators for the Home/Overview.
- Params: none. Uses fixed scenario `"Normal year"` and `ASSESSMENT_WINDOW_MONTHS` (=12) forecast starting the current month.
- `data: OverviewData`: `metrics: list[Metric]`, `security_label: str`, `dry_season_streak: null` (deprecated, HY-01), `year_over_year: str`, `latest_year: int`, `data_mode: "live"|"fallback"`.
- `Metric`: `key: str, label: str, value: float|null, unit: str, period: str, kind: DataKind, detail: str`.
- Metric keys (in order): `season_deviation` (%; only if water seasons available), `latest_month_flow` (%; same condition), `domestic_coverage` (% = production/consumption×100), `net_imports` (TWh), `security_score` (/100).
- `meta.kind="mixed"`, sources OWID + GloFAS.
- Frontend: `useOverview()` in `features/overview/Overview.tsx`, `features/explore/Story.tsx`, `features/analytics/Analytics.tsx`.

### GET `/api/v1/water/flow` → `Flow` (`water.py::flow`)
- Purpose: monthly modelled Naryn discharge with same-month climatology.
- Params: none.
- `data: FlowData`: `rows: list[FlowRow]`, `climatology: list[Climatology]` (12 rows), `baseline_years: [int,int]` (=`[1997, 2024]`), `gauge: {lat: 41.775, lon: 73.025, label}`.
- `FlowRow`: `month: "YYYY-MM"`, `flow_m3s: float`, `normal_m3s, p10_m3s, p90_m3s, anomaly_pct: float|null`, `season: "Irrigation season"|"Winter power season"`, `days_with_data: int|null`.
- `Climatology`: `month_num: int, normal_m3s, p10_m3s, p90_m3s: float`.
- Errors: 503 if water unavailable. `availability`: `live` or `snapshot`.
- Frontend: `useFlow()` in `features/water/WaterPage.tsx`, `features/analyses.tsx` (flow, heatmap analyses), `features/explore/Story.tsx`, `components/map/MapOverlay.tsx`.

### GET `/api/v1/water/seasons` → `Seasons` (`water.py::seasons`)
- Purpose: April–September (growing/irrigation season) mean modelled flow and its difference from the model's own average. Not evidence that a season was dry or wet (KNOWN_ISSUES HY-01).
- `data: SeasonsData`: `rows: list[SeasonRow{year:int, flow_m3s: float, anomaly_pct: float, classification}]`, `baseline_flow_m3s: float`, `months: list[int]` (=`[4..9]`), `dry_season_streak`, `threshold_pct`.
- **Deprecated, do not use:** `classification` ("dry"|"near normal"|"wet", from the model's own numbers), `threshold_pct` (=20.0) and `dry_season_streak` (always null). Sent only for pages from before 2026-12-22; they will be removed (HY-01).
- Errors: 503 if water unavailable.
- Frontend: `useSeasons()` in `WaterPage.tsx`, `analyses.tsx`, `Story.tsx`.

### GET `/api/v1/water/reservoirs` → `Reservoirs` (`water.py::reservoirs`)
- Purpose: Toktogul volumes quoted in the press (packaged CSV).
- `data: ReservoirData`: `name: str`, `lat: 41.79`, `lon: 72.85` (hard-coded), `reports: list[ReservoirReport{date: "YYYY-MM-DD", volume_bcm: float, reported_by, source_publication, source_url, note: str}]`, `restriction_note: str` (contains the URL `https://en.fergana.agency/news/138144/`, not a sentence).
- `meta.availability="packaged"`, `kind="reported"`; `meta.sources` are built from distinct (publication, url) pairs in the CSV.
- Does not 503 when river flow is unavailable.
- Frontend: `useReservoirs()` in `WaterPage.tsx`, `analyses.tsx`, `Story.tsx`, `MapOverlay.tsx`.

### GET `/api/v1/water/carryover` → `Carryover` (`water.py::carryover`)
- Purpose: previous-summer flow vs next-year hydropower; Pearson r and least-squares line.
- `data: CarryoverData`: `rows: list[CarryoverRow{year:int, previous_summer_flow_m3s: float, hydro_twh: float}]`, `correlation: float|null`, `n: int`, `slope: float|null`, `intercept: float|null` (slope/intercept only if `n >= 3`).
- Errors: 503 if water unavailable.
- Frontend: `useCarryover()` in `analyses.tsx`.

### GET `/api/v1/electricity/balance` → `Balance` (`electricity.py::balance`)
- Purpose: annual national electricity balance.
- `data: BalanceData`: `rows: list[BalanceRow]`, `latest_year: int`, `changes: dict[str, float]` (keys from `policy.time_intelligence`: `demand_yoy_pct, production_yoy_pct, imports_yoy_pct, hydro_share_change_pct, domestic_gap_change_twh, demand_change_twh, production_change_twh, net_imports_change_twh, seasonal_deviation_index`), `summary: str`.
- `BalanceRow` (all `float|null` except `year:int`): `production_twh, consumption_twh, hydro_twh, thermal_twh, other_twh, imports_twh, exports_twh, net_imports_twh, domestic_gap_twh, residual_twh, hydro_share_pct, coverage_pct, population_m, electricity_access_pct`. `other_twh = production − hydro − thermal` computed in the route; `residual_twh` = column `net_balance_twh`.
- Frontend: `useBalance()` in `features/electricity/ElectricityPage.tsx`, `analyses.tsx` (balance, mix, trade; Sankey built client-side in `visualizations/options.ts::sankeyOption`), `Story.tsx`.

### GET `/api/v1/electricity/forecast` → `Forecast` (`electricity.py::forecast`)
| Query param | Type | Default | Allowed |
| --- | --- | --- | --- |
| `scenario` | str | `"Normal year"` | `"Normal year"`, `"Dry year"`, `"Wet year"` (else 422) |
| `months` | int | `18` | 1–60 inclusive (else 422) |
- Purpose: estimated monthly history (≤10 years ×12 months) + forecast starting the current month.
- `data: ForecastData`: `scenario: str`, `months: int`, `rows: list[ForecastRow{month: "YYYY-MM", value_twh: float, lower_twh: float|null, upper_twh: float|null, period: "Estimated history"|"Forecast"}]`, `forecast_period: str`, `winter_peak_twh: float`, `winter_peak_month: str|null`, `summer_peak_twh: float`, `summer_peak_month: str|null`, `next_12_months_twh: float`, `range_z: float` (=1.64).
- Notes: `rows` includes history rows (e.g. 120 history + `months` forecast). `next_12_months_twh` = sum of the first ≤12 forecast rows **of this request** — when `months < 12` it sums fewer months (observed: `months=3` → 5.431 TWh). Since 2026-12-22 the peaks come from the same first ≤12 forecast rows, not from the history rows or the whole horizon. If no Dec/Jan/Feb (or Jun/Jul/Aug) month is among them, `peak_demand_summary` falls back to the overall max (winter) / **min** (summer) month (observed: `summer_peak_month: "2027-02"` for a Dec–Feb horizon).
- Frontend: `useForecast(months?)` (scenario + `horizon` from the store; horizon slider 6–36 step 6 in `features/analytics/Analytics.tsx`) in `ElectricityPage.tsx`, `analyses.tsx`.

### GET `/api/v1/electricity/risk` → `Risk` (`electricity.py::risk`)
| Query param | Type | Default | Allowed |
| --- | --- | --- | --- |
| `scenario` | str | `"Normal year"` | three scenario names (else 422) |
- Purpose: Energy Security Index, components, policy rules, briefing, actions, scenario comparison.
- `data: RiskData`: `scenario: str`, `score: float`, `label: str` ("Secure"/"Moderate Risk"/"High Risk"), `production_coverage_pct, hydro_share_pct, demand_growth_pct, reserve_margin_pct: float`, `components: list[Component{key: "balance"|"hydro"|"growth"|"reserve", label, indicator: str, weight: int, score: float, explanation: str}]`, `rules: list[Rule{rule, trigger, value, status: str}]`, `briefing: dict[str,str]` (keys `status, main_driver, key_concern, outlook`), `actions: list[Action{priority, action, evidence, reason: str}]`, `scenarios: list[ScenarioRow{scenario, forecast_demand, security_index, risk_level, net_balance, key_concern: str, demand_multiplier, hydro_multiplier: float}]` (always Dry, Normal, Wet in that order; numeric values pre-formatted as strings, e.g. `"51.6/100"`, `"-1.4 TWh"`), `scenario_summary: str`, `executive_summary: str`, `forecast_period: str`, `thresholds: dict[str,float]` (`secure: 75, moderate: 50` + all `POLICY_RULES`), `briefing_pdf_available: bool` (= availability == "live").
- Cost: computes 4 forecasts (selected + all three scenarios, memoised).
- Frontend: `useRisk()` in `Overview.tsx`, `ElectricityPage.tsx`, `analyses.tsx`, `Story.tsx`, `features/methodology/MethodologyPage.tsx`.

### GET `/api/v1/electricity/briefing.pdf` (`electricity.py::briefing_pdf`)
- Params: `scenario` (as above).
- Response: `application/pdf`, `Content-Disposition: attachment; filename="kyrgyzstan_energy_situation_briefing.pdf"`; built by `energy_dashboard/reporting.py::build_ministry_briefing_pdf` (ReportLab, A4).
- Errors: 422 bad scenario; **503 when national data is not live** (verified by `backend/tests/test_api.py::test_offline_mode_is_reported`).
- Frontend: link in `ElectricityPage.tsx` (disabled when `briefing_pdf_available` is false; passes the scenario) and in `MethodologyPage.tsx` Downloads (always rendered as an active link, no scenario → Normal year; returns the 503 JSON in fallback mode).

### GET `/api/v1/electricity/regions` → `Regions` (`electricity.py::regions`)
- Purpose: 2024 official useful supply per ПЭС distribution area with derived per-capita and share.
- `data: RegionsData`: `year: int`, `rows: list[RegionRow{region, source_label: str, lat, lon: float, useful_supply_gwh: float, population: int, demand_share_pct: float, per_capita_kwh: float, provenance: str, source_url: str}]` sorted by supply desc, `total_gwh: float`, `share_of_national_pct: float`.
- `meta.availability="packaged"`, `kind="mixed"`.
- Frontend: `useRegions()` in `ElectricityPage.tsx`, `analyses.tsx`, `MapOverlay.tsx`.

### GET `/api/v1/geography` (`meta.py::geography`, untyped `dict`, no `meta` block)
- Purpose: point features for the map.
- Response: `plants: list[{id, name (display_name), source_name, capacity_mw: float, fuel, lat, lon, on_naryn: bool}]` from `data/power_plants_gppd.csv` (read on every request); `plants_source: {name, url, licence}`; `gauge: {lat, lon, name}`; `toktogul: {name, latest_volume_bcm: float|null, latest_date: str|null, design_capacity_note}`.
- Frontend: `components/stage/StageHost.tsx` (`useApi<Geography>("/geography")`), `useGeography()` in `MapOverlay.tsx`, `Story.tsx`.

### GET `/api/v1/status` → `Status` (`meta.py::status`)
- Purpose: data-availability panel.
- Response: `api_version: str`, `generated_at: str`, `national_loaded_at: str`, `water_loaded_at: str`, `data_mode: "live"|"fallback"`, `sources: list[SourceState{name, state, detail, checked_at: str}]` (from `datasets.all_statuses()`: OWID, World Bank, Open-Meteo/GloFAS (or an `error` row), plus fixed `packaged` rows for the Settlement Center and Toktogul reports), `periods: dict[str,str]` (keys `electricity`, `regional`, `river_flow`?, `toktogul`?).
- Frontend: `components/nav/SiteNav.tsx`, `components/nav/Panels.tsx`.

### GET `/api/v1/sources` → `Sources` (`meta.py::sources`)
- Response: `sources: list[SourceInfo{id, name, url, provides, licence: str, kind: DataKind, cadence: str}]` — static list `SOURCES` (11 entries: owid, worldbank, glofas, esep, statkg, toktogul, season, copdem, naturalearth, worldcover, gppd).
- Frontend: `MethodologyPage.tsx` (`useApi("/sources")`).

### GET `/api/v1/exports` (`meta.py::export_index`)
- Response: `datasets: list[{id, filename, url}]` for the five exports. Frontend: not called (Methodology page uses a hard-coded `EXPORTS` list + `exportUrl()`).

### GET `/api/v1/exports/{dataset}.csv` (`meta.py::export_csv`)
| `dataset` | Filename | Content |
| --- | --- | --- |
| `national` | `kyrgyzstan_energy_national.csv` | full national DataFrame (all derived columns, unrounded) |
| `regional` | `kyrgyzstan_pes_useful_supply_2024.csv` | regional DataFrame incl. quality columns |
| `river-flow` | `naryn_glofas_monthly_with_anomaly.csv` | monthly flow + climatology + anomaly + last column `flow_basis` (says modelled, since 2026-12-22) (503 if unavailable) |
| `growing-seasons` | `naryn_growing_seasons.csv` | season summary + last column `flow_basis` (503 if unavailable) |
| `toktogul` | `toktogul_volume_reports.csv` | reports CSV |
- Response: `text/csv; charset=utf-8`, `Content-Disposition: attachment`. 404 for other ids.
- Frontend: `exportUrl(id)` in `MethodologyPage.tsx` and `Analytics.tsx` ("Full CSV" button).

## 3. Example responses (sanitised, arrays trimmed)

Generated offline with `fastapi.testclient.TestClient` after monkeypatching `requests.get` in `energy_dashboard.data_sources` and `energy_dashboard.water` to raise (same approach as `backend/tests/conftest.py::offline`). **All values below therefore come from the synthetic fallback national series and the packaged GloFAS snapshot — they are not real Kyrgyz statistics.** Run date 2026-12-18.

`GET /api/v1/overview`
```json
{"meta":{"sources":[{"name":"Our World in Data, energy dataset","url":"https://github.com/owid/energy-data"},{"name":"Copernicus GloFAS via Open-Meteo Flood API","url":"https://open-meteo.com/en/docs/flood-api"}],
  "units":{"season_deviation":"%","domestic_coverage":"%","net_imports":"TWh","security_score":"points"},
  "reporting_period":"Electricity 2024; river flow to Nov 2026","retrieved_at":"2026-12-18T08:25:45+00:00",
  "method":"Headline indicators from the same functions as the legacy dashboard Home page.","kind":"mixed","availability":"fallback","notes":[]},
 "data":{"metrics":[{"key":"season_deviation","label":"Modelled growing-season river flow vs usual","value":-32.42,"unit":"%","period":"Apr–Sep 2026","kind":"modelled","detail":"..."},
   {"key":"latest_month_flow","label":"Modelled Naryn flow vs a usual November","value":-16.73,"unit":"%","period":"November 2026","kind":"modelled","detail":"..."}, "...3 more"],
  "security_label":"Moderate Risk","dry_season_streak":null,"year_over_year":"The shortfall ... shrank by 0.6 TWh ...","latest_year":2024,"data_mode":"fallback"}}
```

`GET /api/v1/water/flow`
```json
{"meta":{"...":"...","reporting_period":"Jan 1997 – Nov 2026","kind":"modelled","availability":"snapshot"},
 "data":{"rows":[{"month":"1997-01","flow_m3s":69.22,"normal_m3s":65.92,"p10_m3s":50.36,"p90_m3s":78.56,"anomaly_pct":5.0,"season":"Winter power season","days_with_data":31},"...358 more"],
  "climatology":[{"month_num":1,"normal_m3s":65.92,"p10_m3s":50.36,"p90_m3s":78.56},"...11 more"],
  "baseline_years":[1997,2024],"gauge":{"lat":41.775,"lon":73.025,"label":"GloFAS cell, Naryn arm of Toktogul"}}}
```

`GET /api/v1/water/seasons` → `data`: `{"rows":[{"year":1997,"flow_m3s":127.9,"anomaly_pct":-36.48,"classification":"dry"},{"year":1998,"flow_m3s":273.28,"anomaly_pct":35.73,"classification":"wet"},"...28 more"],"baseline_flow_m3s":201.34,"dry_season_streak":null,"months":[4,5,6,7,8,9],"threshold_pct":20.0}`

`GET /api/v1/water/reservoirs` → `data`: `{"name":"Toktogul Reservoir","lat":41.79,"lon":72.85,"reports":[{"date":"2024-05-15","volume_bcm":8.245,"reported_by":"Electric Stations JSC (via Economist.kg)","source_publication":"Fergana Agency (2025-05-29)","source_url":"https://en.fergana.agency/news/138144/","note":"..."},"...3 more"],"restriction_note":"https://en.fergana.agency/news/138144/"}`

`GET /api/v1/water/carryover` → `data`: `{"rows":[{"year":2000,"previous_summer_flow_m3s":226.86,"hydro_twh":11.3},"...24 more"],"correlation":0.176,"n":25,"slope":0.00383,"intercept":9.9703}` (fallback national series; README reports r = 0.59, n = 26 with live OWID data).

`GET /api/v1/electricity/balance` → `data.rows[0]`: `{"year":2000,"production_twh":12.45,"consumption_twh":9.1,"hydro_twh":11.3,"thermal_twh":1.15,"other_twh":-0.0,"imports_twh":0.15,"exports_twh":2.9,"net_imports_twh":-2.75,"domestic_gap_twh":3.35,"residual_twh":0.6,"hydro_share_pct":90.763,"coverage_pct":136.813,"population_m":4.9,"electricity_access_pct":98.4}`; `changes`: `{"demand_yoy_pct":0.4,"production_yoy_pct":5.3,"imports_yoy_pct":-12.7,"hydro_share_change_pct":0.6,"domestic_gap_change_twh":0.6,"demand_change_twh":0.1,"production_change_twh":0.7,"net_imports_change_twh":-0.6,"seasonal_deviation_index":0.4}`

`GET /api/v1/electricity/forecast?scenario=Dry%20year&months=3` → `data`: `{"scenario":"Dry year","months":3,"rows":[{"month":"2015-01","value_twh":1.4598,"lower_twh":null,"upper_twh":null,"period":"Estimated history"},"...122 more"],"forecast_period":"December 2026 to February 2027","winter_peak_twh":1.9,"winter_peak_month":"2026-12","summer_peak_twh":1.71,"summer_peak_month":"2027-02","next_12_months_twh":5.431,"range_z":1.64}`

`GET /api/v1/electricity/risk` → `data` (excerpt): `{"scenario":"Normal year","score":51.6,"label":"Moderate Risk","production_coverage_pct":79.5,"hydro_share_pct":84.8,"demand_growth_pct":0.7,"reserve_margin_pct":-21.3,"components":[{"key":"balance","label":"Making enough at home","indicator":"79.5% production coverage","weight":35,"score":26.496,"explanation":"..."},"...3 more"],"rules":[{"rule":"Domestic deficit","trigger":"High > 15%, Moderate > 5%","value":"20.5%","status":"High"},"...4 more"],"briefing":{"status":"Moderate Risk","main_driver":"Domestic deficit","key_concern":"Hydropower variability","outlook":"..."},"actions":["...4"],"scenarios":[{"scenario":"Dry year","forecast_demand":"17.3 TWh","security_index":"51.6/100","risk_level":"Moderate Risk","net_balance":"-1.4 TWh","key_concern":"Reduced hydropower availability","demand_multiplier":1.04,"hydro_multiplier":0.88},"...2 more"],"thresholds":{"secure":75,"moderate":50,"high_deficit_pct":15,"...":"..."},"briefing_pdf_available":false}`

`GET /api/v1/electricity/regions` → `data.rows[0]`: `{"region":"Chuy","source_label":"Чуйское ПЭС","lat":42.5079,"lon":74.7384,"useful_supply_gwh":2898.909,"population":971300,"demand_share_pct":17.644,"per_capita_kwh":2984.6,"provenance":"Official 2024 annual balance, section 6.3, row 1; ...","source_url":"https://esep.energo.kg/..."}`; `total_gwh: 12597.767`, `share_of_national_pct: 76.675` (share depends on national consumption, here synthetic).

`GET /api/v1/geography` → `{"plants":[{"id":"GEODB0041761","name":"At-Bashy HPP (listed as Al-Bashy)","source_name":"Al-Bashy Hydroelectric Power Plant Kyrgyzstan","capacity_mw":40.0,"fuel":"Hydro","lat":41.163,"lon":75.803,"on_naryn":false},"...7 more"],"plants_source":{...},"gauge":{"lat":41.775,"lon":73.025,"name":"GloFAS model cell (Naryn arm of Toktogul)"},"toktogul":{"name":"Toktogul Reservoir","latest_volume_bcm":7.0,"latest_date":"2026-04-01","design_capacity_note":"..."}}`

`GET /api/v1/status` → `{"api_version":"2.0.0","generated_at":"2026-12-18T08:25:46+00:00","national_loaded_at":"...","water_loaded_at":"...","data_mode":"fallback","sources":[{"name":"Our World in Data","state":"fallback","detail":"offline example","checked_at":"2026-12-18 08:25 UTC"},"...4 more"],"periods":{"electricity":"2000–2024 (annual)","regional":"2024 (annual)","river_flow":"Jan 1997 – Nov 2026 (monthly, modelled)","toktogul":"latest report 01 Apr 2026"}}`

Error examples: `GET /api/v1/electricity/briefing.pdf` (fallback) → **503** `{"detail":"The briefing is turned off while backup national data is in use."}`; `?scenario=Flood` → **422**; `forecast?months=0` / `months=61` → **422** (validation); `/exports/nope.csv` → **404**.

## 4. Tests covering the API

`backend/tests/test_api.py` (21 tests, all passed offline on 2026-12-18 with `cd backend && python -m pytest -q`): 13 endpoints return 200 with non-empty meta; fallback mode reported and PDF → 503; parity with legacy functions for security index (all scenarios), scenario table, 18-month dry forecast, overview metrics, flow/seasons/carry-over, regions; bad inputs (422/422/404); five CSV exports. Not tested: `/health`, `/api/v1/exports` index content beyond 200, live (online) mode, PDF in live mode via API, water-unavailable 503 path, CORS.


## 5. My Land and the API

Field mapping (drawing, measuring, saving, import and export) uses **no backend endpoint** and makes
**no request to the DALA backend**. Its only network traffic goes from the browser directly to third
parties, listed below. Field analysis (§6.1) and the optional cloud copy (§6.2a) are the two features of
`/my-land` that do call the backend, each only after an explicit user action.

| Request | Destination | What is sent | When |
| --- | --- | --- | --- |
| Satellite tiles | `tiles.maps.eox.at` | tile coordinates (z/x/y), i.e. the area being viewed | while the satellite basemap is visible |
| Labels overlay tiles | `tiles.maps.eox.at` (`overlay_bright_3857`) | tile coordinates | only when "Place labels" is on |
| Map style, vector tiles, sprite, glyphs | `tiles.openfreemap.org` | style/tile/glyph paths; glyphs are also requested for field labels on the satellite map | standard map; glyphs whenever labels render |
| Place search | `nominatim.openstreetmap.org/search` | the typed search text, `format=jsonv2&limit=6&accept-language=en&countrycodes=kg&viewbox=69.2,43.3,80.3,39.1` | only when the user submits a search that is not a coordinate |
| Oblast boundaries | same origin `/geo/vectors.json` | nothing | on map load |

Field boundaries, names and notes are never sent anywhere. Import reads a local file; export is a local
`Blob` download.

## 6. Field analysis (6.1, implemented) and PROPOSED endpoints (6.2)

Section 6.2 is a proposal. Requirements common to all of them: authentication (none
exists today), CORS changes (the API currently allows GET only), request size limits, and rate limits.

### 6.1 Phases 2–4 — field analysis (IMPLEMENTED; merged as PRs #11 and #12; deployed)

Superseded proposal: the earlier `/latest` endpoint and the Phase 1 `SatelliteObservation` shape were
replaced by the contracts below (`frontend/lib/land/analysis/types.ts`). Router:
`backend/app/api/fields.py`; service: `backend/app/fieldanalysis/service.py`. CORS now allows GET and POST.

Limits (2026-12-22, `backend/app/core/limits.py`): a body above 256 KB is refused with 413 `too_large`, whether
or not its length was declared (5 MB on account routes, only while account sync is on). Input errors list at most 20 problems. Satellite, weather and soil, and water-balance requests each have a fixed number
of running and waiting places; when they are full, or after 60 s of waiting (satellite) or 20 s (the others), the answer is 503 `busy` with `Retry-After`
(seconds). `userRain` and `irrigationLog` take at most 4,000 dates, each schedule 60.

Common rules: JSON bodies ≤ 256 KB; unknown fields are rejected (422) so names, notes or ids cannot be
sent; errors are `{"detail": {"code", "message"}}` (422 input, 503 provider/busy) and never echo the
input; every response has `Cache-Control: no-store`; boundaries are not stored, cached or logged.
Boundary: GeoJSON Polygon (WGS 84, lon/lat), 100 m²–500 ha, ≤ 2000 vertices, ≤ 10 km from corner to corner of its bounding box and a satellite window of ≤ 160,000 pixels at 10 m, about 16 km² (`too_spread_out`), inside 66–82 E, 36–46 N.

| Method and path | Request | Response schema | Notes |
| --- | --- | --- | --- |
| `GET /api/v1/fields/analysis/status` | — | engine version, `waterBalanceSchema`, `rasterReady` (bool: `import rasterio` succeeds in this process, cached; since PR #24. Not proof that a scene can be read: the full read check runs at image build time), `weatherSource` (setting: `ecmwf`, `openmeteo` or `invalid_setting`) and `weatherLast` (what this process's last weather request used: `source` ecmwf/openmeteo/none, `run`, `fallbackReason`, `openMeteoReason`, `at`; `{}` before the first request) (2026-12-20), providers, limits | no network calls |
| `POST …/observations` | `{boundary, from, to, maxScenes? (1–8, default 6), layers? (bool)}` | `dala.observations.v2`: `observations[]` (`dala.observation.v2`), `latestUsableSceneId`, `status` ok/no_clear_scene/no_scene, and since 2026-12-22 no_clear_scene_in_checked_passes, clear_scene_not_measurable (clear, but refused by another gate), scenes_unreadable, unavailable (nothing could be checked); "none" is claimed only when every pass was checked, `search` (adds `passesFound`, `passesChecked`, `allPassesChecked`, `truncated`, `newerPassesUnread`: passes that could not be read and are newer than the image shown or carry no time) | ≤ 120-day window, from 2017. Per index: `name`, `resolutionM`, `status` ok/unavailable, `reasons[]`, `stats` (mean, std, median, p10, p90, min, max) or null, `support` (pixelCount, validAreaFraction, effectiveCount, interiorAreaFraction, shiftSpread, interiorMinusAll), `layer` (PNG data URL + lon/lat corners + scale) |
| `POST …/history` | `{boundary, from, to, yearsBack? (1–6, default 3), scenesPerSeason? (1–3)}` | `dala.history.v1`: `seasons[]` with status (same values as `/observations`), `passes` {`passesFound`, `passesChecked`, `allPassesChecked`} (since 2026-12-22) and summary, `changesVsCurrent[]` (common mask), `trend` | window ≤ 62 days |
| `POST …/weather` | `{lat, lon, pastDays? (≤ 92), forecastDays? (≤ 16), fieldElevationM?}` | `dala.weather.v1`: days (kind reanalysis/model_past/today_partial/forecast, own and provider ET₀), indicators P7/P30/CWB30, baseline, notice, flags. `baseline.status` is `ok`, `unavailable` or `withheld`. **Today a complete window always gives `withheld`** with `reason` `precipitation_sources_differ`, `comparable` false, `currentSource` (`ecmwf-ifs` or `open-meteo-forecast`) and `baselineSource` (`era5`), no percentiles, and `notice` null (KNOWN_ISSUES WX-12). The percentile fields below exist only with `status` `ok`, which then also has `comparable` true; the page ranks nothing without it. Since 2026-12-20, from ECMWF tiles when available: `issueTime` (model run, ISO UTC), `storeGeneratedAt`, per day `run`, `lead_start_h`, `precip_resolution_mm`; `et0_provider_mm` is null; `indicators.cwbEt0` (`provider`/`dala`); `baseline.cwb30PercentileReason`; with the ERA5 baseline tiles also `baseline.cwb30CompareMm` (P − ET₀ at grid height, the value ranked by `cwb30Percentile`), `baseline.attribution`, `baseline.licence`, `baseline.licenceUrl` and `baseline.citation` (licence fields also on the Open-Meteo archive baseline, without a citation), and `baseline.fallbackFrom` {source "era5", reason} when Open-Meteo's archive was used instead (only if that archive is itself listed as comparable; otherwise `unavailable` with the tiles' reason); `baseline.cwb30PercentileReason` may also be `current_window_incomplete`, `grid_elevation_missing` or `insufficient_baseline_years`, and `baseline.percentileReason` `insufficient_baseline_years` (both percentiles null below 20 baseline years, on every path); `source.attribution`; `fallbackFrom` {source, reason} when Open-Meteo answered instead; `grid.fieldElevationM` and `grid.elevationCorrection` (lapse-rate adjustment to the field's height), `source.elevationAttribution`; flags `forecast_shorter_than_requested`, `past_days_from_longer_leads`, `large_elevation_correction`, `elevation_correction_unavailable` | point rounded to 0.01° on the server too |
| `POST …/soil` | `{lat, lon}` | `dala.soil.v1`: SoilGrids rows, layers `fc33`/`fc10`, caveats | |
| `POST …/water-balance` | `{crop, plantingDate, today, areaHa, weather[] (≤ 200 days), layers[] (1–10), initialKind depletion/theta/unknown, initialDate?, initialDepletionMm?, initialTheta?, efficiency?, flowLps?, rainFed?, runoffFraction?, capillaryRiseMm?, rootDepthMaxM?, stageOverride?, kcClimateAdjust?, userRain?, irrigationLog?, schedules? (≤ 5), refillTargetFractionOfRaw?, maxNetPerEventMm?, rotationDates?, sensitivity?}` | `dala.waterbalance.v2`: `initialStates` (recorded or wet/intermediate/dry) → `branches` (no_additional_irrigation, your_plan, refill_at_raw, refill_on_rotation_days) with daily rows and totals, `singlePrescriptionAllowed`, `sensitivity` | pure computation, no provider calls |

Experimental, since 2026-12-22: `winterWheat` in the water-balance request, with `crop: "winter_wheat"`. Without
`DALA_EXPERIMENTAL_WINTER_WHEAT=1` on the server it answers 422 `feature_disabled`; `/status` reports `experimentalWinterWheat`.

- Request: `{latitude (36–46, one decimal is enough), temperature: [{date, tMean}] (°C, ≤ 421 days, from sowing to the last
  projected day), floweringDate?, sowingDepthMm? (10–120, default 50)}`.
- Response: the same `dala.waterbalance.v2` plus `phenology` (dormancy, spring growth, `secondWinterStart` for a crop that did not ripen, and per parameter set the dates, DVS,
  stage and table Kc today). `crop.stages` is null, `window.seasonEnd` is null until maturity falls inside the supplied temperatures,
  `singlePrescriptionAllowed` is always false. `out_of_season` has a `reasonCode`: `not_sown_yet`, `winter_dormancy`, `did_not_ripen`, `after_maturity`.
  `eventsNotUsed` lists supplied irrigation, rain and planned events that no balance used, and the soil-water observation when no day
  was calculated from it: `{kind: irrigation|rain|schedule|observation, name, date, amountMm, reason}`. `reason` is one of the codes above, or
  `before_balance_start`, `missing_history`, `incomplete_projection`, `after_projection`, `after_season_end`. `amountMm` is null for measured water contents.
- For every crop, `duplicate_date` also refuses one irrigation, rain or schedule date written in two formats.
- Refusals (422): `temperature_history_incomplete`, `temperature_range`, `initial_before_spring_growth`,
  `initial_before_flowering`, `winter_wheat_no_winter`,
  `winter_wheat_sowing_date`, `flowering_date`, `stage_override_unsupported`, `winter_wheat_inputs`, `duplicate_date`.

Example and field-by-field detail: the pydantic models in `backend/app/api/fields.py` and
`backend/tests/test_fa_service.py` (API tests).

**Ranges (optional, added 2026-12-22).** `/water-balance` accepts `ranges: {soilMap: [{topM, bottomM, fc, wp, stones}] | null}`,
each of `fc`, `wp`, `stones` three fractions: low, middle and high map value (SoilGrids Q0.05, mean, Q0.95, fine earth), for
the same layers as `layers`; `null` means the soil values are the grower's own. The answer then has a `ranges` block:

- `{schema: "dala.ranges.v1", status: "ok", runs, shortage: {verdict, earliest, latest, best, days, lean, likelyToday}, refill: {date, netMm: {low, best, high}, volumeM3: {low, best, high} | null, moreThanOneDay, afterRecovery} | null, basis: {percentiles: [10, 90], calibrated: false, soil: "map" | "own"}}`.
  `verdict` is `none_in_window`, `open_ended`, `between`, `one_day` or `cannot_tell`; a `null` date means "not within the projected days".
  `lean` is `earlier`, `later` or null: where more than half of the runs fell relative to `best`. `likelyToday`: more than half of the runs are short today. `afterRecovery`: in the planner's balance the first shortage ends before `refill.date` (rain, recorded water), so the amount is for a later one. `moreThanOneDay` is `yes` (the stated flow or limit cannot deliver even the low end in one day), `maybe` (not the high end) or `no`.
- or `{schema, status: "unavailable", reason}` with `plan_<status>`, `start_unknown`, `crop_not_covered`, `soil_capacity_implausible`,
  `soil_map_invalid`, `soil_map_mismatch`, `no_projection`, `too_few_possible_cases`, `busy` (25 ranges already running or waiting, or a wait of more than 5 s; the balance is still sent) or `internal_error`.

Nothing else in the answer changes, and without the option the answer is as before. A backend from before this option refuses
it (422, `extra_forbidden`); the page then asks again without it. Definitions: MATHEMATICS §15.13.

### 6.2 Phase 5 — accounts and server storage (PROPOSED)

Maps the `LandRepository` interface (`frontend/lib/land/repository.ts`) onto REST routes, backed by the
PROPOSED PostGIS schema in `docs/ARCHITECTURE.md` §8.

| LandRepository method | PROPOSED endpoint |
| --- | --- |
| `listFarms()` | `GET /api/v1/land/farms` |
| `createFarm(name)` | `POST /api/v1/land/farms` `{id?, name}` → 201 Farm |
| `renameFarm(id, name)` | `PATCH /api/v1/land/farms/{id}` `{name}` |
| `deleteFarm(id)` | `DELETE /api/v1/land/farms/{id}` (cascade in DB) → 204 |
| `listFields(farmId?)` | `GET /api/v1/land/fields?farm_id=` → GeoJSON FeatureCollection or Field[] |
| `getField(id)` | `GET /api/v1/land/fields/{id}` → 404 maps to `undefined` |
| `createField(draft)` | `POST /api/v1/land/fields` → 201 Field (server re-validates, e.g. `ST_IsValid`) |
| `updateField(id, patch)` | `PATCH /api/v1/land/fields/{id}` (optionally `If-Unmodified-Since: updatedAt` → 412 on conflict) |
| `deleteField(id)` | `DELETE /api/v1/land/fields/{id}` → 204 |
| `clear()` | `DELETE /api/v1/land` (current user's data only; "delete my data") |

PROPOSED error mapping to `LandStorageError` codes: 422 → `validation` (FastAPI detail → property/issues),
404 → `not_found`, 401/403/network → `unavailable`, 413/507 → `quota`.

#### 6.2a Implemented behind a development flag (merged as PR #13; off in production)

`backend/app/api/land.py`. Every route answers **503 `sync_unavailable`** unless the server sets
`DALA_LAND_SYNC=1`, `DALA_LAND_DATABASE_URL`, `DALA_AUTH_ISSUER`, `DALA_AUTH_AUDIENCE` and
`DALA_AUTH_JWKS_URL` (https) — or, only when `DALA_ENV` is `development`/`test`,
`DALA_AUTH_TEST_JWKS`. Optional packages: `backend/requirements-sync.txt`; without them the API
starts and sync reports unavailable. Requests need `Authorization: Bearer <OIDC token>`;
401 codes `signed_out`, `session_expired`, `invalid_token`. Responses are `no-store, private`,
`Vary: Authorization`.

| Route | Notes |
| --- | --- |
| `GET /land/status` | `{available, reason}` (no auth) |
| `GET/POST /land/farms`, `PATCH/DELETE /land/farms/{id}` | PATCH `{name, ifUpdatedAt?}` → 412 `conflict` when stale |
| `GET /land/fields[?farmId]`, `POST /land/fields`, `GET /land/fields/{id}` | server re-validates geometry (Polygon, one ring, closed, WGS 84 ranges, ≤ 5000 vertices, `ST_IsValid`, 1 m²–10 000 km²) and rounds positions to 8 decimals |
| `PATCH /land/fields/{id}` | partial; `ifUpdatedAt` → 412; `newFarm {id,name}` creates a farm and moves the field in one transaction |
| `DELETE /land/fields/{id}` | 204; 404 when not the caller's |
| `GET /land/export` | `{schema: "dala.land.export.v1", farms, fields}` |
| `POST /land/import` | `{farms, fields}` with ids, all-or-nothing; idempotent (`unchanged`), differing records reported as `conflicts` and not overwritten; an id owned by someone else → 409 `id_conflict` |
| `POST /land/rollback` | `{farmIds, fieldIds}`: deletes exactly these (409 `farm_not_empty` if a farm has other fields) |
| `DELETE /land` | delete my data (user row cascades) |
