# Data sources

This file lists every external dataset and service DALA uses, its integration status, licence and
limitations. Part A covers the water/electricity analytics. Part B covers the map and search providers
of My Land. Part C is the original Phase 2 proposal, kept as history and superseded by Part D. **Part D
lists the sources field analysis actually uses** (Sentinel-2 via Earth Search, Open-Meteo, ERA5,
SoilGrids); it is on `main` and deployed. *Header updated 2026-12-20; the parts themselves were checked
against the provider clients in `backend/app/fieldanalysis/providers/` and `soil.py`.*

**Basemap imagery is not measurement data.** The "Satellite" background in My Land is a visual,
cloud-free mosaic: many Sentinel-2 acquisitions blended into one picture (EOX "Sentinel-2 cloudless
2025"). It is a JPEG rendering for orientation and for tracing field edges. It has no calibrated
reflectance, no acquisition date per pixel, and no usable spectral bands. It must never be used to
compute vegetation indices or any other measurement. Analytical multispectral measurements
(Part D) come from Level-2A surface-reflectance products with per-scene dates and quality masks.

# Part A. Existing sources

Legend for **Integration status**: *Live + fallback* = fetched at runtime by the API/legacy app with an automatic packaged fallback; *Packaged* = CSV committed in `data/`, read at runtime; *Static asset* = preprocessed once by `tools/geo/build_geo_assets.py` into `frontend/public/geo/`; *Citation* = convention only, no data ingested.
Links are those present in the repo (file cited). Nothing was fetched from the internet to confirm them; "unconfirmed" means a property is not stated in the repo.

## 1. Existing sources (water and electricity analytics): summary table

| # | Dataset / service | Provider | Link in repo | Used for | Integration status | Auth |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | OWID energy dataset (`owid-energy-data.csv`) | Our World in Data | `https://raw.githubusercontent.com/owid/energy-data/master/owid-energy-data.csv` (`energy_dashboard/data_sources.py::OWID_ENERGY_CSV`); docs `https://github.com/owid/energy-data` (`backend/app/api/common.py::OWID`) | National annual generation, demand, hydro, fossil, net imports, population | Live + fallback (fallback is **synthetic**, see §2.1) | None |
| 2 | World Development Indicators `EG.ELC.ACCS.ZS`, `SP.POP.TOTL` | World Bank | `https://api.worldbank.org/v2/country/KGZ/indicator/{indicator}?format=json&per_page=200` (`WORLD_BANK_API`); `https://data.worldbank.org/country/kyrgyz-republic` | Fill gaps in electricity access % and population | Live; on failure the national frame is returned unchanged (`_merge_world_bank`) | None |
| 3 | Open-Meteo Flood API (Copernicus GloFAS river discharge) | Open-Meteo / Copernicus EMS | API `https://flood-api.open-meteo.com/v1/flood`; docs `https://open-meteo.com/en/docs/flood-api` (`energy_dashboard/water.py`) | Monthly Naryn discharge, anomalies, growing seasons, carry-over | Live + snapshot fallback `data/naryn_glofas_monthly.csv` | None |
| 4 | Brief electricity balance of the Kyrgyz power system for 2024 (section 6.3) | Kyrgyz Electricity Settlement Center (ESEP / «Расчётный центр») | `https://esep.energo.kg/wp-content/uploads/2025/03/2024-...pdf` (in `data/regional_useful_supply_2024.csv` and `common.py::ESEP`) | Useful electricity supply by ПЭС distribution area, 2024 | Packaged (`data/regional_useful_supply_2024.csv`) | n/a |
| 5 | Population estimates as of 1 Jan 2025 | National Statistical Committee (stat.gov.kg) | `https://stat.gov.kg/media/files/4c29e08a-580e-42d4-92c6-65cdf5a1554c.pptx` (`data_sources.py::REGIONAL_POPULATION_SOURCE_URL`) | Per-capita supply by ПЭС | Hard-coded dict `REGIONAL_POPULATION_2025` in `energy_dashboard/data_sources.py` | n/a |
| 6 | Toktogul reservoir volume reports (quoted in the press) | Fergana Agency; 24.kg (quoting Electric Stations JSC / Deputy Energy Minister) | `https://en.fergana.agency/news/138144/`, `https://24.kg/english/371815_...` (`data/toktogul_volume_reports.csv`) | Reported reservoir volumes | Packaged (4 rows) | n/a |
| 7 | Antipova et al. (2002), *Water International* 27(4) | Academic paper | `http://caee.webhost.utexas.edu/prof/mckinney/papers/aral/28-Antipova-WI-02.pdf` (`water.py::SEASON_SOURCE_URL`) | April–September vegetation-season convention | Citation | n/a |
| 8 | Global Power Plant Database v1.3 | World Resources Institute | `https://datasets.wri.org/dataset/globalpowerplantdatabase` (`backend/app/api/meta.py`) | Plant locations / capacities for map | Packaged (`data/power_plants_gppd.csv`, 8 rows) | n/a |
| 9 | Copernicus DEM GLO-90 | ESA / EU Copernicus (DLR, Airbus) via AWS Open Data | `https://registry.opendata.aws/copernicus-dem/` (`meta.py`); tiles `https://copernicus-dem-90m.s3.amazonaws.com/...` (`tools/geo/build_geo_assets.py::read_dem`) | 3D terrain, hillshade, derived drainage | Static asset | None (public S3) |
| 10 | ESA WorldCover 2021 v200 | ESA | `https://esa-worldcover.org/` (`meta.py`); tiles `https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/...` (`build_geo_assets.py::read_cropland`) | Cropland mask (class 40) | Static asset | None |
| 11 | Natural Earth 1:10m vectors | Natural Earth | `https://www.naturalearthdata.com/` (`meta.py`); GeoJSON from `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson` (`docs/GEO_DATA.md`) | Borders, oblasts, lakes/reservoirs, glaciers, named rivers | Static asset | None |

Not data sources but bundled third-party assets: fonts in `static/fonts/` (IBM Plex Sans, Source Serif 4; OFL licence files present) used by the legacy Streamlit UI; `geist` npm fonts in the Next.js app.

## 2. Details per source

### 2.1 OWID energy dataset
| Property | Value (with source) |
| --- | --- |
| Fields used | `electricity_generation`→`production_twh`, `electricity_demand`→`consumption_twh`, `hydro_electricity`→`hydro_twh`, `fossil_electricity`→`thermal_twh`, `net_elec_imports`→ split into `imports_twh` (positive part) and `exports_twh` (negative part), `population`/1e6 → `population_m` (`data_sources.py::_read_owid_energy`) |
| Spatial | Country (rows with `iso_code == "KGZ"`) |
| Temporal | Annual; filtered to 2000–2025 (`mapped["year"].between(2000, 2025)`) |
| Validation | Raises → fallback if no KGZ rows or fewer than 8 non-null `production_twh` values |
| Gap handling | Linear interpolation (`interpolate(limit_direction="both")`) of production/consumption/hydro/thermal, then again on all numeric columns in `load_energy_dataset` — interpolated values are not flagged |
| Timeout | 12 s (`timeout=12`) |
| Licence | "CC BY 4.0" (`backend/app/api/meta.py::SOURCES`) |
| Fallback | `_fallback_national_data()`: **synthetic formula-generated series 2000–2024** (sinusoids + linear trends, e.g. `demand = 9.1 + 0.32·(y−2000) + 0.65·sin((y−2000)/2.4)`), labelled `source="Packaged starter data"`. It is not a snapshot of real data. When active: `data_mode="fallback"`, PDF disabled (503) |
| Limitations | Only net imports are available, so gross imports/exports are not observed; the "residual" identity is therefore ≈0 by construction (README "Accounting reconciliation residual"). Latest year in API examples is 2024 (fallback) — README/VERIFICATION report 2025 with live data. Download size described as "~10 MB CSV" (`backend/app/core/cache.py` docstring) |

### 2.2 World Bank WDI
| Property | Value |
| --- | --- |
| Indicators | `EG.ELC.ACCS.ZS` (access to electricity, % of population), `SP.POP.TOTL` (population, divided by 1e6) (`_merge_world_bank`) |
| Use | `fillna` only — fills missing OWID values; OWID takes precedence |
| Resolution | Country, annual; `per_page=200`; only rows with non-null `value` kept |
| Timeout | 10 s per indicator |
| Licence | "CC BY 4.0" (`meta.py::SOURCES`) |
| Limitations | Failure does not change `data_mode` (only OWID status does — `national_data_mode`). `api.worldbank.org` was blocked in this sandbox (proxy 403 during test run) |

### 2.3 Open-Meteo Flood API / Copernicus GloFAS
| Property | Value |
| --- | --- |
| Request | `latitude=41.775, longitude=73.025, daily=river_discharge, start_date=1997-01-01, end_date=today, cell_selection=nearest` (`water.py::_fetch_naryn_daily`), timeout 15 s |
| Location | One GloFAS grid cell, centre 41.775 N 73.025 E, "on the Naryn arm of the Toktogul reservoir" (`water.py` comments) |
| Spatial resolution | Single cell; grid spacing not stated in repo (the .025/.775 centres are consistent with a 0.05° grid — unconfirmed) |
| Temporal | Daily model output → averaged to calendar months, current incomplete month dropped (`daily_to_monthly`) |
| Historical availability | "GloFAS has no values for this cell before 1997" (`water.py::NARYN_START_DATE` comment) |
| Validation | Fewer than 120 months → exception → snapshot |
| Snapshot | `data/naryn_glofas_monthly.csv`: 359 rows, `month, mean_discharge_m3s, days_with_data`, Jan 1997 – Nov 2026 (README; matches API `reporting_period`) |
| Licence | "CC BY 4.0 (Open-Meteo); Copernicus licence" (`meta.py::SOURCES`) |
| Limitations | **Modelled, not gauged.** In this cell GloFAS runs well below the reservoir's published average inflow, so the site shows it relative to the model's own average (`water.py` module docstring; `FLOW_NOTE` in `backend/app/api/water.py`). Compared with official inflow it misjudged 8 of 29 growing seasons, so no season is called dry or wet (KNOWN_ISSUES HY-01). Only one cell, no basin aggregation. Live vs snapshot only distinguished by `availability: live/snapshot` |

### 2.4 Settlement Center 2024 regional useful supply
| Property | Value |
| --- | --- |
| File | `data/regional_useful_supply_2024.csv` (8 rows; columns `year, region, source_region_label, territory_type, lat, lon, useful_supply_gwh, metric, data_quality, data_provenance, source_organization, source_document, source_url`) |
| Spatial | 8 ПЭС service territories (Chuy, Bishkek City, Talas, Issyk-Kul, Naryn, Osh service territory, Batken, Jalal-Abad); lat/lon are reference points only |
| Temporal | Single year 2024 |
| Conversion | Published thousand kWh → GWh (÷1000) (`data_provenance` column) |
| Validation | `load_official_regional_dataset` checks required columns and that every region maps to a population |
| Licence | "Public document" (`meta.py::SOURCES`) |
| Limitations | Network areas ≠ oblast borders; Osh oblast + Osh city combined; regional production/losses/balance/risk "Not available" and not estimated (README "Regional Planning Layer and Limitations") |

### 2.5 National Statistical Committee population (1 Jan 2025)
Hard-coded `REGIONAL_POPULATION_2025` (Bishkek City 1,321,900; Chuy 971,300; Osh service territory 1,890,200; Jalal-Abad 1,358,500; Batken 594,700; Talas 280,500; Naryn 314,900; Issyk-Kul 549,800). Labelled "Official source / mapped" — administrative population mapped to ПЭС territories, boundary alignment approximate (`add_regional_planning_metrics`). Used as end-2024 population (README).

### 2.6 Toktogul volume reports
| Property | Value |
| --- | --- |
| File | `data/toktogul_volume_reports.csv`: 4 rows — 2024-05-15 8.245 bcm, 2025-05-15 9.529, 2026-01-01 9.14, 2026-04-01 7.0 |
| Columns | `date, volume_bcm, reported_by, source_publication, source_url, note` (loader requires `date, volume_bcm, source_url`) |
| Limitations | Irregular, press-quoted; not a full record. The press reported a restriction in May 2025 (fergana.agency/news/138144), but ICWC bulletins still print the volume; reuse terms not checked (KNOWN_ISSUES HY-02). No interpolation. Test `tests/test_water.py::test_toktogul_reports_are_sourced` checks https links and 0–19.5 bcm range |

### 2.7 WRI Global Power Plant Database v1.3
`data/power_plants_gppd.csv`: 8 plants (6 hydro, 1 coal, 1 oil) with `gppd_idnr, name, capacity_mw, latitude, longitude, primary_fuel, source (GEODB), url, geolocation_source, display_name, on_naryn_cascade`. `display_name` and `on_naryn_cascade` are repo-added columns (e.g. "At-Bashy HPP (listed as Al-Bashy)"). Licence CC BY 4.0 (`meta.py`). Database version is static (v1.3); vintage of capacities not stated in repo.

### 2.8 Copernicus DEM GLO-90
| Property | Value |
| --- | --- |
| Read | 1°×1° COG tiles `Copernicus_DSM_COG_30_N{lat}_00_E{lon}_00_DEM` via `/vsicurl/`, resampled by `Resampling.average` to 200 px per degree (`build_geo_assets.py::read_dem`) |
| Extent | 69.0–80.5 E, 39.0–43.5 N (`W, S, E, N`) |
| Resolution | Analysis grid `STEP = 0.005°` (~450 m, 2300×900); mesh heightmap 576×226 Uint16 m (`height.bin`); textures 2048×802 |
| Derived | Hillshade `terrain.jpg`; drainage network `streams.json` (priority-flood + D8, upstream area ≥ 120 km², "illustrative") |
| Licence/attribution | "© DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the European Union and ESA" (`frontend/public/geo/meta.json`, `docs/GEO_DATA.md`) |
| Limitations | Peaks lowered by averaging (model max 7,224 m vs Jengish Chokusu 7,439 m); relief exaggerated ×3.2 in 3D view; missing tiles filled with the DEM minimum (`np.nanmin`) (`docs/GEO_DATA.md`, `read_dem`) |

### 2.9 ESA WorldCover 2021 v200
3°×3° tiles `ESA_WorldCover_10m_2021_v200_N{lat}E{lon}_Map.tif`, read from overviews (~300 m per the script docstring), aggregated to cropland **fraction** of class 40 on the 0.005° grid, written to the B channel of `data.png`. Licence CC BY 4.0. `meta.json` reports cropland share of country 6.61 %. Single epoch (2021).

### 2.10 Natural Earth 1:10m
Files: `ne_10m_admin_0_countries`, `ne_10m_admin_1_states_provinces`, `ne_10m_rivers_lake_centerlines`, `ne_10m_lakes`, `ne_10m_glaciated_areas` (`docs/GEO_DATA.md`). Simplified into `vectors.json`; glaciers/lakes rasterised into `data.png` (G glaciers, A lakes, Toktogul = 255). Public domain. Generalised (glaciers "generalised"; snow shading above ~4,000 m illustrative).

## 3. Outbound hosts required at runtime (API)
`raw.githubusercontent.com` (OWID), `api.worldbank.org`, `flood-api.open-meteo.com` (`docs/DEPLOYMENT.md`). If unreachable the API falls back and reports it in `/api/v1/status`. The geo build additionally needs `copernicus-dem-90m.s3.amazonaws.com`, `esa-worldcover.s3.eu-central-1.amazonaws.com` and Natural Earth GeoJSON on GitHub (build time only).

## 4. API keys
None. `.env.example`: no API keys are required; every source is public.


# Part B. My Land map and search providers (Phase 1, IMPLEMENTED)

All are called **directly by the browser** on `/my-land`; none needs an API key. "Verified" means the
lead checked the endpoint from a real browser on 2026-12-18 (the development container blocks these
hosts). Automated tests used stubs for all of them (see `docs/TESTING.md`).

| # | Provider / dataset | Endpoint | Used for | Licence | Attribution as rendered | Verification |
| --- | --- | --- | --- | --- | --- | --- |
| B1 | EOX **Sentinel-2 cloudless 2025** (Web Mercator) | `https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/g/{z}/{y}/{x}.jpg` | "Satellite" basemap | **CC BY-NC-SA 4.0 (non-commercial)** | "Sentinel-2 cloudless – https://s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2025), CC BY-NC-SA 4.0" (all linked) | URL, CORS and JPEG format verified in a real browser 2026-12-18 |
| B2 | EOX **overlay_bright** labels | `https://tiles.maps.eox.at/wmts/1.0.0/overlay_bright_3857/default/g/{z}/{y}/{x}.png` | optional place-name overlay on satellite (off by default) | OSM data, ODbL | "© OpenStreetMap contributors, overlay by EOX" | Layer name and `image/png` verified against the WMTS capabilities and a real tile fetch, 2026-12-18. Max zoom 16 is configured, not verified |
| B3 | **OpenFreeMap "liberty"** style (OpenMapTiles schema, OSM data) | `https://tiles.openfreemap.org/styles/liberty` (inner source, sprite and glyph URLs are read from the style at runtime) | "Map" (standard) basemap | OpenMapTiles CC BY 4.0; OSM data ODbL | "OpenFreeMap © OpenMapTiles Data from OpenStreetMap" (linked) | Style URL verified reachable in a real browser 2026-12-18; inner URLs not separately verified |
| B4 | OpenFreeMap glyphs | `https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf`, font "Noto Sans Regular" | field and oblast labels on both basemaps | (font licence of Noto, via OpenFreeMap) | — | ASSUMED from the liberty style; when glyphs fail, MapLibre's local fallback renders Latin labels (observed in tests) |
| B5 | **Nominatim** (OpenStreetMap Foundation) | `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=6&accept-language=en&countrycodes=kg&viewbox=69.2,43.3,80.3,39.1&q=…` | place search | OSM data, ODbL; usage policy max 1 request/s per application, no autocomplete | "Search: Nominatim · © OpenStreetMap contributors" shown with results | Endpoint checked from a real browser 2026-12-18; automated tests used a stub |
| B6 | **Natural Earth** admin-1 (reused) | same-origin `/geo/vectors.json` (already in `frontend/public/geo/`, see Part A §2.10) | country and oblast outlines on the My Land map | public domain | "Boundaries: Natural Earth (indicative, not legal)" | In repository; tested |

### Details and limitations

- **EOX Sentinel-2 cloudless 2025.** Native resolution about 10 m; real data up to zoom 14, upsampled
  (overzoomed) by the map to zoom 19. Field edges of fields smaller than about 1 ha are hard to see
  (estimate of the geospatial engineer: typical fields above roughly 1–2 ha are traceable). It is a
  yearly mosaic, so it does not show the current season. The licence is non-commercial: any commercial
  use of DALA (paid tiers, or a contract that counts as commercial) requires replacing or licensing it
  (see DECISIONS.md D-P1-01 and KNOWN_ISSUES.md K-01). The UI describes it as a "background picture, not
  today's image and not a measurement".
- **Keyed high-resolution hook.** If `NEXT_PUBLIC_LAND_HIRES_TILES` and
  `NEXT_PUBLIC_LAND_HIRES_ATTRIBUTION` (and optionally `NEXT_PUBLIC_LAND_HIRES_MAXZOOM`) are set at
  build time, that XYZ provider replaces EOX for "Satellite". Nothing keyed ships. Candidates and terms
  are in DECISIONS.md D-P1-01.
- **OpenFreeMap.** Keyless and without a published rate limit. The style is fetched once on first use
  of "Map" and merged into the map's own style.
- **Nominatim.** Requests are made only on submit (no autocomplete), serialised to at most 1 per
  second **per browser**, cached in memory (100 entries) and abortable. The OSMF policy limits the whole
  application to 1 request per second, so heavy use needs a caching proxy or another geocoder
  (KNOWN_ISSUES.md K-06). Coordinates typed into the search box are parsed locally and never sent.
- **Privacy.** Tile requests reveal the area being viewed to EOX/OpenFreeMap; search text is revealed
  to Nominatim. Field boundaries are never sent. The in-app notice says this.

# Part C. PLANNED analytical source for Phase 2 (candidates, unverified)

*Historical (kept as written). Superseded on 2026-12-18 by Part D, which records what was integrated.*

Nothing in this part is integrated or verified. The properties listed are the commonly published
characteristics of the product and must be confirmed against the provider's documentation before use.

| Item | Status |
| --- | --- |
| Product | **Sentinel-2 Level-2A** (bottom-of-atmosphere surface reflectance) with the **SCL** scene-classification band for cloud, shadow and cirrus masking |
| Bands needed | NDVI = (B08 − B04)/(B08 + B04) (10 m bands); NDMI = (B8A − B11)/(B8A + B11) (20 m bands). The NDMI band choice is the common convention and must be confirmed when implementing |
| Candidate access routes | (1) Copernicus Data Space Ecosystem (STAC / openEO / Sentinel Hub APIs; account required for some APIs); (2) Microsoft Planetary Computer STAC (`sentinel-2-l2a` collection; signed asset URLs); (3) Element84 Earth Search STAC (`sentinel-2-l2a`, COGs on AWS). All are PLANNED candidates; none has been tested from this project |
| Licence | Copernicus Sentinel data are free and open under the Copernicus data policy (to be confirmed for each access route and its terms of service) |
| Resolution limits | 10 m pixels: a 1 ha field is about 100 pixels; a 0.1 ha plot about 10 pixels, too few for robust statistics; 20 m bands (NDMI) have a quarter of that |
| Revisit | About 5 days with two satellites at the equator, more often at Kyrgyz latitudes; cloud cover reduces usable scenes |
| Interfaces ready | `SatelliteObservation`, `VegetationIndex`, `ObservationQuality`, `FieldAnalysisService` in `frontend/lib/land/types.ts` (interfaces only) |


# Part D. Field analysis sources (Phases 2–4, integrated 2026-12-18; merged as PR #11)

| Source | Use | Access | Licence / terms | Tested how |
| --- | --- | --- | --- | --- |
| Copernicus Sentinel-2 L2A, Collection 1, via Element 84 Earth Search (`sentinel-2-c1-l2a`) | NDVI (B04, B08, 10 m), NDMI (B8A, B11, 20 m), SCL masks | STAC `https://earth-search.aws.element84.com/v1/search`; fallback: S3 listing of `e84-earth-search-sentinel-data` (us-west-2); COG range reads | Copernicus Sentinel data free and open; attribution "Contains modified Copernicus Sentinel data [year]" shown in the panel. Earth Search is a free public service without SLA | live via S3 in the container; STAC path fixture-tested only (host blocked) |
| ECMWF IFS HRES open data, 0.25° (PR #29, merged 2026-12-22; no tiles published until the first `weather-ingest` run) | Preferred weather: 60 past days (6–30 h forecasts of the previous day's 12 UTC run) + today + 7 forecast days; DALA computes ET₀ | Built daily by `.github/workflows/weather-ingest.yml` (`scripts/weather/ecmwf_ingest.py`) from `storage.googleapis.com/ecmwf-open-data` (fallback `ecmwf-forecasts.s3.eu-central-1.amazonaws.com`), GRIB2 byte ranges; published as assets of the `weather-data` GitHub pre-release; the backend reads one 1°×1° tile from `github.com/.../releases/download/weather-data/` | **CC BY 4.0, commercial use allowed**; attribution "Contains ECMWF open data, licensed under CC BY 4.0" shown in the panel. No SLA; archive from 2023 | real ingest in the container 2026-12-20 (run 2026121912, 70 days, no gaps); one point-day cross-checked by an independent lookup; service unit-tested with SYNTHETIC tiles |
| Copernicus DEM GLO-90 (3″ COGs on AWS) | Field height for the ECMWF elevation correction: mean over a 0.01° box around the rounded point | `copernicus-dem-90m.s3.amazonaws.com`, windowed COG read (`providers/dem.py`) | free, commercial use allowed; attribution "© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA" shown in the panel | live read in the container 2026-12-20 (Bishkek point 766 m); service tests use stubs |
| Open-Meteo forecast API (best-match models) | Fallback weather when the ECMWF tiles are unavailable or stale (was the only source until 2026-12-20): 60 past + 7 forecast days, provider ET₀ | `api.open-meteo.com/v1/forecast`, daily, Asia/Bishkek, wind m/s | data CC BY 4.0; **free API for non-commercial use** | recorded fixture (captured live 2026-12-18 in the owner's browser) |
| ERA5 hourly time series on single levels, Copernicus Climate Data Store (from 2026-12-20, follow-up to PR #29) | Preferred 1991–(Y−1) baseline with ECMWF weather: daily P and DALA FAO-56 ET₀ per grid point. Not requested by the backend while the comparison is withheld (KNOWN_ISSUES WX-12) | Built by `.github/workflows/weather-baseline.yml` (`scripts/weather/era5_baseline.py`, `cdsapi`, dataset `reanalysis-era5-single-levels-timeseries`, CSV) with the owner's free CDS key (Actions secret `CDS_API_KEY`); published as assets of the `weather-baseline` pre-release; the backend reads one 1°×1° tile | **CC BY 4.0, commercial use allowed**; attribution "Generated using Copernicus Climate Change Service information …; modified by DALA" shown in the panel. The CDS time-series service is labelled experimental | offline build and service tests with SYNTHETIC hourly series only; no real download yet (needs the key) |
| ERA5 via Open-Meteo historical API (`models=era5`) | Baseline with Open-Meteo weather, and fallback when the ERA5 tiles are missing (rainfall percentile only); not requested by the backend while the comparison is withheld (KNOWN_ISSUES WX-12); once per `weather-baseline` run, the cross-check of the first built tile (one point, one year) | `archive-api.open-meteo.com/v1/archive` | ERA5: Copernicus Climate Change Service; Open-Meteo CC BY 4.0, non-commercial free tier | recorded fixture |
| ISRIC SoilGrids v2.0 | wv0010, wv0033, wv1500, cfvo per depth | `rest.isric.org/soilgrids/v2.0/properties/query` | CC BY 4.0; REST service labelled beta by ISRIC | recorded fixture |
| ECMWF open data archive, 12 UTC runs of 1 May–31 August 2026 | Rain forecasts against the same model's day-0 value at 8 valley grid cells, reduced to a quantile table used by the ranges (`backend/app/fieldanalysis/data/forecast_rain_misses.json`, MATHEMATICS §15.13) | `storage.googleapis.com/ecmwf-open-data`, read once by `scripts/fieldanalysis/forecast_misses.py`; never at run time | CC BY 4.0; the table contains modified ECMWF data | table committed |
| FAO Irrigation and Drainage Paper 56 | equations, Kc tables, Examples 18 and 38 | publication | reference text | known-answer tests |

Privacy: providers receive only a box or point rounded to about 1 km (0.01°); the field boundary goes to
the DALA backend only after consent and is not forwarded. Outbound hosts needed at runtime by the API
for field analysis: `earth-search.aws.element84.com`, `e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com`,
`api.open-meteo.com`, `archive-api.open-meteo.com`, `rest.isric.org`, and since 2026-12-20 `copernicus-dem-90m.s3.amazonaws.com` (terrain height for the ECMWF elevation correction) and `github.com` with its
download hosts `objects.githubusercontent.com` / `release-assets.githubusercontent.com` for the ECMWF and ERA5 baseline tiles (host
allowlists `ALLOWED_HOSTS` in `backend/app/fieldanalysis/providers/sentinel.py`, `providers/openmeteo.py`,
`providers/ecmwf_store.py`, `providers/era5_store.py` and `soil.py`, enforced by `providers/http.py`). The tile request names only a 1° square.
