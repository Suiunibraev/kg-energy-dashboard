# DALA handoff

## Current state (2026-12-22, `main` at `4635cb5`)

This file started as the Phase 1 "My Land" handoff and each later piece of work added a dated section
above the original. **Those sections keep the words of their day**: a heading that says "draft, not merged"
describes the pull request when the section was written. Open pull requests
are listed on GitHub; the last row is the draft that added this line:

| Pull requests | State |
| --- | --- |
| #3–#17 (version 2 site, My Land, field analysis and its audit fixes, accounts behind a flag, languages, pilot capture, evaluation pipeline, engineering tooling) | **merged** to `main` |
| #18 (setup, fresh-thread review, role files), #19 (intermittent browser check, T-04), #20 and #21 (documentation audit and its follow-up) | **merged** to `main` on 2026-12-20 |
| #22 (recurring mistakes, self-review loop, link check), #23 (pilot plan), #24 (satellite reads fixed on production) | **merged** to `main` on 2026-12-20 |
| #25 (public name), #26 (P7-11), #27 (maths verification, engine 0.2.1), #28 (hidden 3D scene, T-05 and T-07), #29 (ECMWF weather), #30 (browser suites and hydration, T-08), #31 (P7-13), #32 (ERA5 baseline) | **merged** to `main` on 2026-12-22 by the owner. The result is identical to the tree that was tested before the merges (REVIEW_HANDOFF Entry T5) |
| #33 (status documents), #34 (saved results keep to the backend's engine version, FA-22), #35 (ERA5 build asks one request at a time, WX-11) | **merged** to `main` on 2026-12-22 |
| #39 (rain rank withheld, WX-12), #38 (API request limits), #42 (backend memory, PROD-04), #36 (winter wheat stages, experimental and off), #37 (pilot preparation: forecast file, soil cores, consent), #44 (river flow without dry and wet labels), #45 (pixel overlap along the outline, stage suite), #46 (Toktogul volumes wording) | **merged** to `main` on 2026-12-22, in this order. Their effect on production was not checked here |
| #41, live-test fixes (KNOWN_ISSUES LT-01 to LT-09, REVIEW_HANDOFF Entry L1) | **draft, not merged**; IMPLEMENTED and TESTED, not LIVE VERIFIED |

The sections below that say "draft" or "not merged" for #18 to #46 were written before they merged.

