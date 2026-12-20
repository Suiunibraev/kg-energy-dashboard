# Changelog

Append-only. Add new entries at the top; do not rewrite earlier entries (correct them with a new entry).
Dates are commit dates (UTC+8 as recorded by git). Earlier entries are reconstructed from `git log main`
and labelled as such.

## 2026-12-20 · Fixes from the fresh-thread review of PR #32 (at 92523a1)

- **Fixed (M1):** an ERA5 series with impossible radiation or precipitation (wrong units or accumulation) is
  refused; the build compares one point with Open-Meteo's ERA5 and publishes nothing on a mismatch, nor before
  a cross-check has passed once (`crossCheck` in the release manifest).
- **Fixed (m3):** the panel shows the water-balance rank with the compared value, why it is withheld, and an
  ERA5 fallback with its reason, in English, Russian and Kyrgyz (ru/ky drafts). English ordinals ("23rd", not
  "23th").
- **Fixed (m4):** the baseline carries `licence`, `licenceUrl` and (ERA5) `citation`; the panel links the licence.
- **Tests (m2):** the backend refuses to rank the reference year against itself, tested with a tile that covers it.
- **Open (m5, owner):** ruleset on `main`, actions pinned to SHAs (KNOWN_ISSUES WX-09).

## 2026-12-20 · Past-years weather comparison from ERA5 (PR #32, stacked on #29)

- **Added:** `scripts/weather/era5_baseline.py` and the resumable `weather-baseline` workflow, which turn ERA5
  hourly time series (Copernicus Climate Data Store) into daily precipitation and DALA FAO-56 ET₀ for every
  grid point of the ECMWF tile area, 1991 to the last final year, published to the `weather-baseline`
  pre-release; `era5_daily.py` (local days, ET₀, windows) and `providers/era5_store.py` (reader).
- **Changed:** with ECMWF weather, both the rainfall and the water-balance percentiles use the ERA5 tiles; the
  water balance is compared at grid height on both sides (`baseline.cwb30CompareMm`); Open-Meteo's archive is
  the reported fallback (`baseline.fallbackFrom`); `/status` lists the ERA5 and Copernicus DEM providers; the
  source line credits the baseline that was actually used.
- **Status:** IMPLEMENTED and TESTED (unit tests, offline build from SYNTHETIC hourly files). BLOCKED for the
  real build until the owner adds the `CDS_API_KEY` secret. Details: REVIEW_HANDOFF Entry W2.

## 2026-12-20 · Weather from ECMWF open data instead of Open-Meteo (draft, PR #29)

- **Added:** `scripts/weather/ecmwf_ingest.py` and the daily `weather-ingest` workflow, which turn the 12 UTC
  ECMWF IFS open-data run into daily Asia/Bishkek values for Kyrgyzstan and publish 1°×1° tiles to the
  `weather-data` pre-release; `ecmwf_daily.py` (aggregation), `providers/ecmwf_store.py` (reader).
- **Changed:** `/weather` uses the ECMWF tiles first (CC BY 4.0, commercial use allowed) and Open-Meteo only
  as a reported fallback; DALA's own FAO-56 ET₀ (dew point first) feeds CWB30; `/status` reports
  `weatherSource`; the panel's source line shows the response's attribution and model run; privacy text
  names the tile request (en, ru and ky drafts).
- **After the fresh-thread review:** values are adjusted to the field's height (6.5 K/km; Copernicus DEM
  GLO-90 for the height), the publish job runs only the GitHub CLI, the 2-day staleness limit is tested at its
  boundary, and the credit says the ECMWF data were modified.
- **Fixed before release:** a negative difference within GRIB packing resolution made a dry day missing
  (WX-01).
- **Status:** IMPLEMENTED and TESTED (unit tests, a real ingest in the container); not deployed; the
  past-years baseline source awaits the owner (WX-02). Details: REVIEW_HANDOFF Entry W1.

---

## 2026-12-20 · Satellite reads confirmed on production after PR #24 merged

