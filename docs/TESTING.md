# Testing

How to test DALA, what the tests cover, and the results observed. Results are copied from actual runs;
nothing is estimated. §1–§3 are the reference (suites, commands, CI); every other section is a dated
record of one piece of work and keeps the branch names and counts of its day.

## ERA5 past-years baseline, follow-up to PR #29 (2026-12-20)

- `backend/tests/test_fa_era5.py`: CSV parsing and refusals (units, columns, two locations), local-day windows
  and missing hours by hand, eq. 7 inversion, one day's ET₀ against a direct `fao56` call, 30-day windows,
  store reader, service paths (ERA5 used, grid-height comparison, fallbacks, bad content), `/status` providers.
- `backend/tests/test_weather_cds_client.py`: the ERA5 builder's submissions, waits and job limits through the real
  Copernicus client with a fake transport and clock (SYNTHETIC, nothing is sent). Needs
  `scripts/weather/requirements-era5.txt` (Python 3.12) and is skipped without it; CI runs it in its own environment.
- `backend/tests/test_weather_baseline.py`: offline build of one tile from SYNTHETIC hourly CSV files, resume,
  time budget, refusals, workflow permissions. No test downloads from the CDS; a real build needs
  `CDSAPI_KEY` (`python scripts/weather/era5_baseline.py --out /tmp/b --tiles n42e074 --years 2020-2020`).
