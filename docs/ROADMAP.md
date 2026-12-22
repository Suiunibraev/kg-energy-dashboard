# Roadmap

Phases 0–8 of DALA. *Status table updated 2026-12-22 against `main` at `4635cb5`.* Status words are the
ones in `docs/SKILLS.md`. Items marked PLANNED or PROPOSED do not exist yet. Dates are given only where the
owner has set them. In the phase sections below, "Current status" lines dated 2026-12-18 or 2026-12-19 were
written while the work was on draft branches; each now has a 2026-12-20 line saying what merged.

| Phase | Name | Status on `main` |
| --- | --- | --- |
| 0 | Existing infrastructure | IMPLEMENTED, TESTED |
| 1 | Interactive agricultural mapping | IMPLEMENTED, TESTED; merged (PRs #9, #10) |
| 2 | Satellite imagery and vegetation analysis | IMPLEMENTED, TESTED; merged (PRs #11, #12). Not field-validated |
| 3 | Historical environmental intelligence | IMPLEMENTED, TESTED (same-window history, common-mask change, Theil–Sen trend); merged. Not field-validated |
| 4 | Weather and drought monitoring | IMPLEMENTED, TESTED (weather, ET₀, dry-period percentile (withheld since the 2026-12-22 station check, KNOWN_ISSUES WX-12), soil prior, FAO-56 water balance); merged. ECMWF weather and ERA5 baseline tiles merged (PRs #29, #32); the weather tiles are built and in use, the ERA5 baseline is not built yet. Not field-validated |
| 5 | Database and user accounts | IMPLEMENTED behind a development flag, off by default; merged (PR #13). Not deployable yet |
| 6 | Multilingual accessibility and distribution | IMPLEMENTED for My Land and field analysis; merged (PR #14). Russian and Kyrgyz are unreviewed drafts |
| 7 | Machine learning and forecasting | Evaluation pipeline IMPLEMENTED; merged (PR #16; irrigation rules PRs #26, #31). No ground truth, no model, no accuracy result |
| 8 | Real-world agricultural validation | Preparation IMPLEMENTED; merged (PR #15). No field session held |

## Next priorities (2026-12-20)

In order. Each needs the owner's decision before it starts.

1. Done 2026-12-20: the setup, browser-check and documentation pull requests (#18, #19, #20) merged.
   No fresh-thread review of #20 was run before it merged; its questions for a reviewer are in
   REVIEW_HANDOFF Entry D1 and can still be answered on `main`.
2. Restrict `BACKEND_URL` on Vercel to Production (KNOWN_ISSUES ENV-01), so previews cannot call production.
3. Native-speaker review of the Russian and Kyrgyz text (P6-01) and of the consent draft.
4. A check of real providers on a physical phone: imagery, search, one analysis (K-03, T-02).
5. The field pilot on 3–5 fields (`docs/pilot/PROTOCOL.md`). Nothing can be called accurate before it.
   The pilot is also what would justify the model upgrades proposed in MATHEMATICS §19.3 (first M1-P1, the
   initial-stage crop coefficient from the wetting interval, and M1-P2, uncertainty ranges in the response;
   the ranges are built, uncalibrated, on a draft branch since 2026-12-22, MATHEMATICS §15.13).
6. After pilot data exists: `scripts/evaluation/evaluate.py audit`, then one sealed final evaluation.
7. Decide the imagery licence question (K-01) and the Open-Meteo commercial terms before any paid or
   promoted use (`docs/DATA_SOURCES.md` Part D).

---

## Phase 0 — Existing infrastructure

- **Objectives:** a transparent water and electricity intelligence site for Kyrgyzstan, with every number sourced and labelled.
- **Required features (delivered):** national electricity balance, Holt-Winters demand forecast with scenarios, Energy Security Index with policy rules and PDF briefing, regional supply layer, Naryn river flow anomalies and growing seasons, carry-over correlation, Toktogul reports, data status panel, CSV exports, 3D terrain story, Next.js frontend, FastAPI backend, legacy Streamlit app.
- **Technical dependencies:** Next.js 16, React 19, three.js/R3F, ECharts, FastAPI, pandas, statsmodels, ReportLab; public sources OWID, World Bank, Open-Meteo (GloFAS).
- **Completion criteria:** API parity with the legacy app; tests green; deployable to Vercel + Render.
- **Current status:** IMPLEMENTED. Backend 21 tests and core 29 tests pass (2026-12-18). Production frontend `https://kg-energy-dashboard.vercel.app` serves `main` (per the lead).
- **Remaining work:** pre-existing issues in `docs/KNOWN_ISSUES.md` §3 (synthetic fallback series, modelled single-cell flow, uncalibrated forecast range, synchronous cache refresh); network-isolate the core tests; profile real-GPU performance.
- **Recommended next steps:** decide when to retire the Streamlit app. (`npm test` was added to CI with PR #10.)

## Phase 1 — Interactive agricultural mapping

- **Objectives:** a farmer can find their land on satellite imagery, draw or import field boundaries, get correct geodesic areas, attach basic attributes, and keep the data private on their device.
- **Required features:** `/my-land` workspace; satellite and standard basemaps; place and coordinate search; polygon drawing and vertex editing on mouse and touch; validation; geodesic area/perimeter/centroid; farm and field management; GeoJSON import/export; browser storage; privacy notice; Phase 2 interfaces.
- **Technical dependencies:** maplibre-gl 6.22.0, terra-draw 1.41.0 (+ MapLibre adapter 1.5.0), geographiclib-geodesic 2.2.0, idb 8.0.4; EOX, OpenFreeMap and Nominatim (keyless).
- **Completion criteria:** all core flows pass end-to-end on desktop and mobile; area accuracy against independent references within the documented tolerances; review "must fix" items resolved; owner acceptance; merged and deployed.
- **Current status:** IMPLEMENTED, pending owner acceptance. 163 unit tests pass; typecheck, lint and build pass; first e2e run on `8f72ee4` passed 20 of 22 checks, and both failures (QA-1, QA-2) plus all review "must fix" items are fixed in the working tree; the e2e re-run result is recorded in `docs/TESTING.md` §6. Not merged, not deployed.
- **Update 2026-12-20:** merged to `main` as PRs #9 and #10 (2026-12-18). The `my-land` browser suite passed 22/22 on `d0a575e` (Chromium, synthetic tiles and search). Vitest runs in CI.
- **Remaining work:** production check with real providers (imagery, style, search) on desktop and a phone. Deferred issues are in `docs/KNOWN_ISSUES.md` §1.
- **Recommended next steps:** owner tests on a phone in the field; decide on the imagery licence question (commercial or not) before any public promotion.

## Phase 2 — Satellite imagery and vegetation analysis

- **Objectives:** for a saved field, show how vegetation and moisture changed over time from real Sentinel-2 measurements, with dates, cloud quality and pixel counts, never invented values.
- **Required features:** NDVI and NDMI time series per field; per-observation quality (cloud fraction, valid-pixel fraction, SCL classes); clear "not enough clear pixels" states; boundary sent to the backend only on explicit user action; an implementation of `FieldAnalysisService` in the frontend.
- **Technical dependencies (candidates, unverified):** Sentinel-2 L2A via a STAC API (Copernicus Data Space Ecosystem, Microsoft Planetary Computer, or Element84 Earth Search) or openEO / a titiler route; backend Python libraries such as `pystac-client`, `rasterio`/`rioxarray`, `shapely`, `numpy`; the existing FastAPI service (PROPOSED endpoints in `docs/API_REFERENCE.md` §6.1).
- **Completion criteria:** for test fields, index values reproduce an independent computation on the same scenes; SCL masking documented and tested; response time and memory within the hosting plan; privacy rule (no boundary stored server-side without accounts) enforced and tested.
- **Current status (2026-12-18):** IMPLEMENTED and TESTED, release candidate on branch `claude/project-thread-1o3852` (draft PR; see `docs/REVIEW_HANDOFF.md` Entry 2). Provider: Element 84 Earth Search `sentinel-2-c1-l2a` (STAC, with an S3-inventory fallback), windowed COG reads on the FastAPI backend (rasterio). Independent spatial audit on a pinned real scene agrees to |Δmean| ≤ 2e-5. The Phase 1 interfaces in `frontend/lib/land/types.ts` are superseded by `frontend/lib/land/analysis/types.ts` (`dala.observation.v2`).
- **Update 2026-12-20:** merged to `main` as PR #11 (2026-12-18) with the audit fixes of PR #12 (2026-12-19). The production API reports engine `dala-fa-0.2.0`. The field-analysis browser suite runs in CI on Chromium and Playwright WebKit against fixtures.
- **Remaining work:** deployed timing on Render/Vercel; tile-seam mosaicking; Safari and physical phones; comparison with ground observations (Phase 8).
- **Recommended next steps:** time `/observations` and `/history` on production with a fictional field.
- **Update 2026-12-20 (production check):** done once; satellite requests failed on production (KNOWN_ISSUES PROD-01, fix in draft PR #24) and weather was rate limited (PROD-02, owner decision). Timings remain to be taken after the fix is deployed. *After #24 merged:* satellite reads LIVE VERIFIED; `/observations` 4 s, `/history` 12 s, page 17 s on one run. Next: replace Open-Meteo with free sources (PROD-02). *Later 2026-12-20:* ECMWF open-data tiles IMPLEMENTED and TESTED in draft PR #29 (owner chose ECMWF); baseline source open (WX-02). Owner chose ERA5 directly: baseline tiles IMPLEMENTED and TESTED on a follow-up branch; the real build waits for the owner's CDS key. *2026-12-22:* #29 and #32 merged; neither workflow has run yet.

## Phase 3 — Historical environmental intelligence

- **Objectives:** put a field and its district in historical context (past seasons' vegetation, water availability, land cover).
- **Required features (PLANNED):** multi-year per-field index history; season-to-season comparison; links to the existing Naryn flow and growing-season analysis.
- **Technical dependencies:** Phase 2 pipeline; archive depth of the chosen provider; the existing GloFAS series (from 1997 for the current cell).
- **Completion criteria:** each historical value traceable to a dated source scene or record.
- **Current status (2026-12-18):** IMPLEMENTED in the release candidate: same calendar window in up to 6 earlier years, per-season medians and MAD, common-mask change vs each year, Theil–Sen trend only with ≥ 5 seasons. Archive gaps (e.g. tile 43TDH in 2017 and 2022) are reported, not hidden.
- **Update 2026-12-20:** merged to `main` with Phase 2.
- **Remaining work:** links to the Naryn flow analysis; land-cover context; farmer questions (Phase 8 interviews) to decide what to show first.
- **Recommended next steps:** ask pilot farmers which comparison they trust (same field last year vs neighbours).

## Phase 4 — Weather and drought monitoring

- **Objectives:** timely, field-relevant weather and drought signals.
- **Required features (PLANNED):** recent and forecast precipitation and temperature for a field; drought indicators; irrigation-season alerts.
- **Technical dependencies:** candidate public sources such as Open-Meteo weather APIs or ERA5-Land (a "spring water outlook" combining ERA5-Land snow and GloFAS flow was proposed in an earlier site review in December 2026; not started); backend scheduling and caching.
- **Completion criteria:** every alert cites its source and timestamp; thresholds documented in `docs/MATHEMATICS.md`.
- **Current status (2026-12-18):** IMPLEMENTED in the release candidate: Open-Meteo weather (60 past + 7 forecast days), own FAO-56 ET₀ (Example 18 reproduced), 30-day rainfall and climatic-water-balance percentiles vs ERA5 1991–(Y−1) (withheld since 2026-12-22, KNOWN_ISSUES WX-12), SoilGrids soil prior, 7-day root-zone balance with scenarios and irrigation comparison, sensitivity ranking. No alerts or notifications (out of scope). NOT field-validated.
- **Audit 2 (2026-12-18, draft PR):** reviewer fixes, time convention v2, experimental constrained scheduler (off). See REVIEW_HANDOFF Entry 3.
- **Update 2026-12-20:** merged to `main` (PRs #11, #12). The water-balance response is `dala.waterbalance.v2`; the page refuses other versions (`CLAUDE.md`, "Frontend and backend versions").
- **Winter wheat (2026-12-22, PR #36, merged):** stages from temperature are IMPLEMENTED and TESTED in the backend, experimental and off; not offered on the page (KNOWN_ISSUES FA-02).
- **Remaining work:** local parameters, a temperature history and the page for winter wheat; forecast ensembles; the spring water outlook; a field pilot (docs/reports/fieldanalysis/VALIDATION.md §8).
- **Recommended next steps:** run the pilot protocol on 3–5 fields before showing irrigation numbers to farmers as advice.

## Phase 5 — Database and user accounts

- **Objectives:** let a farmer keep fields across devices and share them deliberately.
- **Required features (PROPOSED):** authentication; PostgreSQL/PostGIS storage with row-level security; REST endpoints mapping `LandRepository`; one-time upload of local IndexedDB data; "delete my data".
- **Technical dependencies:** an auth provider; a managed Postgres with PostGIS; FastAPI write endpoints (CORS currently allows GET only); `createHttpRepository()` implementing `LandRepository`.
- **Completion criteria:** a user's data is visible only to that user (tested); local → server migration idempotent; data export and deletion work.
- **Current status (2026-12-18):** IMPLEMENTED behind a development flag on branch `claude/phase5-accounts-*` (draft PR): migrations with row-level security, OIDC token verification, land API, HTTP repository, opt-in copy with backup, cancel, retry and undo. Locally tested on a disposable PostgreSQL/PostGIS. NOT deployable: no provider, database or privacy policy chosen (KNOWN_ISSUES P5-01).
- **Update 2026-12-20:** merged to `main` as PR #13 (2026-12-19), still off by default (`DALA_LAND_SYNC`, `NEXT_PUBLIC_LAND_SYNC` unset). Every `/api/v1/land/*` route answers 503 `sync_unavailable` until it is configured.
- **Remaining work:** choose an identity provider and a managed PostgreSQL with PostGIS; privacy policy and consent text; a deployment test. The "technical dependencies" line above predates the implementation: CORS now allows GET and POST, and the HTTP repository exists.
- **Recommended next steps:** decide whether accounts are needed at all for the pilot, or whether export/import is enough.

## Phase 6 — Multilingual accessibility and distribution

- **Objectives:** usable by Kyrgyz- and Russian-speaking farmers on low-end phones and slow networks.
- **Required features (PLANNED):** Kyrgyz and Russian interface; plain-language help; contrast and keyboard fixes (KNOWN_ISSUES K-07, K-08); lighter `/my-land` (KNOWN_ISSUES K-04: the hidden 3D stage is gone, TESTED; real-phone measurement still PLANNED); possibly offline support.
- **Technical dependencies:** an i18n approach for Next.js; translated copy reviewed by native speakers; Cyrillic map labels (untested, K-15).
- **Completion criteria:** all My Land flows usable in Kyrgyz and Russian; WCAG 2.1 AA checks pass.
- **Current status (2026-12-18):** IMPLEMENTED on draft branch `claude/phase6-i18n-1797612127` for My Land and field analysis: en/ru/ky switcher, typed catalogues, locale numbers and dates, decimal-comma inputs, chart summaries, data saver. Locally tested in Chromium. Russian and Kyrgyz are **unreviewed drafts**.
- **Update 2026-12-20:** merged to `main` as PR #14 (2026-12-19).
- **Remaining work:** native review (P6-01); server sentences as codes (P6-02); rem font sizes (P6-04); Safari, real phones and screen readers (P6-06); other site pages (P6-05); offline support not started.
- **Recommended next steps:** native review of `docs/i18n/GLOSSARY.md`, then a phone session with a grower in Kyrgyz.

## Phase 7 — Machine learning and forecasting

- **Objectives:** forecasts that are calibrated and validated, never presented beyond their skill.
- **Required features (PLANNED):** e.g. crop-condition or water-availability forecasts with backtests and uncertainty.
- **Technical dependencies:** Phases 2–4 data; labelled ground truth from Phase 8.
- **Completion criteria:** out-of-sample backtests published with skill scores; limitations stated in the UI.
- **Current status:** EVALUATION PIPELINE IMPLEMENTED (2026-12-18, branch `claude/phase7-evaluation-1797630000`, draft PR): data audit, leakage-safe splits, baselines, metrics, synthetic pipeline test. **No ground truth, no trained model, no accuracy result.** (Earlier status: NOT STARTED.) 2026-12-19: morning review fixes (evidence status from matched real pairs only; past baselines use values known at the time).
- **Update 2026-12-20:** merged to `main` as PR #16.
- **Remaining work:** collect pilot data (Phase 8); score real forecasts; consider any learned correction only after the baselines are reported on real data; optional hindcast with public in-situ data.
- **Recommended next steps:** run the pilot; then `evaluate.py audit`, then one sealed final evaluation.

## Phase 8 — Real-world agricultural validation

- **Objectives:** confirm with real farmers that boundaries, areas and future analyses match reality and are useful.
- **Required features (PLANNED):** field tests of drawing on a phone; comparison of DALA areas with farmers' known areas or documents; feedback on attributes and wording.
- **Technical dependencies:** none beyond a deployed Phase 1; translation help.
- **Completion criteria:** documented sessions with real farmers; findings recorded without invented quotes or figures.
- **Current status:** PREPARATION IMPLEMENTED (2026-12-18, branch `claude/phase8-pilot-1797620000`, draft PR): protocol, English consent draft, data dictionary, area comparison sheet, feedback questions, capture/store/export/delete tools, prediction snapshots, synthetic dry run. **No field session has been held; no validation exists.** (Earlier note kept: the owner plans interviews with 2–3 Kyrgyz farmers, December 2026 plan.)
- **Update 2026-12-20:** merged to `main` as PR #15.
- **Update 2026-12-20 (plan):** PLANNED. `docs/pilot/PILOT_PLAN.md` sets out one season on 3 fields: measurements, sourced list prices, frequency, proposed success criteria and the owner's steps. Nothing bought, nobody contacted. It found four gaps to close first (KNOWN_ISSUES P7-11, P8-11, P8-12, P8-13). Merged to `main` as PR #23 on 2026-12-20; P7-11 is fixed in #26 and P7-13 in #31 (both merged 2026-12-22). P8-11 and P8-12 are implemented and P8-13 is researched, waiting for a lawyer (2026-12-22, REVIEW_HANDOFF Entry P4).
- **Remaining work:** owner review of the protocol and consent; native-speaker Kyrgyz/Russian consent; choose and calibrate a moisture sensor (optional); run the sessions; record area comparisons and season observations; Phase 7 scoring.
- **Recommended next steps:** after deployment, ask 2–3 farmers to map one field each and compare the area with what they know.

## Engineering follow-ups (added 2026-12-20)

- **IMPLEMENTED and TESTED (PR #28, approved by the owner 2026-12-20, merged 2026-12-22):** the 3D terrain scene and its animation loop no longer run on pages without a stage slot, such as
  My Land (KNOWN_ISSUES T-05). **PLANNED:** measure battery or CPU on a real phone before and after.
- **IMPLEMENTED and TESTED (also PR #28, owner's choice 2026-12-20):** the story page's
  scroll-animation loop stops when the visitor leaves it (KNOWN_ISSUES T-07).
- **PLANNED:** apply the same step limit and page hygiene to the browser suites that are not in CI (`my-land`,
  `i18n`, `a11y`, `stress`) if they are ever added to CI.