- **Status:** LIVE VERIFIED for one fictional field: `rasterReady` is `true`; `/observations` 200 in 4.0 s,
  `/history` 200 in 12.0 s, page 17 s. Weather still limited by Open-Meteo's shared quota (PROD-02).
- **Recorded:** free weather sources tested as replacements (KNOWN_ISSUES PROD-02). Documents only.
- **Corrected before merge:** the free-source note had been appended to KNOWN_ISSUES DOC-03 (same closing words
  as PROD-02); it is now under PROD-02 and DOC-03 reads as on `main`.

---

## 2026-12-20 · Production check of field analysis; satellite reads fixed in the image (draft, PR #24)

- **Found on production:** every satellite request answered HTTP 500 because `rasterio` could not load
  (`libexpat.so.1` missing from `python:3.12-slim`); weather answered 503 while Open-Meteo's shared free
  quota was spent. Soil and the water balance worked (KNOWN_ISSUES PROD-01 to PROD-03).
- **Fixed:** `backend/Dockerfile` installs `libexpat1` and fails the build if the satellite libraries cannot
  load (`python -m app.fieldanalysis.selfcheck`).
- **Added:** `rasterReady` in `/api/v1/fields/analysis/status`; CI job `backend-image` builds and checks the
  image Render builds.
- **Changed:** a provider 429 with a `Retry-After` over 10 s is not retried.
- **Status:** IMPLEMENTED and TESTED in CI; not deployed. Details: REVIEW_HANDOFF Entry F1.

---

## 2026-12-20 · First pilot plan (documents only, draft)

- **Status:** PLANNED. No grower contacted, nothing bought, no data.
- **Added:** `docs/pilot/PILOT_PLAN.md`: one season on 3 fields, what to measure, list prices with sources,
  sampling frequency, proposed success criteria, owner's steps.
- **Found, not changed:** KNOWN_ISSUES P7-11 (irrigation inside a forecast window is scored as error), P8-11,
  P8-12, P8-13.
- No product code, test or deployment changed. Details: REVIEW_HANDOFF Entry P1.

---

## 2026-12-20 · Browser test in CI: cause of the intermittent Chromium failure fixed (draft, PR #19)

- **Status:** IMPLEMENTED and TESTED on GitHub's hosted runner (12 of 12 runs passed after the fix; 4 of 6 before).
- **Fixed (test harness):** `frontend/e2e/field-analysis.e2e.mjs` renders the phone check at one device pixel per
  CSS pixel, closes the first page before checks 5 and 6, and uses a 60 s step limit. The map is drawn in software
  on the runner, and single steps had been taking 9 to 20 s against a 20 s limit.
- **Added:** `run-smoke.mjs` passes `DEBUG` (for example `pw:api`) to the suite.
- **Found, not changed:** My Land loads the 3D scene invisibly (KNOWN_ISSUES T-05).
- No product code and no assertion changed. Details: REVIEW_HANDOFF Entry T3.

---

## 2026-12-19 · Engineering tooling: project skills, check scripts, browser test in CI (draft, PR #17)

- Eight Claude Code skills in `.claude/skills/` (`dala-audit`, `dala-math`, `dala-test`, `dala-merge-check`,
  `dala-release`, `dala-debug`, `dala-data`, `dala-review`); shared rules in `docs/SKILLS.md`.
- `scripts/dala/`: `irrigation_check.py` (independent irrigation arithmetic), `merge_check.py` (rehearses a
  pull-request merge order in a throwaway worktree; never pushes), `validate_skills.py`.
- `backend/tests/test_dala_tooling.py` (18 tests). `playwright` 1.63.0 pinned as a frontend dev dependency.
- `frontend/e2e/run-smoke.mjs` (`npm run test:e2e:smoke`) and a `browser` CI job (Chromium and WebKit) running
  the field-analysis suite against fixtures. The suite gains a local-only guard (check 7).
- After independent review of `1ce757f`: `merge_check.py` refuses unverifiable `--expect` values (22 regression
  tests); the `dala-test` skill no longer suggests `git checkout` or kill-by-name cleanup; the runner serves
  every browser suite in isolation.