**Production, 2026-12-22 after the eight merges (read-only checks, 03:13 UTC, while the last deploys were still
running).** `/api/v1/fields/analysis/status` reports `"engineVersion":"dala-fa-0.2.1"`, `"rasterReady":true` and
`"weatherSource":"ecmwf"`; `/`, `/my-land` and `/methodology` answer 200. No analysis was run, so the new weather path
was not LIVE VERIFIED then. **Weather, later the same day:** `weather-ingest` ran and the live API answered three
fictional points from ECMWF tiles (Entry W3). The first `weather-baseline` run was cancelled with no tile finished,
so the past-years baseline still comes from Open-Meteo until the WX-12 fix (#39) deploys and withholds the comparison; the fix for WX-11 (#35)
has since merged and no later run was checked here.

**Production, 2026-12-20 after #24 merged (Render deploy of `26ec3a9`, live about 80 s after the merge).**
`/api/v1/fields/analysis/status` reports `"rasterReady":true`. One analysis of the fictional field
`narrow_irregular_1p1ha`: `/observations` 200 in 4.0 s (4 scenes, NDVI identical to a local run of the same
request), `/history` 200 in 12.0 s (5 years, 2 scenes per season, as the page asks; 2022 has no scene,
FA-05), the page finished in 17 s with no page errors. **Satellite reads on production are LIVE VERIFIED
(PROD-01 closed).** Weather is still unavailable while Open-Meteo's shared free quota is spent (PROD-02);
free replacements were tested and are listed under PROD-02. The water balance needs weather, so it is
skipped on such days.

**Live test of the deployed site, 2026-12-22 (`main` `64a6f23`, one fictional field).** Satellite, earlier seasons, ECMWF weather,
soil and the water balance answered, and the 60-day balance matched a separate recalculation. Nine problems were found
and eight are fixed on a draft pull request; slow soil data (LT-02) stays open (KNOWN_ISSUES LT-01 to LT-09, REVIEW_HANDOFF Entry L1).

**Weather, later on 2026-12-20 (draft PR #29, owner chose ECMWF).** The branch replaces Open-Meteo with daily
ECMWF open-data tiles built by a GitHub Actions workflow (`weather-ingest`) and published as release assets;
the backend reads one tile per point and falls back to Open-Meteo, saying so. IMPLEMENTED and TESTED, not
deployed. After the merge the first ingest must be started by hand (`docs/DEPLOYMENT.md`). Open: the
past-years baseline source (KNOWN_ISSUES WX-02, owner decision). REVIEW_HANDOFF Entry W1.
The owner then chose Copernicus ERA5: a follow-up branch on top of #29 builds ERA5 baseline tiles in a
`weather-baseline` workflow and ranks both the rainfall and the water balance against them. IMPLEMENTED and
TESTED with synthetic series; the real build needs the owner's free CDS key as the `CDS_API_KEY` secret
(`docs/DEPLOYMENT.md`). REVIEW_HANDOFF Entry W2. This is draft PR #32, based on #29's branch: merge #29 first,
then retarget #32 to `main`. Its fresh-thread review (at 92523a1) asked for unit guards, a leakage test, the
water-balance rank on the page and a licence link; all four are fixed on the same branch, and the owner items
are KNOWN_ISSUES WX-08 (check the first build's cross-check) and WX-09 (ruleset, SHA pinning).

**API limits, 2026-12-22 (PR #38, merged the same day as `23a815b`).** Request size, record counts and the number of
analyses running and waiting are limited, and `/health` is independent of them. IMPLEMENTED and TESTED.
REVIEW_HANDOFF Entry R1.

**Update earlier on 2026-12-20, before #24 merged (kept as written).** The first
field analysis on production, with a fictional field, found that **every satellite request fails**
(KNOWN_ISSUES PROD-01: `rasterio` cannot load in the Render image) and that **weather is unavailable** while
Open-Meteo's shared free quota is spent (PROD-02, owner decision). Soil and the water balance work. Draft PR #24
fixes the image and adds a build-time check, a CI image job and `rasterReady` in the status response. After it
merges, check `rasterReady: true` and run one analysis (`docs/DEPLOYMENT.md`). REVIEW_HANDOFF Entry F1.

- Production (observed before #18–#20 merged; those three changed no product code): Vercel was on `main` `e49a6f6`; the API reported engine `dala-fa-0.2.0` and
  `dala.waterbalance.v2`. No analysis was run on production (`docs/DEPLOYMENT.md`). *(Superseded by the update above.)*
- Nothing is field-validated. No pilot session has been held. Russian and Kyrgyz are unreviewed drafts.
- Off by default and not configured anywhere: cloud sync, the experimental irrigation scheduler.
- Start a session with `CLAUDE.md`, then `bash scripts/dala/bootstrap.sh`. Every document is listed in
  `docs/README.md`, which says which are current reference and which are dated records.
- Review is by a separate fresh Claude thread per pull request. ChatGPT reviewed until 2026-12-20; older
  entries that say "independent reviewer" mean ChatGPT.
- `CLAUDE.md` lists the project's known recurring mistakes and a self-review loop that is mandatory before
  every report. There is no scheduled or automatic recurring review; the loop is a rule each thread follows,
  and CI is the only part that runs by itself (KNOWN_ISSUES DOC-06).
- Next priorities are in `docs/ROADMAP.md` ("Next priorities").
- Documentation audit of 2026-12-20: REVIEW_HANDOFF Entry D1.

## My Land open issues and data losses (2026-12-22, branch `claude/project-thread-kczoc7`, draft PR, not merged)

Fixes K-05, K-08, K-21, K-22, K-29, K-31 and most of K-07, K-09 and K-30 (`docs/KNOWN_ISSUES.md`). Stacked on the live-test
fixes (Entry L1): merge those first. REVIEW_HANDOFF Entry K1.

## What a forecast knew about irrigation (2026-12-20, branch `claude/irrigation-known-from-inputs-1797787000`, draft PR #31, not merged)

Follow-up to #26 (P7-13): the forecast's own `irrigationLog` decides whether it knew about water applied before
issue, by date and depth; a request without a log is treated as unknown. Base is #26's branch; merge after #26,
then retarget to `main`. Needed before the first real forecast is frozen. See
REVIEW_HANDOFF Entry P3.

## Farmer app, iPhone test build (2026-12-22, branch `claude/project-thread-45dtp0`, draft, not merged)

My Land packaged with Capacitor (`docs/MOBILE_APP.md`). Next step is on the owner's Mac: compile, install, and
work through the phone check list. Nothing was compiled or run on a phone here. Keep My Land on the website until
an Android version exists (D-APP-01). Contains #43, #41 and #47; merge it after them. See REVIEW_HANDOFF Entry A1.

## Irrigation after a forecast (2026-12-20, branch `claude/p7-11-irrigation-windows-1797756000`, draft, not merged)

Readings taken after post-issue irrigation are now skipped in evaluation (P7-11). This branch is cut from the
pilot-plan branch below and merges after it. See REVIEW_HANDOFF Entry P2.

## Pilot preparation gaps (2026-12-22, branch `claude/pilot-gaps-1797918000`)

P8-11 (forecast file from the web page) and P8-12 (soil-core records) are implemented and tested with fictional data.
P8-13 (consent and the Digital Code) is read and written up in `docs/pilot/CONSENT_LAW_REVIEW.md`, and needs a lawyer
and the owner's blanks in `docs/pilot/CONSENT.md`. The pilot plan is still a proposal. See REVIEW_HANDOFF Entry P4.

## First pilot plan (2026-12-20, branch `claude/project-thread-vg2k9k`, draft, not merged)

`docs/pilot/PILOT_PLAN.md` plans one season on 3 fields. Documents only. Before any real scoring, close
KNOWN_ISSUES P7-11 (irrigation after the issue time is scored as forecast error). The success thresholds in
the plan are proposals; record the owner's accepted values in `DECISIONS.md` before the first reading. See
REVIEW_HANDOFF Entry P1.

## Winter wheat, experimental (2026-12-22, PR #36, merged on 2026-12-22)

Backend only, off unless `DALA_EXPERIMENTAL_WINTER_WHEAT=1`. Model and sources: MATHEMATICS §15.7a. Resume point: get observed
flowering dates for Kyrgyz varieties, then a source of daily temperatures since sowing, then the page (KNOWN_ISSUES FA-02).
See REVIEW_HANDOFF Entry WW1.

## Mathematics verification (2026-12-20, branch `claude/project-thread-d8e9rg`, draft)

Every formula in MATHEMATICS §11 and §15–§18 was checked against FAO-56 and separate reference code
(`scripts/fieldanalysis/independent/`, 278 checks). One product fix (overcast-day longwave, engine 0.2.1), four
document corrections, six proposals (MATHEMATICS §19). Run `verify.py` after any change to the scientific code.
See REVIEW_HANDOFF Entry M1.

## Backend memory and repeated work (2026-12-22, PR #42, merged as `98cc2bb`)

Two memory pools instead of many, shapes only for outline pixels, and dashboard
answers kept for up to 10 minutes. IMPLEMENTED and TESTED. Seen live at 08:37 UTC: two reads of `/api/v1/status` two seconds apart gave the same
`generated_at`. REVIEW_HANDOFF Entry C1, KNOWN_ISSUES PROD-04.
**Follow-up (PR #45, merged on 2026-12-22; production not checked):** pixel overlaps are summed along the outline (D-PERF-04) and fields that stretch too far are not
analysed (D-PERF-05), REVIEW_HANDOFF Entry C2.

## Browser job in CI (2026-12-20, PR #19, draft)

The intermittent Chromium failure (T-04) was slow software rendering against a 20 s step limit, not a product
defect. Fixed in the suite only; see REVIEW_HANDOFF Entry T3. Open product follow-up: T-05 (hidden 3D scene on
My Land).

## Ranges for the watering date and amount (2026-12-22, branch `claude/project-thread-d5zguv`, draft, not merged)

The owner chose to show ranges instead of one date and amount. Model: MATHEMATICS §15.13; limits: KNOWN_ISSUES FA-24.
Resume points: calibrate against pilot readings.
See REVIEW_HANDOFF Entry U1.

## Public name (2026-12-20, branch `claude/project-thread-io66sq`, draft, not merged)

The owner chose to keep "Kyrgyzstan Water & Energy Intelligence" and add "by DALA" (DECISIONS D-BRAND-01,
KNOWN_ISSUES DOC-03). The wording is in `frontend/lib/brand.ts`; the API title and the Streamlit titles repeat it.
See REVIEW_HANDOFF Entry B1. Open: the header, home page and browser titles are still English only.

## Evaluation verdicts (2026-12-19, PR #16, draft)

Read the comparison verdict from `report["comparison"]["status"]`, not from `audit["evidence_ready"]` (input
audit only). See `docs/evaluation/METHOD.md` §4.1 and REVIEW_HANDOFF Entry 16.

## Rain no longer ranked against another model's past years (2026-12-22, PR #39, merged on 2026-12-22)

A comparison with Kyrgyz stations showed that ECMWF and ERA5 rain are not comparable, and that at Talas the
dry-period notice would have appeared on 59% of dates against 23% like for like (KNOWN_ISSUES WX-12). The rank and
notice are withheld with an explanation. Next: a comparable baseline, tested on held-out dates, before listing a pair
in `drought.COMPARABLE_PRECIP`. The ERA5 tile build can go on, but nothing reads its tiles until then. See
REVIEW_HANDOFF Entry W4.

## Hidden 3D scene on My Land (2026-12-20, branch `claude/project-thread-983zhv`, draft)

The owner approved fixing KNOWN_ISSUES T-05. `StageHost` now creates the 3D scene only while a page has a stage
slot, so My Land and Methodology run no 3D scene or animation loop. Two defects found on the way were fixed too
(frozen map after returning; label error when the scene is removed). New browser suite `e2e/stage.e2e.mjs`, also
in CI. The story page's scroll-animation loop (T-07) is fixed in the same pull request; after the fresh-thread
review of `b89dee2` the story no longer uses GSAP ScrollTrigger at all (its listeners piled up per visit). Not
measured on a real phone. See REVIEW_HANDOFF Entry S1 and DECISIONS D-STAGE-01.

## Setup and reviewer change (2026-12-20, branch `claude/project-thread-dtvg9k`, draft, not merged)

ChatGPT no longer reviews. Independent review is a separate fresh thread per pull request
(`docs/TARGET_ENVIRONMENT.md` §1.1). Start a session with `bash scripts/dala/bootstrap.sh`. A fresh cloud
thread has no project packages and WebKit cannot launch until that runs. Vercel previews still call the
production backend until the owner restricts `BACKEND_URL` to Production (KNOWN_ISSUES ENV-01). See
REVIEW_HANDOFF Entry E1.

## River flow without dry and wet labels (2026-12-22, PR #44, merged on 2026-12-22)

The site called growing seasons dry or wet from modelled flow, and the check against official inflow showed that this
was often wrong. The labels, their colours and the "in a row" count are gone; the modelled numbers stay with a warning.
Next steps, in order: remove the deprecated API fields once the new page is live, then check whether official inflow
may be shown. KNOWN_ISSUES HY-01, REVIEW_HANDOFF Entry H1. A follow-up pull request corrects the claim that Toktogul
volumes are no longer public (HY-02, Entry H2).

## Browser suites and hydration (2026-12-20, branch `claude/project-thread-93x9ja`, draft)

A browser suite must not act on a server-rendered control before the page has hydrated. Choose files with
`chooseFile` from `frontend/e2e/lib/choose-file.mjs` (KNOWN_ISSUES T-08, REVIEW_HANDOFF Entry T4).

## Branch conventions and remaining merges (2026-12-19)

Read `CLAUDE.md` before opening more than one PR. Remaining order: #15, then #16 (merge commits). See
REVIEW_HANDOFF Entry 15.

## Before merging PRs #12–#16 (2026-12-19)

Read REVIEW_HANDOFF Entry 14: merge #12, then #13/#14/#15, then #16, with merge commits (not squash), and roll
out the backend before relying on the new page (`docs/DEPLOYMENT.md`).

## Phase 7 evaluation pipeline (2026-12-18, branch `claude/phase7-evaluation-1797630000`, draft PR, not merged)

Offline scoring of frozen forecasts against pilot moisture readings. No real data yet, so only the
synthetic pipeline test has been run. Start with `docs/evaluation/METHOD.md` and REVIEW_HANDOFF Entry 7.
- Run `scripts/evaluation/evaluate.py audit --store DIR` first; it says whether anything is scoreable.
- Open the final period only once (`--open-final --seal FILE`); do not re-tune after.
- Hindcasts (replays) must use `--hindcast` and are reported separately.

## Morning review fixes (2026-12-19, PR #16, draft, not merged)

The evaluation now refuses mixed synthetic/real inputs, counts only matched real pairs toward evidence, and
rebuilds past baselines from what was known at the time (findings 3 and 4). See REVIEW_HANDOFF Entry 12, which
also holds the table for all six findings, and `docs/reports/morning-review-2026-12-19/PR16.md`.

## Morning review fixes (2026-12-19, PR #15, draft, not merged)

The pilot store now keeps each observation's correction history and can rebuild what was known at any time
(finding 4, store part); consent withdrawals are recorded. See `docs/REVIEW_HANDOFF.md` Entry 11 and
`docs/reports/morning-review-2026-12-19/PR15.md`.

## Phase 8 pilot capture (2026-12-18, branch `claude/phase8-pilot-1797620000`, draft PR, not merged)

Tools and documents to run a 2–3 grower pilot later; nothing has been run with real people. Start with
`docs/pilot/PROTOCOL.md`, `docs/pilot/DATA_DICTIONARY.md` and REVIEW_HANDOFF Entry 6.

Continuity notes:
- Records: `backend/app/pilot/`; append-only JSONL; ids `P-/F-/O-/C-/S-`, fictional ones `SYN-`.
- Freeze a prediction with `pilot.py snapshot` (`--forecast FILE` for a file saved on the page) as soon as DALA is run; late snapshots are refused.
- Contacts file must sit outside the store folder (`pilot.py delete` refuses otherwise).
- Before use: owner review of consent, native ky/ru consent translation, decide where the store lives.

## Morning review fixes (2026-12-19, PR #14, draft, not merged)

Finding 6 is fixed on this branch (strict, locale-aware number entry), plus Kyrgyz decimal commas in Chromium
and translated delivery texts from #12. See `docs/REVIEW_HANDOFF.md` Entry 10 and
`docs/reports/morning-review-2026-12-19/PR14.md`. Russian and Kyrgyz still need a native reviewer.

## Phase 6 interface languages (2026-12-18, branch `claude/phase6-i18n-1797612127`, draft PR, not merged)

Built on the audit-2 fix branch (PR #12). My Land and field analysis now switch between English,
Russian and Kyrgyz (picker in the panel header; choice kept in `localStorage["dala.locale"]`).
Start with `docs/REVIEW_HANDOFF.md` Entry 5 and `docs/i18n/GLOSSARY.md`.

Continuity notes:
- Add every new user-visible string to `frontend/lib/i18n/en.ts` first; TypeScript will then demand
  it in `ru.ts` and `ky.ts`. Use `useI18n()` in components and pass `{ t, locale }` to `explain.ts`.
- Format numbers with `fmt`/`formatArea` from `lib/land/format.ts` (follows the language) and dates
  with `formatDate` from `lib/i18n/core.ts`. Never format coordinates with a comma.
- Russian and Kyrgyz are drafts (P6-01). Do not show them to growers as final.

## Morning review fixes (2026-12-19, PR #13, draft, not merged)

Finding 5 is fixed on this branch: account copies and undo stay within the API limits and keep an exact
receipt through retries and lost responses; undo keeps records edited later. See `docs/REVIEW_HANDOFF.md`
Entry 9 and `docs/reports/morning-review-2026-12-19/PR13.md`. Sync is still off by default.

## Phase 5 accounts and sync (2026-12-18, branch `claude/phase5-accounts-*`, draft PR, based on the audit-2 branch)

Opt-in, off by default. Backend `backend/app/land/` + `api/land.py`, browser `lib/land/storage/http.ts`,
`lib/land/sync/`, `features/my-land/sync/CloudSync.tsx`. Start with `docs/REVIEW_HANDOFF.md` Entry 4.
To try locally: `python scripts/land/dev_stack.py` (disposable DB + test identities, never production).

## Deployment compatibility (2026-12-19, PR #12, draft, not merged)

The page refuses any water-balance version other than v2 with a clear message, so it can go live before or
after the backend without showing wrong numbers. Follow `docs/DEPLOYMENT.md` "Rolling out field analysis v2"
(backend first, check `/api/v1/fields/analysis/status`). Details: REVIEW_HANDOFF Entry 13.

## Morning review fixes (2026-12-19, PR #12, draft, not merged)

Findings 1 and 2 of the 19 Dec review are fixed on this branch: per-day pump limits that include water
already applied that day, and planned watering outside the modelled days reported instead of dropped. Start
with `docs/REVIEW_HANDOFF.md` Entry 8 and `docs/reports/morning-review-2026-12-19/PR12.md`. Branches #13,
#14 and #15 were refreshed on this branch, and #16 on #15.

## Audit 2 fixes (2026-12-18, branch `claude/fa-audit-fixes-1797608817`, draft PR, not merged)

PR #11 is merged into main (`aec9887`). This branch fixes the second independent review: time
convention v2 (start of today, today + 7 future days), explicit `incomplete_history` /
`partial_projection` statuses, strict soil/schedule/date validation, delivery feasibility, rain-aware
refill benchmark, robust sensitivity, 500 ha refusal, cancellation and response-shape checks, storage
error handling, and an experimental constrained scheduler that stays off. Start with
`docs/REVIEW_HANDOFF.md` Entry 3 and `docs/reports/fieldanalysis/audit2/README.md`.

Continuity notes:
- Water-balance schema is now `dala.waterbalance.v2`; the engine version `dala-fa-0.2.0` is part of
  the stored-result hash, so old stored analyses show as stale and are recomputed.
- Independent oracle: `scripts/fieldanalysis/audit/oracle.py` (imports nothing from `backend/`).
- Scheduler: `backend/app/fieldanalysis/scheduler.py`; needs `DALA_EXPERIMENTAL_OPTIMIZER=1` on the
  server and `experimentalOptimizer: true` in the request. Do not expose it to growers (FA-15).
- Not done: live provider re-check with the 8-day forecast request (FA-16), WebKit, field validation.

## Phases 2–4 field analysis (2026-12-18, branch `claude/project-thread-1o3852`, draft PR, not merged)

Release candidate for satellite indices, history, weather, drought, soil and a 7-day FAO-56 water
balance behind an **Analyze field** button with explicit consent. Start with `docs/REVIEW_HANDOFF.md`
(Entry 2): what changed, how to reproduce, equations (`docs/MATHEMATICS.md` §15), test results
(`docs/TESTING.md`), validation (`docs/reports/fieldanalysis/VALIDATION.md`), open issues
(`docs/KNOWN_ISSUES.md` §4), decisions (`docs/DECISIONS.md` D-FA-01..08).

Continuity notes for the next engineer:
- Backend package `backend/app/fieldanalysis/`, router `backend/app/api/fields.py`; new runtime deps
  rasterio, shapely, pyproj (`backend/requirements.txt`). Render must install the rasterio wheel (it
  bundles GDAL); untested on Render.
- Frontend: `frontend/lib/land/analysis/` (contracts, payload, client, IndexedDB store `dala-analysis`)
  and `frontend/features/my-land/analysis/`. The panel is portalled to `<body>` because the field
  panel is inside an animated (transformed) container.
- The Phase 1 promise "never uploaded" is now "saving, opening and editing never upload; analysis sends
  one field after consent" (`parts.tsx` DeviceNotice, consent dialog text).
- Offline browser testing uses `scripts/fieldanalysis/fixture_backend.py`.
- Not done: field validation, winter wheat, seam mosaicking, WebKit, deployed timing.

## Follow-up on 2026-12-18

PR #9 merged into `main`. The historical handoff below describes the original feature branch. The proposed follow-up on `fix/my-land-safe-imports` replaces compensating deletes with atomic farm and field writes, separates refresh failures from save failures and protects GeoJSON restores from duplicate fields and lost farm groups. No database migration is required.

Use the [verification prompt](MY_LAND_VERIFICATION.md) and [testing guide](TESTING.md) for this branch. Desktop Safari testing of the earlier version showed duplicate area after reimport. Dragging a corner in Safari remains inconclusive. Verify it separately from deleting a corner. Check the draft PR for current CI results.

## Original Phase 1 handoff

- **Date:** 2026-12-18
- **Repository:** `Suiunibraev/kg-energy-dashboard` (owner: Suiun, GitHub `Suiunibraev`)
- **Branch:** `feature/my-land`; commit `8f72ee4` plus uncommitted fixes in the working tree (the lead
  commits them; the commit id is added at push). Base: `main` at `1c04758`.
- **Written by:** the documentation agent, from the specialist, QA and review notes, the code, and git.

This handoff is self-contained. Supporting detail lives in the other files of `docs/` (see §C and the
table in `docs/PROJECT_CONTEXT.md`).

---

## A. EXECUTIVE SUMMARY

DALA (formerly "Kyrgyzstan Water & Energy Intelligence") now has a field-mapping workspace at
`/my-land`. A farmer can search for a village or type coordinates, see Sentinel-2 cloudless imagery or
a standard map, draw a field boundary with a mouse or a finger, and get its area on the WGS 84
ellipsoid in m², hectares, km² and acres. Fields can be grouped into farms, given crop, land class,
irrigation, planting date and notes, edited, deleted, and exported or imported as GeoJSON. Everything
is stored in the browser's IndexedDB; nothing is uploaded. No satellite analysis exists yet; the
interfaces for Phase 2 are defined.

Quality: 163 unit tests pass (area agrees with an independent PROJ implementation to about 1e-11
relative), typecheck, lint and production build pass, backend tests pass (21 + 29). The first
browser QA run on `8f72ee4` passed 20 of 22 checks; the two failures (panel positioning, "Show all"
framing) and all eight "must fix" review findings are fixed in the working tree. The end-to-end re-run
on the fixed tree is recorded in §I by the lead.

Phase 1 status: **IMPLEMENTED, pending owner acceptance. Not merged. Not deployed.**

The main open owner decision: the satellite basemap (EOX) is licensed **non-commercial only**
(CC BY-NC-SA 4.0) and is about 10 m resolution. Commercial use needs a different or licensed provider
(§N).

## B. CURRENT PROJECT STATE

| Area | State |
| --- | --- |
| `main` | Version 2 (Next.js + FastAPI + legacy Streamlit). Production `https://kg-energy-dashboard.vercel.app` serves `main` (per the lead) |
| `feature/my-land` | 1 commit (`8f72ee4`) + working-tree fixes. Tracked changes vs `main` including the working tree: 36 files, +10,146 / −947 (incl. the lockfile); at `8f72ee4` alone the reviewer counted +9,948 / −946. Untracked: `frontend/e2e/`, `docs/screenshots/`, and this documentation set |
| Phase 0 | IMPLEMENTED; analytics and API VERIFIED by 21 + 29 passing tests |
| Phase 1 | IMPLEMENTED, pending acceptance; 8 library features VERIFIED by unit tests; UI features IMPLEMENTED with e2e evidence from `8f72ee4` (details in `docs/DEVELOPMENT_STATUS.md`) |
| Phases 2–8 | NOT STARTED (Phase 2 interfaces exist) |
| Backend | Unchanged by Phase 1; My Land adds no endpoint |
| CI | Runs backend tests and frontend lint/typecheck/build; does **not** run vitest or the e2e script |
| Deployment | Not deployed; a draft PR will be opened by the lead |

Working-tree changes on top of `8f72ee4` (from `git status`): `components/nav/SiteNav.tsx`,
`features/my-land/MyLandWorkspace.tsx`, `features/my-land/map/LandMap.tsx`,
`features/my-land/map/basemaps.ts`, `features/my-land/my-land.css`, `features/my-land/parts.tsx`,
`lib/land/__tests__/geometry.test.ts`, `lib/land/geojson.ts`, `lib/land/geometry.ts`, and the rename
`vitest.config.ts` → `vitest.config.mts`.

Observation: `README.md` starts with a line reading `PAUSED` (also on `main`); its intent is not
recorded. The README header still describes branch `v2-redesign`.

## C. TECHNICAL ARCHITECTURE

Full detail: `docs/ARCHITECTURE.md` (diagrams in §13).

- **Frontend:** Next.js 16.5.3 App Router, React 19.3.1, Tailwind 4.3.3. `/my-land` renders
  `MyLandWorkspace`, which loads `LandMap` with `next/dynamic({ ssr: false })`. MapLibre GL 6.22.0 and
  Terra Draw 1.41.0 live in a lazy chunk loaded only by `/my-land`.
- **Map:** a `LandMapController` class owns MapLibre and Terra Draw; one owned style; basemaps are
  layer groups switched by visibility (`setStyle` is never called); saved fields are plain MapLibre
  layers; drawing uses Terra Draw polygon mode; editing uses select mode with a snapshot undo stack.
- **Geometry:** `lib/land/geometry.ts` with GeographicLib (geodesic area/perimeter), an ellipsoidal
  LAEA centroid, and an own self-intersection test.
- **Storage:** `LandRepository` interface; IndexedDB implementation (`dala-my-land` v1, stores `farms`
  and `fields`, index `byFarm`) with an in-memory fallback; PROPOSED PostGIS schema for Phase 5.
- **State:** stored data in `useLand` (re-read after each write, measurements derived); workspace
  state machine in `MyLandWorkspace` (`mode` × `panel`); high-frequency pointer/view in an external
  store; map state in the controller.
- **Backend:** FastAPI, unchanged; My Land makes no request to it.
- **External services (browser direct, no keys):** EOX tiles, OpenFreeMap, Nominatim.
- **Deployment:** Vercel (Root Directory `frontend`, env `BACKEND_URL`), Render Blueprint for the API,
  Streamlit Cloud for the legacy app.

## D. CHANGES MADE THIS SESSION

1. **Commit `8f72ee4`** "Add My Land: draw, measure and save farm fields on a satellite map":
   new `frontend/app/my-land/`, `frontend/features/my-land/` (workspace, parts, hook, CSS, map
   folder), `frontend/lib/land/` (contracts, geometry, formatting, coordinates, GeoJSON, storage,
   tests and fixtures), `tools/land/make_geodesic_fixtures.py`, `frontend/vitest.config.ts`,
   dependencies in `frontend/package.json` and the lockfile, a "My Land" nav item, an "Analyze a field"
   entry on the Water page, `.gitignore` entry for `exports/`.
2. **Browser QA** on `8f72ee4`: `frontend/e2e/my-land.e2e.mjs` and screenshots in `docs/screenshots/`
   (both untracked at the time of writing). Result 20/22.
3. **Independent code review** of `8f72ee4` (read-only). 8 "must fix" and 30 follow-up findings.
4. **Fixes in the working tree** (uncommitted): QA-1, QA-2, QA-4, QA-5; review 1–8; follow-ups F1,
   F5 (part), F10 (part), F12, F14, F15, F17 (part), F21 (part), F22, F24 (licence link), F25 (URL
   verified), F26, F28 (part); `@turf/kinks` removed; `vitest.config.mts`. List with files:
   `docs/KNOWN_ISSUES.md` §2.
5. **Documentation:** new `docs/HANDOFF.md`, `PROJECT_CONTEXT.md`, `DEVELOPMENT_STATUS.md`,
   `ROADMAP.md`, `CHANGELOG.md`, `DECISIONS.md`, `API_REFERENCE.md`, `DATA_SOURCES.md`,
   `MATHEMATICS.md`, `TESTING.md`, `KNOWN_ISSUES.md`, `docs/reports/2026-12-18-phase1-review.md`,
   `docs/reports/2026-12-18-phase1-qa.md`; `docs/ARCHITECTURE.md` rewritten with the v2 content kept in
   §14; new `scripts/export_project_context.py`.

## E. MULTI-AGENT CONTRIBUTIONS

| Contributor | Work | Files owned |
| --- | --- | --- |
| **Lead engineer** (the coordinating session) | Audit of the existing system; wrote the shared contracts `lib/land/types.ts` and `lib/land/repository.ts` and the `LandMap` prop/handle contract; installed dependencies; integrated the UI (`MyLandWorkspace`, `parts`, `useLand`, page, nav, Water entry, CSS); applied all post-review/QA fixes; verified provider endpoints from a real browser; ran tsc/lint/build/backend tests | `types.ts`, `repository.ts`, `package.json`/lockfile, `features/my-land/*.tsx/.ts/.css`, `app/my-land/page.tsx`, `SiteNav.tsx`, `WaterPage.tsx` |
| **Geometry specialist** | Geodesic measurement, validation, self-intersection, LAEA centroid, formatting, coordinate parser, pyproj fixtures, 104 tests at hand-off; draft of the maths section | `lib/land/geometry.ts`, `format.ts`, `coords.ts`, their tests, `fixtures/geodesic-reference.json`, `tools/land/make_geodesic_fixtures.py` |
| **Storage specialist** | IndexedDB and memory repositories, validation, error mapping, SSR-safe entry point, persistence helpers, GeoJSON export/import, 57 tests at hand-off; PROPOSED PostGIS schema and REST mapping | `lib/land/storage/*`, `lib/land/geojson.ts`, their tests |
| **Geospatial engineer** | `LandMap` and `LandMapController`, basemap registry, Terra Draw configuration, touch handling, search client, draw styles, map CSS; harness tests with stubbed providers; basemap decision record | `features/my-land/map/*` |
| **QA agent** | End-to-end Playwright script with provider stubs, 22 checks, screenshots, bug reports QA-1…QA-5 | `frontend/e2e/my-land.e2e.mjs`, `docs/screenshots/` |
| **Independent reviewer** | Read-only review of the diff, numeric spot-check with PROJ, build inspection, dependency-resolution check | none (notes only) |
| **Existing-system docs agent** | Audit notes of the pre-existing architecture, API, data sources, mathematics and known issues | none (notes, merged into `docs/`) |
| **Docs agent** | This documentation set and the export script | `docs/*.md` (except the four unchanged v2 docs), `docs/reports/`, `scripts/export_project_context.py` |

**How the work was integrated**

- **File ownership boundaries:** each specialist wrote only its own files (table above); nobody but
  the lead edited `types.ts`, `repository.ts` or `package.json`. QA and the reviewer did not modify
  application source.
- **Shared contracts first:** the lead fixed `types.ts` (data model, validation types, Phase 2
  interfaces), `repository.ts` and the `LandMapHandle`/`LandMapProps` interface before parallel work.
  Specialists reported proposed contract changes instead of making them (none were required; the map
  added backwards-compatible extensions: `DRAFT_FIELD_ID`, `finishDrawing`, `deleteActiveVertex`,
  `DraftInfo`, `className`).
- **Dependency injection across boundaries:** storage accepts a `GeometryValidator` and
  `parseGeoJsonImport` accepts `validate`, so both use the geometry specialist's `validateBoundary`
  without importing it directly; the UI passes it in.
- **Consolidations:** a single coordinate parser (`lib/land/coords.ts`; `search.ts parseCoordinates`
  delegates to it); `@turf/kinks` dropped in favour of the own intersection test; `DRAFT_FIELD_ID` moved
  to `map/constants.ts` so the page does not pull MapLibre into its bundle; `@turf/area`/`length` kept
  as dev-only test references.
- **Contract deviation accepted:** `parseGeoJsonImport` throws `GeoJsonImportError` for whole-file
  problems (the result type has no slot for them); the UI catches it.

## F. IMPORTANT IMPLEMENTATION DETAILS

Paths are relative to `frontend/`.

**`lib/land/types.ts`** — `LngLat = [number, number]` (lon, lat); `LinearRing`; `PolygonGeometry
{ type: "Polygon"; coordinates: LinearRing[] }`; `FieldBoundary { geometry; crs: "EPSG:4326"; source:
"drawn" | "imported" }`; `FieldMeasurement { areaM2, areaHa, areaKm2, areaAcres, perimeterM, centroid,
bbox: [w,s,e,n], vertexCount }`; `LAND_CLASSES`, `CROP_TYPES`, `IRRIGATION_METHODS` with label maps;
`Farm { id, name, createdAt, updatedAt }`; `Field { id, farmId, name, landClass, crop, plantingDate:
string | null, irrigation, notes, boundary, createdAt, updatedAt, schemaVersion: 1 }`; `FieldDraft =
Omit<Field, "id" | "createdAt" | "updatedAt" | "schemaVersion">`; `ValidationCode` (`empty`,
`not_polygon`, `invalid_coordinate`, `out_of_range`, `not_closed` (never emitted), `too_few_vertices`,
`duplicate_points`, `self_intersection`, `holes_not_supported`, `zero_area`, `too_large`);
`ValidationIssue { code, message }`; `ValidationResult { ok, issues, geometry? }`; Phase 2:
`ObservationQuality`, `VegetationIndexName = "NDVI" | "NDMI"`, `VegetationIndex`,
`SatelliteObservation`, `FieldAnalysisService.listObservations(field, range)`.

**`lib/land/repository.ts`** — `interface LandRepository { listFarms; createFarm(name); renameFarm(id,
name); deleteFarm(id) /* cascades */; listFields(farmId?); getField(id); createField(draft);
updateField(id, patch); deleteField(id); clear() }`.

**`lib/land/storage/index.ts`** — `getLandRepository({ validateGeometry? }): Promise<{ repo,
persistent }>` (never rejects; browser singleton; IndexedDB or memory fallback; SSR returns a fresh
memory repo); `requestPersistentStorage()`; `isStoragePersisted()`. **`indexeddb.ts`** —
`createIndexedDbRepository({ dbName?, idbFactory?, validateGeometry?, now? }):
IndexedDbLandRepository` (adds `ready()`, `close()`), `LAND_DB_NAME = "dala-my-land"`,
`LAND_DB_VERSION = 1`, `MIGRATIONS`. **`memory.ts`** — `createMemoryRepository()`. **`errors.ts`** —
`LandStorageError { code: "validation" | "not_found" | "unavailable" | "blocked" | "quota" |
"unknown"; property?; issues }`, `isLandStorageError`, `toLandStorageError`. **`validate.ts`** —
`NAME_MAX_LENGTH = 120`, `NOTES_MAX_LENGTH = 2000`, `validateFieldDraft`, `validateFieldPatch`,
`mergeField`, `nextTimestamp`.

**`lib/land/geometry.ts`** — `validateBoundary(input: unknown): ValidationResult` (normalises: drops
altitude, rounds to 8 dp, removes consecutive duplicates, closes ring, CCW exterior);
`measurePolygon(g): FieldMeasurement`; `measureLine(coords): number`; `hasSelfIntersection(openRing)`;
`lambertAzimuthalEqualArea(lon0, lat0)`; `laeaRingArea`; constants `SQUARE_METRES_PER_ACRE =
4046.8564224`, `MIN_FIELD_AREA_M2 = 1`, `MAX_FIELD_AREA_M2 = 1e10`, `COORDINATE_DECIMALS = 8`,
`MAX_FIELD_VERTICES = 5000`, `AUTHALIC_RADIUS_M`.

**`lib/land/format.ts`** — `formatArea(m2, "ha" | "m2" | "km2" | "acres")`, `formatAreaAuto`,
`formatLength`, `formatLngLat(lngLat, "decimal" | "dms")`. **`lib/land/coords.ts`** —
`parseCoordinateQuery(text): { lngLat, note? } | null`.

**`lib/land/geojson.ts`** — `fieldsToFeatureCollection(fields, farms, { measure?, exportedAt? })`;
`exportFileName(prefix?, date?)`; `downloadText(filename, text, mime?)` (URL revoked after 10 s);
`parseGeoJsonImport(text, { validate, maxBytes? }): { candidates, rejected, warnings }` (throws
`GeoJsonImportError` with `code` `too_large | invalid_json | not_geojson | unsupported_crs |
too_many_features`); `EXPORT_SCHEMA = "dala.fields.v1"`, `IMPORT_MAX_BYTES` = 5 MiB,
`IMPORT_MAX_FEATURES = 500`.

**`features/my-land/map/LandMap.tsx`** — `LandMap` (`forwardRef<LandMapHandle, LandMapProps>`), load
with `next/dynamic` and `ssr: false`. Props: `fields: MapField[]` (`{ id, name, geometry, landClass }`),
`selectedId`, `editingId`, `basemap: "satellite" | "standard"`, `showBoundaries`, `showLabels?`,
`padding?`, callbacks `onSelect`, `onModeChange(mode: "idle" | "drawing" | "editing")`,
`onDraftChange(g, info: DraftInfo)`, `onDrawFinish(g)`, `onHistoryChange({ canUndo, canRedo })`,
`onPointer`, `onView(MapView)`, `onStatus`, `onTileError?`, `className?`. Handle: `startDrawing`,
`finishDrawing`, `startEditing(fieldId | DRAFT_FIELD_ID)`, `finishEditing(): PolygonGeometry | null`,
`cancel`, `undo`, `redo`, `deleteDraft`, `deleteActiveVertex(): boolean`, `flyTo(lngLat, zoom?)`,
`fitGeometry(g, { padding? })`, `fitBbox(bbox)`, `resetView`, `resetNorth`, `zoomIn`, `zoomOut`,
`locateUser(): Promise<LngLat | null>`, `setMarker(lngLat | null, label?)`. `DRAFT_FIELD_ID =
"__draft__"` (in `map/constants.ts`). Geometry from the map is closed, 9 dp, orientation not
normalised: always pass it through `validateBoundary` before saving.

**`features/my-land/map/basemaps.ts`** — `getBasemap(id)`, `EOX_S2_CLOUDLESS`, `OPENFREEMAP_LIBERTY`,
`GLYPHS_URL`, `LABEL_FONT`, `ADMIN_BOUNDARIES`, `KG_BBOX = [69.2, 39.1, 80.3, 43.3]`, env hook
`NEXT_PUBLIC_LAND_HIRES_TILES` / `_ATTRIBUTION` / `_MAXZOOM`.

**`features/my-land/map/search.ts`** — `searchPlaces(query, { signal?, countryCodes? = "kg", limit?
}): Promise<PlaceResult[]>` (throws `SearchError` with `code` `aborted | rate_limited | http | network |
bad_response`); `parseCoordinates(input)` (delegates to `coords.ts`); `NOMINATIM_ATTRIBUTION_TEXT`.

**`features/my-land/MyLandWorkspace.tsx`** — panel state machine `Panel = none | register |
details(id) | edit-details(id) | edit-boundary(id)` combined with the map `mode`. Key functions:
`startDraw`, `onDrawFinish` (validates → `register`), `saveNew` (creates farm if needed, rolls back on
failure), `saveDetails`, `editBoundary` (+ 1.5 s start watchdog), `saveBoundary` (write first, then
`finishEditing`), `editDraftBoundary` / `finishDraftEdit`, `askDeleteField`, `askDeleteFarm`,
`onImportFile` (size check before reading), `runImport` (rollback on failure), `exportFields`,
`pickPlace`, `askPersistence`. `createLiveStore()` + `InfoStrip`/`LiveCompass` for pointer/view.
Wrapped in `MotionConfig reducedMotion={reducedMotion ? "always" : "user"}`.

**`features/my-land/useLand.ts`** — `useLand(): { status, persistent, farms, fields, error?,
measurements: Map<id, FieldMeasurement>, actions: { createFarm, renameFarm, deleteFarm, createField,
updateField, deleteField } }`; every action re-reads both lists; `errorMessage(e)`.

## G. MATHEMATICAL AND SCIENTIFIC IMPLEMENTATION

Full text with formulas: `docs/MATHEMATICS.md` §11–§14.

- **Area and perimeter:** geodesic polygon on WGS 84 (a = 6 378 137 m, f = 1/298.257223563) with
  GeographicLib (Karney 2013), `Polygon(false).Compute(false, true)`, absolute value; perimeter = sum of
  geodesic edge lengths. Units: ha = m²/10⁴, km² = m²/10⁶, acre = 4046.8564224 m² (exact).
- **Centroid:** area-weighted planar centroid in an ellipsoidal Lambert azimuthal equal-area projection
  centred on the bbox centre, projected back (Snyder 1987).
- **Validation:** ordered structural checks, then duplicates, collinearity, self-intersection (relative
  collinearity tolerance 1e-10), area 1 m² … 10 000 km², ≤ 5,000 vertices; output CCW and closed.
- **References and tolerances (observed):** vs pyproj/PROJ ≤ 1.3e-11 relative (tolerance 1e-9); vs the
  closed-form authalic quadrangle ≤ 5e-12; total ellipsoid area vs 4πR_q² < 1e-10; LAEA planar vs geodesic
  ≤ 2.7e-8; Turf sphere differs by −0.17 % at 42.8° N, +0.45 % at the equator, −0.73 % at 69.6° N
  (matching the predicted R²/(MN) − 1).
- **Worked example:** 7-vertex Chuy-valley test field: 1 130 921.8962 m² = 113.09 ha = 279.46 acres,
  perimeter 4004.1855 m, centroid 42.80379° N, 74.59712° E. A 100 m geodesic "square" at 42.85° N:
  9 999.9913 m².
- **In the browser (QA):** 115,682 m² in the UI vs 115,681.8 m² from GeographicLib in the test script.
- **Limits:** area is on the ellipsoid, not sloped terrain (+1.5 % at 10° slope); accuracy is bounded by
  the drawn boundary (1 m along a 4 km perimeter ≈ ±0.4 ha), not by the arithmetic; basemap imagery is
  about 10 m.
- **Existing analytics** (unchanged): national balance, Holt-Winters forecast, Security Index, river-flow
  anomalies, seasons, carry-over (`docs/MATHEMATICS.md` §1–§10).

## H. DEPENDENCIES AND EXTERNAL SERVICES

New runtime dependencies (installed versions): maplibre-gl 6.22.0, terra-draw 1.41.0,
terra-draw-maplibre-gl-adapter 1.5.0, geographiclib-geodesic 2.2.0, idb 8.0.4. New dev dependencies:
vitest 4.1.12, fake-indexeddb 6.2.9, @turf/area 7.5.1, @turf/length 7.5.1. Unchanged: next 16.5.3,
react 19.3.1, motion 15.0.3, three 0.187.0. Offline tool: pyproj 3.8.0 (PROJ 9.8.1). E2E only:
Playwright 1.63.0 and `sharp` (not declared in `package.json`).

Install with `npm ci` (not `npm install` without the lockfile; KNOWN_ISSUES K-12). vitest was added
with `--legacy-peer-deps`.

| Service | Use | Key | Licence / policy | Verified |
| --- | --- | --- | --- | --- |
| EOX Sentinel-2 cloudless 2025 | satellite basemap | none | CC BY-NC-SA 4.0, **non-commercial** | endpoint/CORS/format in a real browser 2026-12-18 |
| EOX overlay_bright | optional labels | none | OSM ODbL | layer and PNG format 2026-12-18 |
| OpenFreeMap liberty | standard map, glyphs | none | OpenMapTiles CC BY 4.0, OSM ODbL | style URL 2026-12-18 |
| Nominatim (OSMF) | place search | none | ODbL; 1 request/s per application, no autocomplete | endpoint 2026-12-18 |
| Natural Earth (shipped) | oblast outlines | — | public domain | in repo |

Environment variables (names only): existing `BACKEND_URL`, `NEXT_PUBLIC_API_URL`, `CORS_ORIGINS`,
`CORS_ORIGIN_REGEX`, `NATIONAL_CACHE_TTL`, `WATER_CACHE_TTL`, `WARM_CACHE_ON_STARTUP`, `PORT`; new and
optional `NEXT_PUBLIC_LAND_HIRES_TILES`, `NEXT_PUBLIC_LAND_HIRES_ATTRIBUTION`,
`NEXT_PUBLIC_LAND_HIRES_MAXZOOM`. No secrets are needed.

## I. TEST RESULTS

Added 2026-12-19 (PR #17, draft): project skills in `.claude/skills/` with shared rules in `docs/SKILLS.md`;
`npm run test:e2e:smoke` and a `browser` CI job run the field-analysis browser suite against fixtures in
Chromium and WebKit; `python scripts/dala/merge_check.py --order <prs>` rehearses a merge order locally.
See `docs/REVIEW_HANDOFF.md` Entry T1.

| Check | Tree | Result |
| --- | --- | --- |
| `cd frontend && npx vitest run` | `8f72ee4` | 161 passed (reviewer) |
| `cd frontend && npx vitest run` | working tree | **163 passed**, 6 files (lead; re-confirmed by the docs agent) |
| `npm run typecheck` | working tree | 0 errors |
| `npm run lint` | working tree | clean |
| `npm run build` | working tree | OK; `/my-land` static |
| `cd backend && python -m pytest -q` | working tree | 21 passed |
| `python -m pytest -q tests` | working tree | 29 passed (World Bank blocked in the container; fallback) |
| E2E first run | `8f72ee4` | 20/22 PASS; failed: 20 (QA-1 layout), 16.2 (QA-2 Show all after search) |

**E2E re-run on the fixed tree: 22/22 PASS** (final run, 2026-12-18, no CSS workaround; details in `docs/TESTING.md` §6).
(Command: `QA_NO_SHIM=1 node frontend/e2e/my-land.e2e.mjs` against `npx next start -p 3200` and the
backend on :8000.)

Export script (`python3 scripts/export_project_context.py`) was run by the docs agent on 2026-12-18;
the secret scan over all exported files reported no findings (details in the generated
`MANIFEST.md`).

Not verified automatically: real providers, Safari/Firefox, real GPUs and touch devices, geolocation,
private mode, screen readers, reduced motion, large imports (full list: `docs/TESTING.md` §7).

## J. VISUAL IMPLEMENTATION

Design: dark "ink" interface consistent with the rest of the site; the agricultural accent is agri
green `#a3c98b`; fields are coloured by land class within the green family (agricultural field
`#a3c98b`, pasture `#c8d48a`, orchard `#7fc79a`, greenhouse `#dbe7ef`, other `#94a3b8`); the selected
field gets a thicker light outline with a dark casing; active vertex is an amber ring. Desktop: left
farm panel (336 px), right context panel (360 px), drawing toolbar centred between them, info strip
with coordinates, zoom and scale. Mobile (< 1024 px): bottom sheet with a summary, hidden while drawing
or editing; larger vertex handles for touch.

Screenshots in `docs/screenshots/` were produced by the e2e script with **synthetic stub tiles** (a
patchwork labelled "SYNTHETIC TEST TILE"), not real imagery. The first-run set was taken on `8f72ee4`
with the layout bug visible ("as shipped"); the e2e re-run may regenerate them on the fixed tree.

| File | Shows |
| --- | --- |
| `01-homepage.png` | Homepage, Explore view (regression) |
| `02-overview.png` | Overview view (regression) |
| `03-my-land-initial.png` | My Land initial state (Kyrgyzstan extent, empty list) |
| `04-satellite-map.png` | Satellite basemap at zoom 15 (stub tiles) |
| `05-polygon-drawing.png` | Drawing a pentagon with live area |
| `06-completed-field.png` | Registration panel after finishing the polygon |
| `07-field-info-panel.png` | Field details panel |
| `08-saved-farm-management.png` | Three fields across two farms |
| `09-mobile.png` | Mobile (iPhone 13) layout; also `09b`–`09d` for drawing, register, saved |
| `10-empty-state.png` | Empty state after deleting all farms |
| `11-validation-error.png` | Crossing point refused while drawing |
| `12-water-entry-point.png` | "Analyze a field" entry on the Water page |

Also included: `09b`–`09d` (phone drawing, registration, saved), `10-edit-boundary-dragged.png`,
`11b-validation-two-points.png`, `15a-layers-satellite.png`, `15b-layers-standard-map.png`. All were
taken in the final 22/22 run on the fixed build; the first-run bug screenshots were removed because
the bugs they showed are fixed.

## K. DEPLOYMENT STATUS

- **Branch:** `feature/my-land`. **Commits:** `8f72ee4`; working-tree fixes to be committed by the lead
  (commit id added at push).
- **Deployed:** **NO.** Production `https://kg-energy-dashboard.vercel.app` serves `main` (per the
  lead), which does not contain My Land.
- **Pull request:** draft PR from `feature/my-land` into `main` (link in the PR list of the repository; opened 2026-12-18).
- **Preview:** Vercel may build a preview deployment for the PR if the Vercel GitHub integration is
  enabled for the repository; whether it is enabled is unknown.
- **Requirements to deploy:** none beyond merging; My Land needs no new environment variable, secret or
  backend change. Optional `NEXT_PUBLIC_LAND_HIRES_*` must be set before the build if a keyed imagery
  provider is adopted.
- **Legacy Streamlit app:** unaffected.

## L. KNOWN ISSUES

Summary (full list with repro, files, cause and fix: `docs/KNOWN_ISSUES.md`):

- **High (product/legal):** EOX imagery is non-commercial and about 10 m (K-01).
- **Medium:** local-only data can be evicted (K-02); real providers not covered by automated tests (K-03);
  global 3D stage still runs on `/my-land` (K-04); `npm install` without lockfile crashes (K-12); not
  deployed and CI does not run vitest (K-19).
- **Medium-Low / Low:** map camera ignores reduced motion (K-05); Nominatim limit per browser (K-06);
  no map focus outline / keyboard drawing (K-07); faint text contrast (K-08); silent refusal of crossing
  points (K-09); import reload per field (K-10); reload error reported as save error (K-11); schema
  version stamping (K-13); edited imported boundary keeps `imported` (K-14); label font (K-15); mobile
  attribution (K-16); draft contrast on light map (K-17); large files (K-18); non-atomic rollback (K-20);
  tabs not synced (K-21); and minor UX items (K-22 to K-26).
- **Resolved this session (pending re-test):** QA-1 … QA-5, review 1–8 and several follow-ups (§2 of
  KNOWN_ISSUES).
- **Pre-existing:** synthetic fallback national series, modelled single-cell river flow, synthetic
  monthly history, sparse Toktogul data, forecast and cache issues (§3 of KNOWN_ISSUES).

## M. NEXT DEVELOPMENT PHASE

**Phase 2 — Sentinel-2 L2A NDVI/NDMI for a saved field, through the existing FastAPI backend.**

- **Scope:** for a field the user explicitly chooses to analyse, find Sentinel-2 L2A scenes over a date
  range (STAC search), mask clouds, shadows and cirrus with the SCL band, compute NDVI
  ((B08 − B04)/(B08 + B04)) and NDMI ((B8A − B11)/(B8A + B11), band choice to confirm) over the field
  polygon (zonal statistics: mean, median, min, max, standard deviation, pixel count), and return a
  time series.
- **Contracts already in place:** `SatelliteObservation`, `VegetationIndex`, `ObservationQuality` and
  `FieldAnalysisService` in `frontend/lib/land/types.ts`. A frontend `FieldAnalysisService`
  implementation would call PROPOSED backend endpoints (`docs/API_REFERENCE.md` §6.1).
- **Candidate new dependencies:** backend `pystac-client`, `rasterio` and/or `rioxarray`, `shapely`,
  `numpy`; or delegate raster work to a titiler or openEO route.
- **Outstanding decisions:** data provider (Copernicus Data Space Ecosystem, Microsoft Planetary
  Computer, Element84 Earth Search); compute location (Render backend vs a hosted processing API);
  caching of results (per field hash and scene id); sending boundaries to the backend only on explicit
  user action and never storing them without accounts; rate limits and costs.
- **Risks:** cloud cover (few usable scenes in some seasons); 10 m / 20 m pixels vs small fields (a 1 ha
  field is about 100 pixels at 10 m and 25 at 20 m; edge pixels mix neighbouring land); Render free
  tier memory and request timeouts for raster reads; provider rate limits; misinterpretation of index
  values by users.
- **Acceptance criteria:** (1) for at least three synthetic test polygons and fixed scenes, index
  statistics match an independent computation (e.g. a notebook on the same COGs) within a documented
  tolerance; (2) SCL masking rules documented and unit-tested; (3) observations with too few valid
  pixels are shown as unusable, not as values; (4) no boundary leaves the device without an explicit
  action, and the backend does not persist it; (5) response time and memory measured on the chosen
  hosting plan; (6) every value displays scene id, date and resolution.

## N. INFORMATION NEEDED FROM THE PROJECT OWNER

1. **Commercial or non-commercial use?** This determines whether the EOX Sentinel-2 cloudless basemap
   (CC BY-NC-SA 4.0) can stay. Any paid tier or contract that counts as commercial requires another
   provider or a licence.
2. **High-resolution imagery:** do you want to create an Esri (ArcGIS Location Platform) or MapTiler
   account and key? It plugs in through `NEXT_PUBLIC_LAND_HIRES_*` without code changes, but the key is
   visible in the browser and the provider's terms apply.
3. **Sentinel-2 provider for Phase 2:** if Copernicus Data Space Ecosystem is chosen, an account is
   needed for some of its APIs; alternatively Planetary Computer or Earth Search.
4. **Merge and deploy:** do you accept Phase 1 for merge to `main` (which deploys it to production)?
5. **Render plan:** is the API staying on the free plan? Its memory and timeouts limit Phase 2
   processing on the backend.
6. **Search volume:** do you expect enough users that Nominatim needs a caching proxy or another
   geocoder?
7. **Farmer testing:** can My Land be tried with the 2–3 farmers in your interview plan, to compare
   DALA areas with areas they know?

## O. REVIEWER CONTEXT

Brief for an external planning assistant:

- DALA is a sourced, honest water/energy/agriculture site for Kyrgyzstan (Next.js 16 + FastAPI; legacy
  Streamlit). Rule: never invent data, results or quotes.
- Phase 1 "My Land" (branch `feature/my-land`, not merged): farmers draw or import field polygons on
  keyless imagery (EOX Sentinel-2 cloudless, 10 m, **non-commercial licence**), get geodesic WGS 84
  areas (GeographicLib, verified against PROJ to ~1e-11), and store everything locally in IndexedDB
  behind a `LandRepository` interface. GeoJSON import/export. No backend change; no analysis yet.
- Quality: 163 unit tests; first browser QA 20/22 on `8f72ee4`; both failures and all review
  "must fix" items fixed in the working tree; e2e re-run result in `docs/TESTING.md` §6.
- Main risks: imagery licence and resolution; local-only data (eviction, no multi-device); third-party
  rate limits (Nominatim); a second WebGL context from the global 3D stage on `/my-land`.
- Next: Phase 2 Sentinel-2 L2A NDVI/NDMI via the backend (provider, compute and privacy decisions
  open), then accounts (PostGIS schema proposed), multilingual UI, and validation with real farmers.
- Read first: `docs/HANDOFF.md`, `docs/DECISIONS.md`, `docs/KNOWN_ISSUES.md`, `docs/ROADMAP.md`.
