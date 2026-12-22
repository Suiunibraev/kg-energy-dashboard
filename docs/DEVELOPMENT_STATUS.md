# Development status

*Updated 2026-12-22 against `main` at `4635cb5`.* The per-phase summary below is current. The detailed
feature tables for Phases 0 and 1 further down are a **record of 2026-12-18** (branch `feature/my-land`
at `8f72ee4`, before it merged) and are kept as written; their "re-test pending", "not merged" and
"NOT STARTED" notes are superseded by the summary and by the later entries in `docs/TESTING.md`.

Status words in the summary are the ones defined in `docs/SKILLS.md`: IMPLEMENTED (the code exists),
TESTED (named tests passed on a named commit), LIVE VERIFIED (checked in the deployed environment),
FIELD VALIDATED (compared with independent real-world observations), PLANNED. The 2026-12-18 tables use
an older set (NOT STARTED, IN PROGRESS, IMPLEMENTED, VERIFIED, BLOCKED) where VERIFIED means an automated
test run or recorded check is cited.

## Summary (2026-12-22)

Nothing is FIELD VALIDATED. All phases below are on `main`. The dry-period percentile of phase 4 is
withheld since the 2026-12-22 station check (KNOWN_ISSUES WX-12).

| Phase | What exists | Status | Evidence | Main gaps |
| --- | --- | --- | --- | --- |
| 0 Existing infrastructure | Electricity and water analytics, API, 3D story site, legacy Streamlit app | IMPLEMENTED, TESTED | `backend/tests/test_api.py`, `tests/` | Synthetic fallback series, modelled single-cell river flow, uncalibrated forecast range (KNOWN_ISSUES §3) |
| 1 My Land | Field drawing, editing, measurement, farms, import and export, browser storage (PRs #9, #10) | IMPLEMENTED, TESTED | frontend unit tests; `my-land` browser suite 22/22 on `d0a575e` (Chromium, synthetic tiles) | Real imagery, search and physical phones untested; imagery licence decision (K-01) |
| 2 Satellite analysis | Sentinel-2 L2A NDVI and NDMI per field with masks and quality gates (PRs #11, #12) | IMPLEMENTED, TESTED | `backend/tests/test_fa_*.py`; spatial audit on a pinned real scene (`docs/reports/fieldanalysis/`) | Deployed timing, tile seams, ground comparison |
| 3 History | Same calendar window in up to 6 earlier years, common-mask change, Theil–Sen trend | IMPLEMENTED, TESTED | same suites | Links to river-flow analysis; land cover |
| 4 Weather and water balance | ECMWF open-data weather tiles with Open-Meteo as fallback (PR #29), ERA5 baseline tiles (PR #32), own FAO-56 ET₀, dry-period percentile, SoilGrids prior, root-zone balance with scenarios (`dala.waterbalance.v2`) | IMPLEMENTED, TESTED | FAO-56 examples, independent oracle (`scripts/fieldanalysis/audit/`), reviewer cases | Production uses the ECMWF tiles; the ERA5 baseline is not built yet; soil requests can time out (KNOWN_ISSUES LT-02); no field pilot; winter wheat and GDD staging; the constrained scheduler is experimental and off |
| 5 Accounts and cloud copy | OIDC verification, PostgreSQL/PostGIS store with row-level security, opt-in copy with undo (PR #13) | IMPLEMENTED behind a development flag, off by default | `backend/tests/test_land_sync.py` (needs a local PostgreSQL; otherwise skipped) | Not deployable: no provider, database or privacy policy (P5-01) |
| 6 Languages | English, Russian, Kyrgyz for My Land and field analysis; locale numbers and dates; data saver (PR #14) | IMPLEMENTED, TESTED | `frontend/lib/i18n/__tests__`, `i18n` and `a11y` browser suites | Russian and Kyrgyz unreviewed (P6-01); other pages English only; Safari and screen readers |
| 7 Evaluation | Offline pipeline: audit, leakage-safe splits, baselines, metrics (PR #16) | IMPLEMENTED, TESTED on synthetic data only | `backend/tests/test_evaluation*.py` | No ground truth, no trained model, no accuracy result |
| 8 Pilot capture | Protocol, consent draft, data dictionary, capture, export and delete tools, prediction snapshots (PR #15); one-season plan `docs/pilot/PILOT_PLAN.md` (PR #23, PLANNED) | IMPLEMENTED, TESTED on synthetic data only | `backend/tests/test_pilot*.py`; synthetic dry run | No field session held; nothing bought; owner decisions in the plan §8 |
| Tooling | Eight project skills, merge rehearsal, irrigation check, browser runner, CI browser job (PR #17) | IMPLEMENTED, TESTED | `backend/tests/test_dala_*.py` | Intermittent Chromium check (T-04; fix merged as PR #19, keep watching the failure rate) |

Suite sizes on `main` `18f664f` (the same tree, `d72d1df`, was tested on 2026-12-20 before the merges): backend 655
passed and 5 skipped; shared analytics 29 passed; frontend unit tests 320 passed and 3 skipped. Details:
REVIEW_HANDOFF Entry T5. Earlier sizes, kept as a record:

Winter wheat stages (FA-02, 2026-12-22) exist in the backend as an experiment: off by default, not on the page, not field
validated. IMPLEMENTED, TESTED (REVIEW_HANDOFF Entry WW1).

Suite sizes on `89292ad` (pull request #18's head, since merged), run 2026-12-20:
backend 409 passed and 1 skipped; shared analytics 29 passed; frontend unit tests 288 passed and
3 skipped in 13 files. The skipped tests need services that are not present in a plain checkout.

Live observation, 2026-12-20: `https://kg-energy-dashboard.vercel.app/api/v1/fields/analysis/status`
returned `engineVersion` `dala-fa-0.2.0` and `waterBalanceSchema` `dala.waterbalance.v2`, and `/my-land`
returned HTTP 200; Vercel's production deployment was READY on `main` at `e49a6f6`. That shows the page
and the field-analysis backend are deployed. It is not a check of any user journey, and the API's
deployed commit was not identified.

Production check, later on 2026-12-20 (Render deploy of `main` `b40ddbb`): one analysis of a fictional
field. Soil and water balance worked; satellite and history failed with HTTP 500 because `rasterio` could
not load in the image (KNOWN_ISSUES PROD-01, fix in draft PR #24); weather was rate limited by Open-Meteo
(PROD-02). Field analysis on production is therefore **not working** until PR #24 is merged and deployed.

*Update, 2026-12-20 after #24 merged (`26ec3a9`):* satellite and history work on production for the
fictional field (`rasterReady: true`; LIVE VERIFIED). Weather still depends on Open-Meteo's shared free
quota (PROD-02), so the water balance is skipped on days the quota is spent.

---

# Record of 2026-12-18 (Phases 0 and 1, kept as written)

State then: branch `feature/my-land` at commit `8f72ee4` plus uncommitted fixes in the working tree;
`main` was at `1c04758`.

## Summary (2026-12-18)

| Phase | Features | VERIFIED | IMPLEMENTED | IN PROGRESS | NOT STARTED |
| --- | --- | --- | --- | --- | --- |
| 0 Existing infrastructure | 17 | 7 | 10 | 0 | 0 |
| 1 Interactive agricultural mapping (My Land) | 35 | 8 | 24 | 1 | 2 |

Phase 1 overall on that date: IMPLEMENTED, pending owner acceptance, not merged, not deployed. Since then:
merged as PRs #9 and #10; P1-34 (CI runs vitest) is done; P1-35 (deployment) happened with the merge;
P1-36 (satellite analysis) is Phase 2 above; the e2e script is tracked and Playwright is a pinned dev
dependency.

---

## Phase 0 — Existing infrastructure (on `main`)

Evidence keys: **[API21]** `cd backend && python -m pytest -q` → 21 passed (2026-12-18);
**[CORE29]** `python -m pytest -q tests` → 29 passed (2026-12-18, World Bank blocked, fallback used);
**[E2E-1]** e2e check 1 on `8f72ee4`: `/`, `/?view=overview`, `/water`, `/electricity`,
`/methodology`, `/dashboard` return 200 with 0 page errors; **[V2]** `docs/VERIFICATION.md` (v2
session: headless Chromium checks at 1440×900 and 390×844).

| ID | Feature | Status | Files | Dependencies | Description | Verified functionality (evidence) | Remaining work | Blockers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P0-01 | National electricity balance | VERIFIED | `energy_dashboard/data_sources.py`, `derived.py`, `backend/app/api/electricity.py` | OWID, World Bank | Annual production, consumption, mix, trade, gap, residual | API = legacy functions [API21]; data contract [CORE29] | Fallback is synthetic (D1) | none |
| P0-02 | Demand forecast and scenarios | VERIFIED | `energy_dashboard/forecasting.py`, `services/datasets.py` | statsmodels | Holt-Winters on synthetic monthly history; Normal/Dry/Wet | Forecast parity, shape, scenario order [API21][CORE29] | Uncalibrated range (D5), B1/B2 | none |
| P0-03 | Energy Security Index, rules, briefing, actions | VERIFIED | `energy_dashboard/policy.py`, `api/electricity.py` | — | 0–100 index (35/20/20/25), policy thresholds, scenario table | Index and components for all scenarios [API21]; fixed 12-month window [CORE29] | Weights are assumptions (D8) | none |
| P0-04 | Executive PDF briefing | VERIFIED | `energy_dashboard/reporting.py`, `api/electricity.py` | reportlab | PDF; 503 while fallback data is in use | 503 on fallback [API21]; PDF smoke test [CORE29] | Methodology link stays active in fallback (site F1) | none |
| P0-05 | Regional useful supply (ПЭС) | VERIFIED | `data_sources.py`, `data/regional_useful_supply_2024.csv` | — | 2024 supply by territory, per capita, share | Totals and per-capita [API21][CORE29] | One year only (D12) | none |
| P0-06 | Naryn river flow, climatology, anomaly | VERIFIED | `energy_dashboard/water.py`, `api/water.py`, `data/naryn_glofas_monthly.csv` | Open-Meteo GloFAS | Monthly modelled flow with p10–p90 | Anomaly mean = 0 over baseline, snapshot completeness [CORE29]; parity [API21] | Modelled single cell (D2) | none |
| P0-07 | Growing seasons | VERIFIED (calculation only) | `water.py`, `api/water.py` | — | Apr–Sep modelled means against their own average | Complete-season rule [CORE29]; parity [API21]; `test_flow_claims.py` | Differs from official inflow; dry/wet class and streak removed (HY-01) | Show official inflow after a licence check |
| P0-08 | Carry-over correlation | IMPLEMENTED | `water.py`, `api/water.py` | numpy | Previous-summer flow vs next-year hydro, r, n, fit | r and n parity [API21]; lag alignment [CORE29]; slope/intercept untested | Descriptive only (D13) | none |
| P0-09 | Toktogul reservoir reports | IMPLEMENTED | `data/toktogul_volume_reports.csv`, `api/water.py` | — | 4 press-quoted volumes with links | Sourcing test [CORE29] | No time series (D7) | ICWC bulletins print more, not shown until their reuse terms are checked (HY-02) |
| P0-10 | Status, sources, data availability | IMPLEMENTED | `api/meta.py`, `components/nav/SiteNav.tsx`, `Panels.tsx` | — | Per-source state, periods, cache times | Endpoint returns 200 [API21] | — | none |
| P0-11 | CSV exports | IMPLEMENTED | `api/meta.py`, `MethodologyPage.tsx` | — | Five datasets as CSV | Five exports return CSV [API21] | `/exports` index unused (site F5) | none |
| P0-12 | 3D terrain story and persistent stage | IMPLEMENTED | `components/stage/*`, `scene/*`, `public/geo/*` | three.js, R3F | One WebGL canvas following page slots, created only while a page has a slot (T-05, TESTED in `e2e/stage.e2e.mjs`); SVG fallback | Visual checks [V2]; pages load [E2E-1] | Real-GPU and phone profiling | none |
| P0-13 | Explore / Overview / Analytics views | IMPLEMENTED | `features/Experience.tsx`, `overview/`, `analytics/`, `explore/` | GSAP, ECharts | One component tree with Flip transitions | [V2]; nav and view switching in e2e check 2 | — | none |
| P0-14 | Water, Electricity, Methodology pages | IMPLEMENTED | `features/water/`, `electricity/`, `methodology/` | ECharts | Topic pages with labelled charts | [V2]; [E2E-1] (`/water` renders 5 ECharts instances) | — | none |
| P0-15 | Legacy Streamlit app | IMPLEMENTED | `app.py`, `energy_dashboard/ui.py`, `story.py` | streamlit, plotly | Original dashboard, still deployed on Streamlit Cloud | Not run in this session | Retire once v2 deployment is accepted (V2-02) | none |
| P0-16 | Deployment configuration | IMPLEMENTED | `render.yaml`, `frontend/Dockerfile`, `backend/Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` | Vercel, Render | Vercel frontend + Render API; CI lint/typecheck/build/tests | Production frontend at `https://kg-energy-dashboard.vercel.app` serves `main` (per the lead; not checked by the docs agent) | CI lacks vitest (K-19) | none |
| P0-17 | Geo asset pipeline | IMPLEMENTED | `tools/geo/build_geo_assets.py`, `docs/GEO_DATA.md` | rasterio, pillow, numpy | DEM, WorldCover, Natural Earth → `public/geo/` | Not re-run in this session | — | none |

---

## Phase 1 — Interactive agricultural mapping (My Land, `feature/my-land`)

Evidence keys: **[UNIT]** `cd frontend && npx vitest run` → 6 files, 163 passed on the working tree
(2026-12-18); **[E2E#n]** e2e check n passed on `8f72ee4` (first run, 20/22; see `docs/TESTING.md` §5);
**[REV]** independent review spot-check; **[GEO]** the geospatial engineer's harness run on a dev
server with stubbed providers (`docs/reports/` and HANDOFF §E); **[MANUAL]** endpoint check from a
real browser by the lead on 2026-12-18.

### Core libraries

| ID | Feature | Status | Files | Dependencies | Description | Verified functionality (evidence) | Remaining work | Blockers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1-01 | Shared contracts | IMPLEMENTED | `frontend/lib/land/types.ts`, `repository.ts` | — | `Field`, `Farm`, `FieldDraft`, `FieldMeasurement`, validation types, `LandRepository` | Type-checked (tsc 0 errors) | Optional shared `Bbox` alias | none |
| P1-02 | Geodesic measurement | VERIFIED | `lib/land/geometry.ts` | geographiclib-geodesic | Area, perimeter, centroid, bbox on WGS 84 | Area/perimeter vs pyproj ≤ 1.3e-11 relative; closed form ≤ 5e-12 [UNIT]; UI 115,682 m² vs GeographicLib 115,681.8 m² [E2E#6]; PROJ spot-check [REV] | — | none |
| P1-03 | Boundary validation | VERIFIED | `lib/land/geometry.ts` (`validateBoundary`, `hasSelfIntersection`) | — | Structural checks, self-intersection, area bounds, 5,000-vertex limit, CCW normalisation | All validation codes incl. `too_large` [UNIT]; 5,000-point circle in 14 ms (lead) | `not_closed` code never emitted | none |
| P1-04 | Unit formatting | VERIFIED | `lib/land/format.ts` | — | ha, m², km², acres, length, lat/lon | [UNIT] (10 tests) | — | none |
| P1-05 | Coordinate parsing | VERIFIED | `lib/land/coords.ts`; `map/search.ts` delegates | — | Decimal, DMS, hemisphere letters, swap note | [UNIT] (26 tests); "42.80, 74.40" → 0 geocoder requests [E2E#4] | — | none |
| P1-06 | Browser storage (IndexedDB) | VERIFIED | `lib/land/storage/*` | idb | `dala-my-land` v1, two stores, `byFarm` index, migrations, error mapping, memory fallback | Same suite on memory and IndexedDB, refresh survival, version and quota mapping [UNIT]; reload persistence [E2E#8] | Blocked upgrade and real quota only unit-mapped; `mergeField` schemaVersion (K-13) | none |
| P1-07 | GeoJSON export/import library | VERIFIED | `lib/land/geojson.ts` | — | `dala.fields.v1` export; tolerant import with rejections and warnings | [UNIT] (21 tests); exported files shape [E2E#12]; import dialog [E2E#13] | — | none |
| P1-08 | Geodesic reference fixtures tool | VERIFIED | `tools/land/make_geodesic_fixtures.py`, `__tests__/fixtures/geodesic-reference.json` | pyproj (offline) | Generates Reference A values | Fixtures record pyproj 3.8.0 / PROJ 9.8.1 and are used by passing tests [UNIT] | — | none |

### Map

| ID | Feature | Status | Files | Dependencies | Description | Verified functionality (evidence) | Remaining work | Blockers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1-09 | Map component and controller | IMPLEMENTED | `features/my-land/map/LandMap.tsx` | maplibre-gl, terra-draw, adapter | One owned style; React mounts a controller | Strict-mode mount, remount, no-WebGL message [GEO]; map ready in 3.1–4.2 s [E2E#19] | Split file (K-18) | none |
| P1-10 | Satellite basemap (EOX S2 cloudless 2025) | IMPLEMENTED | `map/basemaps.ts` | EOX tiles | Default basemap with linked CC BY-NC-SA 4.0 attribution | Endpoint, CORS, format [MANUAL]; rendering only with stub tiles [E2E#3][E2E#15] | Real imagery untested automatically (K-03) | product decision on licence (K-01) |
| P1-11 | Place labels overlay (EOX overlay_bright) | IMPLEMENTED | `map/basemaps.ts`, `LandMap.tsx` | EOX tiles | Optional, off by default | URL and PNG format [MANUAL] | Not exercised by tests; error attribution (K-25) | none |
| P1-12 | Standard map (OpenFreeMap liberty) | IMPLEMENTED | `map/basemaps.ts`, `LandMap.tsx` | OpenFreeMap | Merged into the owned style on first use | Style URL [MANUAL]; switch without refetch, draft preserved [GEO]; stub style [E2E#15] | Real style/glyphs untested | none |
| P1-13 | Oblast boundaries overlay | IMPLEMENTED | `LandMap.tsx`, `public/geo/vectors.json` | Natural Earth | Country, neighbours, oblasts; toggle | Toggle works [E2E#15]; visual effect at zoom 15 not checked | — | none |
| P1-14 | Keyed high-resolution imagery hook | IMPLEMENTED | `map/basemaps.ts` (`hiresFromEnv`) | env vars | `NEXT_PUBLIC_LAND_HIRES_TILES`/`_ATTRIBUTION`/`_MAXZOOM` replace EOX | Not exercised (no provider configured) | Choose provider | owner decision |
| P1-15 | Polygon drawing | IMPLEMENTED | `LandMap.tsx`, `drawStyles.ts`, `MyLandWorkspace.tsx` (`DrawToolbar`) | terra-draw | Click/tap corners, live area and edge length, undo/redo, finish/cancel | Pentagon, undo/redo, finish [E2E#5]; touch drawing [E2E#17][GEO]; toolbar layout fixed after QA-1 (re-test pending) | Per-click crossing message (K-09); keyboard drawing (K-07) | none |
| P1-16 | Boundary editing | IMPLEMENTED | `LandMap.tsx`, `MyLandWorkspace.tsx` (`saveBoundary`) | terra-draw | Drag vertices/midpoints, delete vertex, undo/redo, save/cancel | Drag and save, 6 repeat cycles [E2E#10][E2E#10.2]; midpoint insert, right-click delete, Delete key [GEO]; save flow rewritten after review (re-test pending) | — | none |
| P1-17 | Camera controls | IMPLEMENTED | `LandMap.tsx`, `MyLandWorkspace.tsx` | maplibre-gl | Zoom, rotate, reset north, Show all, locate, full screen | Zoom, rotate, reset north, Show all after field selection [E2E#16]; Show all after search failed on 8f72ee4 (QA-2), fixed (re-test pending) | Locate and full screen untested; camera ignores reduced motion (K-05) | none |
| P1-18 | Place search UI | IMPLEMENTED | `parts.tsx` (`PlaceSearch`), `map/search.ts` | Nominatim | On-submit search limited to Kyrgyzstan, pin, attribution | Stubbed Nominatim flow and throttle [E2E#4][GEO] | Real Nominatim untested; per-app rate limit (K-06) | none |

### Workspace

| ID | Feature | Status | Files | Dependencies | Description | Verified functionality (evidence) | Remaining work | Blockers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1-19 | `/my-land` route, nav item, Water entry point | IMPLEMENTED | `app/my-land/page.tsx`, `components/nav/SiteNav.tsx`, `features/water/WaterPage.tsx` | — | Full-screen workspace; "My Land" nav item; "Analyze a field" link | [E2E#1][E2E#2]; mobile `aria-current` added after QA-5 (re-test pending) | CTA wording (review F29) | none |
| P1-20 | Workspace layout (desktop panels) | IMPLEMENTED | `MyLandWorkspace.tsx`, `my-land.css` | tailwindcss, motion | Left farm panel, right panel, toolbar, info strip | Failed on 8f72ee4 (QA-1); fixed with `@layer components` (re-test pending) | Large file (K-18) | none |
| P1-21 | Mobile layout (bottom sheet) | IMPLEMENTED | `MyLandWorkspace.tsx` (`MobileSheet`) | — | Sheet with summary; hidden while drawing/editing | Flow passed with CSS shim [E2E#17]; sheet logic changed after review 1 (re-test pending) | Hydration flash (K-23); expanded attribution (K-16) | none |
| P1-22 | Field registration form | IMPLEMENTED | `parts.tsx` (`FieldForm`), `MyLandWorkspace.tsx` (`saveNew`) | — | Name, farm (or new farm), land class, crop (required, no default), planting date, irrigation, notes | [E2E#7]; form now kept mounted during "Adjust boundary" (re-test pending) | — | none |
| P1-23 | Farm and field list | IMPLEMENTED | `MyLandWorkspace.tsx` (`FarmPanel`, `FarmGroup`) | — | Grouped list, totals, create/rename farm | [E2E#7][E2E#13] (totals) | Farm rename untested | none |
| P1-24 | Field details and edit details | IMPLEMENTED | `MyLandWorkspace.tsx` (`FieldDetails`), `parts.tsx` | — | Area in four units, perimeter, centre, attributes | [E2E#7][E2E#9] | Map selection during edit-details (K-22) | none |
| P1-25 | Delete field / farm with confirmation | IMPLEMENTED | `MyLandWorkspace.tsx`, `parts.tsx` (`ConfirmDialog`) | — | Farm delete cascades to its fields | [E2E#14] | — | none |
| P1-26 | Import and export UI | IMPLEMENTED | `MyLandWorkspace.tsx` (`onImportFile`, `runImport`, `ImportDialog`, `exportFields`) | — | 5 MB pre-check, rejection reasons, all-or-nothing rollback, single and all export | [E2E#12][E2E#13]; size pre-check and rollback added after review (re-test pending) | Per-field reload (K-10); not atomic (K-20) | none |
| P1-27 | Privacy notice and persistence request | IMPLEMENTED | `parts.tsx` (`DeviceNotice`), `MyLandWorkspace.tsx` (`askPersistence`) | — | States data stays on the device and which providers see what | Notice present [E2E#3] (wording updated after review) | Eviction risk (K-02) | none |
| P1-28 | Accessibility basics | IMPLEMENTED | `parts.tsx` (`Dialog`), `SiteNav.tsx`, `MyLandWorkspace.tsx` | — | Labelled controls, modal dialogs with focus trap, `aria-current`, `aria-expanded` | No unnamed controls, dialog semantics [E2E#18]; focus trap added after QA-4 (re-test pending) | Map focus outline, contrast, keyboard drawing (K-07, K-08) | none |
| P1-29 | Reduced motion | IN PROGRESS | `MyLandWorkspace.tsx` (`MotionConfig`), `LandMap.tsx` | motion | Panel animations follow the site setting | Not tested | Map camera (K-05) | none |
| P1-30 | Phase 2 analysis interfaces | IMPLEMENTED | `lib/land/types.ts` | — | `SatelliteObservation`, `VegetationIndex`, `ObservationQuality`, `FieldAnalysisService` (interfaces only) | Type-checked | Implementation is Phase 2 | none |

### Quality and delivery

| ID | Feature | Status | Files | Dependencies | Description | Verified functionality (evidence) | Remaining work | Blockers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1-31 | Unit test suite | VERIFIED | `frontend/lib/land/**/__tests__`, `vitest.config.mts` | vitest, fake-indexeddb, @turf/* | 163 tests | [UNIT] | Add to CI (K-19) | none |
| P1-32 | End-to-end script | IMPLEMENTED | `frontend/e2e/my-land.e2e.mjs` (untracked at time of writing) | Playwright, sharp | 22 checks, stubbed providers, screenshots | First run 20/22 on 8f72ee4 | Re-run on fixed tree (pending); Playwright not in `package.json` | none |
| P1-33 | Documentation set and export script | IMPLEMENTED | `docs/*.md`, `docs/reports/*`, `scripts/export_project_context.py` | Python 3 stdlib | Handoff, architecture, status, roadmap, decisions, maths, sources, testing, issues | Export script run and secret scan recorded in HANDOFF §I | — | none |
| P1-34 | CI runs vitest | NOT STARTED | `.github/workflows/ci.yml` | — | Add `npm test` to the frontend job | — | One-line change | none |
| P1-35 | Deployment of My Land | NOT STARTED | — | Vercel | Merge to `main` triggers the production deployment | — | Owner acceptance, merge | owner decision |
| P1-36 | Satellite vegetation analysis | NOT STARTED | — | Phase 2 | Out of Phase 1 scope (DECISIONS D-P1-11) | — | See ROADMAP Phase 2 | provider and compute decisions |

(The summary table counts P1-01 to P1-35. P1-36 belongs to Phase 2 and is listed here only to make the Phase 1 boundary explicit.)