- No product code changed. Report: `docs/reports/tooling-2026-12-19/REPORT.md`.

---

## 2026-12-20 · Target environment revision 2 and session setup (draft, branch `claude/project-thread-dtvg9k`)

- `docs/TARGET_ENVIRONMENT.md`: the owner's intended setup, revised. ChatGPT is no longer the reviewer; a
  fresh review thread replaces it. Staging is the CI browser job plus a Vercel preview. Monitoring and
  PostGIS are deferred with triggers. No automatic model routing. Branch protection is a recommendation
  with conditions. Manual steps for the owner are listed.
- `scripts/dala/bootstrap.sh` prepares a checkout; `scripts/dala/check_environment.py` reports what is
  ready (READY, MISSING, WARNING, SKIPPED). `backend/tests/test_dala_environment.py`, 13 tests.
- `CLAUDE.md`, `docs/SKILLS.md` and the `dala-review` skill say who the independent reviewer is now.
- `.claude/settings.json` turns off the commit trailer, pull request line and session link that Claude Code
  adds (the owner's standing rule). Its effect in a new thread is unverified; it does not remove the footer
  the GitHub connection appends to pull request text.
- `.claude/agents/`: eight role files (backend, frontend, math, data, qa, infra, security, reviewer), added at
  the owner's request. None sets a model or may start further agents; the two review roles have no editing
  tools. `backend/tests/test_dala_agents.py`, 12 tests. Loading by Claude Code is unverified.
- No product code, CI job or browser suite changed. Placed below the PR #17 entry on purpose, to keep
  clear of another open change to this file.

## 2026-12-20 · Known recurring mistakes and a mandatory self-review loop (draft, branch `claude/project-thread-65pexx`, cut from `main` `b40ddbb`)

- `CLAUDE.md`: "Known recurring mistakes" (thirteen, each with what to do instead and a link to the detail) and
  "Self-review loop before every report" (suites, the mistakes list, `dala-review`, the `dala-reviewer`
  pre-check, fix and repeat up to three rounds, confirm on GitHub, report).
- `scripts/dala/check_docs.py`: checks that relative links in Markdown files resolve.
  `backend/tests/test_dala_docs.py` (9 tests) runs it in CI and keeps the two `CLAUDE.md` sections in place.
- `docs/SKILLS.md`, `ARCHITECTURE` §15.6, `TESTING` §1, `HANDOFF`, `KNOWN_ISSUES` DOC-06.
- No product code changed.

## 2026-12-20 · Merge states refreshed after #18, #19 and #20 merged (documents only)

- `HANDOFF` "Current state", `PROJECT_CONTEXT`, `ROADMAP` priorities, `DEVELOPMENT_STATUS` and `docs/README.md`
  no longer call #18 and #19 open (merged as PR #21).
- The entry below was written while #20 was a draft; it merged on 2026-12-20.

## 2026-12-20 · Documentation audit: every document checked against `main` (draft, branch `claude/project-thread-65pexx`)

Documents and `.env.example` only. No product code, test, CI job or deployment changed.

- `README.md`: now describes DALA (site, API, field analysis, tooling, quick start, document map). The
  Streamlit description is kept below it as the legacy section. Removed a stray "PAUSED" first line, the
  note about a `v2-redesign` branch that merged on 2026-12-18, and four links to screenshot files that
  never existed.
- New `docs/README.md`: index of every document, separating current reference from dated records.
- `docs/ARCHITECTURE.md`: system overview, repository layout, backend, deployment, CI, environment
  variables and local development brought up to date; new §15 for field analysis, accounts, languages,
  pilot capture, evaluation and tooling, which the document did not mention.
- `docs/API_REFERENCE.md`: the introduction said the API was GET-only, had no authentication and that the
  field-analysis and account endpoints did not exist. Corrected; all 36 route and method pairs in the
  generated OpenAPI document are described.
- `docs/PROJECT_CONTEXT.md`, `DEVELOPMENT_STATUS.md`, `ROADMAP.md`: said Phases 2–8 were not started or
  still on draft branches. Now state what is on `main`, with a "Next priorities" list in the roadmap.
- `docs/DEPLOYMENT.md`: what was observed live on 2026-12-20, field-analysis hosts, flags that must stay
  unset in production, the state of accounts.
- `docs/TESTING.md`: current suites, counts and skip reasons. `docs/KNOWN_ISSUES.md`: K-19 resolved;
  DOC-01 to DOC-05 added. `docs/HANDOFF.md`: "Current state" section.
- `.env.example`: lists the optional variables the code reads (commented out, no values).
- Headers of `DATA_SOURCES`, `DECISIONS`, `MATHEMATICS`, `VERIFICATION`, `MY_LAND_VERIFICATION` and
  `frontend/README.md` corrected. `CLAUDE.md`: points to the index and names `DEPLOYMENT` and
  `ARCHITECTURE` among the documents to keep current.
- Not changed, with reasons: REVIEW_HANDOFF Entry D1.

## 2026-12-19 · Evaluation: verdict from compared rows, exact 240-hour baseline limit (draft, branch `claude/phase7-evaluation-1797630000`)

- **Status:** IMPLEMENTED and TESTED on generated data; not merged; no ground truth.
- **Fixed:** a report could say "scored" and adequate with nothing compared. The verdict now counts only rows where every model has a prediction, and says "not scored: insufficient data" otherwise.
- **Fixed:** the persistence baseline accepted readings up to 263 hours old; the limit is now exactly 240 hours.
- **Changed (report format):** new keys `comparison`, `pairs_dropped`, `dropped_because`, `issue_dates_common`, `fields_common`, `final_comparison`; `inadequate_because` wording now says "compared".

## 2026-12-19 · Sequential-merge audit and branch conventions (draft, branches #15 and #16)

- **Status:** #15 and #16 refreshed on `main` after #12–#14 merged; remaining merges simulated locally and fully TESTED; not merged; not deployed.
- **Added:** `CLAUDE.md` with conventions for stacked PRs (consolidate, chain, simulate the order, report simulated and GitHub status separately).

## 2026-12-19 · Final pre-merge integration audit of PRs #12–#16 (draft, branch `claude/phase7-evaluation-1797630000`)

- **Status:** all five heads combined locally and TESTED (backend, Streamlit, maths scripts, unit, build, five browser suites); not merged; not deployed. Details and merge order: REVIEW_HANDOFF Entry 14.

## 2026-12-19 · Morning review: honest evidence status and fixed past baselines (draft, branch `claude/phase7-evaluation-1797630000`)

- **Status:** IMPLEMENTED and TESTED on synthetic data; not merged; no ground truth.
- **Fixed:** unmatched or mixed records can no longer mark a report as evidence; synthetic + real together are refused; the data label can no longer be replaced.
- **Fixed:** later corrections no longer change persistence baselines or training data from before they were recorded.
- **Added:** split adequacy, minimum group size 10, leave-one-field-out needs 3 fields; withdrawn participants excluded.
- Tests: 17 new in `tests/test_evaluation_review3.py`; backend 321 passed.

## 2026-12-18 · Phase 7 offline evaluation pipeline (draft, branch `claude/phase7-evaluation-1797630000`)

- **Status:** IMPLEMENTED and TESTED on synthetic data; draft PR; not merged; not deployed. **No ground truth exists; no accuracy result for DALA.** No farmer-facing ML.
- Added `backend/app/evaluation/` (pairs, audit, leakage-safe splits with a sealed final period, persistence/climatology/FAO baselines, bias/MAE/RMSE/coverage), CLI `scripts/evaluation/evaluate.py`, synthetic pipeline test, `docs/evaluation/METHOD.md`, `docs/reports/evaluation/`.
- Tests: backend 203 → 221 (18 new in `tests/test_evaluation.py`).

## 2026-12-19 · Morning review: observation history and withdrawals (draft, branch `claude/phase8-pilot-1797620000`)

- **Status:** IMPLEMENTED and locally TESTED with fictional records; not merged; no field data.
- **Added:** each observation keeps its correction history; views "as known at" any time ignore later corrections.
- **Added:** a consent withdrawal record; withdrawn participants leave every evaluation view.
- **Changed:** corrections can no longer be backdated or follow a retraction.

---

## 2026-12-18 · Phase 8 pilot data capture (draft, branch `claude/phase8-pilot-1797620000`)

- **Status:** IMPLEMENTED and TESTED with fictional data only; draft PR; not merged; not deployed. **Preparation, not field validation.** No grower contacted.
- Added `backend/app/pilot/` (schema `dala.pilot.v1`, units, snapshots, append-only store with corrections, audit, export, deletion, separate contacts file), CLI `scripts/pilot/pilot.py`, synthetic dry run `scripts/pilot/dry_run.py`.
- Added pilot protocol, English consent draft, data dictionary, area comparison sheet and feedback questions in `docs/pilot/`; dry-run report in `docs/reports/pilot/`.
- Tests: backend 172 → 204 (32 new in `tests/test_pilot.py`). Irrigation records must say whether the depth is gross or net (self-review fix).

## 2026-12-19 · Morning review: number entry, Kyrgyz numbers (draft, branch `claude/phase6-i18n-1797612127`)

- **Status:** IMPLEMENTED and locally TESTED (Chromium only); not merged; not deployed; ru/ky drafts pending native review.
- **Fixed:** malformed or ambiguous numbers ("1 2", "1 2,3 4", "1e1") are refused; English "1,234.56" is accepted; values survive reload and language switches unchanged.
- **Fixed:** Kyrgyz analysis sentences show decimal commas in Chromium.
- **Added:** translated per-day delivery table, already-applied line and excluded-event notices (drafts).

---

## 2026-12-18 · Accessibility scan fixes (draft, branch `claude/phase6-i18n-1797612127`)

- **Status:** IMPLEMENTED and locally TESTED (Chromium, axe-core); not merged; not deployed.
- Added `frontend/e2e/a11y.e2e.mjs` (24 states, en/ky desktop, ru phone).
- Fixed: header accessible names that did not match visible text; low-contrast hint text in the analysis panel; two unlabelled date inputs.

## 2026-12-18 · Phase 6 interface languages: English, Russian, Kyrgyz (draft, branch `claude/phase6-i18n-1797612127`)

- **Status:** IMPLEMENTED and locally TESTED (Chromium); draft PR on top of PR #12; not merged; not deployed. Russian and Kyrgyz texts are drafts not reviewed by native speakers.
- **Added:** typed catalogues `frontend/lib/i18n/{en,ru,ky}.ts`, locale store and language picker (persisted on the device, `<html lang>`), locale-aware numbers/units/dates, decimal-comma number inputs, chart text summaries, "Data saver" low-bandwidth option, glossary `docs/i18n/GLOSSARY.md`.
- **Changed:** My Land shows the planting date and timestamps in the interface language ("15 Apr 2026" in English, "15.04.2026" in Kyrgyz); analysis requests now always send `sensitivity`.
- Tests: frontend unit 212 → 241; new e2e `frontend/e2e/i18n.e2e.mjs` (11 checks); existing e2e 22/22 and 6/6.

## 2026-12-19 · Morning review: large account copies (draft, branch `claude/phase5-accounts-1797610894`)

- **Status:** IMPLEMENTED and locally TESTED against a disposable database; not merged; not deployed; sync off by default.
- **Fixed:** every copy and undo request stays within the API's 500-item limit; farms are sent once, before their fields.
- **Fixed:** a retry after a lost response keeps the receipt accurate; an interrupted copy continues from its receipt.
- **Changed:** undo keeps records edited in the account after the copy and farms that still have other fields, and says so (was: refuse the whole undo).

---

## 2026-12-18 · Phase 5 accounts and optional sync (draft, development flag, branch `claude/phase5-accounts-*`)

- **Status:** IMPLEMENTED and locally TESTED on a disposable database; off by default; not deployable (P5-01).
- **Added:** `backend/app/land/` (migrations, runner, OIDC verifier, SQL store), `backend/app/api/land.py`, `backend/requirements-sync.txt`; `frontend/lib/land/storage/http.ts`, `frontend/lib/land/sync/{migration,oidc}.ts`, `frontend/features/my-land/sync/CloudSync.tsx`; `scripts/land/dev_stack.py`.
- **Tests:** `backend/tests/test_land_sync.py` (13, real PostgreSQL 16 + PostGIS 3.4), `lib/land/sync/__tests__` (11 + 2 integration).

## 2026-12-19 · Deployment compatibility of the water balance (draft, branch `claude/fa-audit-fixes-1797608817`)

- **Status:** IMPLEMENTED and TESTED locally (unit, contract, Chromium against main's backend); not merged; not deployed.
- **Fixed:** with the old backend, the water balance now says the service is on a different version instead of "incomplete result"; v1 results are never shown.
- **Added:** `waterBalanceSchema` in `/api/v1/fields/analysis/status`; rollout steps in `docs/DEPLOYMENT.md`.

## 2026-12-19 · Morning review: daily pump limit, excluded events (draft, branch `claude/fa-audit-fixes-1797608817`)

- **Status:** IMPLEMENTED and locally TESTED; not merged; not deployed.
- **Fixed:** the 24-hour pump check now covers all water on a calendar date, including water already recorded that day; refill rules and the experimental optimiser respect it.
- **Fixed:** planned watering after the crop season (or after a missing weather day) is listed as not counted, the comparison is marked incomplete and no single amount is offered.
- **Changed:** the scenario table shows net, gross, volume and pump hours *to add*, with water already applied today on its own line.
- **Fixed:** remaining daily capacity is rounded down when shown.

---

## 2026-12-18 · Boundary-case matrix; implausible soil guard (draft, branch `claude/fa-audit-fixes-1797608817`)

- **Status:** IMPLEMENTED and locally TESTED; not merged; not deployed.
- **Fixed:** a soil profile with almost no plant-available water (θFC − θWP < 0.02 m³/m³, e.g. a typing error) is now flagged and gets no single watering amount (FA-17).
- **Added:** `scripts/fieldanalysis/audit/boundary_matrix.py` (343 API cases, all level pairs of 8 factors, 6 invariants) and its JSON report.

## 2026-12-18 · Mutation check and test gaps (draft, branch `claude/fa-audit-fixes-1797608817`)

- **Status:** tests only; no production code changed. 27 deliberate bugs tried in a disposable copy; 5 real test gaps closed (percentile ties, Theil–Sen outlier, cloud buffer classes, five-season history request here; bias sign in PR #16), 2 equivalent mutants recorded.

## 2026-12-18 · Field analysis audit 2 fixes (draft, branch `claude/fa-audit-fixes-1797608817`)

- **Status:** IMPLEMENTED and locally TESTED; draft PR; not merged; not deployed; not field-validated.
- **Changed:** water-balance time convention (start of today; today + 7 future days); schema `dala.waterbalance.v2`; engine `dala-fa-0.2.0`.
- **Fixed:** every planner and frontend case in the second review (REVIEW_HANDOFF Entry 3 §2): history/projection gaps, future weather rewriting the past, layer overlap/order, root growth across layers, theta below WP, old initialisation, contradictory schedules and caps, refill + rain, sensitivity breaking the base result, lost same-date waterings, 600 ha clamp, missing u₂, rain-fed candidate, hash gaps, calendar bugs, cancellation, malformed responses, storage failures, blocking async endpoints.
- **Added:** delivery feasibility, rain-aware refill benchmark, partial results while running, experimental constrained scheduler (off), independent oracle, 10k Monte Carlo, strategy comparison, performance script.
- **Correction to the Phases 2–4 entry:** the Example 38 gap was attributed to table rounding; a round-and-carry test does not reproduce the table. The largest gap (day 10) comes from the table's full-refill irrigation of 27.46 mm, printed as 27 (KNOWN_ISSUES FA-13, resolved).
- Tests: backend 133 → 172, frontend unit 191 → 212, e2e 6/6 and 22/22.

## 2026-12-18 · DALA Phases 2–4 field analysis (draft, branch `claude/project-thread-1o3852`)

- **Status:** IMPLEMENTED and TESTED as a release candidate; draft PR; not merged; not deployed; not field-validated.
- Added an **Analyze field** action in My Land with an explicit consent dialog. Saving and editing stay on the device.
- Backend `backend/app/fieldanalysis/`: Sentinel-2 L2A NDVI/NDMI with SCL masking, exact pixel–polygon weights and blocking quality gates; same-window history with common-mask change and Theil–Sen trend; Open-Meteo weather with own FAO-56 ET₀; 30-day rainfall percentile vs ERA5; SoilGrids soil prior; 7-day FAO-56 root-zone balance with scenarios, irrigation comparison and sensitivity ranking.
- API `POST /api/v1/fields/analysis/{observations,history,weather,soil,water-balance}`, `GET …/status`.
- Frontend `frontend/lib/land/analysis/` and `frontend/features/my-land/analysis/`; analysis results stored per field in IndexedDB and removed with the field.
- Tests: backend 21 → 81, frontend unit 178 → 191, new Chromium e2e (6 checks). Audits and reports in `docs/reports/fieldanalysis/`.
- Docs: REVIEW_HANDOFF Entry 2, MATHEMATICS §15, KNOWN_ISSUES §4, DECISIONS D-FA-01..08, TESTING, ROADMAP, HANDOFF, API_REFERENCE §6.1, DATA_SOURCES.

## 2026-12-18 · My Land save and restore fixes (draft)

- Keep a moved field safe when the list refresh fails. Retry the refresh without repeating the save.
- Commit a farm and its field together. Check for duplicates inside each import transaction.
- Preview skipped duplicates and preserve farms by default for multi-farm backups. Users can still choose one destination.
- Add regression tests, a WebKit browser option and a Vitest step in frontend CI. See [verification instructions](MY_LAND_VERIFICATION.md).

## 2026-12-18 — Phase 1 "My Land" (branch `feature/my-land`, not merged)

- **Commit:** `8f72ee4` "Add My Land: draw, measure and save farm fields on a satellite map".
- **Follow-up fixes:** second commit on the branch, "Fix review and QA findings in My Land; add the DALA docs set and export script" (see `git log feature/my-land`). Final e2e run 22/22 PASS.
- **Status:** IMPLEMENTED, pending owner acceptance. Not deployed.

### Added
- `/my-land`: a full-screen field-mapping workspace (`frontend/app/my-land/page.tsx`,
  `frontend/features/my-land/`), a "My Land" item in the main navigation, and an "Analyze a field"
  entry point on the Water & Agriculture page.
- Map: MapLibre GL 6 with Terra Draw; EOX Sentinel-2 cloudless 2025 satellite basemap; OpenFreeMap
  liberty standard map; Natural Earth oblast outlines; optional EOX place-label overlay; optional keyed
  high-resolution imagery through `NEXT_PUBLIC_LAND_HIRES_*`.
- Drawing and editing of field boundaries on mouse and touch, with undo/redo and vertex delete.
- Geodesic measurement on WGS 84 (GeographicLib): area in m², ha, km², acres; perimeter; centroid in an
  ellipsoidal equal-area projection (`frontend/lib/land/geometry.ts`).
- Boundary validation (structure, ranges, duplicates, self-intersection, area bounds, vertex limit).
- Browser-local storage in IndexedDB (`dala-my-land` v1) behind a `LandRepository` interface, with an
  in-memory fallback (`frontend/lib/land/storage/`).
- Farm and field management: register, list, details, edit details, edit boundary, delete.
- GeoJSON (RFC 7946) export (`dala.fields.v1`) and import with per-feature rejection reasons.
- Place search (Nominatim, on submit, throttled) and local coordinate parsing.
- Phase 2 interfaces only: `SatelliteObservation`, `VegetationIndex`, `ObservationQuality`,
  `FieldAnalysisService`.
- Tests: vitest suites (161 at `8f72ee4`, 163 after fixes), pyproj fixture generator
  (`tools/land/make_geodesic_fixtures.py`), Playwright end-to-end script `frontend/e2e/my-land.e2e.mjs`.
- Dependencies: maplibre-gl 6.22.0, terra-draw 1.41.0, terra-draw-maplibre-gl-adapter 1.5.0,
  geographiclib-geodesic 2.2.0, idb 8.0.4; dev: vitest 4.1.12, fake-indexeddb 6.2.9, @turf/area and
  @turf/length 7.5.1.
- Documentation: `docs/HANDOFF.md`, `PROJECT_CONTEXT.md`, `DEVELOPMENT_STATUS.md`, `ROADMAP.md`,
  `DECISIONS.md`, `API_REFERENCE.md`, `DATA_SOURCES.md`, `MATHEMATICS.md`, `TESTING.md`,
  `KNOWN_ISSUES.md`, this changelog, `docs/reports/`; `docs/ARCHITECTURE.md` rewritten (v2 content
  preserved in its §14); `scripts/export_project_context.py`; `.gitignore` ignores `exports/`.

### Fixed (working tree, after QA and independent review)
- QA-1: overlay panels, toolbar and mobile sheet were not positioned (CSS layer order).
- QA-2: "Show all of Kyrgyzstan" after a search was mis-framed (panel padding now set once on the MapLibre transform; camera calls add only their own margin).
- Dialog focus trap and stable focus; mobile nav `aria-current`; layers button `aria-expanded`.
- Mobile sheet no longer covers the editing toolbar.
- Panel returns to details if editing ends on the map side or does not start.
- Boundary save writes before ending the edit; edits survive a failed save.
- Compensating rollback for new-farm saves and imports.
- Registration form kept while adjusting the draft boundary.
- Import size check before reading; 5,000-vertex limit.
- Pointer/view updates no longer re-render the whole workspace.
- Persistent-storage request after the first save; Motion follows the reduced-motion setting.
- Privacy copy, required crop choice, EOX licence link, verified labels overlay URL, centred toolbar,
  single WebGL error message, delayed object-URL revoke, filename fallback for non-Latin names,
  crossing-point explanation, single coordinate parser, removal of `@turf/kinks`,
  `vitest.config.mts`.

### Known open issues
See `docs/KNOWN_ISSUES.md` §1.

---

## Earlier milestones (reconstructed from `git log main`)

### 2026-12-18 — Version 2: Next.js + FastAPI (PR #7, merge `1c04758`)
- `d11a443` Add FastAPI backend that serves the existing analysis with source metadata.
- `31d264b` Rebuild the interface as a Next.js app with a 3D terrain story and animated dashboard views.

### 2026-12-18 — Visual refresh (PR #6, merge `ae0e9f8`)
- `1d1f5ba` Calmer, more consistent visual design.
- `32c0bdd` Scroll effects and a reading-progress bar.
- `7509243` Home page opens with a scroll-driven valley scene.

### 2026-12-18 — Restructure (PR #5, merge `3d383d4`)
- `9b85a65` Reorganise the dashboard into four pages with plain-language copy.
- `67db5cf` Start forecasts from the current month instead of the last data year.
- `4f4ccb0` Reword the year-over-year summary.

### 2026-12-18 — Water & Agriculture section (PR #4, merge `f519367`)
- `01cf75f` Naryn river flow and irrigation seasons.

### 2026-11-24 — Maintenance pass (PR #3, merge `84c8d67`) and cleanup
- Validation of regional CSV columns, PDF metadata and smoke test, unit tests for monthly
  disaggregation and forecasting, shared Security Index component maths, policy-threshold-driven gauge
  bands, fixed source URLs; `3b519a8` removed internal working notes.

### 2026-06-21 to 2026-06-23 — Original Streamlit dashboard
- `57de0e5` Initial commit (2026-06-21); uploads of the app, data and `docs/MINISTRY_ONE_PAGER.md`;
  `e8d1891` ministry decision-support layer; `e1a3401` dashboard definitions and policy tests;
  PDF download and summary; `b502479` "energy dashboard"; `284c316` real data; README updates.