- After the fresh-thread review of 92523a1: plausibility refusals and the cross-check (stubbed Open-Meteo
  answers, SYNTHETIC) in the two files above; `frontend/lib/land/analysis/__tests__/baseline-display.test.ts`
  (rank, reasons and fallback lines in en/ru/ky, English ordinals); `frontend/e2e/field-analysis.e2e.mjs`
  check 8 (a SYNTHETIC ERA5 baseline patched into the fixture backend's answer shows the rank and a licence link).

## Live-test fixes, Entry L1 (2026-12-22)

- `backend/tests/test_fa_pass_search.py`: synthetic passes with chosen cloud, tile and read failures: the older clear image is found,
  "none" only when all were judged, limits at and beyond their boundary, an outage, the time limit, overlapping tiles, history counts. No network.
- `test_schema_contract.py::test_form_limits_match_the_api` reads `INPUT_LIMITS` from the page's source and posts each
  limit, and values outside it, to `/water-balance`. `test_reporting.py` covers the scenario text, `test_api.py` and `tests/test_app_monthly.py` (runs the Streamlit page) the 12-month peaks.
- `frontend/lib/land/analysis/__tests__/live-findings.test.ts` and `frontend/lib/declutter.test.ts`: messages in three languages, input
  limits, label choice.
- Browser: `field-analysis.e2e.mjs` checks 6 (credits, opaque sheet), 9 (wrong values, slow storage) 10 (storage that never answers) and 11, 12, 14 and 15 (slow storage), `stage.e2e.mjs` check 9 (short windows, map
  labels, Water page), `a11y.e2e.mjs` one more state (a marked wrong value).

## My Land open issues, Entry K1 (2026-12-22)

`my-land.e2e.mjs` gained checks 21–31, one context each, so `ONLY=21,…,31` runs them alone: keyboard drawing and focus
outline, contrast, camera under reduced motion (with a full-motion control), refused point, two tabs, unsaved edits
(desktop and phone), a typed watering after reload, and an offline run. Not covered: screen readers, physical phones.
Unit tests: `lib/land/changes.test.ts`, `lib/land/analysis/__tests__/keep-saved.test.ts` and `saved-inputs.test.ts`.

## ECMWF weather, PR #29 (2026-12-20)

- `backend/tests/test_fa_ecmwf.py`: windows, hand-calculated daily values at leads 6, 126 and 150 h, packing
  tolerance (regression WX-01), snow cap, missing fields, tile addressing, service path with SYNTHETIC tiles,
  fallback reasons, status field, store host and name checks.
- `backend/tests/test_weather_ingest.py`: GRIB cropping on a synthetic global field (needs eccodes; CI installs
  it), packing step, merge rules, an offline two-day run with backfill, CLI refusals, workflow guards.
- Real data: `python scripts/weather/ecmwf_ingest.py --out /tmp/x --backfill-days 62` (needs network to
  `storage.googleapis.com`). Results in REVIEW_HANDOFF Entry W1.
- Browser suites still use recorded Open-Meteo responses (KNOWN_ISSUES WX-04).

## Request limits (2026-12-22)

`backend/tests/test_request_limits.py`: body size with and without a declared length, at and around the limit, on several
routes; record caps at the limit and one above; the gates (running, waiting, refused, timed out, cancelled, new event
loop); `/health` and a page that uses worker threads answer while the satellite and lookup gates are full. Synthetic
input, no network. Not covered: the hosting provider's own proxy, and a load test on the deployed server.

## Production check and image fix, PR #24 (2026-12-20)

On `cd58552` (local container; the page is identical to `main` `b40ddbb`): backend 422 passed, 1 skipped
(13 new: `test_fa_selfcheck.py` 7, `test_fa_http_retry.py` 6); shared analytics 29 passed; frontend unit 288
passed, 3 skipped; lint, type check and production build clean. Browser suites (Chromium, fixture backend):
field-analysis 7/7, a11y all pass, stress pass, my-land 22/22 (`QA_NO_SHIM=1`), field-analysis on Playwright WebKit 7/7; i18n
11/12 on the first run (check 6b, T-06) and 12/12 on a rerun of the same build. CI on `350499c` and `cd58552`:
all jobs green (field-analysis on Chromium and Playwright WebKit among them), including the new `backend-image` (red on `ee89aae`, before the fix, as intended). Production
requests and the page run are in REVIEW_HANDOFF Entry F1.

## Backend memory and repeated work (2026-12-22)

`cd backend && python -m pytest -q tests/test_fa_overlap_weights.py tests/test_response_cache.py` (synthetic shapes and a
stub application, no network). The first compares every pixel weight with an all-pixels reference written in the test, on
random, thin, holed, grid-aligned and partly outside shapes. The second covers the time limit at its boundary, a
dataset reload, errors, size limits and the routes that are never kept. The effect of the allocator setting on memory
is not a unit test: only its presence in `backend/Dockerfile` is.

## Independent mathematics verification (2026-12-20)

`python scripts/fieldanalysis/independent/verify.py --out docs/reports/math-verification-2026-12-20` → 278 checks,
0 failed (3 000 random balance sequences, 86 400-step Ra integration). `cd backend && python -m pytest -q
tests/test_fa_math_verification.py` → 16 passed (14 fail with `b40ddbb`'s `fao56.py` and `waterbalance.py`). Full results of the
suites on the PR head are in REVIEW_HANDOFF Entry M1.

## Farmer app (2026-12-22)

`npm run build:farmer-app && npm run test:e2e:farmer-app` in `frontend/` (`BROWSER=webkit` for WebKit). It serves
`farmer-app/out` on loopback and refuses every other address. Its eight checks: a fictional field can be added and the map
draws it, also when the script-visible origin is replaced by the app's; it is still there after reopening; no website page is linked; the import, delete, analysis and consent dialogs stay
clear of emulated phone bars, upright and sideways (Chromium only); nothing goes to DALA until the farmer agrees, and the field's name is not sent;
a watering typed offline is kept, and an offline analysis does not replace the saved result (a synthetic one);
an export reaches a stand-in for the phone's share window, is reported as done only when it is, and a double tap opens one window;
every file the page asks for is in the package. The server sends `.mjs` files without a script type, as Capacitor may.
It runs in the CI browser job. With the map's worker file removed it fails on both engines.

Results on `edc55ab`, which contains #43, #41 and #47 (`b01b78d`):

| Suite | Result |
| --- | --- |
| Backend | 1204 passed, 6 skipped |
| Shared analytics | 39 passed |
| Frontend unit, lint, type check, website build | 447 passed, 3 skipped; clean |
| Website: My Land | 46/46 on Chromium |
| Website: field analysis | 15/15 on Chromium and on Playwright WebKit |
| Website: stage, accessibility, i18n | pass on Chromium |
| Farmer app files | 8/8 on Chromium and on Playwright WebKit |

Not run: anything in Xcode or on a phone; drawing a field by touch in the packaged files (they are imported here); the
stress suite.

## PR #16 review round 2 (2026-12-19)

`cd backend && python -m pytest -q tests/test_evaluation_review4.py` → 20 passed (16 failed on `5377419`). Evaluation
and pilot suites together 96 passed; full backend 359. Synthetic benchmark regenerated: values unchanged, keys
added. Frontend suites not rerun (no frontend change). Report: `docs/reports/pr16-review-2026-12-19/REPORT.md`.

## Winter wheat stages (2026-12-22)

- `backend/tests/test_fa_winter_wheat.py`: each response at and beside its limits, a hand-calculated season (SYNTHETIC
  constant temperature), dates against PCSE's for 7 place-seasons and 3 sets, the six-day rule, Kc by hand from PCSE's DVS,
  no balance across the winter, forecast temperatures cannot change the current state, missing days, flag off by default,
  and the pre-check findings and the fresh-thread review (of its 127 tests, 11 failed on `bbbffa4`, 14 on `d6d27db`, 2 on `b05035e` and 6 on `f6356aa`;
  REVIEW_HANDOFF WW1).
- Fixtures: `winter_wheat_temperature.json` (Open-Meteo's default model mix at three public places, not ERA5), `winter_wheat_extremes.json`
  (ERA5 at Sary-Tash and Batken) and `winter_wheat_pcse.json` (written by
  `scripts/fieldanalysis/independent/pcse_phenology.py`, which needs `pip install pcse==6.1.1` in its own environment).
- Not covered: any real flowering date, the page (it does not offer winter wheat).

## Irrigation after a forecast (P7-11, 2026-12-20)

`cd backend && python -m pytest -q tests/test_evaluation.py -k irrigation` → 5 passed; with
`backend/app/evaluation/dataset.py` reverted to `c10851d`, 4 of the 5 fail (the retraction test passes on both,
because without the fix nothing is excluded). Full backend 414 passed, 1 skipped (psycopg not installed);
root `python -m pytest -q tests` 29 passed. `ruff check backend/app/evaluation backend/tests/test_evaluation.py`
reports the same 14 findings before and after (none new; ruff is not part of CI). Frontend suites not run (no
frontend change).

## Ranges for the watering date and amount (2026-12-22)

`cd backend && python -m pytest -q tests/test_fa_ranges.py` (engine, verdict limits, API) and
`cd frontend && npx vitest run lib/land/analysis/__tests__/ranges.test.ts` (request, fallback, wording in three languages).
Browser: check 13 of `field-analysis.e2e.mjs` compares the page with the backend's own answer and plays an old backend.
`scripts/fieldanalysis/forecast_misses.py` rebuilds the rain table (downloads about 0.5 GB). Results: REVIEW_HANDOFF Entry U1.

## Fresh-thread review of #31 at `4211255` (P7-13, 2026-12-20)

`cd backend && python -m pytest -q tests/test_evaluation.py -k review31` → 5 passed; with `dataset.py` from
`4211255`, 4 fail (the reviewer's three cases, extended with the tolerance boundary and the gross conversion; the
same-day sum test passes on both). Six earlier tests were updated because the rule they described changed
(store-time fallback replaced, depths now compared); whole file on `4211255`'s `dataset.py`: 8 failed, 34 passed.
Full backend 457 passed, 1 skipped; root 29 passed; `check_docs.py` 0 broken links; `validate_skills.py` 0
problems; synthetic benchmark identical to the committed file; ruff count unchanged. Frontend not run (no
frontend change).

## Second fresh-thread review, of `a973889` (P7-13, 2026-12-20)

`cd backend && python -m pytest -q tests/test_evaluation.py -k review` → 8 passed; with `dataset.py` from
`d0a0484`, 6 fail (5 new tests and the changed M1 test). After the pre-check review of `e6339dc`:
`-k precheck` → 5 passed; all 5 fail with `dataset.py` from `e6339dc`. Full backend 431 passed, 1 skipped (psycopg not
installed); root 29 passed; `check_docs.py` 0 broken links in 64 files; ruff findings unchanged at 14.
Synthetic benchmark values unchanged (one audit key added). Frontend not run (no frontend change).

## Fresh-thread review of `eb1dff1` (P7-11, 2026-12-20)

`cd backend && python -m pytest -q tests/test_evaluation.py -k review` → 3 passed; all 3 fail on `eb1dff1`
(M1 late-entered irrigation, M2 re-dated duration, Low 1 synthetic irrigation). Evaluation and pilot suites
together 104 passed. Full backend and root results are in REVIEW_HANDOFF Entry P2.

## Past-years comparison withheld, WX-12 (2026-12-22)

- `backend/tests/test_fa_rank_withheld.py` (SYNTHETIC): no rank, notice or baseline request for ECMWF or Open-Meteo rain
  against ERA5; an incomplete window keeps its own state; a listed pair is ranked and marked; listing the ERA5
  tiles does not allow the Open-Meteo archive, nor the reverse. `test_fa_era5.py` declares
  the pairs comparable so the ranking code stays tested.
- `frontend/lib/land/analysis/__tests__/baseline-display.test.ts`: reason shown and rank and notice hidden for the new
  response, an older backend's and a saved result, in en/ru/ky. `field-analysis.e2e.mjs` check 2 checks the page.

## Session setup and readiness report (2026-12-20)

`bash scripts/dala/bootstrap.sh` then `python scripts/dala/check_environment.py [--quick] [--network]`.
`cd backend && python -m pytest -q tests/test_dala_environment.py` → 13 passed. On `a989436` (PR #17 head
`1f22482` merged with main `d0f6c82`, plus this change): backend 397 passed, 1 skipped; root 29 passed;
vitest 288 passed, 3 skipped; eslint, `tsc --noEmit` and build clean; `field-analysis` through the runner 7/7
in Chromium and 7/7 in Playwright WebKit on Linux (fixtures; not Safari). `a11y`, `i18n`, `stress` and
`my-land` were not rerun: no frontend or backend product file changed.

## Public name "by DALA" (branch `claude/project-thread-io66sq`, 2026-12-20)

Run on the branch head, bootstrap report 8 ready, 0 missing.

- Regression tests written first and seen failing: `frontend/lib/brand.test.ts` (wording, and that the layout,
  header and home page read it from `lib/brand` instead of repeating it) and `backend/tests/test_brand.py`
  (API and OpenAPI title).
- Frontend: `npm test` 290 passed, 3 skipped (14 files); `npm run typecheck`, `npm run lint`, `npm run build` clean.
- Backend: `python -m pytest -q` in `backend/` 410 passed, 1 skipped. Streamlit tests: `python -m pytest tests -q`
  29 passed.
- Browser, local production build, no backend: Chromium and Playwright WebKit (not Safari) at 1440×900 and
  390×844 read the titles of `/`, `/water` and `/my-land`, the `application-name` tag, the logo link's
  accessible name and visible text, and checked for horizontal overflow (none). On the phone width the logo text
  is hidden as before, so "by DALA" shows there in the headline and browser title only.
- `npm run test:e2e:smoke` (field-analysis suite, Chromium, fixtures): 7/7 passed.
- Not run: the full my-land and i18n browser suites (no code they cover changed), the Streamlit app in a browser,
  any deployed environment.
- After the pre-check review (REVIEW_HANDOFF Entry B1, "Pre-check findings"): the frontend name test now
  requires each surface to use the bylined wording and was seen failing (2 of 5) on a copy with the byline removed
  from the header, logo label and browser title; a backend test now covers the Streamlit titles and failed when
  the sidebar byline was removed. Re-run: `npm test` 293 passed, 3 skipped (14 files); type check and lint clean;
  backend 411 passed, 1 skipped; Streamlit tests 29 passed; `validate_skills.py` 0 problems. Build and browser
  checks not re-run (only tests and documents changed).
- After merging `main` `135eebf` (#22, #23) into the branch and adding the logo-label comma: `npm test` 293 passed,
  3 skipped; type check, lint and build clean; backend 420 passed, 1 skipped; Streamlit tests 29 passed;
  `check_docs.py` 64 files, 0 broken links; `validate_skills.py` 0 problems. Browser, Chromium, fixtures:
  field-analysis smoke 7/7; `SMOKE_SUITE=i18n.e2e.mjs` 12/12 in one run (check 6b passed; it is intermittent,
  KNOWN_ISSUES T-06). Not run: my-land suite, WebKit locally, any deployed environment.

## No dry or wet labels on modelled flow (HY-01, 2026-12-22)

`backend/tests/test_flow_claims.py` (API text, deprecated fields, downloads), `tests/test_flow_claims.py` (renders three
Streamlit pages offline and reads their text) and `frontend/lib/flow.test.ts` (chart options with old and new API
payloads, and a scan of the page source for the old wording) and `frontend/features/flowClaims.test.ts` (added after the
pre-check: titles, readings, downloads, colours, and the warning on each page). Page and API versions were also crossed in Chromium
(`docs/DEPLOYMENT.md`). Results on the head commit: REVIEW_HANDOFF Entry H1.

## Sequential-merge simulation, #15 then #16 (2026-12-19)

`git checkout -B sim origin/main && git merge --no-ff <#15 head> && git merge --no-ff <#16 head>` (local only):
both clean, tree identical to the #16 head. Complete suite on it: backend 339, root 29, maths scripts unchanged,
vitest 288 (+3 skipped), tsc/eslint/build clean, my-land 22/22, field-analysis 6/6, i18n 12/12, a11y 0 serious,
stress PASS. Details: REVIEW_HANDOFF Entry 15.

## Browser suites wait for hydration (T-08, 2026-12-20)

`frontend/e2e/lib/choose-file.mjs` is how a suite chooses a file: it waits for hydration first. On branch
`claude/project-thread-93x9ja` (local container, Chromium, fixture backend): field-analysis 7/7; with
`E2E_SLOW_JS_MS=1500` 7/7, and 0/7 with the old `setInputFiles` line (checks 1 to 4 fail with the messages of CI
job 156264673630; an artificial delay, not a measurement on the runner); Playwright WebKit 7/7; a11y, stress pass; i18n 12/12 in one run; my-land 22/22 (`QA_NO_SHIM=1`). After the pre-check review: unit tests 297 passed, 3 skipped (9 new in
`lib/e2eChooseFile.test.ts`; one fails when a suite contains a raw `setInputFiles`), lint and type check clean,
field-analysis 7/7 and 7/7 slowed again. Backend not rerun locally (no backend file changed); CI runs it. Details: REVIEW_HANDOFF Entry T4.

## Final integration audit, PRs #12–#16 (2026-12-19)

Combined tree: backend 339, root 29, vitest 288 (+3 skipped), tsc/eslint/build clean, my-land 22/22,
field-analysis 6/6, i18n 12/12, a11y 0 serious (27 states), stress PASS; reviewer cases identical, maths audit
15/15, strategies and boundary matrix byte-identical. main's own e2e on the combined build: 2 intended text
changes only. Full table: REVIEW_HANDOFF Entry 14.

## Phase 7 evaluation pipeline (branch `claude/phase7-evaluation-1797630000`, 2026-12-18)

| Suite | Command | Result |
| --- | --- | --- |
| Evaluation unit tests (19) | `cd backend && python -m pytest -q tests/test_evaluation.py` | 19 passed (incl. bias-sign test added after the mutation check) |
| Full backend | `cd backend && python -m pytest -q` | 222 passed (after merging the Phase 8 gross/net fix) |
| Quantile vs numpy (500 random cases) | ad-hoc check | all equal to 1e-12 |
| Synthetic pipeline test | `python scripts/evaluation/evaluate.py synthetic` | injected bias recovered within sampling noise (README in `docs/reports/evaluation/`) |
| Audit on the Phase 8 dry-run store | `evaluate.py audit --store …` | 2 synthetic pairs; not evidence ready (3 reasons listed) |

Covered: target formula, comparison-date rule incl. UTC input, lead window, persistence information
cut-off, uncalibrated exclusion, purging, sealed final, leave-one-field-out, integrity check catching
4 kinds of leak, training-only climatology, common-pair scoring, coverage, open-once seal, empty data,
hindcast labelling, synthetic recovery for two seeds.

## Morning review fixes, PR #16 (2026-12-19)

`cd backend && python -m pytest -q tests/test_evaluation_review3.py tests/test_evaluation.py` → all passed (17 new).
On `c0cff2a` the new file fails at import (`EvidenceError` missing). Full backend 321 passed after merging the
corrected #15. Synthetic report regenerated: metric values unchanged.

## Morning review fixes, PR #15 (2026-12-19)

`cd backend && python -m pytest -q tests/test_pilot_versions.py tests/test_pilot.py` → 40 passed. Full backend
285 passed. `python scripts/pilot/dry_run.py` → 28 steps, 13 refused (unchanged).

## Phase 8 pilot capture (branch `claude/phase8-pilot-1797620000`, 2026-12-18)

| Suite | Command | Result |
| --- | --- | --- |
| Pilot unit tests (32) | `cd backend && python -m pytest -q tests/test_pilot.py` | 32 passed |
| Full backend | `cd backend && python -m pytest -q` | 204 passed |
| Synthetic dry run | `python scripts/pilot/dry_run.py` | 28 steps, 14 added, 13 refused as intended, 1 repeat |
| CLI smoke | `python scripts/pilot/pilot.py audit --store /tmp/emptystore` | empty audit JSON |

Covered: unit conversion and refusal of unknown units; wrong units, missing values, naive timestamps;
repeats and conflicting repeats; possible-duplicate and late-entry warnings; consent gating and withdrawal;
synthetic/real separation; corrections and retractions; late-snapshot refusal; snapshot hashing and
forbidden keys; export without contacts; deletion completeness; contact-like free text.
Not covered: any real data (none exists); concurrent writers; encrypted storage.

## Morning review fixes, PR #14 (2026-12-19)

`cd frontend && npx vitest run` → 264 passed (`lib/i18n/__tests__/numbers.test.ts` new). Browser, Chromium
1243 headless, fixture backend + `next start -p 3200`: `node e2e/i18n.e2e.mjs` 12/12 (check 6b: entry, paste,
reload, language switch, Kyrgyz decimal commas; screenshot `docs/screenshots/phase6/ky-delivery-table.png`);
`node e2e/a11y.e2e.mjs` 27 states, 0 serious/critical. Not run: WebKit (browser not installable here), real
phones, screen readers.

## Morning review fixes, PR #13 (2026-12-19)

`cd frontend && npx vitest run lib/land/sync` → 20 passed, 2 integration skipped (10 of the new cases failed on
`f9fa0e1`). With the disposable stack: `python scripts/land/dev_stack.py --port 8010 --tokens /tmp/dala-land-tokens.json &`
then `LAND_IT_TOKENS=/tmp/dala-land-tokens.json npx vitest run lib/land/sync` → 23 passed (1,001 farms + 250 fields).
`cd backend && python -m pytest -q tests/test_land_sync.py` → 15 passed (PostgreSQL 16 + PostGIS 3 local).

## Phase 5 accounts and sync (branch `claude/phase5-accounts-*`, 2026-12-18)

Needs PostgreSQL 16 and PostGIS 3 binaries locally (`apt-get install postgresql-16 postgresql-16-postgis-3`;
the PostgreSQL minor version must match the one PostGIS was built for). Tests skip with a reason when absent.

| Suite | Command | Result |
| --- | --- | --- |
| Real-database API + policy tests | `cd backend && pip install -r requirements-sync.txt && python -m pytest -q tests/test_land_sync.py` | 13 passed |
| Browser library unit tests | `cd frontend && npx vitest run lib/land/sync` | 11 passed, 2 integration skipped |
| Browser library against a live disposable stack | `python scripts/land/dev_stack.py --port 8010 &` then `LAND_IT_TOKENS=/tmp/dala-land-tokens.json npx vitest run lib/land/sync` | 13 passed |
| Flag off | full vitest, build, both e2e suites | unchanged (223 vitest, 6/6, 22/22) |
| Flag on, no provider | `NEXT_PUBLIC_LAND_SYNC=1 npm run build`, open Cloud sync | dialog says unavailable (screenshot `docs/screenshots/phase5/cloud-sync-fail-closed.png`) |

Not tested: a real identity provider, a hosted database, connection pooling, concurrent writers beyond
the 412 precondition, WebKit.

## Deployment compatibility, PR #12 (2026-12-19)

`cd backend && python -m pytest -q tests/test_schema_contract.py` → 3 passed; full backend 248. vitest 224 (4 new
"response version" tests in `audit2.test.ts`). Cross-version browser runs: start main's fixture backend from a
worktree of `aec9887` on port 8001, build this frontend with `BACKEND_URL=http://127.0.0.1:8001`, run
`node e2e/field-analysis.e2e.mjs` → 5/6 (only the water-balance content check fails, by design; the section
shows the version message). Main's frontend built with `BACKEND_URL` pointing at this backend → main's
field-analysis e2e 6/6.

## Morning review fixes, PR #12 (2026-12-19)

`cd backend && python -m pytest -q tests/test_fa_review3.py` → 59 passed (32 failed on the reviewed head
`520090b`). Full backend 245 passed; vitest 220 passed (`review3.test.ts` 6); tsc and eslint clean.
`python scripts/fieldanalysis/reviewer_cases.py --json /tmp/x.json` → identical to `reviewer_cases_after.json`
(21 cases). `run_audit.py` 15/15 PASS; `compare_strategies.py` values unchanged; `boundary_matrix.py` 0
invariant failures. Browser suites on all five branches merged locally: see the Phase 7 branch TESTING entry
of the same date.

## Stress sequence (2026-12-18)

`node frontend/e2e/stress.e2e.mjs` (fixture backend + `next start`; `STEPS`, `SEED`). 30 seeded steps of
analyze, cancel, close mid-run, switch field mid-run, double-click send and reload on 3 fictional fields, with
random 150–1350 ms server delays. Run on all five PRs merged locally: PASS. 17 water-balance requests, no
duplicate run from double-clicks, 3 stored analyses (one per field, each with its own crop), no request left
running after close, no page errors, JS heap after GC 17.5 → 21.1 MB. Bounded run only; not a soak test.

## Boundary-case matrix (2026-12-18)

`python scripts/fieldanalysis/audit/boundary_matrix.py` → 343 cases, 0 invariant failures (exits 1 on any).
With the FA-17 fix stashed it reports I6 failures, so the check detects the bug it was added for.

## Mutation check (2026-12-18)

See `docs/reports/fieldanalysis/audit2/MUTATION.md`. New tests on this branch: `backend/tests/test_fa_mutation_gaps.py`
(13 passed) and vitest `asks for five earlier seasons…` in `audit2.test.ts`. Backend on this branch: 185 passed.

## Field analysis audit 2 (branch `claude/fa-audit-fixes-1797608817`, 2026-12-18)

Container, Linux, Python 3.13.18, Node 22.23.5, Chromium from Playwright. Full commands in
`docs/REVIEW_HANDOFF.md` Entry 3 §3.

| Suite | Result |
| --- | --- |
| Repo pytest (`python -m pytest -q`, includes backend) | 201 passed |
| Backend pytest | 172 passed (new: `test_fa_audit2.py` 52 cases incl. parametrised, `test_fa_scheduler.py` 39) |
| Frontend vitest | 212 passed (new: `lib/land/analysis/__tests__/audit2.test.ts` 21) |
| Typecheck, lint, build | clean, clean, success |
| Analysis e2e (fixtures) | 6/6; now also checks forecastDays = 8, u₂ in the request and the time-convention text |
| Phase 1 e2e | 22/22 |
| Reviewer cases, oracle audit, Monte Carlo, strategies, perf | scripts in `scripts/fieldanalysis/`, outputs in `docs/reports/fieldanalysis/audit2/` |
| WebKit / Safari / physical iPhone | NOT RUN |

## Field analysis (Phases 2–4, branch `claude/project-thread-1o3852`, 2026-12-18)

Results below are from runs in the development container (Linux, Python 3.11, Node 22, Chromium from
Playwright). Nothing estimated. Full context: `docs/REVIEW_HANDOFF.md` Entry 2.

| Suite | Command | Result | Network |
| --- | --- | --- | --- |
| Backend pytest (all) | `cd backend && python -m pytest -q` | 81 passed (21 before) | none (fixtures, synthetic scenes) |
| Field-analysis subsets | `python -m pytest -q tests/test_fa_fao56.py` (13), `test_fa_indices.py` (9), `test_fa_service.py` (24), `test_fa_audit.py` (2), `test_fa_stress.py` (12; 3000 + 300 seeded cases) | all pass | none |
| Repo pytest | `python -m pytest -q` at repo root | 110 passed | World Bank blocked → packaged fallback; needs `plotly` installed |
| Frontend unit | `cd frontend && npm ci && npx vitest run` | 191 passed (178 before; 13 in `lib/land/analysis/__tests__/analysis.test.ts`) | none |
| Typecheck / lint / build | `npx tsc --noEmit`, `npm run lint`, `npm run build` | clean / clean / success | none |
| Analysis e2e | see below | 6/6 passed (Chromium desktop 1440×900 + Pixel 7 emulation) | none (fixture backend, stubbed map) |
| Phase 1 e2e | `QA_NO_SHIM=1 node frontend/e2e/my-land.e2e.mjs` | 22/22 passed | stubbed providers |
| WebKit | `BROWSER=webkit node frontend/e2e/field-analysis.e2e.mjs` | NOT RUN: WebKit download host blocked | — |
| Spatial audit | `python scripts/fieldanalysis/spatial_audit.py` (`--fetch` to re-read live) | matches `docs/reports/fieldanalysis/spatial_audit.json` | none / S3 with `--fetch` |
| Gate sensitivity | `python scripts/fieldanalysis/gate_sensitivity.py` | `gate_sensitivity.json/.svg` | none (stored windows) |
| Uncertainty | `python scripts/fieldanalysis/uncertainty.py [N]` | `uncertainty.json` | none |

Analysis e2e:

```bash
python scripts/fieldanalysis/fixture_backend.py --port 8000 &     # real API, recorded/synthetic providers
cd frontend && npm run build && npx next start -p 3200 &
node e2e/field-analysis.e2e.mjs                                    # screenshots → docs/screenshots/field-analysis/
```

The browser clock is frozen at 2025-08-16 (Asia/Bishkek) to line up with the recorded ERA5 weather.
Satellite values in these runs are synthetic (scene ids start with `SYN`). Kill `next-server` before a
rebuild (`pkill -f next-server`).

What the e2e checks: declining consent sends nothing; an accepted run sends only the selected field
(no names, notes, ids; neighbour coordinates absent; weather point rounded to 0.01°); all five sections
render with sources and units; results persist across reload and are hidden when an input changes;
deleting the field removes its stored analysis; a full API outage shows reasons and leaves the field
editable; no horizontal overflow on a phone.

Not verified by any automated test: live Open-Meteo/SoilGrids/STAC calls from the backend (blocked in
the container; captured live in the owner's browser as fixtures), deployed timing on Vercel/Render,
Safari/WebKit, physical phones, agreement with field measurements.

## Follow-up checks for `fix/my-land-safe-imports`

Use [the verification prompt](MY_LAND_VERIFICATION.md) for the current acceptance cases. The suite counts and observed results below refer to the original feature branch. The follow-up adds repository tests for both storage implementations, duplicate preview and a fresh-profile multi-farm restore.

## 1. Test suites

### Current suites (2026-12-20, `89292ad`: pull request #18's head, which contains `main` `e49a6f6`)

| Suite | Command | Result | Inputs |
| --- | --- | --- | --- |
| Backend (20 files) | `cd backend && python -m pytest -q` | 409 passed, 1 skipped | offline: recorded and synthetic fixtures, FastAPI TestClient |
| Shared analytics (4 files) | `python -m pytest -q tests` | 29 passed | makes live calls to OWID and World Bank and falls back when blocked |
| Frontend unit (13 files) | `cd frontend && npm test` | 288 passed, 3 skipped | none |
| Type check, lint, build | `npm run typecheck`, `npm run lint`, `npm run build` | not rerun for this documents-only change; they run in CI | — |
| Browser suites | `npm run test:e2e:smoke` with `SMOKE_SUITE=<file>` (§3) | not rerun for this change; last full run on `d0a575e`: field-analysis 7/7 (Chromium and WebKit), a11y 27 states with 0 serious or critical, i18n 12/12, stress PASS, my-land 22/22 | fixture backend, stubbed map tiles and search |

Skipped tests: `backend/tests/test_land_sync.py` needs `backend/requirements-sync.txt` and a disposable
PostgreSQL with PostGIS (`scripts/land/dev_stack.py`); three tests in
`frontend/lib/land/sync/__tests__/migration.test.ts` need `LAND_IT_TOKENS` from that same stack. A skip
is not a pass: the account store is untested in any run that shows these skips.

| Backend file (`backend/tests/`) | Tests | Covers |
| --- | --- | --- |
| `test_api.py` | 21 | national analytics endpoints, parity with the legacy functions, errors, exports |
| `test_fa_fao56.py`, `test_fa_indices.py`, `test_fa_service.py`, `test_fa_scheduler.py` | 13, 9, 24, 39 | FAO-56 known answers, index and mask arithmetic, the field-analysis API, the experimental scheduler |
| `test_fa_audit.py`, `test_fa_audit2.py`, `test_fa_review3.py`, `test_fa_mutation_gaps.py`, `test_fa_stress.py` | 2, 53, 59, 13, 12 | regression tests from the audits and reviews, mutation gaps, stress |
| `test_schema_contract.py` | 3 | `PLAN_SCHEMA` equals the frontend's `BALANCE_SCHEMA` |
| `test_land_sync.py` | skipped without PostgreSQL | account store, row-level security |
| `test_pilot.py`, `test_pilot_versions.py` | 32, 8 | pilot records, store, export, deletion, correction history |
| `test_pilot_gaps.py` | 79 | soil-core records, forecast file into a snapshot, command line |
| `test_evaluation.py`, `test_evaluation_review3.py`, `test_evaluation_review4.py` | 19, 17, 20 | pairs, splits, metrics, evidence status, issue-time baselines |
| `test_dala_tooling.py`, `test_dala_merge_check.py`, `test_dala_environment.py`, `test_dala_agents.py` | 18, 22, 13, 12 | skills validator, irrigation check, merge rehearsal arguments, readiness report, role files |
| `test_dala_docs.py` (added after the counts above) | 9 | relative links in Markdown resolve; `CLAUDE.md` keeps the mistakes list and the self-review loop |

| Frontend file (`frontend/lib/`) | Tests |
| --- | --- |
| `land/__tests__/{geometry,coords,format,geojson}.test.ts` | 70, 26, 10, 21 |
| `land/storage/__tests__/{repository,index}.test.ts` | 46, 5 |
| `land/analysis/__tests__/{analysis,audit2,review3}.test.ts` | 14, 26, 8 |
| `land/sync/__tests__/{migration,oidc}.test.ts` | 19 (3 skipped), 4 |
| `i18n/__tests__/{i18n,numbers}.test.ts` | 29, 13 |

Browser scripts in `frontend/e2e/`: `field-analysis`, `my-land`, `i18n`, `a11y`, `stress`, `stage` (`*.e2e.mjs`).
Only `field-analysis` and `stage` (added 2026-12-20, see below) run in CI. `a11y.e2e.mjs` needs `axe-core` and `my-land.e2e.mjs` needs `sharp`;
both are installed only as dependencies of other packages (KNOWN_ISSUES DOC-02).

### 3D stage lifecycle suite (added 2026-12-20, KNOWN_ISSUES T-05)

`SMOKE_SUITE=stage.e2e.mjs npm run test:e2e:smoke` (about two minutes; `BROWSER=webkit` for WebKit). Eight checks:
1–2 `/my-land` (emulated phone) and `/methodology` opened directly create no terrain canvas, neither download nor run
three.js, request neither `/api/v1/geography` nor the scene's textures, and stop requesting animation frames (one
2-second window out of five with at most 12; a perpetual loop never gets there, a short burst does);
3 `/electricity` → My Land → `/electricity` → My Land and back within 200 ms → Methodology removes the scene, brings
it back drawing (at least 2 WebGL clears in 5 s), keeps one canvas on a quick return, and removes it again;
4 a cold load of the story, then Overview → My Land → story → My Land → story and two more round trips, does the
same for the story page, counts frames on My Land (KNOWN_ISSUES T-07), checks a chapter's scroll animation on the
cold load, after Overview, on the return and after the two extra round trips, and checks that orientation media
queries and window scroll and resize listeners do not grow over those two round trips;
5 Electricity → Water: the map flies (a frame more than 100 px from its slot), and with reduced motion it jumps;
under reduced motion every displayed chapter text of the story is fully shown (desktop and phone);
6 the 2D setting; 7 no WebGL; 8 no request leaves the machine. Page errors and console errors or warnings (minus
404s from stubs, three.js notices and software-WebGL driver notes) fail checks 1–5. It counts frames, canvases
and positions in desktop engines with software WebGL; it says nothing about battery or a real phone.

### Suites as of 2026-12-18 (Phase 1 record, kept as written)

| Suite | Framework | Location | Tests | Network |
| --- | --- | --- | --- | --- |
| My Land unit tests | vitest 4.1.12 (Node environment) | `frontend/lib/land/**/__tests__/*.test.ts` | 163 | none |
| Frontend static checks | TypeScript 5.9.3, ESLint 10 (`eslint-config-next` 16.5.3), Next.js build | `frontend/` | — | none |
| API contract + parity | pytest 8.4.2, FastAPI TestClient | `backend/tests/test_api.py` | 21 | offline (fixture monkeypatches `requests.get`) |
| Core analytics | pytest | `tests/` (`test_data_contract`, `test_forecasting`, `test_reporting`, `test_water`) | 29 | **live calls**: `test_data_contract.py` calls OWID and World Bank and falls back on failure |
| My Land end-to-end | Playwright (Chromium) in a plain Node ESM script | `frontend/e2e/my-land.e2e.mjs` | 22 checks | external map providers stubbed |

### Unit test files (counts from `npx vitest run --reporter=verbose`, 2026-12-18)

| File | Tests | Covers |
| --- | --- | --- |
| `lib/land/__tests__/geometry.test.ts` | 70 | geodesic area/perimeter vs pyproj fixtures (Reference A), closed-form authalic quadrangle (Reference B), Turf sphere bound (Reference C), LAEA round trip and equal-area check, centroid, validation codes incl. the 5,000-vertex limit, self-intersection cases, orientation and rotation invariance |
| `lib/land/__tests__/coords.test.ts` | 26 | coordinate parser: accepted and rejected forms, swap note, round trip of `formatLngLat` |
| `lib/land/__tests__/format.test.ts` | 10 | area, length and coordinate formatting |
| `lib/land/__tests__/geojson.test.ts` | 21 | export shape, derived properties, filename, round trip, import of Feature/Polygon/MultiPolygon/GeometryCollection, property mapping, rejections, Z drop, swapped-axis warning, file-level errors (invalid JSON, too large, not GeoJSON, CRS, > 500 features) |
| `lib/land/storage/__tests__/repository.test.ts` | 31 | 13 behavioural tests run against both repositories (memory, IndexedDB via `fake-indexeddb`), plus 5 IndexedDB-specific (survives a new repository on the same database, schema shape, newer on-disk version → `unavailable`, missing IndexedDB → `unavailable`, quota mapping) |
| `lib/land/storage/__tests__/index.test.ts` | 5 | SSR returns a fresh memory repository, browser singleton uses IndexedDB, fallback to memory, `requestPersistentStorage` |

Reference fixtures: `lib/land/__tests__/fixtures/geodesic-reference.json`, generated by
`tools/land/make_geodesic_fixtures.py` with pyproj 3.8.0 / PROJ 9.8.1 (versions recorded in the JSON).

## 2. Commands

`bash scripts/dala/bootstrap.sh` installs everything the commands below need and reports what is ready.

```bash
# Frontend (from the repo root)
cd frontend
npm ci                    # not `npm install` without the lockfile (see KNOWN_ISSUES K-12)
npm test                  # = vitest run
npx vitest run            # same
npx vitest run lib/land/__tests__/geometry.test.ts   # one file
npm run typecheck         # = tsc --noEmit
npm run lint              # = eslint
npm run build             # next build

# Backend and core (from the repo root)
pip install -r backend/requirements-dev.txt -r requirements-dev.txt
cd backend && python -m pytest -q       # API, offline
python -m pytest -q tests               # core; makes live network calls (OWID, World Bank)

# Regenerate geodesic fixtures (offline tool, needs pyproj)
pip install pyproj && python3 tools/land/make_geodesic_fixtures.py
```

### End-to-end (My Land)

*These by-hand instructions are from 2026-12-18. Prefer the runner in §3
(`QA_NO_SHIM=1 SMOKE_SUITE=my-land.e2e.mjs SMOKE_SUITE_MS=1500000 npm run test:e2e:smoke`), which starts
its own fixture backend and frontend, writes to a temporary directory and stops only what it started.*

Requires Playwright with Chromium, `sharp`, and the frontend's dev dependencies (`@turf/area`,
`geographiclib-geodesic`). The script falls back to a Playwright install at `/opt/node-tools` if
`playwright` is not resolvable from `frontend/`.

```bash
(cd frontend && npm run build)
(cd backend && uvicorn app.main:app --port 8000) &
(cd frontend && npx next start -p 3200) &
# From the repo root, with both servers running
SHOT_DIR="$(mktemp -d)" node frontend/e2e/my-land.e2e.mjs
BROWSER=webkit SHOT_DIR="$(mktemp -d)" node frontend/e2e/my-land.e2e.mjs
```

Environment variables of the script: `BASE_URL` (default `http://localhost:3200`), `SHOT_DIR` (default
`docs/screenshots`), `ONLY=1,5,7` (subset; later checks depend on earlier ones), `HEADFUL=1`,
`BROWSER=webkit` (requires the Playwright WebKit binary). The historical CSS workaround is off by default. A full run takes
about 9–10 minutes under SwiftShader. It prints one PASS/FAIL line per check, exits non-zero on any
failure, and writes `summary.json` to `$TMPDIR/my-land-e2e-*/`.

Stubs used by the script (so real providers are **not** exercised): EOX tiles → generated JPEGs marked
"SYNTHETIC TEST TILE"; EOX labels → 404; OpenFreeMap liberty → a minimal style with synthetic raster
tiles, fonts and sprites → 404; Nominatim → a canned response ("Sokuluk" → one village; anything else
→ `[]`). All test geometry is synthetic, near 42.80° N, 74.40° E.

## 3. CI

`.github/workflows/ci.yml` runs on pull requests and pushes to `main`: backend job (Python 3.12, both
pytest suites) and frontend job (Node 22, `npm ci`, `npm test`, lint, `tsc --noEmit`, build), plus the browser job described next.

### Browser smoke test in CI (added 2026-12-19, PR #17)

A third job, `browser`, runs on the same triggers for Chromium and WebKit: `npm ci`,
`npx playwright install --with-deps <browser>`, `npm run build` with `BACKEND_URL=http://127.0.0.1:8000`,
then `npm run test:e2e:smoke`. Locally:

```bash
cd frontend && npm ci && npx playwright install chromium   # once; add webkit and `install-deps webkit` for WebKit
npm run build                                              # BACKEND_URL unset or loopback
npm run test:e2e:smoke                                     # BROWSER=webkit for WebKit
```

`frontend/e2e/run-smoke.mjs` starts `scripts/fieldanalysis/fixture_backend.py` and `next start` on 127.0.0.1
(ports 8000 and 3200; `SMOKE_BACKEND_PORT`, `SMOKE_FRONTEND_PORT`), waits at most 90 s for each, runs
`field-analysis.e2e.mjs` with `E2E_LOCAL_ONLY=1` and screenshots in a scratch directory, and stops both
servers. It refuses a build whose `/api/v1` rewrite is not its own loopback backend, and refuses busy ports.
Exit code: the suite's; 2 refused or failed setup; 3 timeout. With `E2E_LOCAL_ONLY=1` the suite adds check 7:
a request to any host outside the stubs is blocked and fails the run.

Inputs are fixtures: synthetic satellite values, recorded weather and soil for a fictional point, stubbed map
tiles. WebKit is Playwright's Linux build with device emulation, not Safari and not a physical iPhone.
Any suite can be run the same way, isolated, with `SMOKE_SUITE=<file>` (for My Land:
`QA_NO_SHIM=1 SMOKE_SUITE=my-land.e2e.mjs SMOKE_SUITE_MS=1500000 npm run test:e2e:smoke`). Prefer this to the
older instructions in this file that start servers by hand, restore `docs/screenshots` with `git checkout` or
kill `next-server` by name: the runner writes to a temporary directory and stops only what it started.
On `d0a575e` through the runner (Chromium): `field-analysis` 7/7, `a11y` 27 states 0 serious or critical, `i18n`
12/12, `stress` PASS, `my-land` 22/22; WebKit `field-analysis` 7/7. `tests/test_dala_merge_check.py` → 22 passed.
Results on `1ce757f`: Chromium 7/7 and WebKit 7/7, locally and in CI. Other browser suites remain manual; on
the same commit locally (Chromium): `a11y` 27 states with 0 serious or critical, `i18n` 12/12, `my-land` 22/22.
Tooling tests: `cd backend && python -m pytest -q tests/test_dala_tooling.py` → 18 passed.
Full results and negative cases: `docs/reports/tooling-2026-12-19/REPORT.md`.

**Timing on the hosted runner (2026-12-20, PR #19).** The suite draws the map with software WebGL, so steps that
need fresh frames are many times slower on GitHub's runners than locally. After the T-04 fix the slowest step in
12 runs was 11.0 s; the step limit is 60 s (`STEP_MS` in `field-analysis.e2e.mjs`). To see step timings, run
`DEBUG=pw:api npm run test:e2e:smoke`; to approximate the runner locally, prefix with `taskset -c 0`. The phone
check uses the phone's viewport, user agent and touch at pixel ratio 1, so its screenshots are 412 px wide.

## 4. Results observed on 2026-12-18

| Check | Commit / tree | Result | Who ran it |
| --- | --- | --- | --- |
| `npx vitest run` | `8f72ee4` | 6 files, **161 passed** | independent reviewer |
| `npx vitest run` | working tree with fixes | 6 files, **163 passed** (re-confirmed by the docs agent, 561 ms) | lead; docs agent |
| `npx tsc --noEmit` | working tree | 0 errors | lead |
| `npm run lint` (eslint) | working tree | clean | lead |
| `npm run build` | working tree | OK; `/my-land` prerendered as static | lead |
| `cd backend && python -m pytest -q` | working tree (backend unchanged) | **21 passed** | lead |
| `python -m pytest -q tests` | working tree | **29 passed** (World Bank calls blocked by the container proxy; tests pass via fallback) | lead |
| `npm ci --dry-run` with the committed lockfile | `8f72ee4` | pass | independent reviewer |
| `npm install --package-lock-only` without lockfile | `8f72ee4` | **crash** (npm arborist `edgesOut`), see K-12 | independent reviewer |
| E2E first run | `8f72ee4` | **20 of 22 PASS**; checks 20 (layout, QA-1) and 16.2 (Show all after search, QA-2) failed | QA agent |
| E2E re-run | working tree with fixes | see §6 | lead |

## 5. E2E first run on `8f72ee4` (details)

Environment: Node v22.23.5, Playwright 1.63.0, Chromium 158.0.8127.88 headless with SwiftShader WebGL;
Next 16.5.3 production server on :3200; FastAPI 0.168.3 / uvicorn 0.54.0 on :8000 (fallback data, nav
shows "Partial data"); desktop 1440×900 at device scale 2; mobile = Playwright `iPhone 13`.

| # | Check | Result |
| --- | --- | --- |
| 1 | Existing pages return 200 with 0 page errors; `/water` has one "Analyze a field" link to `/my-land` | PASS |
| 2 | Nav order and `aria-current` (desktop) | PASS (mobile `aria-current` missing: QA-5) |
| 3 | Initial state of `/my-land` | PASS |
| 20 | Layout as shipped (no shim) | **FAIL** (QA-1: toolbar at y=798 outside the viewport; panels in normal flow; mobile sheet at the top) |
| 4 | Search: one stubbed geocoder request for "Sokuluk"; 0 requests for "42.80, 74.40" | PASS |
| 5 | Draw pentagon; live area 11.57 ha; undo/redo | PASS |
| 6 | Measurement: UI 115,682 m²; GeographicLib 115,681.8 m²; Turf +0.171 % | PASS |
| 7 | Register field with attributes | PASS |
| 8 | Persistence after reload | PASS |
| 9 | Edit details persist | PASS |
| 10 | Edit boundary: 115,682 → 125,242 m², persists | PASS |
| 10.2 | 6 drag→save cycles, saved area equals live area | PASS |
| 11 | Crossing point refused; 2 points cannot finish | PASS (no message: QA-3) |
| 12 | Export single and all; RFC 7946 shape, `area_ha` matches | PASS |
| 13 | Import: 2 valid, 1 rejected with reason; invalid JSON toast | PASS |
| 14 | Delete field and farm, with confirmation | PASS |
| 15 | Layers: satellite ⇄ standard, attribution swaps, oblast toggle | PASS |
| 16 | Zoom, rotate, reset north, Show all after selecting a field | PASS |
| 16.2 | Show all after a search | **FAIL** (QA-2: centre 71.73015° E, zoom 5.1 instead of 73.05289° E, 5.9) |
| 18 | Keyboard and dialog semantics | PASS (Tab not trapped: QA-4) |
| 17 | Mobile (iPhone 13) flow | PASS with the test CSS shim; as shipped the sheet was at the top (QA-1) |
| 19 | Performance (informational): map ready 3.1–4.2 s; `/my-land` JS 925 KB transferred / 3,701 KB decoded; `/` 969 KB / 3,106 KB | PASS (informational) |

A flaky observation: in the very first run (layout broken), check 10 once saved the old boundary; it
did not reproduce in 4 later full runs and 24 targeted cycles. The boundary-save flow was later
rewritten (review finding 3), so it should be re-checked in the re-run. Full report:
`docs/reports/2026-12-18-phase1-qa.md`.

## 6. E2E re-run on fixed working tree

| Item | Value |
| --- | --- |
| Commit / tree | fixed working tree, committed in the second commit on `feature/my-land` (see `git log`) |
| Command | `QA_NO_SHIM=1 node frontend/e2e/my-land.e2e.mjs` (production build, backend on :8000) |
| Result (passed / total) | **22 / 22 PASS** (final run, 2026-12-18) |
| Failed checks | none |
| Notes | Intermediate re-runs found three more problems, all fixed before the final run: (1) after switching to transform padding the selected-field fit was cancelled by the padding update, so selecting a saved field after reload did not zoom to it (check 8); (2) on phones, the compatibility "click" that follows the tap closing a polygon landed on the bottom-sheet handle that had just opened under the finger and closed the sheet again (check 17); (3) the mobile check had to choose a crop because the crop no longer has a default. Real providers stubbed as in §5. Key measured values: drawn pentagon 115,682 m² in the UI vs GeographicLib 115,681.8 m² (0.0001 %) and @turf/area 115,484 m² (0.171 %, sphere vs ellipsoid); `/my-land` map ready in 2.7–4.2 s under SwiftShader; 927 KB JS transferred on `/my-land` vs 970 KB on `/`. |

## 7. Functionality not verified by any automated test

- Real tile providers: EOX imagery and zoom limits, the real OpenFreeMap liberty style and its fonts and
  sprites, the EOX labels overlay (endpoints were checked manually in a real browser on 2026-12-18).
- Real Nominatim: relevance, rate limiting / HTTP 429, network errors.
- Firefox, Safari/WebKit, real GPUs (only Chromium with SwiftShader was used).
- Real touch devices: pinch zoom, two-finger rotate, long-press, iOS Safari address-bar resizing, pen input.
- "Show my location" (geolocation permission flow), full screen, the satellite "Place labels" toggle,
  farm rename, "Delete selected corner" and right-click vertex delete in the browser, midpoint insert
  in the e2e flow (covered by the geospatial engineer's harness run, not by the e2e script).
- Private mode / IndexedDB unavailable in a real browser (the memory fallback is unit-tested), real
  quota exhaustion, blocked upgrades, several tabs at once.
- Screen readers, colour contrast (measured by the reviewer, not tested), `prefers-reduced-motion`.
- Large imports near 500 features or 5 MB; MultiPolygon splitting and CRS members in the browser (unit-tested only).
- WebGL context loss and restore.
- Performance with many fields.

## 8a. Accessibility scan (2026-12-18, branch `claude/phase6-i18n-1797612127`)

`node frontend/e2e/a11y.e2e.mjs` with the fixture backend on :8000 and `next start -p 3200`. axe-core 4.14,
tags wcag2a/wcag2aa/wcag21a/wcag21aa; 24 states (8 states × en desktop, ky desktop, ru phone 390 px).
First run: 2 header label mismatches, 8–10 contrast failures per analysis state, 1 unlabelled input per
analysis state. After fixes: 0 violations. Exits non-zero on any serious or critical violation.
Also run against the five draft PRs merged together locally (not pushed): backend 234 passed, vitest 252
passed (2 skipped), tsc/eslint clean, e2e my-land 22/22, field-analysis 6/6, i18n 11/11.

## 8. Phase 6 language checks (2026-12-18, branch `claude/phase6-i18n-1797612127`)

| Check | Result |
| --- | --- |
| `npx vitest run` | **241 passed** (29 in `lib/i18n/__tests__/i18n.test.ts`) |
| `npx tsc --noEmit`, `npx eslint .`, `npm run build` | clean |
| `node e2e/i18n.e2e.mjs` (fixture backend + `next start`) | **11/11**: default and switching, persistence and `<html lang>`, Kyrgyz import with Ө Ү Ң, Russian details and byte-identical export, Kyrgyz analysis with chart summary and no names sent, data saver with decimal-comma input, keyboard, 15 width × language layouts, 200 % zoom, throttled network, 390 px analysis and consent |
| `node e2e/field-analysis.e2e.mjs` | 6/6 |
| `QA_NO_SHIM=1 node e2e/my-land.e2e.mjs` | 22/22 (check 7 updated for the localized planting date) |

Not covered: Safari/WebKit, real phones, screen readers, translation quality (P6-01, P6-06).
