# DALA review handoff (Claude → independent reviewer)

Shared progress record, one entry per piece of work, begun with the Phases 2–4 build. Newer entries are
towards the top, but entries of pull requests that were open at the same time were placed apart on
purpose, so read the dates. Earlier entries are kept as history: their "draft" and "not merged" lines
describe the day they were written (all pull requests up to #32 have merged). The reviewer is a separate
fresh Claude thread (`docs/TARGET_ENVIRONMENT.md` §1.1); before 2026-12-20 it was ChatGPT.
**Nothing here is field-validated.** All field geometries are fictional.

## Entry W3 — 2026-12-22, ERA5 build: sequential requests

**Request:** the owner reported that Copernicus rejects some requests as too many in a short time. **Base** `main`
`6c8cd30`. **Changed:** `scripts/weather/era5_baseline.py` (one request at a time, waits of 1/5/15 min, `CdsError`,
`BudgetReached`, stop rules, `PointStore`), `.github/workflows/weather-baseline.yml` (cache for finished points, step
time limit), `ci.yml` (one step for the new test file), tests in `backend/tests/test_weather_baseline.py` and
`test_weather_cds_client.py`, documents. **Mathematical changes:** none. **Reproduce:** `cd backend && python -m pytest -q tests/test_weather_baseline.py`. The CDS is replaced by
stand-ins; no real request was made from the container. **Rejection path** (source of ecmwf-datastores-client 0.6.0,
and the real client against a local server): a job rejected later is reported as `ProcessingFailedError` or as HTTP
400 from `/jobs/<id>/results`, both retried; only a 4xx on the submission (`/execution`) is final.
**Pre-check** (`dala-reviewer`, on `cb2d8b8`) found, and this version fixes with tests: the HTTP 400 rejection was
taken as final; after a refusal the next point was still requested; a key pasted with a line break could be printed;
the refusal counter was not reset by a bad series; points of an unfinished tile were thrown away. The client's own
retries were cut from 20 to 6 per call.
**Second pre-check** (on `6a5f1b6`), fixed with tests: the client itself repeated an HTTP 429 submission every 60 s
(24 submissions for one point), now one submission per wait; a request could start 30 minutes past the budget, now
none starts after 280 minutes, which leaves 50 for the last one; a failed cross-check was repeated from the same kept
points, now dropped; an incomplete kept point was accepted; an HTTP 401 before the submission was not final; tiles
that received points counted as refused in a row.
**Third pre-check** (on `36a0e0f`), fixed with tests: dropped points came back from an older cache; a submission could
follow the client's own retries past the budget; the wrapper's installation was untested.
**Fresh-thread review** (on `3076ec8`): not ready, five findings, all reproduced and fixed. 1 (high): a lost answer or
failed polling left up to 8 jobs active; now the account's job list must be empty before a submission, a job is resumed
after a polling failure and deleted when given up. 2: polling had no end; now 20 minutes past the budget, and the build
step has its own limit (315 of the job's 330 minutes). 3: points were dropped before publishing; now when the published
manifest names their tile. 4: no wait between refused tiles; now 15 minutes. 5: kept points were not range-checked; now
with the backend's own `extract_point`. `test_weather_cds_client.py` runs the real client against a fake service: 6 of
its 14 tests fail on `3076ec8`, all pass now. Unknown jobs are waited for, not deleted: one may be the owner's own.
**Pre-check of the fixes** (on `af5475c`): one low finding. With every connection timing out after the budget the run could
reach 322 minutes; the budget is now 265 instead of 280.
**Open question for the reviewer:** the job list's `status` filter is taken from the client's source and is not
confirmed against the live service; if the service refused it, the run would stop at once with the reason in the log.
**Not checked:** a real run with this version; the duration of one request; the Actions cache steps.
**Production, same day:** `weather-ingest` run 50965427526 succeeded (60 tiles) and three fictional points
(42.81 N 74.64 E, 40.52 N 72.80 E, 41.43 N 76.00 E) were answered from ECMWF tiles without `fallbackFrom`: ECMWF weather
is LIVE VERIFIED at the API. The past-years baseline still came from Open-Meteo's archive.

## Entry T5 — 2026-12-22, PRs #25 to #32 merged; status documents updated

**Merged by the owner**, with merge commits, in this order: #25, #26, #27, #28, #29, #30, #31, #32 (03:08 to 03:13 UTC).
`main` is `18f664f`. Its tree is `d72d1df`, the exact tree of the last rehearsal, so the combined test results
below describe `main` itself. Heads merged: #25 `f474c89`, #26 `6b6d30f`, #27 `c68a70e`, #28 `50303be`, #29 `05964f8`,
#30 `d2436a9`, #31 `cee004b`, #32 `f8cbb97`.

**Last rehearsal (2026-12-20, after Entry T4's record; #28, #30 and #31 had moved).** 56 ordered pairs and 62 full orders
without conflict, one tree. On it: backend 655 passed, 5 skipped (psycopg, eccodes not installed); shared analytics 29;
`verify.py --quick` 278 checks, 0 failed (repeated on this branch 2026-12-22, same result); frontend unit 320 passed,
3 skipped; lint, type check, build clean; field-analysis 8/8 and stage 8/8 (Chromium; stage also on Playwright WebKit),
i18n 12/12, a11y pass, stress pass. Not rerun on that tree: my-land, and field-analysis on WebKit (both passed
on the pass before it).

**This change:** documents only (HANDOFF, ROADMAP, DEVELOPMENT_STATUS, DEPLOYMENT, KNOWN_ISSUES, PROJECT_CONTEXT,
DATA_SOURCES, this file, CHANGELOG). A separate-context pre-check of `7574487` confirmed heads, order and live values and
found five stale or loose wordings; four are fixed. The fifth (ARCHITECTURE §15.1 says weather is "normally" read from
ECMWF tiles) describes the design and stays; HANDOFF says no tiles exist yet.

**Not checked:** an analysis on production after the merges; a real phone; either weather workflow (no run exists yet).

## Entry L1 (PR #41) — 2026-12-22, nine problems found by the live test, eight fixed (draft, not merged)

| | |
| --- | --- |
| Branch and base | `claude/project-thread-yl8qtc`, cut from `main` `6c8cd30`, refreshed with `main` several times. Since the last refresh it contains #43 (`b237457`), so merge #43 first |
| Request | The owner asked to test the live site ("test everything and verify it all works"); this pull request fixes what that found. The problems are KNOWN_ISSUES LT-01 to LT-09 |
| Backend | `fieldanalysis/service.py` (which passes are read, statuses, counts), `satellite.py` (`read_mask_fractions`), `api/electricity.py` (peaks), `energy_dashboard/policy.py` (scenario text), `app.py` |
| Frontend | `AnalysisPanel.tsx`, `payload.ts` (`INPUT_LIMITS`), `explain.ts`, three languages, `scene/Markers.tsx` with `lib/declutter.ts`, Overview, Water page, phone sheet |
| Mathematics | No formula, threshold or engine version changed. New is which passes are chosen (MATHEMATICS §15.4) and which months the peaks come from |
| Status | IMPLEMENTED and TESTED. Not LIVE VERIFIED |

**Reproduce.** LT-01: `backend/tests/test_fa_pass_search.py` (synthetic scenes, no network); live, `/observations` for a fictional field
near Bishkek, 2026-11-07 to 2026-12-22, answered `no_clear_scene` with 6 of 11 passes on `main` and finds 2026-11-08 here (11 of 11
checked, 6.2 s from the container). LT-03, LT-08, LT-09: `field-analysis.e2e.mjs` checks 6 and 9. LT-05, LT-06, LT-09: `stage.e2e.mjs`
check 9. LT-04: `tests/test_reporting.py`. LT-07: `test_forecast_peaks_belong_to_the_next_12_months`.

**Tests before the fix.** Run on the code before each fix, these failed: 15 pass-search tests, 18 frontend unit tests, 2 on the scenario
text, 2 on the peaks, and the form-limits contract. The new browser checks run against the page of `main`: stage check 9
fails on every point (hidden indicators, 35 labels drawn with overlaps at both widths, the Water sentence), and field-analysis checks 6 and 9 fail.

**Old and new versions together (Chromium, fixtures).** New page with the backend of `main`: field-analysis 9/9. Page of `main` with the
new backend: its own field-analysis suite, 8/8. The fixtures have a clear image, so the old page with a new status was
checked in the code only: it shows an unknown status code as plain words.

**Pre-check of `ade0bf1`, round 1 (reviewer and security roles, same model, started by this thread).** All findings were reproduced and fixed
in the next commit; 10 of the new pass-search tests fail on `ade0bf1`.

| Finding | Outcome |
| --- | --- |
| High: the form allowed 1000 mm for a watering, the engine 300; planned 0, root depth 0.14 and two waterings on one day also passed the form. The contract test built only the request model | `INPUT_LIMITS` corrected, `overwateredDates` added, the test now posts to the endpoint; two missing refusal texts added in three languages |
| Medium: "could not be read" was said of images that were read or never tried | Read, failed and not tried are counted apart; `/history` tries the next tile when the first misses the field |
| Medium: a newer pass that failed to read was not mentioned beside the image shown | `newerPassesUnread` and a sentence |
| Medium: answers without counts (old backend, saved results) could still say "none" | The page compares them with the notes, rejected images and `found` |
| Medium (security): an outage or slow provider held an analysis slot about four times longer; the repeated search could fall back to 60 single requests | Batches, 45 s limit, stop on failure, no fallback on the repeated search |
| Low: a total shown for a cut-off search; "Nothing was sent"; cost stated in passes, not reads; an image without a time caused an error | Corrected |

**Pre-check of `6ab4429`, round 2 (reviewer role).** Its 1000 random archives found no false "none", no lost pass and no broken bound; history
for a normal season equals `main`. Fixed afterwards, with 7 tests that fail on `6ab4429`:

| Finding | Outcome |
| --- | --- |
| Medium: a field too narrow for the pixels was told that no image was clear, and older images were read in vain | `clear_scene_not_measurable`, no look-back |
| Medium: `/history` made up to four times as many failing reads in an outage | Stops after four failed reads in a row, 80 s, or twice the images asked for |
| Medium-low: the warning about unread newer images could be wrong or missing | Counted by pass; a failed tile beside one that shows the whole field is ignored; undated images count |
| Low: the repeated search ignored the time limit; wording | Fixed. A catalogue image from an unexpected host still fails the whole search, as on `main` |

**Pre-check of `238646b`, round 3 (reviewer role).** Nothing serious; 1200 random archives without a false status, history of a normal season
byte-identical to `main`. Five small points fixed afterwards: cloud over part of a very small field was blamed on the field; the
counts were missing beside `clear_scene_not_measurable`; an old answer with unchecked images could say "no image"; the `/history` limits now
hold between the tiles of a pass; a newer pass shown only in part could miss the warning. No fourth round was run, so these last fixes
are covered by their tests only.

**Results.** Full run on `238646b` (Chromium, fixtures): backend 695 passed, 5 skipped (psycopg and eccodes not installed); shared analytics 33;
frontend unit 351 passed, 3 skipped; type check, lint and build clean; `field-analysis` 9/9, `i18n` 12/12, `a11y` and `stress` passed,
`stage` 9/9, `my-land` 22/22. An earlier `my-land` run failed once on check 8 while other suites were running (LT-11). After
round 3 and with `main` `bb48d7e` (#35) merged in: backend 737 passed, 6 skipped; analytics 33; frontend unit 351 passed, 3 skipped; type check,
lint, build clean; `field-analysis` 9/9. The other browser suites were not rerun, because only the satellite service and one text
function had changed. CI also runs `field-analysis` and `stage` in Chromium and Playwright WebKit.

**After CI.** Check 9 of `field-analysis` failed in CI on Chromium at `238646b` and on both engines at `fba432d`. Cause: a real,
older defect (LT-12), now fixed; the check holds the device store busy for 2 s and fails every time on the old form. The smaller SoilGrids request was
taken back (LT-02), so `soil.py` is as on `main`. Results on
the final code: backend 736 passed, 6 skipped (one test less, the soil request); frontend unit 351 passed, 3 skipped; type check, lint, build clean;
`field-analysis` 9/9 on Chromium and Playwright WebKit; `a11y`, `stress`, `i18n` passed; `my-land` 22/22. `stage` was not rerun locally. The form
lock was not in any pre-check round.

**Separate review of `e997975`** ([on GitHub](https://github.com/Suiunibraev/kg-energy-dashboard/pull/41#pullrequestreview-6455485781)): nothing blocks merging, four
low points, all done afterwards. F1: tests added for the Streamlit peaks (`tests/test_app_monthly.py`, runs the page), the 60 % share of an older pass and
the oldest pass of a cut-off search; each fails when its behaviour is broken as the reviewer described. F2: storage that never answers no longer
locks the form (LT-12); check 10 fails without the time limit. F3, F4: MATHEMATICS §15.4 and DEPLOYMENT. **Only F2 changes behaviour and needs a
re-check** (`frontend/lib/land/analysis/store.ts`). Results: backend 739 passed, 6 skipped; analytics 34;
frontend unit 352 passed, 3 skipped; type check, lint, build clean; `field-analysis` 10/10 on Chromium and Playwright WebKit; `a11y` and `stress`
passed; `my-land` 22/22. `stage` and `i18n` were not rerun locally.

**Merged with `main` `5004c8b`** (#39, #38, #42, #36). Conflicts: the import line of `AnalysisPanel.tsx` (both sides kept) and four documents
(`/observations` and `/history` rows from here, the `/weather` row from `main`). `service.py` merged by itself: #39 changed the weather part, this branch the
satellite part. New together: the wait for a place from #38 and the look-back add up (LT-01). Results on the combined tree: backend 951 passed, 6 skipped;
analytics 34; frontend unit 364 passed, 3 skipped; type check, lint, build clean; `field-analysis` 10/10 on Chromium and
Playwright WebKit, `stage` 9/9, `i18n` 12/12, `a11y` passed. `my-land` (22/22 before this merge) and `stress` were not rerun: `main` brought no change to
the map page.

**Re-check of `551e578`.** R1 (medium, data loss) and R2 (low), both from the 5 s limit in `83de9d8`: reproduced as checks 11 and 12, which fail on `551e578`, and
fixed. R3 (low): these checks and check 9 hold the store until the test releases it, not for a fixed time. The limit is no longer in the store but in the form, and the form never writes over a record it has not read (LT-12). New sentence
`storageKept` in three languages (ru/ky drafts). `main` `d89fe6c` (#37, #44) is merged in,
without conflicts. Results on the combined tree: backend 1073 passed, 6 skipped; analytics 39; frontend unit 393 passed, 3 skipped; type check, lint, build clean;
`field-analysis` 12/12 on Chromium and Playwright WebKit, `stage` 9/9, `i18n` 12/12, `a11y` passed. `my-land` 22/22 and `stress` passed with the storage
fix, before #37 and #44 were merged in.

**Re-check of `ccfb7a1`: passed, nothing blocks merging.** R4 (low): an analysis still waiting for slow storage was written after its field had been
deleted, because the save read and wrote in two steps. Now `putFirst` does both in one database transaction, so a delete or clear asked for later always comes
after it. Check 14 fails on the page of `ccfb7a1` (one analysis left). A first version of this fix kept the older of two analyses run while storage
was busy; found while rereading it, check 15 fails on that version. **This fix (`store.ts`, `save` in `AnalysisPanel.tsx`) came after the re-check.** The
reviewer's note on the My Land suite is LT-13.

**Merged with #43 at `b237457`**, which contains `main` `4635cb5` (#45, #46). Conflicts only in the state lines of DEVELOPMENT_STATUS, HANDOFF and ROADMAP. Both
branches had added a check 9 to `field-analysis.e2e.mjs`; the ranges check is now **13** (the entry of #43 still calls it check 9). The typing problem noted under FA-24 is the
one the form lock fixes. Results on the combined tree: backend 1199 passed, 6 skipped; analytics 39; frontend unit 419 passed, 3 skipped; type check, lint,
build clean; `field-analysis` 15/15 on Chromium and Playwright WebKit; `stage` 9/9, `i18n` 12/12, `my-land` 22/22, `a11y` and
`stress` passed (Chromium).

**For the reviewer.** (1) Is any path left where "none" is said although a pass was not judged? (2) Are the masks of 24 older passes and 4 further
analyses, with one more search, an acceptable load, given two analyses at a time per server? (3) `/history` still opens only 2 or 3 images
per season and says so: is that enough? (4) The new Russian and Kyrgyz sentences are unreviewed drafts.

**Not checked:** production (`/soil` timing above all, LT-02), a real phone, a real screen reader, Safari.

## Entry K1 — 2026-12-22, My Land: K-05, K-07, K-08, K-09, K-21, K-22 and two data losses (draft, not merged)

- **Branch:** `claude/project-thread-kczoc7`, stacked on `claude/project-thread-yl8qtc` (Entry L1). Merge that one
  first with "Create a merge commit", then retarget this to `main`. Frontend only; no API, schema or engine change.
- **Request:** the owner asked for ten long tasks to run unattended; this one is the open My Land issues. The
  coordinating thread added the two data losses (K-29, K-30), reported by another thread.
- **Acceptance checks:** browser checks 21–31 in `frontend/e2e/my-land.e2e.mjs`
  (`ONLY=21,…,31`). On the unfixed build (code of `6ab4429`) checks 21–28 all failed; check 24 then showed no
  message, check 28 showed the stored good result overwritten, and check 27 first failed on a wrong button name in the
  check itself, which was corrected before the fix was tested.
- **Look hardest at:** `AnalysisPanel.tsx` (what is stored, and when, including a run that finishes after more typing);
  `addCornerAtCentre` in `LandMap.tsx`, which sends synthetic pointer events to Terra Draw; `useLand.ts` keeping the
  old object for a field whose `updatedAt` did not change.
- **Pre-check** (the `dala-reviewer` role, at `3301bdb`; not the independent review) found: typing in one tab
  overwrote what another tab saved or cleared; typing after a failed read overwrote the unread record; a field change
  from another tab left a run stuck; a stale "could not be saved" note; contrast 3.9:1 on the selected row; "not
  replaced" claimed after a write that had failed; and, older than this change, a phone lost the new-field form on
  "Adjust boundary". All are fixed, with checks 29–31, the tinted rows in check 22 and `saved-inputs.test.ts`. The
  fixes themselves were not reviewed again.
- **Anything reading a stored analysis record** must compare `result.inputsHash` with the hash of the stored inputs:
  the two can now differ.
- **Run on `7b6e428`:** backend 736 passed, 6 skipped; Streamlit 33; frontend unit 362 passed, 3 skipped; type
  check, lint, build; Chromium browser suites field analysis 9/9, My Land 33/33, languages 12/12 three times,
  accessibility, stress, stage 9/9; Playwright WebKit field analysis 9/9 and My Land checks 21–31. Fixture backend,
  synthetic satellite values, stubbed map tiles.
- **Also changed:** `i18n.e2e.mjs` check 6b read the wrong box (T-06, cause found). The stress suite failed once
  and its cause is not established (T-11).
- **Limits:** K-07 (corner editing), K-09 (concave refusal), K-30 (partly failed runs). Keyboard drawing was not
  tried with a screen reader or on a physical device. Test fields are synthetic and map tiles are stubs.

**Merge with PR 41 at `ccfb7a1` (same day).** PR 41 fixed the same danger from its side (LT-12: never write over a stored record that
was not read). Its rule is kept and save-as-typed obeys it: nothing typed is written until the record has been read; if the read shows
nothing was saved, what was typed meanwhile is saved then. A run that fetched nothing is not written while the stored result cannot be
read in time.

**Separate-context pre-check of `5af034a`** (same model, a component harness without a DOM or browser) found: a late save not announced
to other tabs (F1), Clear undone by a run in another tab (F2), a failed save's warning cleared while the value was still unsaved (F3),
messages outliving the result they describe (F4, F5), a filled form with nothing stored after Clear (F6), a Clear button for a record
never shown (F7), wording (F8). All were fixed; F1 to F7 have browser checks 32 to 35, which failed before the fix. Clear now also
empties the form. These fixes have not been reviewed again at that point.

**Separate review of `10d14ac`** (another thread, Chromium, fictional fields): a partly failed run replaced a full saved result; an empty
"Add a watering" row was saved as 30 mm; the not-saved warning vanished on Analyze then Cancel; two tabs could lose a watering without
a message; an old run could overwrite another tab's newer result. All were reproduced with the reviewer's probe and fixed (browser checks
36 to 41; unit tests for the guarded write, `keepsSaved` and `showableResult`).

- **Two tabs:** no merging. A write is refused when the stored record is one the form was not shown, or was removed; the form then saves
  nothing more and says so. The reviewer's probe checks 50, 51 and 53 expect both waterings to be stored; here the second tab is told that
  its entry is not saved, as the coordinator preferred.
- **Older result:** after an input changes, the last result stays, marked with its date. This needs the inputs saved with the result; older
  records without them are hidden as before. A change of boundary, crop or engine version still hides it.
- **Not changed:** the details form (K-32).

### Second look at 2bb7aef (separate review, 2026-12-22) and fixes

The four findings of the first review were resolved. Two more changes were asked for, and one fix for a possible cause of T-12.
Each got a check in `my-land.e2e.mjs` that failed on `2bb7aef`'s app code first:

- **Check 42.** An offline run while storage was slow left the empty run in the panel's record, so the next typed watering wiped the
  saved result. Now what the panel last saw stored counts when storage does not answer.
- **Check 43.** The "older result" banner was far above the water figures on a phone. The water section now says so itself.
  The ru and ky sentences are drafts.
- **Check 44.** Import before the field database opened failed with a fading message. The dialog now waits for the stored data.

## Entry W2 (follow-up to PR #29) — 2026-12-20, past-years comparison from ERA5

**Branch** cut from PR #29's head `05964f8` (a linear chain: it contains #29 and merges after it).
**Owner's request:** the owner chose "Copernicus ERA5 directly" for the past-years comparison (decision card,
2026-12-20 16:11 UTC), then asked for overnight work without further questions. **Head and test results:**
see "Evidence" (the commit tested is named in the pull request).

### What changed
- `backend/app/fieldanalysis/era5_daily.py`: CSV parsing with unit and column refusals, Asia/Bishkek local
  days from hourly values, ET₀ with `weather.compute_et0`, the 30-day windows. MATHEMATICS §15.12.
- `scripts/weather/era5_baseline.py` + `.github/workflows/weather-baseline.yml`: one CDS request per grid point
  (`cdsapi`, hash-pinned in `scripts/weather/requirements-era5.txt`), tiles nearest the Chuy valley first, a
  time budget per run, resume from the published manifest; release `weather-baseline` (separate from
  `weather-data`, whose publish step prunes unknown assets). Build job read-only with the CDS key in one step;
  publish job runs only the GitHub CLI.
- `providers/era5_store.py`, `service._baseline_era5`, `service._era5_comparison`: ECMWF path ranks P30 and
  CWB30* (P − ET₀ at the ECMWF grid height, computed on copies before the field-height adjustment) against
  ERA5; one point kept in memory; Open-Meteo archive fallback with `fallbackFrom`.
- `/status` provider list (ERA5, Copernicus DEM); frontend types and the baseline credit.

### Evidence
- Unit tests: `test_fa_era5.py` (hand-calculated window boundaries, trapezoid, missing hours, eq. 7 inversion,
  one day's ET₀ against a direct `fao56` call, windows, store reader, service paths, status) and
  `test_weather_baseline.py` (offline build of one tile from SYNTHETIC hourly files, resume, budget, refusals,
  workflow permissions).
- Final run on the commit after the second pre-check's fixes: backend 578 passed, 1 skipped; analytics 29; frontend
  unit 288 passed, 3 skipped; type check, lint and build clean; field-analysis browser suite 7/7; i18n 11/12 — check
  6b ("Russian shows 12,5") failed, the known intermittent T-06, which earlier runs on this branch passed (12/12);
  not re-run to green. Rehearsal: `origin/main` (`26ec3a9`) is already contained in the branch, and #29's head
  (`05964f8`) is its base, so merging #29 then this branch gives exactly the tested tree.
- Not done: no real ERA5 download (the CDS host is not reachable from this container and no key exists yet). The
  CSV layout (zip archive, `valid_time`, `latitude`/`longitude`, short names `t2m` … `ssrd`, SI units) was taken
  from published client code (SUEWS `supy.util._era5`), and the parser refuses any other layout. The hourly
  accumulation convention (value covers the hour ending at the valid time) is the documented ERA5 convention,
  not checked against our own download. Speed of the CDS time-series service for 960 points is unknown.

### Pre-checks of `00d24a7` (same model, started by this thread; not the fresh-thread review)
Three role runs: `dala-reviewer`, `dala-math` (an independent stdlib reference written from the specification
matched `daily_values`, `point_series` and `windows` within 1e-13 on 1965 synthetic days; no arithmetic error)
and `dala-security` (no critical or high finding). Every fix below has a test that fails on `00d24a7`.

| # | Finding | Fix | Test |
| --- | --- | --- | --- |
| R-F1 | one failing point ended the run and lost every finished tile; a persistent failure blocked all later tiles | per-tile failure is skipped and retried next run; manifest rewritten after each tile; upload and publish run even if the job fails or times out | `test_a_failing_tile_does_not_discard_or_block_the_others`, workflow test |
| R-F2 | a dropped tile download (urllib3 error while reading the body) became HTTP 500 | `http.get_json` treats urllib3 errors as network errors (`unreachable`) | `test_dropped_download_falls_back_instead_of_a_500` |
| R-F3, S3 | tile point not checked against the requested cell; `Infinity` and impossible values accepted | `extract_point`: 16 points, matching coordinates, finite values within 0–1000 mm (P) and 0–30 mm (ET₀); `get_json` rejects NaN/Infinity | `test_reordered_points_…`, `test_implausible_or_infinite_values_…`, `test_json_infinity_…` |
| R-F4 | percentiles from fewer than 20 years | ERA5 path: none below 20 (`insufficient_baseline_years`); the older archive path is WX-07 | `test_too_few_years_give_no_percentile` |
| R-F5, M-F3 | missing ECMWF grid height treated as 0 m | CWB30 percentile withheld, `grid_elevation_missing` | `test_missing_grid_height_…` |
| M-F1 | comparison ET₀ used the field's latitude, the baseline the grid point's | grid-point latitude | `test_comparison_cwb_ignores_the_field_height_adjustment` (direct fao56 recomputation) |
| M-F2 | comparison ET₀ fell back to RH when dew point was missing; the baseline uses dew point only | dew point only; the window is then incomplete | `test_missing_dew_point_is_not_replaced_…` |
| S1 | a lost manifest (failed upload after `--clobber`) made the prune delete published tiles | builder rebuilds the manifest from the release's asset names; prune keeps the previous manifest and removes nothing without one | `test_manifest_rebuilt_from_release_assets_when_missing`, `test_previous_manifest_is_written_…` |
| S2 | each uncached point re-downloaded and parsed the whole tile; concurrent downloads unbounded; 8 MB cap | one download at a time; all 16 points cached packed (`array('d')`); failures remembered 10 min; cap 4 MB | `test_one_download_serves_every_point_…`, `test_a_failed_tile_is_not_retried_…` |
| S4 | publish uploaded any `n*.json`/`s*.json` | names checked against the tile pattern before upload | workflow test |
| S6 | `\d` matches non-ASCII digits | `[0-9]` in both tile-name patterns (ERA5 and ECMWF) | `test_tile_names_need_ascii_digits` |
| S7 | `CDSAPI_URL` could send the key elsewhere | refused unless on `https://cds.climate.copernicus.eu/` | `test_key_is_sent_only_to_the_cds` |
| R-F7 | "Asia/Bishkek local days" is wrong for 1991–2005 winters (UTC+5) | wording: fixed UTC+6 | docs only |
| R-F8–F10 | API reasons, 0.30 mm CWB rounding bound, "cannot touch" overstated | docs corrected | — |

Second pre-check (`dala-reviewer`, on `b78c144`): items 2, 3, 5, 6, 8 confirmed fixed with its own reproductions
(independent recomputation of `cwb30CompareMm`: 9.615889 vs 9.615888607; loopback sockets for dropped and
stalled bodies; 32 threads on one uncached tile → one download). New or remaining, all fixed in the next commit,
each with a test that fails on `b78c144`:

| # | Finding | Fix | Test |
| --- | --- | --- | --- |
| M1 | a lost manifest was not republished when no tile needed building | rebuilt manifest written and published | `test_manifest_rebuilt_from_release_assets_when_missing` |
| M2 | archive paths still ranked against < 20 years | 20-year rule on every path (WX-07) | `test_fallback_archive_with_few_years_…`, `test_open_meteo_weather_with_few_years_…` |
| L1 | one lock for all tiles: a stalled download blocked every tile | a lock per tile, at most two downloads at once | `test_a_slow_tile_does_not_hold_up_another_tile` |
| L2 | `1e400` parsed as infinity; deeply nested JSON escaped as a 500 | `parse_float` refuses non-finite numbers; RecursionError → `bad_response` | `test_non_finite_or_absurd_json_…` |
| L3 | strings, booleans and NaN coordinates accepted in a tile | numeric types and finite coordinates required | `test_non_numbers_in_a_tile_are_refused` |
| L4 | a partly written tile could be uploaded | `.part` then rename; upload only manifest-named tiles | `test_a_failing_tile_…` (no stray files), `test_publish_uploads_only_manifest_named_files` |
| L5 | anonymous API call (60 an hour on shared runner IPs) | the job's read-only token | workflow (not run) |
| L6 | a persistently failing tile stayed green; a failed tile waited for all 16 downloads | exit 1 when any tile fails (publishing still runs); remaining downloads cancelled | `test_a_failing_tile_…` |
| L7 | 0.4 vs 0.2 MB per point | 0.2 MB | docs |
| L8 | the page does not say why no percentile | not changed: "No long-term comparison is available right now" is shown; reasons are in the API | — |

Not changed: action SHA pinning (S4; other repositories are outside this session's access); the two grid heights
come from different terrains (R-F6, M; documented in WX-06); the CWB percentile is not shown on the page (API only).

### For the reviewer
1. Check the local-day windows (24 accumulations L−1 19:00 … L 18:00; 25 instants L−1 18:00 … L 18:00).
2. Check that the CWB30 comparison is like with like (grid height on both sides, the same ET₀ function, the
   same humidity method) and that the field-height value shown is unaffected.
3. Check that no year at or after the reference year enters the baseline, and that missing days never count as zero.
4. Check the workflow: the CDS key reaches only the build step, the publish job's commands name only
   `weather-baseline` (its token could still write elsewhere; only a ruleset would prevent that), and the prune
   keeps every tile the new and previous manifests name.
5. Question: after the first real build, should a measured ERA5-vs-IFS ET₀ difference (WX-06) be corrected or
   only reported?

### Fresh-thread review of 92523a1 and fixes (PR #32, 2026-12-20)
Review: github.com/Suiunibraev/kg-energy-dashboard/pull/32#pullrequestreview-6431416603 (changes requested; maths,
windows and merge order found sound). Each fix has a test that fails on 92523a1.

| Finding | Fix | Test (fails on 92523a1) |
| --- | --- | --- |
| M1 units guard one-sided: `ssrd` as W m⁻² passed, July ET₀ 5.37 → 2.34 | `era5_daily.check_plausible` (Rs ≤ 1.1 Rso daily, mean Rs/Ra 0.3–0.85, annual P 30–3000 mm), hourly `tp` ≤ 0.1 m; builder `crosscheck` against Open-Meteo ERA5, mismatch publishes nothing, result in manifest `crossCheck`; workflow `--crosscheck auto` (after the pre-check below) | `test_mean_flux_in_w_m2_read_as_j_m2_is_refused` and 6 more in `test_fa_era5.py` (7 failed on the old module); cross-check tests in `test_weather_baseline.py` (new code) |
| m2 leakage guard untested | none needed (code was right) | `test_service_never_ranks_the_reference_year_against_itself` ×3: fails with the mutant `last_year = ref_day.year` |
| m3 rank and fallback not shown | `describeWeather`: rank line with the compared value, reason line, fallback line; en/ru/ky strings (ru/ky drafts); English ordinals | `baseline-display.test.ts` (10 of 12 failed on the old `explain.ts`); browser check 8 |
| m4 licence notice | `baseline.licence`, `licenceUrl`, `citation` (Hersbach et al. 2020); panel links the licence (https only) | `test_baseline_carries_licence_link_and_citation`, fallback and archive variants; browser check 8 |
| m5 workflow privileges | owner actions, not code: KNOWN_ISSUES WX-09 | — |

Not fixed here: the dataset's own DOI is not cited (not verified from the container); the panel's source line
is still English only, as before this PR; the cross-check is skipped when Open-Meteo cannot be reached (WX-08).
Browser check 8 was not run against the old frontend.

**Pre-check of the fixes (dala-reviewer at d8f0eb6, a self-review, not the fresh-thread review).**
F1 (medium): run-accumulated precipitation at a dry point (SYNTHETIC 162 mm/yr → 1296 mm) passed the
plausibility limits, and with `--crosscheck optional` an unreachable Open-Meteo let it be published. Fixed:
`--crosscheck auto` (workflow) requires a passed cross-check before anything is published and keeps that record
(also F4: the manifest no longer loses which state the tiles were checked in); tests
`test_auto_requires_a_crosscheck_until_one_has_passed` ×3, `test_auto_keeps_a_passed_record…`,
`test_auto_first_build_publishes_after_a_pass`; docs no longer say the limits catch accumulation errors.
F2 (low): the driest cell is not Kashgar; one real ERA5 point (39.25 N 79.5 E) had max Rs/Rso 1.045 and
annual P 49.6 mm, recorded in MATHEMATICS §15.12; mountain cells unchecked. F3 (low): the Open-Meteo path now
gives `cwb30PercentileReason` (`insufficient_baseline_years`, `current_window_incomplete`);
`test_open_meteo_path_says_why_the_water_balance_is_withheld` fails on d8f0eb6. F5 (low): ru/ky now say
"эвапотранспирация" for ET₀ (drafts, pending native review).

**Fresh-thread re-review of bc3ac40** (github.com/Suiunibraev/kg-energy-dashboard/pull/32#pullrequestreview-6431587184):
the four items fixed, no blocking findings. L1: the Open-Meteo archive path's leakage guard was untested; added
`test_archive_fallback_never_ranks_the_reference_year_against_itself` ×2 (fails with `last_year = ref_day.year`
in `service._baseline`). L2: the table row above said "optional"; corrected. R2: `auto` now checks again when the
last baseline year changes (`test_auto_checks_again_when_the_year_range_moves`). R1 (mountain tiles refused by
the daily Rso limit) is recorded as KNOWN_ISSUES WX-10, to be judged on the first build's failed-tile list.

## Entry E1 (PR #34) — 2026-12-22, saved results keep to the backend's engine version (FA-22)

| | |
| --- | --- |
| Base | `main` `18f664f`; no dependency on another open pull request |
| Changed | `frontend/lib/land/analysis/payload.ts` (`ANALYSIS_MODEL_VERSION` 0.2.1), `store.ts` (`freshResult`), `types.ts` (optional field), tests `test_schema_contract.py`, `audit2.test.ts`, documents. No calculation |
| Status | IMPLEMENTED and TESTED. Production not checked |

Both new tests failed before the fix. On `7e885b1`: backend 656 passed, 5 skipped; shared analytics 29; frontend unit
321 passed, 3 skipped; type check, lint and build clean; `field-analysis` in Chromium 8/8 on fixtures. A separate-context
pre-check of `7e885b1` found no blocking defect. Its Low finding is an accepted limit: `/weather` carries no engine
version, so a result saved during an update with weather as its only successful section is not caught. Its document
findings were corrected.

**Fresh-thread review of `0a62fec` (2026-12-22), three findings, answered in the commit that adds this paragraph:**

| # | Finding | Outcome |
| --- | --- | --- |
| 1 | Medium: with a saved result hidden, the page said "Nothing about this field has left your device" | Reproduced: `field-analysis` check 3 failed on the old text. Fixed: `AnalysisPanel.tsx` shows `savedOutdated` in three languages. Clearing a result gave the same false text (check 5 failed), and so did a cancelled run (from the code), so `nothingYet` no longer says what was sent before |
| 2 | Low: no test that the key alone hides results of another engine | `inputsHash` takes the engine as a parameter; the new test in `audit2.test.ts` failed while the hash ignored it |
| 3 | Low: weather from the old backend can feed a balance from the new one | Accepted limit, now stated in KNOWN_ISSUES FA-22 and DEPLOYMENT. Closing it needs a backend response change |

The Russian and Kyrgyz sentences are drafts and need a native reader. On `b0aa3bb`: backend 656 passed, 5 skipped;
shared analytics 29; frontend unit 322 passed, 3 skipped; type check, lint and build clean; `field-analysis` 8/8 in
Chromium and in Playwright WebKit, `i18n` 12/12 and `a11y` passed in Chromium, all on fixtures. A separate-context
pre-check of `b0aa3bb` found no blocking defect and four low points, corrected in the next commit: the hash test now
also covers the default engine, the empty text waits until storage was read, and DEPLOYMENT and this entry were
completed. `docs/HANDOFF.md` and the status tables are left to PR #33, which edits them.

## Entry WW1 — 2026-12-22, winter wheat growth stages (FA-02, experimental, off by default)

**Branch** `claude/project-thread-ms0pmw`, cut from `main` `bb48d7e`; no dependency on another open pull request. The ids
D-FA-16 and mistake 20 leave D-FA-15, 18 and 19 to other open pull requests.
**Owner's request:** ten heavy tasks to run unattended; this one is winter wheat (FA-02), designed from sourced methods, checked by an
independent route, one draft PR, off by default, saying where published parameters may not suit Kyrgyz varieties.

### What changed
- `winter_wheat.py` (new, pure functions); `planner.py` (stage source, season limits, `phenology`, no single prescription);
  `api/fields.py` (`winterWheat`, server flag, status field). No frontend file. Formulas, sources, limits: MATHEMATICS §15.7a.
- Response version and engine version unchanged. Old page + new backend: the page never sends `winterWheat`, and results
  for the three existing crops are unchanged. An old backend refuses the new field (422), and no page sends it.
- Deployment: nothing to set. Rollback: unset the flag, or revert.

### Reproduce
```bash
cd backend && python -m pytest -q tests/test_fa_winter_wheat.py
python -m venv /tmp/pcse && /tmp/pcse/bin/pip install pcse==6.1.1
/tmp/pcse/bin/python scripts/fieldanalysis/independent/pcse_phenology.py   # rewrites the reference file; git diff must be empty
```

### Evidence
- Backend 821 passed, 6 skipped (local PostgreSQL, eccodes and CDS client absent), of which 127 are new; shared analytics 29 passed; frontend unit
  322 passed, 3 skipped; type check, lint and build clean; browser suites `field-analysis` 8/8 (rerun after the fixes) and
  `stress` (Chromium, fixture backend). `my-land`, `i18n` and `a11y` not rerun: no frontend file changed; the frontend unit tests, type
  check, lint and build ran on `bbbffa4` for the same reason.
- PCSE 6.1.1 comparison: 21 runs, every date within one day (MATHEMATICS §15.7a). Same-model check of the existing crops: 300
  seeded SYNTHETIC requests give identical output on `main` and on this branch (278 valid plans; the optimiser's run time excluded).
- 33 deliberate faults (among them the reviewer's eight; parameters, six-day rule, DVS limit, event list, forecast leakage, return to winter, winter refusal, single prescription) each fail a test.
- Data: Open-Meteo's default model mix at three public places and ERA5 at two (model values, not observations); soil, ET₀ and rain in the tests are SYNTHETIC.
- Not checked: any real flowering date, production, a run with the flag on outside the tests.

### Pre-checks of `bbbffa4` (same model, started by this thread; not the fresh-thread review)
`dala-reviewer` and `dala-math`. Formulas confirmed against a second implementation written from §15.7a before reading the code
(1207 series × 3 sets, no difference in dates); 120 random seasons in the reviewer's own balance; the PCSE file reproduced byte
for byte. The defects below were reproduced; 11 new tests failed on `bbbffa4` and pass now.

| # | Finding | Fix |
| --- | --- | --- |
| A | today's temperature missing: roots fell back to 0.15 m, so depletion was 15 mm instead of 102 mm | start of the day = end of the last known day |
| B | events vanished in the winter-rest and after-maturity answers | `eventsNotUsed` with date, amount and reason |
| C | six mild days ended the winter for good; Osh 2021 ran through −6.1 °C | a later cold run returns the crop to its winter rest (narrowed by P3 and P4 below); shorter freezes are flagged |
| D | a January "flowering" date switched off the winter refusal | refused before 1 April or without spring growth |
| E | one date written two ways passed the duplicate check | checked after parsing |
| F | year 9999 gave HTTP 500, also for maize on `main` | years outside 1900–2200 are refused for every crop |
| G, H, I | wrong reason texts (flowering, missing temperature, unsupported crop) | own codes and texts |
| M-F2 | a full subsoil made the wet, intermediate and dry starts meet within 1 mm | the scenario also applies below the roots |
| M-F3 | unstated conventions; "heading (flowering)" is in FAO-56 chapter 5, not 6 | §15.7a corrected |
| M-F4 | Kc jumped from 0.4 to 1.15 when a mild series flowers before spring | refused (`winter_wheat_no_winter`) |
| M-F5 | the stage sensitivity can skip one side when the soil is almost empty | not changed: it is listed as skipped |

### Second pre-checks, of `d6d27db` (same two roles)
Own implementations again: about 5,000 random SYNTHETIC seasons for the stages and about 270,000 day rows through the planner agree to
2e-13 mm; an own day-by-day tracker agrees on 4,000 series of warm and cold runs; 398 of 400 requests with the flag off equal `main`
(the other two are the reworded refusal). 14 new tests fail on `d6d27db` (one of them because it calls a changed function) and pass now.

| # | Finding | Fix |
| --- | --- | --- |
| P1 | with a gap in history or forecast, or after the horizon or maturity, events still vanished | every unused event is listed with its own reason |
| P2 | a soil-water observation vanished when no balance is given | listed as `observation` |
| P3 | the return to winter (fix C) refused the rest of the season, and an observed flowering date too, after a cold week in May (Chuy) | no return to winter from DVS 0.5 on; an observed flowering date needs only that spring growth had once begun |
| P4 | six cold days in May set Kc from about 0.9 back to 0.4 and threw away the water history | same limit; Kc counts from the first spring growth |
| P5 | the frost flag was lost when dates were written `YYYYMMDD` | normalised dates |
| P6 | one watering date written two ways dropped one amount, for every crop and on `main` | refused (`duplicate_date`) |
| P7 | gaps and one wrong sentence in §15.7a | corrected |
| P8 | frost broken every few days by a day of 5 °C is never a winter rest; a crop that would flower in autumn gets one day of Kc 1.15 before it is refused | not changed: contrived or flagged, stated in Limits (frost) and here |

### Third and last pre-check, of `b05035e` (`dala-reviewer`)
Own tracker: 19,876 mornings, no difference in state. 6,622 requests: every irrigation, rain and schedule event used or listed once. Balance recomputed
for 503,843 day rows. The code fixes below were not pre-checked again (limit of three rounds), only tested.

| # | Finding | Outcome |
| --- | --- | --- |
| Q1 | **Open.** In Naryn DVS 0.5 comes at the end of May, so a cold week in early May still returns the crop to winter and refuses the older observation | statements corrected, limit documented and fixed in a test; a better criterion needs observed stages |
| Q2 | an observation on a day without weather was not listed | listed |
| Q3 | an observation dated in the future was echoed in the winter rest | refused |
| Q4 | **Open, also on `main`.** `areaHa` 5e-324 gives HTTP 500 for every crop | not changed here: needs a realistic minimum area |

### Fresh-thread review of `f6356aa` (separate thread; not external validation)
[Review](https://github.com/Suiunibraev/kg-energy-dashboard/pull/36#pullrequestreview-6455030544): formulas, balance, off switch and the
existing crops confirmed with separate code; not ready because of R1 and R2. All reproduced. 6 new tests fail on `f6356aa`; the tests for
R5 and the new-value checks pass there, as they close gaps in the tests, not in the code.

| # | Finding | Outcome |
| --- | --- | --- |
| R1 | medium: a crop that never ripens got a balance through a second winter (Sary-Tash, Kc 1.08) | `did_not_ripen` from 1 August on; 24 sowings at Sary-Tash and Naryn with ERA5 give no balance after ten freezing days |
| R2 | medium: temperatures called ERA5 were Open-Meteo's default mix (ERA5-Land, then ECMWF IFS) | confirmed day by day; labels corrected, date table made again with ERA5 and ERA5-Land named, the size of the difference added |
| R3 | a winter without a cold run lost its history in January (Batken 2023/24) | the balance can start at sowing |
| R4 | frost in the forecast not flagged; sowing into frozen ground | flag `freezing_days_in_projection`; the second is stated in Limits |
| R5 | eight deliberate faults passed the tests, among them the server flag accepting any value | each now fails a test |
| R6 | `replay_start` in the pilot evaluation used another start | uses the planner's season |
| R7 | **Open.** PR #37's forecast-file check does not check dates inside `winterWheat` | for whichever merges second (KNOWN_ISSUES FA-02) |
| Q4 | autumn Kc 0.4 too low on unfrozen soil | flag `autumn_kc_assumes_frozen_soil` |

Pre-check of `ba69cf3` (`dala-reviewer`): 16,496 requests against its own tracker and the date table recomputed, no high or medium defect. Five
low ones fixed: a crop reported mature could later be called unripe; the autumn flag stopped before emergence; the source effect was
understated; two texts were out of date.

### For the reviewer
1. Is the balance right to refuse the winter, and is DVS 0.5 a sensible limit for returning to it? It has no source.
2. Roots follow DVS, so they are shallow when spring growth starts (about 0.3–0.5 m). Is that acceptable against Annex 8?
3. Does the page-to-text reading of [R], [A], [B] and [V] match the originals? A person or a session with access should check.
4. `kc_ini` 0.4 is used in autumn as well; Table 12 gives 0.7 for non-frozen soils.

## Entry W1 (PR #29) — 2026-12-20, weather from ECMWF open data

**Branch** `claude/project-thread-kmxnt0`, base `main` `26ec3a9`; the branch also carries the documents-only
commit `05f6765` (production check after #24). **Owner's request:** replace Open-Meteo, whose shared free
quota fails on production (KNOWN_ISSUES PROD-02), with a free source; the owner chose ECMWF.
**Head and test results:** see "Tests" below (the commit tested is named there).

### What changed
- `backend/app/fieldanalysis/ecmwf_daily.py`: pure aggregation of forecast steps to local days (windows,
  accumulations, extremes, trapezoidal means, RH, packing tolerance) and tile reading. MATHEMATICS §15.11.
- `scripts/weather/ecmwf_ingest.py` + `.github/workflows/weather-ingest.yml`: daily ingest of the 12 UTC run
  (Google Cloud mirror, AWS fallback; byte-range GRIB reads; eccodes), 62-day backfill, merge, 60 tiles and a
  manifest uploaded to the `weather-data` pre-release; never pushes to a branch.
- `providers/ecmwf_store.py`, `service.weather_summary`: ECMWF first, Open-Meteo fallback with
  `fallbackFrom`; stale after 2 days; missing past dates kept as missing days; ET₀ dew point first; CWB30 from
  DALA's ET₀ and its percentile withheld (baseline ET₀ differs). `/status` `weatherSource`.
- Frontend: types, source line (attribution, model run), privacy text in en/ru/ky (ru/ky are drafts).
- CI installs `scripts/weather/requirements.txt` so the GRIB tests run.

### Evidence
- Real ingest in the container, run `2026121912`, 8 forecast days + 62 backfilled days, 60 tiles, 5.0 MB,
  92 s, 739,200 values, none missing. Precipitation packing resolution per day: median 0.18 mm, max 0.98 mm.
- Independent recomputation of one point-day (`/tmp` script, eccodes nearest-point lookup, hand-written
  windows): equal to the stored values within rounding (MATHEMATICS §15.11).
- Found and fixed during the real run: 2026-12-14 at 42.25 N 74.25 E was missing because tp was packed with a
  0.244 mm step; test `test_packing_step_sets_the_tolerance` (KNOWN_ISSUES WX-01).
- Not done: comparison with Open-Meteo's own ECMWF daily values (the container's Open-Meteo quota was spent);
  no live run of the workflow (runs only from `main`); no browser suite with ECMWF-shaped data (WX-04).

### Pre-check by the `dala-reviewer` role (same model, started by this thread; not the fresh-thread review)
Run on `5339841`. It reproduced against real run 2026121912, with its own eccodes reads, the grid-point
choice at four towns, precipitation at leads 6 and 126 h, Tmax across the 144 h step change, the packing
clamp and the §15.11 point-day. It found nine defects; each now has a test that fails on `5339841`:

| # | Finding | Fix | Test |
| --- | --- | --- | --- |
| F1 | `+` in tile names (GitHub renames such assets; prune would then delete fresh tiles) | names `n42e074-<run>.json` | `test_full_offline_run_writes_tiles_and_backfills` (name pattern) |
| F2 | redirects to any host were followed (`check_host` saw only the first URL) | redirects followed by hand, each hop checked, at most 3 | `test_redirect_to_another_host_is_refused`, `…_loop_is_bounded` |
| F3 | workflow token in every step, `contents: write` for all, credentials kept by checkout, unpinned packages | read-only build job, no stored credentials, write only in a publish job that runs only `gh`; all packages pinned by hash | `test_workflow_publishes_only_weather_assets` |
| F4 | non-object JSON raised AttributeError (HTTP 500) instead of falling back | type checks → `bad_response` | `test_store_non_object_json_is_a_provider_error` |
| F5 | a fallback was invisible | warning log (no coordinates); `/status` `weatherLast`; source line names the fallback | `test_fallback_is_logged_and_shown_in_status` |
| F6 | past days could keep 30–78 h forecasts after missed runs | re-backfilled; otherwise flagged `past_days_from_longer_leads` | `test_past_days_from_longer_leads_are_backfilled_again`, `test_service_flags_past_days_from_longer_leads` |
| F7 | an old page names Open-Meteo for ECMWF data | not fixable in the old page; DEPLOYMENT states it | docs only |
| F8 | tile-name check was a deny-list | full-match allow-list of the scheme | `test_store_tile_names_are_allow_listed` |
| F9 | a failed download of published tiles let prune delete them; `--force` overwrote tiles | download failure stops the job; the workflow never rebuilds a published run | workflow test |

After the fixes: backend 489 passed, 1 skipped; frontend unit 288 passed, 3 skipped; type check, lint, build
clean; field-analysis browser suite 7/7; a new real ingest (same run) wrote 61 files with the new names.

### Fresh-thread review of `6554b0e` (2026-12-20, posted on the PR) and outcome
Independent real-data reference matched exactly (tp, ssrd, Tmax, Tmin, Td, sp, wind, u2, ET₀); 14 of 16
mutations caught. Findings and outcome:

| # | Finding | Outcome | Test |
| --- | --- | --- | --- |
| F1 | grid-cell temperatures not corrected for height (valleys 1-3 K too cold; Open-Meteo corrects) | `downscale.py`: 6.5 K/km, hypsometric pressure, constant RH, to the request height or Copernicus DEM GLO-90; Rso at field height | `test_service_corrects_valley_temperatures_and_et0` (fails on `6554b0e`), `test_downscale_hand_values_…` (eq. 7 cross-check) |
| F2 | publish job ran `download-artifact` with a write token | publish job runs only `gh run download` and `gh release`; ruleset on `main` left to the owner | workflow test |
| F3 | staleness boundary untested | tests at 2 days (used) and 3 days (refused) | `test_staleness_limit_is_two_days` |
| F4 | credit did not say the data were modified | "Based on modified ECMWF IFS open data © ECMWF, CC BY 4.0 …" | `test_service_corrects_valley_temperatures_and_et0` |
| F5 | fallback sentence English only | not changed: the whole source line is English-only since before this PR | — |

Not done: action SHA pinning (reading other repositories is outside this session's access); validation of the
lapse-rate correction against stations (WX-05).

### For the reviewer
1. Check the window arithmetic and the 3 h/6 h step change at 144 h (`required_fields`, `aggregate_window`).
2. Check that a missing field or date can never become zero rain or shift a 7/30-day window.
3. Check that the store reader cannot be pointed at another host and that tile names cannot traverse.
4. Check the workflow: permissions, that it cannot push to a branch, and the asset pruning.
5. Question: is withholding the CWB30 percentile (rather than showing it with a caveat) the right call?

## Entry R1 — 2026-12-22, request limits on the API

**Branch** `claude/project-thread-luopvh`, cut from `main` `bb48d7e`; no other pull request is needed first.
**Owner's request:** make the API's limits hold, in one draft pull request.

**What changed**
- `backend/app/core/limits.py`: `BodyLimit` (reads and counts the body before anything parses it, then hands it on) and
  `Gate` (fixed running and waiting places; waiting holds no worker thread).
- `backend/app/api/fields.py`: three gates. Satellite 2 running and 8 waiting, weather and soil 12 and 24, water balance
  4 and 24. Satellite waits at most 60 s, because the page stops after 90 s; the others 20 s. A waiting request whose
  visitor leaves is dropped. Record counts capped. The middleware replaces the size check in each route.
- `backend/app/main.py`: the middleware, inside CORS; `/health` answers from the event loop; at most 20 input errors
  are listed. `pydantic` is now at least 2.8, for `fail_fast` on boundary points.

**No change** to calculations, `ENGINE_VERSION`, response schemas or the frontend. The page already shows `busy` in
three languages. A request with more than 4,000 rain readings or waterings gets a general input error.

**To check:** the limits at, just below and just above each boundary; a refused request leaves no place taken; a body
in several parts reaches the app whole; streamed CSV and PDF downloads still work.
`cd backend && python -m pytest -q tests/test_request_limits.py` (synthetic input, no network).

**Limits of this change:** the numbers are for one process. The satellite places were compared with other settings
in a local run held to the present server size (synthetic scenes, one run each); the 60 s wait and the other places are
a judgement. A cloud copy whose batch of 100 fields
exceeds 5 MB is refused; accounts are not deployed.

**Evidence (2026-12-22, local, stand-in providers)**

| Check | Result |
| --- | --- |
| Backend suite, final code | 748 passed, 5 skipped (optional weather-ingest packages and database tests; the account tests passed in a separate run before the last changes) |
| Shared analytics; frontend unit tests, type check, lint, build | 29 passed; 322 passed, 3 skipped; clean. Run before the pre-check fixes, which change no frontend file |
| Browser: field analysis in Chromium and Playwright WebKit; cancel and restart suite in Chromium | passed on the final code |
| Browser: three languages, Chromium | 12 of 12, before the pre-check fixes |
| Merged after draft PR #36 (winter wheat) | no conflict |

**Pre-check by two roles started from this thread, at `2a78391` (not the fresh-thread review).** Fixed, each with a test
that failed first unless noted: a waiting request whose visitor had left kept its place; long error lists; the record
caps were raised from 400 to 4,000 dates so that no plausible log is refused. Added: one test per route for its gate
(these passed at once). A second pre-check, of `eb1495c`, found that a newcomer could be told "busy" in the instant a
freed place was handed over: fixed with a failing test. Wording corrected in API_REFERENCE and this entry.

**Fresh-thread review of `626eaee`:** no defect in the limits. Tests added for a job that fails, for a schedule at
exactly 60 events and for the chosen numbers; the first fails when the place is not returned after an error. The
`pydantic` version in ARCHITECTURE is corrected. Accepted and recorded in D-API-01: a visitor who has already left
still gets a place when one is free.

## Entry F1 (PR #24) — 2026-12-20, first field analysis on production; satellite reads fixed in the image

| | |
| --- | --- |
| Branch | `claude/project-thread-kmxnt0` (draft PR #24), base `main` `b40ddbb`, no dependency on other open PRs. Open siblings on the same base (2026-12-20): #22, #23, #25, #26, #27. None changes a file this PR changes except the append-only documents; resolve those by keeping both sides. #27 changes `backend/app/fieldanalysis/__init__.py`; the tests here do not assert the engine version. PR #22's `check_docs.py`, run on this branch: 0 broken links |
| Commits | `ee89aae` checks only (expected red), `350499c` image fix, `cd58552` retry policy, then documents |
| Changed | `backend/Dockerfile`, `backend/app/fieldanalysis/selfcheck.py` (new), `backend/app/api/fields.py` (`rasterReady` in status), `backend/app/fieldanalysis/providers/http.py` (429 retry), `.github/workflows/ci.yml` (job `backend-image`), tests `test_fa_selfcheck.py`, `test_fa_http_retry.py`, documents |
| Maths | none. No formula, unit or threshold changed |
| Status | IMPLEMENTED and TESTED (CI and local, below). Not deployed. Production is still failing until the owner merges |

### What was run on production (owner approved, KNOWN_ISSUES DOC-04)

Fictional polygon `narrow_irregular_1p1ha` (`scripts/fieldanalysis/audit_polygons.py`, 1.44 ha geodesic,
Chuy valley, not a farm). Render deploy `dep-dcjo81tbedkc73bdjlhg`, commit `b40ddbb`, live. Requests went
through `https://kg-energy-dashboard.vercel.app/api/v1/fields/analysis/…` on 2026-12-20, 08:34 to 08:47 UTC.

| Endpoint | Request | Result | Time |
| --- | --- | --- | --- |
| `GET /status` | — | 200, `dala-fa-0.2.0`, `dala.waterbalance.v2` | 32.6 s (cold start of the free instance) |
| `POST /soil` | point 42.80, 74.60 | 200, SoilGrids layers | 6.0 s |
| `POST /water-balance` | maize, synthetic weather (ET0 5 mm/day, one 12 mm rain day), one soil layer 0.33/0.17 | 200, `status: ok`; byte-identical to a local backend at `b40ddbb` with the same body | 1.25 s |
| `POST /observations` | 2026-06-01 to 08-31, 4 scenes | **500**: `ImportError: libexpat.so.1` (Render log, `providers/raster.py` line 74) | 0.75 s |
| `POST /history` | 2026-07-01 to 08-31, 1 year, 1 scene | **500**, same path | 0.54 s |
| `POST /weather` | point, 45 past days, 7 forecast | **503** `rate_limited` (3 times) and `unreachable` once from the page | 3.5 s |

The page itself, driven by headless Chromium in the development container through the production site
(import GeoJSON, consent, "Send and analyze"): finished in 8.4 s with no page errors. Satellite and history
sections read "Unavailable: http 500 (Internal Server Error)", weather "Unavailable: The data service could
not be reached", soil showed the SoilGrids table, and the water balance was skipped with "Weather is
unavailable, so water use cannot be modelled." No number was shown that the backend did not compute.
Screenshots were not committed. This is browser emulation, not a phone.

### Cause and reproduction (PROD-01)

1. `docker run python:3.12-slim` (Debian 13, Python 3.12.16), `pip install -r backend/requirements.txt`
   gives `rasterio` 1.5.2 (GDAL 3.12.2). `python -c "import rasterio"` fails with the same ImportError.
   `ldd` over the wheels' shared objects: `libexpat.so.1 => not found` (16 times), nothing else missing.
2. Copying the host's `libexpat.so.1` into that container makes `python -m app.fieldanalysis.selfcheck`
   report `ready: true`. Docker Hub and the Debian mirror were rate limited or unreachable from the container,
   so the full `docker build` with `apt-get install libexpat1` was run only in CI (below).
3. A local backend at `b40ddbb` (host Python, system libexpat present) answered the same `/observations`
   request with 200 in 3.0 s (4 Sentinel-2 scenes, NDVI computed) and `/history` with 200 in 3.0 s. So the
   code path works once the library loads; the defect is in the image only.

### Fix and regression tests

- `backend/Dockerfile` installs `libexpat1` and runs `python -m app.fieldanalysis.selfcheck` after copying the
  app: a GeoTIFF written and read back through `providers/raster.read_window`, a UTM 43N to WGS 84 transform
  checked against the zone's central meridian (75° E at easting 500 000 m), and a shapely intersection area.
  The check uses synthetic 8 × 8 pixels; it proves the libraries load, not that remote scenes are reachable.
- `/api/v1/fields/analysis/status` adds `rasterReady` (true when `rasterio` loads; cached; no I/O). Additive:
  the page does not read `/status`, so old page + new backend and new page + old backend are unaffected.
- CI job `backend-image` builds the image, runs the self-check, starts the container and requires
  `"rasterReady":true`. It failed on `ee89aae` (build step: `{"ready": false, "error": "ImportError:
  libexpat.so.1 …"}`) and passed on `350499c` (`libexpat1` 2.9.0-1~deb13u1, `ready: true`).
- `backend/tests/test_fa_selfcheck.py` (7): self-check passes and fails correctly (rasterio import blocked by a
  test double), status flag both ways, Dockerfile keeps `libexpat1` and the build-time check, CI keeps the job.
- Local suites on `cd58552`: backend 422 passed / 1 skipped, analytics 29, frontend unit 288 / 3 skipped, lint, types, build; browser field-analysis 7/7 (Chromium) and 7/7 (Playwright WebKit), a11y, stress, my-land 22/22; i18n 11/12 then 12/12 on rerun (T-06). Details: `docs/TESTING.md`.
- PROD-02: `providers/http.py` no longer retries a 429 whose `Retry-After` exceeds 10 s.
  `backend/tests/test_fa_http_retry.py` (6, hand-written response doubles): the quota case failed on
  `350499c` (3 calls instead of 1) and passes now; short and missing `Retry-After` keep the old retries.

### Not fixed, needs the owner

- PROD-02: weather is down whenever Open-Meteo's shared free quota is spent. Options are on a decision card in
  the project thread (paid plan, accept for now, self-host). No code change restores it.
- PROD-03: the "http 500" wording (Low).

### Fresh-thread review of `4adfe44` (2026-12-20) and outcome

A separate Claude thread reviewed `4adfe44` (review posted on PR #24): all six acceptance checks pass, no
blocking findings. It reproduced check 2 by hiding `libexpat.so.1` in a mount namespace (`rasterReady:
false`, self-check exit 1).

| Finding | Outcome |
| --- | --- |
| R1 · Low · the merge is also the deploy (Render deploys every commit to `main`); a failed self-check leaves the previous, broken deploy live | Fixed: said in `docs/DEPLOYMENT.md` |
| R2 · Low · a short 429 was retried after the fixed 1 s / 2 s back-off, ignoring `Retry-After` (pre-existing) | Fixed: sleep `max(back-off, Retry-After)` when it is 10 s or less. `test_short_retry_after_is_honoured_before_retrying` failed before (slept 1 s, not 8 s) and passes; two more tests cover the back-off and `nan` |
| Note · `rasterReady` checks only the import, cached | Documented in `selfcheck.raster_ready` and `docs/API_REFERENCE.md` |

Merge rehearsal (`scripts/dala/merge_check.py`, 2026-12-20, base `main` `b40ddbb`, #24 at `2c15f37`): #24
merges clean on its own and is followed cleanly by #22. Merged after #24, each of #23, #25, #26, #27 and #28
conflicts **only in append-only documents** (`CHANGELOG`, `REVIEW_HANDOFF`, and for #25 and #27 also
`DECISIONS`, `TESTING`); no code file conflicts. Resolve by keeping both sides. Whichever of these merges
first, the others (and #24, if it is still open) need a refresh by merging `main` in before they are reported
ready. The combined result of #24 with the siblings was not tested.

Refresh, 2026-12-20: #22 and #23 merged (`main` `135eebf`); `main` was merged into this branch (merge commit,
no rebase). Conflicts were only in `CHANGELOG` and `REVIEW_HANDOFF`, resolved by keeping both sides. #23 had
also used the name "Entry P1", so this entry was renamed F1 and its references updated. After the refresh:
backend 434 passed, 1 skipped; `check_docs.py` 0 broken links in 68 files.

### For the reviewer

Reproduce PROD-01 with step 1 above, or read job `backend-image` on `ee89aae` and `350499c`. Check that the
self-check would also fail for a missing GEOS or PROJ library (it imports and exercises shapely and pyproj),
that `rasterReady` cannot be true while `rasterio` fails to import, and that the retry change cannot turn a
short burst limit into a hard failure. After merge and deploy, someone must run step 3 of
`docs/DEPLOYMENT.md` on production and record real timings (FA-06); until then the satellite path on
production is not LIVE VERIFIED.

## Entry W4 — 2026-12-22, rain is not ranked against past years from another weather model (WX-12)

**Branch** `claude/project-thread-26rhvw`, base `main` `bb48d7e`; no dependency on another open pull request.
**Request:** hide the rainfall rank and dry-period notice whenever the current rain and the past years come from sources
that are not comparable, with a plain explanation in their place; include WX-07 if it fits. **WX-07** was already
fixed on every path by PR #32 (checked in `service._summarize` and `_era5_comparison`); no change needed.
**Changed:** `drought.py` (`precip_comparable`, empty `COMPARABLE_PRECIP`), `service._summarize` (`baseline.status`
`withheld`; no baseline request), `explain.ts` and `AnalysisPanel.tsx` (rank, notice and baseline credit only with
`baseline.comparable`), `types.ts`, section title and one sentence in en/ru/ky, tests, documents.
**Mathematics:** the condition for ranking (MATHEMATICS §15.6). No weather, ET₀ or water-balance value changes, so
`ENGINE_VERSION` stays; saved results are covered by the missing `comparable` mark.
**Reproduce:** `cd backend && python -m pytest -q tests/test_fa_rank_withheld.py` (5 of the first 6 fail on `bb48d7e`);
`cd frontend && npx vitest run lib/land/analysis/__tests__/baseline-display.test.ts` (10 fail without the change).
**Evidence for the decision:** NOAA GHCN hourly station reports (observations), ECMWF open data (6–30 h forecasts), ERA5
through Open-Meteo (reanalysis). The analysis scripts are in the project's shared files, not in the repository, and
have not been independently reviewed. The tests here use SYNTHETIC values and recorded fixtures.
**Compatibility:** `origin/main`'s `describeWeather` given the new response prints the 30-day rain and "No long-term
comparison is available right now."; the new page given an older response with a rank shows the explanation.
**Results on `c5882fb`** (container, code of that commit): backend 700 passed, 6 skipped; shared analytics 29;
`verify.py --quick` 278 checks, 0 failed; frontend unit 334 passed, 3 skipped; type check, lint and build clean;
`field-analysis` 8/8 in Chromium and in Playwright WebKit, `i18n` 12/12 and `a11y` pass in Chromium, on fixtures.
**Pre-check of `c5882fb`** (`dala-reviewer` role, not the independent review): no rank or notice shown wrongly.
F1 (medium, latent): one name covered DALA's ERA5 tiles and Open-Meteo's archive, so listing one would have allowed
the other; now separate, with two tests (on `c5882fb` they fail because the separate names do not exist there;
the second pre-check reproduced the wrong rank and notice on that commit). F2 (medium): documents said the notice "gave false dry
periods" and included Open-Meteo, which was not measured; reworded. F3 (medium): DEPLOYMENT, MATHEMATICS, KNOWN_ISSUES
WX-02, ROADMAP and `/status` still described the archive as in use; corrected. F4 (low): duplicate number in `CLAUDE.md`;
now 19 (#36 uses 18). F5 (low): a code comment claimed too much; narrowed. F6 (low), **left open:** when the 30-day total is
unknown the page keeps its older "right now" wording.
**After the fixes:** backend 702 passed, 6 skipped; no frontend file changed since `c5882fb`, so its suites were not rerun locally.
**Second pre-check, of `bd74b88`:** no code finding; 384 combinations of listed pairs, provider states and years
matched a separate calculation, and only `baseline` and `notice` differ from `bb48d7e`. Four document points (R1–R4:
old wording in ARCHITECTURE, WX-08, HANDOFF and DEPLOYMENT, the F1 test wording, the PR's test numbers) corrected.
**Separate review of `d77bfc2`** (fresh thread, pull request review 6454785516; not external validation): the rain change is
correct (256 combinations against a separately written rule, no difference). 1 (medium): the T-09 wait let a text that
appears and hides again pass; reproduced with its change to `Story.tsx`, fixed (T-09). 2 (low): three of nine stations
were left out of the table without saying so; recomputed from the study's daily table and added. 3 (low, optional): the page
sentence named only a false dry period; it now also says that a real one could be missed (en, ru/ky drafts).
**Browser suite:** the WebKit job failed once on `b5b3c5f` (documents only) in the home page's story check. `stage.e2e.mjs`
now waits for the text instead of sleeping 2.5 s; measurements and the deliberate failures are in KNOWN_ISSUES T-09.
**Not checked:** production; the ru/ky wording by native speakers; Open-Meteo's forecast against the gauges.
**Questions for the reviewer:** is any other place left that shows or stores the rank? Is withholding right also where
the two models happen to be close (Jalal-Abad)?

## Entry P3 — 2026-12-20, what a frozen forecast knew about irrigation comes from its request (P7-13)

| | |
| --- | --- |
| Branch | `claude/irrigation-known-from-inputs-1797787000` (draft PR #31, base `claude/p7-11-irrigation-windows-1797756000`, i.e. #26's branch). Cut from #26's `d0a0484`; #26's head `6b6d30f` merged in on 2026-12-20 so the PR shows only this change. After #26 merges, retarget this PR to `main` by hand |
| Merge order | #26 first, then this, with merge commits. Linear chain: this branch contains #26 |
| Changed | `backend/app/evaluation/dataset.py`, `backend/tests/test_evaluation.py`, synthetic benchmark JSON (one key), METHOD, MATHEMATICS, DECISIONS (D-P7-08, proposed), KNOWN_ISSUES, CHANGELOG, TESTING, HANDOFF, `CLAUDE.md` (known mistake 14) |
| Merged / deployed | **No**. Offline evaluation code only |

**Request.** The second fresh-thread review of #26 (`a973889`) passed all six acceptance checks and found one
Medium gap, to fix before the first real forecast is frozen; the coordinator asked for it as a follow-up.

**Findings and outcome.**

| Finding | Reproduced by | Fix |
| --- | --- | --- |
| M1 Repro A: water in the store but not in the request's `irrigationLog` was scored | `test_review2_m1a_…` | skipped as `irrigation_not_in_forecast_inputs` (by local date, inside the simulated period) |
| M1 Repro B: water in the request but entered late lost its pair | `test_review2_m1b_…` | the request decides when it has a log; store availability only as fallback |
| Simulated period (from the reviewer's suggestion) | `test_review2_events_before_…` | events before the start of a recorded `initialDate` are ignored |
| Logged water with no store record | `test_review2_audit_…` | counted in the audit, not skipped |
| Low 1: depth corrected after issue was scored | `test_review2_low1_…` | skipped beyond max(5 mm, 20 %) (D-P7-08); the earlier M1 test now expects this reason for 40 → 30 mm |
| Low 2: `lead_0_same_day` also labels lead −1 | — | recorded in KNOWN_ISSUES P7-13, not changed |
| Low 3: #26 description out of date | — | description corrected |
| Note: per-lead lost-pair count | — | still open as P7-12 |

**Reproduce.** `cd backend && python -m pytest -q tests/test_evaluation.py -k review`. With `dataset.py`
from `d0a0484`, 6 fail. Full results: TESTING, same date.

**Pre-check review of `e6339dc` (self-review loop step 4, a `dala-reviewer` run started by this thread, not
an independent review).** Its probe agreed on the main rule, local dates, the `initialDate` boundary and the
tolerance boundaries (inclusive). Found and fixed, each with a test that fails on `e6339dc`:

| Finding | Test | Fix |
| --- | --- | --- |
| M-1: depth corrected to 0, or a retraction, after issue was never flagged | `test_precheck_m1_…` | the correction check runs over every irrigation row, not only effective events; a retraction counts as 0 mm |
| M-2: recorded state without `initialDate` used the first weather day | `test_precheck_m2_…` | starts at `today`, as the planner does |
| L-1: unknown state ignored `today` and planting | `test_precheck_l1_…` | earlier of first weather day and `today`, not before `plantingDate` without a stage override |
| L-2: log key `"20260602"` was not matched | `test_precheck_l2_…` | log keys parsed with `date.fromisoformat` |
| L-3: record written after issue, then corrected | `test_precheck_l3_…` | with a log, compared with its first version |
| TESTING said 9 passed for `-k review` | — | corrected to 8 |

Not changed: `irrigation_log_dates_without_record` also counts log dates before the replay start (informational).

**Fresh-thread review of `4211255` (posted on PR #31; separate context, not external validation).** All six
acceptance checks passed; an independent oracle agreed with `build_pairs` on 4,000 random single-version cases.
Findings and outcome:

| Finding | Test (fails on `4211255`) | Fix |
| --- | --- | --- |
| M1: the log's depth was never compared with the store's (log 5 mm, record 50 mm net was scored) | `test_review31_m1_…` (3) | per logged date, store net depth (current versions, summed; gross × request `efficiency`) within max(5 mm, 20 % of the log) or skipped as `irrigation_depth_differs_from_forecast_inputs`; gross without efficiency → `irrigation_depth_unverifiable` |
| L1: a request without `irrigationLog` fell back to store entry times | `test_review31_l1_…` | treated as unknown: readings after recorded water skipped as `irrigation_log_missing_from_inputs`. The store-time reason `irrigation_unknown_at_issue` is no longer produced. Choice (coordinator's request): unknown rather than the API's empty-log default, because a hand-built request may have left it out (D-P7-08) |
| L2: logged water with no store record is scored (audit only) | — | not changed; recorded in KNOWN_ISSUES P7-13 |
| I1: with `stageOverride`, no lower bound on the replay start | — | not changed (can only skip extra pairs) |

Six earlier tests were changed because the rule they encoded changed, each with a comment: window boundaries,
the store end-to-end test (later forecasts now skip readings after the water as `irrigation_log_missing_from_inputs`;
synthetic requests carry no log), #26's M1 and M2 tests, review-2 Low 1 and pre-check L3 (now reported as
`irrigation_depth_differs_from_forecast_inputs`), and two log depths in review-2 M1a and pre-check L2 set to the
record's depth. Known conservative case: with a log, a record corrected after issue to the depth the log already
had is still skipped as corrected.

**Questions for a reviewer.** Is max(5 mm, 20 %) a sensible tolerance for log-vs-store depth? Should an event
spanning midnight be matched on its start date only? Is "unknown" (not the API's empty log) right for a request
without `irrigationLog`?

**Placement (integration thread, 2026-12-20).** This entry and the CHANGELOG entry were moved from the top of
their files to just above #26's entries (documents only, on `da27635`), because PR #29 also inserts at the top
and the two collided in every merge order. No code or test changed. Later: the sentence above the
`CLAUDE.md` recurring-mistakes table no longer counts the rows (same words as on PR #28, which adds row 15), so
the two tables merge.

## Entry P4 — 2026-12-22, pilot preparation gaps: forecast file, soil cores, consent rules (P8-11, P8-12, P8-13)

| | |
| --- | --- |
| Branch | `claude/pilot-gaps-1797918000`, base `main` (cut from `6c8cd30`, then `main` `bb48d7e` merged in) |
| Changed code | `backend/app/pilot/{records,snapshot,store}.py`, `scripts/pilot/pilot.py`; `frontend/lib/land/analysis/{forecast-file,run,types}.ts`, `frontend/features/my-land/analysis/{SaveForecast,AnalysisPanel}.tsx`, the three language files |
| Overlap | The website-fixes branch `claude/project-thread-yl8qtc` also edits `AnalysisPanel.tsx`, the language files and `types.ts`. The button is its own component and its texts their own section to keep the two apart |
| Merged / deployed | **No**. No API, response version or engine change; the page works with the deployed backend as it is |

**Request (owner's coordinator, 2026-12-22).** A way to export a forecast from the web page for `pilot.py snapshot`; a
record shape for direct core readings; read the Digital Code's consent rules and list where the consent draft falls
short, for the owner to confirm with a lawyer.

**What to check.**

1. The file holds the exact request sent, the response and the issue time, and nothing that names or places the field.
2. `snapshot --forecast` refuses a file it cannot trust (age, future, wrong day, wrong crop, no engine version), and the
   same forecast cannot be counted twice.
3. A core's value must follow from its weighings; the maths in MATHEMATICS §17.
4. Older stores and older saved results still load.
5. The consent documents claim no more than was read. The official text was not read.

**Evidence** (fictional data; all suites rerun after the pre-check fixes, with `main` `bb48d7e` merged in).

| Check | Result |
| --- | --- |
| `cd backend && python -m pytest -q` | 774 passed, 6 skipped |
| `python -m pytest -q tests` | 29 passed |
| `cd frontend && npx vitest run`, `tsc --noEmit`, `eslint .`, `npm run build` | 327 passed, 3 skipped; clean; clean; built |
| Browser: `field-analysis` | Chromium 8 of 8 with `node e2e/run-smoke.mjs` (check 7 runs only there). The new checks compare the file byte for byte with the request sent |
| Browser: `i18n`, `a11y` | Chromium, passed |
| Browser file through `snapshot_from_export` and a store | accepted, no warnings (by hand, fictional field) |
| WebKit | not run locally (system libraries missing in the container); left to CI |

**Pre-checks of `683c7ef`** (`dala-reviewer`, `dala-math`, `dala-security`; same model, started by this thread; not the
fresh-thread review).

| Finding | Outcome |
| --- | --- |
| A file frozen after a core was taken, but before it was entered, was scored as a forecast (Medium) | Fixed: `measured_before_freeze`; `test_reading_taken_before_the_file_was_stored_is_not_scored` |
| The file reader accepted a wrong version, status, crop, days, NaN, impossible depletion, extra fields such as a name or a coordinate, and free text; damaged files gave a traceback (Medium) | Fixed: the request is checked against the API's own model, the answer against `_check_export_response`; 45 refusal cases. 63 real planner answers (3 crops, 3 planting dates, 3 starts, complete and partial weather) are accepted (throwaway script) |
| `PROTOCOL.md` still said the outline stays on the phone; the consent text named only DALA's server (Medium) | Fixed |
| Badly dried cores were scored; no warning for unusual bulk density or a forgotten container (Medium) | Fixed: not scored, and warned |
| Real wet loose soil above 0.65 refused; depth limit rounding; wrong text above 110 °C; long drying called late (Low) | Fixed, tested |
| Repeating the same command was refused with a misleading message; a missing file gave a traceback (Low) | Fixed, tested |
| Copies of the file on phones and computers survive a deletion (Medium) | Reminder printed, protocol step added; still a manual step |
| Export ignores consent point 4 and withdrawal (High before real use, older than this PR) | **Open**, P8-15 |
| CSV formulas in typed notes; full-precision area (Low) | **Open**, P8-16 |

**Second round, on `ddfea3f`** (`dala-reviewer` again; same model).

| Finding | Outcome |
| --- | --- |
| A genuine file was refused when the start date had been cleared, because the page sent `""` (Medium) | Fixed on both sides, tested |
| Text or a huge integer in place of a number gave a traceback or was stored (Medium, Low) | Fixed: strict types |
| Saturated cores were left out of scoring by rounding, which would bias the kept readings towards dry (Medium; caused by the first fix) | Fixed: 0.03 m³/m³ tolerance |
| A core's time could be corrected to after its drying (Low) | Fixed |
| Unknown day kinds, negative water, impossible soil, gaps in past days accepted (Low) | Fixed |
| An analysis that runs across midnight in Bishkek cannot be frozen (Low) | Kept, because the lead days would shift; the message now says so and asks for a new run |

**Fresh-thread review of `a9ee47d`** (separate thread, same model; posted on PR #37, 2026-12-22). Each finding was
reproduced before the fix.

| Finding | Outcome |
| --- | --- |
| M1 (medium): one file could be frozen under two fields; the planting date was not compared | Fixed: a page file is refused on any second field (snapshots made in a batch from request and response may share inputs across fields, as the synthetic evaluation data does), and a different planting date warns; `test_one_file_cannot_be_frozen_under_two_fields`, `test_other_planting_date_warns` (both fail on `a9ee47d`) |
| L1: the page tests passed when the file lost its irrigation log | Fixed: a test with one watering, which fails under that change |
| L2: `shown_to_grower` was silently false for page files | Fixed: `--shown` or `--not-shown` is required with `--forecast`; PROTOCOL §5 says when |
| L3: the law review left out Article 79 (1) and the third part of 79 (3) | Added, with a question for the lawyer; read again in the same unofficial copy |

**Re-check of `effc76a`** (same fresh thread, same model). The four findings are confirmed fixed. One new finding:

| Finding | Outcome |
| --- | --- |
| R1 (medium before real use): a file frozen under the wrong field was stored with only a warning, scored, and could not be retracted | Fixed (P8-17, D-P8-11): refused unless `--same-field`; new `retraction` record and `pilot.py retract`; `test_doubt_about_the_field_must_be_confirmed`, `test_retracted_snapshot_is_kept_not_scored_and_frees_the_file`, `test_retraction_after_the_outcome_is_counted_and_warned`, `test_retraction_rules` |

**Third and last pre-check round, on `46252e4`** (`dala-reviewer`, started by this thread).

| Finding | Outcome |
| --- | --- |
| M1: the count of retractions made after an outcome used typed entry times and read 0 in four cases (backdated, core not entered yet, future entry time, re-dated reading) | Fixed: file order and reading times decide; renamed `snapshots_retracted_after_reading`; `test_retraction_after_a_reading_is_counted_whatever_the_typed_times_say` |
| M2: retracting and storing the same file for the same field moved the freezing time past a reading, which then dropped out | Fixed: refused; `test_retracted_file_cannot_return_to_the_same_field` |
| L1: repeating the command for a retracted id said it was stored and to delete the file | Fixed, same test |
| L2: `--request/--response` is not compared with the field | **Open**, P8-18 (older than this PR) |
| L3: older tools refuse a store with a retraction | Documented in D-P8-11 |

**Second re-check, of `9ee585a`** (same fresh thread). R1 is confirmed fixed. Two new findings:

| Finding | Outcome |
| --- | --- |
| R2 (medium before real use): retracting the worst forecasts after their readings improved the score and the verdict stayed `eligible` | Fixed: one late retraction makes the comparisons, the final one included, `descriptive_only`, with the reason in `because` and `result` and all ids and reasons listed (METHOD §4.1). The reviewer's suggested second score is not built (D-P8-11). `test_late_retraction_lowers_the_verdict`, `test_evaluate_command_reports_a_late_retraction`. Repeated on the synthetic store with the worst third of the final forecasts: `eligible` became `descriptive_only` |
| R3 (low): a retraction typed up to an hour early could miss a reading | Fixed: the store writes its own time; case `backdated_not_entered_yet` |

**Refresh on `main` `5004c8b`** (2026-12-22, after #39, #38, #42 and #36 merged; no text conflict). As FA-02 item 7 asked, the
file reader now checks the inputs inside `winterWheat`: readable dates, one temperature per day, a flowering date that fits
the sowing and the issue day, and the inputs present for winter wheat only. Found on the way: `winterWheat.latitude` could
be stored at full precision, although the file promises no point; at most one decimal is accepted now, also with
`--request/--response`. A real planner answer is accepted (`test_winter_wheat_file_is_accepted`); 12 refusal cases failed
before the change. Still open: the evaluation pools winter wheat with the other crops.
On the merged tree: backend 1015 passed, 6 skipped; root tests 29 passed; frontend 340 passed, 3 skipped; type check, lint and
build clean. Browser suites left to CI.

Merging with #43: both change `frontend/lib/land/analysis/run.ts`. Whichever merges second must keep `balanceSent` equal to
the request that was really sent, and check that `pilot.py snapshot --forecast` accepts the file. Not tested together.

The WebKit job failed on `effc76a` in `stage` check 4, a fixed 2.5 s wait on the home page that this branch does not
touch; #39 fixes it (T-09 there).

After the first four fixes: backend 776 passed, 6 skipped; root tests 29 passed; frontend 328 passed, 3 skipped; type check, lint and
build clean. No page code changed, so the browser suites were not rerun locally; CI runs them.
After all rounds: backend 790 passed, 6 skipped; root tests 29 passed; dry run 28 steps, 13 refused as intended. No frontend file
changed, so its suites were not rerun.

**Limits.** The issue time comes from the phone's clock and the file can be edited. The 24-hour limit, the 5 % area
warning and the 0.005 m³/m³ tolerance are judgements. Russian and Kyrgyz texts are drafts. The pilot plan is still a
proposal.

## Entry P2 — 2026-12-20, irrigation after a forecast is not scored as forecast error (P7-11)

| | |
| --- | --- |
| Branch | `claude/p7-11-irrigation-windows-1797756000` (draft), cut from `claude/project-thread-vg2k9k` (`420394e`, PR #23). After #22 and #23 merged, `main` `135eebf` was merged in and the PR retargeted to `main` |
| Merge order | #23 first, then this, with merge commits. Linear chain: this branch contains #23 |
| Changed | `backend/app/evaluation/dataset.py`, `backend/tests/test_evaluation.py`, the synthetic benchmark JSON (one key), METHOD, MATHEMATICS, DECISIONS (D-P7-07, proposed), KNOWN_ISSUES, PILOT_PLAN, CHANGELOG, TESTING, HANDOFF |
| Merged / deployed | **No**. Offline evaluation code only; no API, schema, frontend or deployment change |

**Request.** The owner, away, asked work to continue; the coordinator asked for this fix in a separate draft
pull request with a failing regression test first. Found while planning the pilot (Entry P1).

**Defect.** `backend/app/pilot/snapshot.py` freezes the `no_additional_irrigation` branch, and `build_pairs`
never read irrigation observations. A reading taken after the grower irrigated would be compared with a
forecast that assumed no water, and the difference counted as DALA error.

**Fix.** `irrigation_events()` collects, per field, (start, end) of every effective irrigation with depth > 0
(latest version; retracted ones dropped; no end time means end = start). A pair is skipped as
`irrigation_after_issue` when an event satisfies end > issued_at and start ≤ observed_at. The check runs after
the existing lead and date checks, so other skip counts are unchanged. Audit gains `irrigation_observations`.

**Reproduce.** `cd backend && python -m pytest -q tests/test_evaluation.py -k irrigation` (5 tests). Revert
`dataset.py` to `c10851d` and 4 fail. Tests use fictional fields (`F-1`, `SYN-` store).

**Results.** Full backend 414 passed, 1 skipped (psycopg absent); root 29 passed; benchmark values unchanged.

**Choices a reviewer should challenge.**
1. Exclusion uses the latest version of the irrigation record, not the version known at issue time. This is
   selection by what actually happened, not a value known later entering a prediction; is that acceptable for
   training pairs too?
2. A zero-depth irrigation record excludes nothing; an event with no end time is instantaneous. An unrecorded
   irrigation still corrupts pairs, which only field practice can prevent (PILOT_PLAN §2).
3. Rain after issue is not excluded: rain is part of the forecast's weather input, so its error is forecast
   error. Is that the right line?
4. Exclusion rather than a labelled hindcast replay (D-P7-07 alternatives).

**Fresh-thread review of `eb1dff1` (2026-12-20): needs changes, two Medium.** The reviewer's independent
reference (400 random fictional scenarios, 1,824 candidate pairs) agreed with `build_pairs` with 0 mismatches
on the original rule. Each finding was reproduced with a test that fails on `eb1dff1`, then fixed:

| Finding | Test | Fix |
| --- | --- | --- |
| M1: irrigation applied before issue but recorded after it was scored as error | `test_review_m1_…` | skipped as `irrigation_unknown_at_issue` when no version was available at issue, or the version then had a different start; no time limit |
| M2: a re-dated event kept its old end time | `test_review_m2_…` | the end moves by the same amount as the start |
| Low 1: a synthetic irrigation row could remove a real pair | `test_review_low1_…` | irrigation rows join the synthetic/real check (`EvidenceError`) |
| Low 2: PILOT_PLAN named the branch | — | now names #26 and P7-11 |
| Low 3: training pairs filter on the latest outcome time | — | recorded as KNOWN_ISSUES P7-12, not fixed |
| Design note: report lost pairs by lead | — | recorded in P7-12, not done |

A value correction made after issue (40 → 30 mm) does not mark an event unknown; only its existence and start
time are checked. After the fixes: backend 417 passed, 1 skipped; root 29 passed; synthetic benchmark
unchanged; ruff findings unchanged. Plan branch `e6e6612` (review notes on #23) merged in.

**Refresh on `main` `26ec3a9` (after #24 merged), 2026-12-20.** `main` merged in, no rebase. Conflicts only in
CHANGELOG and this file, both entries kept. This entry and the CHANGELOG entry sit below #24's (Entry F1), and
the HANDOFF "Current state" table is left exactly as on `main` (PR #29 updates it), so that the open sibling
pull requests (#25 to #29) each insert at a different place and none conflicts after another merges. No code change. On the merge
result: backend 442 passed, 1 skipped (psycopg absent); root 29 passed; `check_docs.py` 0 broken links;
`validate_skills.py` 0 problems. Frontend suites not rerun locally (no frontend file differs from `main`); CI
runs them. Merge order of the open pull requests: #26, #27, #25, #28.

## Entry A1 — 2026-12-22, farmer app: iPhone test build

**Branch** `claude/project-thread-45dtp0`, cut from `main` `bb48d7e`. **Merge order:** #43, #41, #47, then this one. It
contains the other three (#47 at `b01b78d`); #47 fixes APP-02 (lost waterings, overwritten results).
**Owner's request:** make the farmer part of DALA an app, iPhone first, usable with no signal; on 2026-12-22 the
owner chose "Package My Land as an iPhone app", whose stated next step was a rough build for the owner's iPhone.

**Acceptance checks:** (1) the packaged files open, add a field and keep it with every other address blocked;
(2) no energy page or site header in the app; (3) nothing is sent to DALA without the farmer asking; (4) the API accepts the
app's origin and refuses look-alikes; (5) the website's build and suites are unchanged; (6) full-screen dialogs stay clear of the status bar and home bar.

**Changed:** `frontend/farmer-app/`, `mobile/`, `backend/app/core/config.py` (one CORS origin), CI (one step in the
browser job), docs, and three small fixes in shared My Land code (`LandMap.tsx`: a full worker address;
`AnalysisPanel.tsx`: the consent box scrolls on a low screen; `parts.tsx`: so do the other dialogs). No calculation or response version changed.

**Reproduce:** `cd frontend && npm ci && npm run build:farmer-app && npm run test:e2e:farmer-app`
(`BROWSER=webkit` for WebKit); `cd backend && python -m pytest -q tests/test_app_origin.py` (its first test fails
without the config change). Fixtures: one fictional field; no provider is called.

**Results** are in `docs/TESTING.md`, "Farmer app". **Not checked:** compiling in Xcode, a real iPhone, location,
the map with real imagery inside the app, an analysis from `capacitor://localhost` against a running backend.

**Pre-checks of `e6d17d6`** (same model, started by this thread; not the fresh-thread review): `dala-reviewer` and
`dala-security`. No critical finding, and no field data left before consent. Fixed, each with a check that fails on `e6d17d6`:

| Finding | Fix | Check |
| --- | --- | --- |
| The analysis screen's close button was under the iPhone status bar | `app.css` insets every full-screen layer | farmer-app suite, check 4 |
| The suite failed 2 of 9 runs on Chromium: the panel ignores taps for 450 ms after it moves, and the suite tapped once | tap until the panel reports it is open | the suite, ten runs per engine |
| The suite passed with a broken map | it counts the field's pixels on the map, and fails on any missing file | checks 1 and 8 |
| Region borders were missing (`/geo/vectors.json` 404) | `pack.mjs` copies the file | check 8 |
| Capacitor may serve `.mjs` without a script type; Chromium then draws no field | `pack.mjs` renames the files to `.js` | check 1 |
| The build accepted an `http://` backend and the cloud-copy flag | `next.config.ts` refuses both | `lib/farmerAppConfig.test.ts` |

**Second pre-check, of `80f8f3e`** (`dala-reviewer`, same model). Fixed:

| Finding | Fix | Check |
| --- | --- | --- |
| If the page's origin and its files' origin do not compare equal, as a URL parser says for `capacitor://localhost`, MapLibre loaded its worker from a `file://` address and drew no field. Reproduced with a substituted origin, not on a phone | `LandMap.tsx` passes a full address | check 1, second drawing: 0 pixels before |
| Sideways, the start of the consent question was above the screen and could not be scrolled to | the box is limited to the screen and scrolls | check 4: top at -50 px before |
| Check 4 did not cover the import and delete dialogs, the consent box itself, or the phone held sideways | it measures the import, delete and consent dialogs with their buttons, and the analysis screen with its header, both ways up, in English | check 4 |
| Running `pack.mjs` twice failed with a misleading message | it says the files are already packed | run by hand |

**Third pre-check, of `50fb3e5`** (`dala-reviewer`, same model, last round). It reproduced the two fixes above by undoing
them, and found delete, analysis and consent clear of the bars in English, Russian and Kyrgyz. Fixed after it, and not reviewed again:

| Finding | Fix | Check |
| --- | --- | --- |
| Sideways, an import file with skipped features made the import dialog taller than the screen, with its close button out of reach (older fault, website too) | `Dialog` in `parts.tsx` stays on the screen and scrolls below its title | check 4 imports a file with eight skipped points |
| A second `pack.mjs` run accepted a partly packed folder | it checks the references again and refuses a mixed folder | run by hand, both cases |

**Fresh-thread review of `f15f6ea`** ([review](https://github.com/Suiunibraev/kg-energy-dashboard/pull/40#pullrequestreview-6454935372)): changes needed.

| Finding | Outcome |
| --- | --- |
| 1, high: a watering logged offline is lost, and an offline run replaces the stored result (APP-02) | Accepted, open on this branch. Fixed in `claude/project-thread-kczoc7`, which merges first. Rehearsed with its `1ef9524`: no conflict, and new offline checks for both pass on Chromium and Playwright WebKit in the combined files; on this branch alone they fail. They were added at the refresh, as check 6 |
| 2, high: export in the app very likely saves nothing but says "Exported" | Fixed: `share.tsx`, `saveText` in `lib/land/geojson.ts`. Suite check 7 fails without `share.tsx`. Not run on a phone |
| 3, low notes | `npm audit`, MapLibre's `-dev` files and CI not installing `mobile/` stay as they are |

**Refresh, and the re-check of `9b4800a`** ([review](https://github.com/Suiunibraev/kg-energy-dashboard/pull/40#pullrequestreview-6455319481): nothing blocks merging).
#47 at `b01b78d` is merged in without a conflict. Two low findings are fixed: a second tap on Export while the share window opens
does nothing (`MyLandWorkspace.tsx`; the suite saw two windows before the fix), and `PrivacyInfo.xcprivacy` gives Apple's reason for
reading file dates (`lib/farmerAppConfig.test.ts`; not checked in Xcode; what is left is APP-10).

Recorded, not fixed: APP-07 (cloud copy), APP-08 (phone backups), APP-09 (no content policy), and `npm audit`'s 5 high
entries in `mobile/`, one advisory in the Capacitor command-line tool's `plist`, which is not in the app.

**Questions for the reviewer:** is always allowing `capacitor://localhost` acceptable (any Capacitor app with
default settings has this origin; the API holds no sessions and sends no credentials header)? Is a second Next.js project
that imports the website's screens the right seam?

**Deployment:** merging redeploys the backend. Old page with new backend and new page with old backend are
unaffected. The app's analysis needs the new backend. Rollback: revert the pull request.

## Entry P1 — 2026-12-20, plan for the first pilot season (documents only)

| | |
| --- | --- |
| Branch | `claude/project-thread-vg2k9k` (draft), base `main` `b40ddbb` |
| Dependencies | none. Pull request #22 (`71ec9f5`) is open from a sibling branch and edits some of the same records. Rehearsed locally on 2026-12-20 in a throwaway worktree from `main` `b40ddbb`: #22 then this (`c10851d`), and the reverse, both merge with no conflict; on the #22-then-this result `scripts/dala/check_docs.py` reports 0 broken links in 64 files and the three document test files pass (38). Recheck after either merges |
| Changed | `docs/pilot/PILOT_PLAN.md` (new); pointers and entries in `PROTOCOL`, `README` (docs index), `ROADMAP`, `KNOWN_ISSUES`, `CHANGELOG`, `HANDOFF`. **No product code, test, CI job or deployment** |
| Merged / deployed | **No** |

**Request.** The owner approved planning the first field pilot: what to measure, equipment with an
estimated cost (estimates only), frequency, consent and privacy, how data enters the evaluation pipeline,
success criteria and the owner's own steps. Nobody contacted, nothing bought, every number sourced.

**Mathematical content.** No formula changed. Three pieces of arithmetic in the plan: sensor error over a
root zone (0.03 × 0.5 × 1000 = 15 mm; MATHEMATICS §17 form), core volume (π × 2.54² × 10.16 ≈ 206 cm³), and
the expected pair count (18 × 2 × 2 × 3 = 216 readings), which is a schedule estimate and not data.

**How to check.** Compare each threshold in §6 with `backend/app/evaluation/dataset.py`
(`MIN_FIELDS`, `MIN_TEST_PAIRS`, `MIN_TEST_DATES`) and METHOD §4.1; the potato season with `crops.py`
(`l_ini`…`l_late`, `zr_max_range_m`); P7-11 with `grep -n irrigat backend/app/evaluation/*.py` (only the
synthetic generator matches) and `backend/app/pilot/snapshot.py` lines 51–54; each price with its source
page.

**Tests.** `pytest tests/test_dala_tooling.py tests/test_dala_agents.py` (the tests that read documents and
role files): 30 passed on the working tree of this change. No other suite was run, because no code, test or
fixture changed; not run is not the same as passed.

**Data sources.** External pages listed in the plan, read on 2026-12-20 through a summarising fetch tool.
No field data, no fixture.

**Known limitations.** Prices are foreign list prices without shipping or customs; local items are unpriced.
The Digital Code's consent articles were not read. Thresholds marked proposed are not decisions.

**Questions for a reviewer.**
1. Is P7-11 real as described, and which treatment is right: separate scoring of windows with irrigation, or
   a hindcast replay with the recorded irrigation?
2. Should the frozen forecast be the no-sensor one (plan §7 item 5)?
3. Are 20 and 40 cm acceptable for potato given P7-02?

**Next steps.** Owner decisions in plan §8; then a separate code pull request for P7-11, P8-11 and P8-12 with
a fresh-thread review.

**Fresh-thread review of `420394e` (2026-12-20): ready, four notes.** Arithmetic re-checked independently.
(1) Forecasts frozen only at visits give pairs at few leads (lead 0 is skipped), so per-lead results would
have n < 10: §2, §4 and §5 now freeze one forecast per field daily, and §4 states that pairs from one
reading are not independent. (2) Irrigation depth carries the area's uncertainty: added to §2. (3) Prices and
the Digital Code date could not be checked from the reviewer's environment; the plan already says to re-read
them. (4) P7-11 is handled in #26. No test applies (documents only).

## Entry C2 — 2026-12-22, pixel overlap summed along the outline; fields that fit one satellite read

**Branch** `claude/project-thread-4f0v1i`, cut from `main` `5004c8b` after PRs #38 and #42 merged; no other pull request is
needed first. **Request:** a follow-up to the review of PR #42, so that the time of an analysis depends less on the field's outline.

**What changed**
- `overlap_weights` in `backend/app/fieldanalysis/zonal.py` (method: MATHEMATICS §15.2, reasons: DECISIONS D-PERF-04).
- `parse_boundary` in `geometry.py`: code `too_spread_out` (D-PERF-05), and its message in `frontend/lib/i18n/{en,ru,ky}.ts`.
- Status lines of PRs #38 and #42 in the documents. **No change** to response schemas or `ENGINE_VERSION`.

**Evidence** (synthetic shapes and values, local; the comparison scripts are not in the repository, so repeat them with your own)
- Old against new, 12,816 random cases, most of them snapped to a grid or rectangular: largest weight difference 8·10⁻¹⁰ of a
  pixel, the same pixels counted, the same quality gates, eight ties (D-PERF-04).
- The `dala-math` role, on `d75c328`, against its own exact rational reference: 3,027 shapes, largest error 10⁻⁹ of a pixel (dropped slivers apart); 5,766 fields with the
  same counts and gates as before, four ties.
- `test_no_shape_operation_per_pixel` and the refusals in `test_how_far_a_field_may_stretch` fail on the earlier code.
  (`test_edges_added_in_groups_give_the_same_areas` also fails there, only because the constant did not exist.)

**Pre-checks** (`dala-reviewer`, `dala-math`; not independent review). The first commit (`b41cb2b`) limited the length of the outline instead;
that did not bound the work and was removed. On `d75c328`: areas correct; the extent of a field had no limit; four statements in the documents corrected. On `f181a2f` (third
and last round): areas and time as intended; fields under the new 10 km limit could still be too large for a satellite read, and the page then gave a false reason.
Fixed after that round and tested, but not pre-checked again: `_fits_one_read`, `test_every_accepted_field_fits_in_one_satellite_read` (fails on `f181a2f`).

**To check**
1. `cd backend && python -m pytest -q tests/test_fa_overlap_weights.py tests/test_fa_service.py`
2. `overlap_weights` against your own reference: outlines on and beside grid lines, holes and parts in both drawing directions, fields
   partly outside the grid on each side, 2,000 vertices.
3. Whether leaving `ENGINE_VERSION` unchanged is justified, and whether the limits could refuse a real field.
4. The page with a refused field: satellite and earlier seasons explain it, weather, soil and water balance go on.

**Also here:** `frontend/e2e/stage.e2e.mjs` waits for the 3D scene to be removed instead of a fixed time (KNOWN_ISSUES T-10); it failed on `main` too.

**Separate review** (fresh thread, at `8f778e6`): nothing blocks merging; weights, holes, parts, grid edges, ties, zone edges and ten
deliberate breaks checked. Two small points fixed after it: the refusal message could be confused with the 500 ha limit, so it now says
"too long or too spread out for one satellite image"; `docs/DEPLOYMENT.md` now says to release the frontend first, because `main`'s page shows Russian and
Kyrgyz readers only the bare code. One further speed idea (reuse work between images on the same grid) is left for a later change.

**Limits of this change:** a person has not read the Russian and Kyrgyz messages. The drawing tool does not warn before the analysis.

## Entry C1 — 2026-12-22, lower backend memory and reused dashboard answers (KNOWN_ISSUES PROD-04)

**Branch** `claude/project-thread-4f0v1i`, cut from PR #38's branch and containing it. **Merge order: #38, then this one**,
each with "Create a merge commit". **Owner's request:** the recommended free capacity fixes in one draft pull request.

**What changed**
- `backend/Dockerfile`: `ENV MALLOC_ARENA_MAX=2` (D-PERF-01).
- `backend/app/fieldanalysis/zonal.py`: `overlap_weights` intersects only the pixels that the outline crosses (D-PERF-02,
  MATHEMATICS §15.2).
- `backend/app/core/response_cache.py` and one line in `backend/app/main.py`: finished answers of 12 public GET
  endpoints are kept for up to 10 minutes (D-PERF-03).

**No change** to results, response schemas, `ENGINE_VERSION` or the frontend.

**Evidence** (all inputs synthetic or recorded fixtures; nothing was run against production)
- The regression tests for each of the three parts fail on the previous code and pass now.
- Old `overlap_weights` against new: identical weights in 4,556 random and grid-aligned cases (reviewer role), and
  identical statistics and quality gates on 5,376 small fields (maths role), both on `7818106`. After the fix below, on
  `179d9bf`: identical weights in 2,438 cases, and in 592 more by the reviewer role (189 with holes).
- Peak memory in one fixed local workload was about 40% lower, one run each, real GDAL reads of synthetic files. The
  workload and its scripts are with the owner, so this figure is not reproducible from this repository.
- Home page data: the main cost was the repeated calculation, which a kept answer skips. The first measurement gave
  about 75 ms of processor time per visit before and 4 ms now; the reviewer role measured 120 and 38 ms on eight
  endpoints, test client included.

**Pre-check** by the `dala-reviewer` and `dala-math` roles on `7818106` (not independent review). No wrong result found: the
maths role compared 4.4 million pixels with its own exact rational-arithmetic reference, worst difference 1e-9 of a
pixel. Fixed after it:
1. `overlap_weights` called from several threads with the same polygon could abort the process (GEOS point queries on a
   shared prepared polygon). No current caller shares one. It now queries a private copy;
   `test_the_callers_polygon_is_not_prepared` fails on `7818106`.
2. The test for replayed encoding missed a change that would let gzip alter a kept answer; it now asks for gzip twice.
3. Wording and sources of some statements in the documents.

A second pre-check, of the fixes only (`179d9bf`), found no code or test defect and four low documentation points, fixed.

**Fresh-thread review** (`4821bdc..642c382`): no wrong result and nothing that blocks merging after #38. Two low points, fixed
with tests that fail without the fix: the 10-minute limit used by the app was not tested (the test passed its own), and
`overlap_weights` no longer accepted a field in several parts (`MultiPolygon`; no current caller sends one).

The entry stays in this position on purpose, so that the open pull requests do not conflict.

**To check**
1. `cd backend && python -m pytest -q tests/test_fa_overlap_weights.py tests/test_response_cache.py`
2. `overlap_weights` against your own reference: outlines on grid lines, through pixel corners, thinner than a pixel,
   partly outside the grid, and at the limit of 2,000 vertices.
3. The kept answers: nothing from a field, an account or one visitor's origin or encoding can be replayed to another.
4. The image sets the variable: `docker run --rm <image> env`. The image was not built here (no Docker daemon); CI builds it.

**Limits of this change:** the memory figures are local; the effect on production is not known. Days of continuous use were not tested, and
the terrain-height read was replaced by a delay in the local runs.

## Entry M1 — 2026-12-20, independent verification of the mathematics

| | |
| --- | --- |
| Branch | `claude/project-thread-d8e9rg`, base `main` `b40ddbb`. No dependency on other open work (PR #22 touches `CLAUDE.md` and docs tooling only) |
| Owner's request | Full independent check of `docs/MATHEMATICS.md` and the scientific code: FAO-56 water balance, ET₀ and Kc, TAW/RAW, irrigation volume and efficiency, pump capacity, optimizer constraints, vegetation indices, evaluation metrics, the 240-hour baseline. Re-derive from sources, check units, compute reference values independently, never with the production helpers. Fix the doc where wrong; failing test then fix where the code is wrong. Later: "make sure the math is complex, correct, and scientifically correct", read with the rule that complexity needs a measurable benefit |
| Changed | `backend/app/fieldanalysis/fao56.py` (Rs/Rso lower limit, flag), `__init__.py` (engine `dala-fa-0.2.1`), `scheduler.py` (comment only); tests `test_fa_math_verification.py` (new), `test_pilot.py` and `test_schema_contract.py` (version string); `scripts/fieldanalysis/independent/` (new); `docs/MATHEMATICS.md` (§11, §15.1, §15.5, §15.8, new §19); records |
| Status | IMPLEMENTED, TESTED. Not field-validated; not deployed |

### Reproduce

```bash
python scripts/fieldanalysis/independent/verify.py --out /tmp/mv     # 278 checks, 0 failed; table in /tmp/mv/results.md
cd backend && python -m pytest -q tests/test_fa_math_verification.py  # 16 passed (14 fail on b40ddbb)
# with b40ddbb's fao56.py and waterbalance.py: 12 failed (M1-03, M1-06, and the reference agreement test); verify.py --quick: 12 of 278 fail
```

`reference.py` imports only the standard library. A reviewer should confirm that by reading its imports, and
check each published value in `verify.py` against https://www.fao.org/4/x0490e/ (chapter and example are named
on every row).

### Findings

M1-01 to M1-05 and the rounded constants are in MATHEMATICS §19.2. Only M1-03 changes numbers: net longwave
on days with Rs/Rso < 0.3 (heavy overcast). Source for the limit: ASCE-EWRI (2005), *The ASCE Standardized
Reference Evapotranspiration Equation*, eq. 18 ("limited to 0.3 < Rs/Rso ≤ 1.0"; the cloud factor is then at least 0.055). Effect on
synthetic overcast days 0.15–0.30 mm/d of ET₀; no recorded fixture day reaches the limit, so every recorded
result and every earlier audit output is unchanged. Proposals M1-P1 to M1-P6 (MATHEMATICS §19.3) are not
implemented (DECISIONS D-MATH-02).

### Tests run (working tree on `b40ddbb` plus this change)

| Suite | Result |
| --- | --- |
| `verify.py` full | 278 checks, 0 failed (after the review fixes; 255 on `5522628`) |
| backend `pytest` | 425 passed, 1 skipped (account store needs PostgreSQL); 423 on `c031a72`, 416 on `5522628` |
| root `pytest tests` | 29 passed |
| `run_audit.py`, `boundary_matrix.py`, `reviewer_cases.py`, `irrigation_check.py` | no failures; 343 boundary cases, 0 invariant failures; irrigation 100/125 m³, 12.5 h; 1 L/s infeasible (34.72 h) |
| frontend vitest | 288 passed, 3 skipped |
| `tsc --noEmit`, `eslint .`, `next build` | clean |
| `npm run test:e2e:smoke` (field-analysis, fixtures) | 7/7 Chromium, 7/7 Playwright WebKit (Linux; not Safari) |

Not run: `my-land`, `i18n`, `a11y`, `stress` browser suites (no frontend file changed).

### Questions for the reviewer

1. Is the ASCE-EWRI lower limit the right reading, or should DALA keep FAO-56's text exactly and only flag?
2. Do the tolerances in `verify.py` each have a sufficient reason (column "Tolerance")?
3. Is any formula in §15–§18 still without an independent reference? (Known: the history change detection and
   the sensitivity ranking are checked only through existing tests, not re-derived.)

### Separate-context review of `5522628` (2026-12-20)

A Claude reviewer role run in a separate context (a pre-check, not the fresh-thread review of
`docs/TARGET_ENVIRONMENT.md` §1.1 and not external validation) was given the PR, the request and the acceptance
checks. It reproduced the regression (5 failed on the old `fao56.py`), 81.805 km, Annex 7 0.533 and 21.8 mm, and
found no High defect. Outcome of each finding:

| Id | Finding | Outcome |
| --- | --- | --- |
| M-1 (Medium) | The reference still used the old eq. 39 and `verify.py` had no overcast case, so the "independent agreement" test passed on the unfixed code | Fixed: the reference applies the ASCE-EWRI limit from the standard; 24 overcast checks and a fixture-day count added; 12 checks fail on the old `fao56.py` |
| M-2 (Medium) | ET₀, Rs, Rnl and Rn tolerances 10–100 times the observed differences, with reasons contradicted by FAO's text | Fixed: tolerances 0.01; reasons and MATHEMATICS §19.2 "slips" corrected (Example 18's 16.3 and Example 17's 0.10 do not reach the printed results) |
| L-1 | §19.1 understated differences against published values | Fixed: table now gives both columns (worst 0.749 mm, Example 38 day 10) |
| L-2 | ARCHITECTURE still said `dala-fa-0.2.0` | Fixed |
| L-3 | DEPLOYMENT did not state the stale-cache effect | Fixed |
| L-4 | "held at 0.05": the held value is 0.055 | Fixed in code comment and docs |
| L-5 | "physically impossible" overstated | Reworded: empirical equation outside its fitted range. "PROPOSED" kept: it is the word the repository already uses for unbuilt items (ROADMAP) |
| L-6 | Overcast example lacked its inputs | Fixed (RH 95/70 %, u₂ 2 m/s, 800 m) |
| L-7 | Some "independent references" are re-typed equations | Fixed: §19.1 separates independent methods from re-typed equations |
| L-8 (pre-existing) | `daily_net_capacity_mm` returned None (no limit) for flow or efficiency 0 | Fixed as M1-06 with failing tests first |

Not checked by the reviewer: the ASCE-EWRI text itself (its hosts were blocked for it; this thread read eq. 18 from
the 2005 report PDF), the browser suites, full-mode `verify.py`. All were run by this thread (tables above).

### Fresh-thread review of `c031a72` (2026-12-20)

A separate fresh Claude thread reviewed PR #27 at `c031a72` (GitHub review 6430785420). It passed all six
acceptance checks, re-derived 81.805 km, the FAO slips, Annex 7 and 21.8 mm with its own code, confirmed 12 failures
on `b40ddbb` and byte-identical fixture ET₀. Outcome of each finding:

| Id | Finding | Outcome |
| --- | --- | --- |
| L1 | `scheduler.enumerate_all` (the exhaustive check of the optimiser) still read flow 0 as "no pump limit": 30 mm where `optimise` raised | Reproduced (30.0). Test `test_zero_flow_is_rejected_by_the_exhaustive_oracle_too` failed first; fixed with `waterbalance.validate_supply`, called by both solvers. The hours arithmetic stays separate |
| L2 | Pump hours 0 ("pump unavailable", valid before the PR) now raised in `optimise`; `enumerate_all` returned infeasible | Reproduced. Test `test_zero_pump_hours_means_no_irrigation_in_both_solvers` failed first; hours ≥ 0 accepted, 0 gives capacity 0, both solvers agree (infeasible on the test case) |
| N1 | Test docstring said fcd ≥ 0.05, the docs 0.055 | Both now state that the ratio floor gives 0.055 and ASCE's separate fcd floor is 0.05 |
| N2 | `rs_rso_below_0.3_limited` has no UI text | Left for a frontend PR with FA-22 (KNOWN_ISSUES FA-22 note) |

### Deployment

Backend only, no schema change, either order (DEPLOYMENT "Engine 0.2.1"). Follow-up KNOWN_ISSUES FA-22 (page
cache key).

### Refresh on `main` `26ec3a9` (after #24 merged), 2026-12-20

`main` merged in, no rebase. Conflicts only in CHANGELOG, DECISIONS, HANDOFF, TESTING and this file; both sides kept,
each entry once. This entry and the other log entries sit below #24's and the pilot plan's, so that the open
sibling pull requests (#25 to #29) insert at different places and none conflicts after another merges. No code
change in the refresh. On the merge result: backend 450 passed, 1 skipped (psycopg absent); root 29 passed;
`verify.py --quick` 278 checks, 0 failed; `check_docs.py` 0 broken links; `validate_skills.py` 0 problems.
Frontend suites not rerun locally for this branch alone (no frontend file differs from `main`); CI runs them.
#24's tests do not assert the engine version, so 0.2.1 here and `rasterReady` there do not interact.
Later the same day PR #29 grew a decision section at the end of DECISIONS, so this branch's "Mathematics decisions"
section was moved up, before "Phases 2–4 decisions", to keep the two from colliding (documents only, `b517ade` + 1).
CI on `b517ade`: the Chromium browser job failed once (checks 1 to 4) and passed when re-run once; the cause is a
test race on `main`, not this branch (KNOWN_ISSUES T-08 in the pull request from `claude/project-thread-93x9ja`).

## Entry U1 — 2026-12-22, ranges for the watering date and amount

| | |
| --- | --- |
| Branch | `claude/project-thread-d5zguv`, base `main` `4635cb5`. No dependency on other open work |
| Owner's request | "Show farmers a range instead of one watering date and amount?" answered "Show ranges": farmers see for example "9 to 14 July, best estimate 12 July", or "cannot tell yet" when the range is too wide |
| Changed | `backend/app/fieldanalysis/ranges.py` and `data/forecast_rain_misses.json` (new), `backend/app/api/fields.py` (optional `ranges`), `frontend/lib/land/analysis/ranges.ts` (new), `explain.ts`, `run.ts`, `types.ts`, `AnalysisPanel.tsx`, texts in three languages, `scripts/fieldanalysis/forecast_misses.py` (new) |
| Mathematics | New: MATHEMATICS §15.13. Unchanged: the planner, its results, `ENGINE_VERSION`, `PLAN_SCHEMA` |
| Status | IMPLEMENTED, TESTED. Not calibrated, not field-validated, not deployed |

### Reproduce

```bash
cd backend && python -m pytest -q tests/test_fa_ranges.py
cd frontend && npx vitest run lib/land/analysis && npm run build && npm run test:e2e:smoke   # BROWSER=webkit as well
```

### Results before the pre-check

Backend 767 passed, 6 skipped (one more test was added afterwards; `test_fa_ranges.py` 74 passed); root suite 796 passed, 6 skipped; `independent/verify.py --quick`
278 checks, 0 failed; Vitest 339 passed, 3 skipped; type check, lint and build clean. Browser, fixtures: field-analysis 9/9 in
Chromium and in WebKit (twice); i18n 12/12; accessibility 27 states, 0 serious or critical; stress PASS. My first WebKit run failed
check 9: the test chose an input before saved inputs were read, and the choice was lost (KNOWN_ISSUES FA-24); the
test now waits as check 1 does. Old page with new backend 8/8 and new page with old backend 9/9 (wrong, see the correction under the separate review), real builds of `bb48d7e`,
run before `ranges.ts` was split out of `explain.ts` and `payload.ts` (code moved, not changed).

### Pre-check of `4ba7104` (three separate-context agents: review, mathematics, data handling)

All reproduced; each fix has a test unless stated.

| Finding | Outcome |
| --- | --- |
| Many ranges at once used too much memory | limited to one at a time to protect memory; the others wait briefly, then `busy` |
| An infinite value failed after the guard and removed the base result | the block is checked inside the guard |
| With a flow or per-watering limit the amount looked like one day's delivery | `moreThanOneDay` and a sentence saying so |
| "Cannot tell yet" still gave one date in the chart's description, and hid water already applied and events not counted | removed; both now stay outside the closed table (browser check; the not-counted line shares the code and has no check of its own) |
| Texts untrue in some states: a "range above" that was not there, "or later" after the season end, "full watering" for a rain-fed field, "as early as" | reworded per state, three languages |
| Page did not say that some calculations fall outside, or that most fell before the best estimate | two sentences; `lean` in the answer |
| Potato: first-stage Kc drawn mostly below its own value, stage lengths taken from maize rows | per crop |
| Every forecast of 5 mm or more was treated alike | new class from 10 mm, as a share of the forecast |
| Net water applied could exceed what was pumped; `runs` counted repeats | capped; distinct draws |
| No range because the map had no low and high values was silent | called a rough estimate, like every result without a range |
| Specification not reproducible; rain bias of the cited source not mentioned | MATHEMATICS §15.13 completed |
| Table script: fixed period, accepted NaN, 12 parallel downloads | fixed; 8 downloads as in the daily ingest (no test for the number) |

Left as they are, documented: rain bias not corrected; Kc,mid spread partly double-counted; verdict can change with the seed at a limit.

**After the fixes:** backend 779 passed, 6 skipped; root suite 808 passed, 6 skipped; `verify.py --quick` 278 checks, 0 failed; Vitest 340 passed,
3 skipped; type check, lint, build clean; field-analysis 9/9 in Chromium and WebKit; i18n and accessibility suites pass. Afterwards the
guard moved from `fields.py` into `ranges_or_reason` to avoid a conflict with #38 and #42; `test_fa_ranges.py`, `test_fa_service.py` and
`test_schema_contract.py` 113 passed. The mixed page and backend versions were run on `4ba7104` and not again.

### Second check, of `0d341a4` (separate-context agent)

The fixes held; its own loop agreed with `ranges.py` in 8 cases (shares within 0.005). Fixed after it, with tests:

- "Not projected to run short" could stand beside "refilling today would take …" when rain was forecast for today. No amount then.
- With 1 to 3 projected days left before the season end, "cannot tell yet" hid a near-certain shortage. It now needs at least 4 days.
- The Russian "not at all this season" could be read as "no moisture"; reworded (still a draft).
- The pump sentence now also covers a high end that does not fit, and names only the flow, the one limit the page can enter.
- "From 27 July on, or not by 27 July" has its own sentence; at most 8 requests wait; the `lean` test covers "exactly on the best day".

**After these fixes:** backend 787 passed, 6 skipped; root `tests/` 29 passed; `verify.py --quick` 278 checks, 0 failed; Vitest 340
passed, 3 skipped; type check, lint and build clean; browser, fixtures: field-analysis in Chromium and WebKit, i18n, accessibility
(27 states, 0 serious or critical) and stress pass. The mixed page and backend versions were not run again.

### Third check, of `271b06f` (separate-context agent, newest commit only)

Fixed after it, with tests. No fourth check was run (three is the limit in CLAUDE.md), so the separate review should read these first:

- The amount vanished when today was covered by rain or a recorded watering although a later day was still short. It now belongs
  to the first projected day that starts and ends short without added water and has no recorded water (MATHEMATICS §15.13).
- An amount was given for a later day whose forecast rain alone ends the shortage. Same rule, same fix.
- With 2 or 3 projected days left, "cannot tell yet" is back when "no shortage" is also possible. With 1 day left the page says
  "on that day, or not in these days at all".
- `moreThanOneDay` is now `yes`, `maybe` or `no`; the page says "takes" or "can take". The per-watering limit has a test.
- Kyrgyz last-day sentence softened (still a draft).

**On the final code:** backend 796 passed, 6 skipped; Vitest 340 passed, 3 skipped; type check, lint and build clean; browser,
fixtures: field-analysis in Chromium and WebKit, i18n, accessibility and stress pass. Not
run again: `verify.py` (engine unchanged), the mixed versions, and the test runs of merged pairs.

### Separate fresh-thread review, of `be6c637` (same model, another thread; not external validation)

Verdict: nothing blocks merging. Its own model from §15.13 gave the same dates in 12 of 12 cases (shares within 0.008), and 300
requests without `ranges` got the same bytes as from `main`. Its four points, all handled in the commit after `be6c637`:

| Finding | Outcome |
| --- | --- |
| An amount dated days after the first shortage read like advice to wait | `refill.afterRecovery`; the page says the amount is for the next shortage and not to wait for that day |
| "Cannot tell yet" could hide that most runs are short today | `shortage.likelyToday` (more than half of the runs); the page says "check the field now", for every wide range |
| "New page with old backend 9/9" above is wrong | **Correction:** 8 of 9. Check 9 needs a backend that knows ranges and fails by design on the old one; the page itself works (checks 1 to 8, and check 9's own played old backend on the new one) |
| DEPLOYMENT gave the time on a full core only | Said so then; it gives no time any more |

**At `18c482a`:** backend 798 passed, 6 skipped; Vitest 342 passed, 3 skipped; type check, lint, build clean; browser, fixtures:
field-analysis 9/9 in Chromium and WebKit, i18n, accessibility, stress pass. Mixed versions with real builds against `bb48d7e`, Chromium:
old page with new backend 8/8; new page with old backend 8 of 9 as explained above.

### Re-check of `18c482a`, and `main` at `5004c8b` merged in (#36, #38, #39, #42)

- **Fixed:** the amount could be dated two or more days after the first short day without a note, because RAW moves from day to day
  and a day that follows a short one need not start above its own RAW. The amount now belongs to the day after the first short
  day, unless the shortage ends or water is recorded (MATHEMATICS §15.13; 150 synthetic cases in the test, which fails without the fix).
- **Wording:** "short of water by the end of today" in all three languages, which is what is counted.
- **Found while merging, fixed:** with the request limits of #38, ranges computed inside a balance's place could use up its queue, so balances
  were refused (503). Ranges now use their own `Gate`
  (one running, 24 waiting, 5 s) after the balance's place is free. A slow range no longer costs a balance.
  The two semaphores in `ranges.py` are gone. This part is new since the re-check: please read `water_balance` in `fields.py`.
- **Renumbered** after the merge, because #36 uses the same numbers: DECISIONS D-FA-20 and KNOWN_ISSUES FA-24 are the ranges.
- HANDOFF, ROADMAP and KNOWN_ISSUES no longer call #36, #38, #39 and #42 drafts.

**On the merged code:** backend 1011 passed, 6 skipped; root `tests/` 29 passed; `verify.py --quick` 278 checks, 0 failed; Vitest 354 passed,
3 skipped; type check, lint, build clean; browser, fixtures: field-analysis 9/9 in Chromium and WebKit, i18n, accessibility, stress pass.
Mixed versions with real builds against `5004c8b`, Chromium: old page with new backend 8/8; new page with old backend 8 of 9 (check 9
needs a backend that knows ranges).

### Third check by the review thread, of `9a7d218`

Nothing blocks merging and no code defect found. In 130 synthetic answers with an amount, 128 are dated on the first short day or the
day after; the other two come after a real recovery and say so. Every queue was empty again after a run with visitors leaving and
ranges forced to fail. 300 requests without `ranges` got the same bytes as from `main`. Changed after it: comments and documents only.

### Refresh on `main` `d89fe6c` (#37 and #44 merged)

- **`run.ts`, resolved by hand:** `postBalance` now returns the answer together with the request that was answered, and `balanceSent`
  keeps that one: with `ranges` when the backend took the option, without it when an old backend refused it and was asked again.
- **Found in the merge, fixed:** `pilot.py snapshot --forecast` checks files in strict mode, and there the three map values of `ranges`
  (typed as tuples) refused the lists a JSON file holds, so no forecast for a mapped soil could be stored. They are lists of exactly three
  now; the API accepts the same requests. Tests: `test_a_forecast_asked_with_ranges_is_accepted_and_keeps_the_request` (fails with
  tuples), `test_a_ranges_option_cannot_carry_a_place`, one in `forecast-file.test.ts` for both backends, and check 9.
- A file saved by the page in check 9 (fictional field, dates moved to today) was stored with the real command `pilot.py snapshot`.
- **Results:** backend 1136 passed, 6 skipped; root `tests/` 34 passed; Vitest 384 passed, 3 skipped; type check, lint, build clean; browser,
  fixtures: field-analysis 9/9 in Chromium and WebKit, i18n, accessibility, stress pass. Mixed versions: run by the review thread, next section.

### Fourth check by the review thread, of `e78521a`

Nothing blocks merging and no code finding. Four forecast files from the page's own code, with a new and an old backend and with map soil and
own soil values, held the request that was answered, and the pilot code stored them. 144 requests with `ranges` gave the same bytes as
`9a7d218`, 300 without gave the same bytes as `main` `d89fe6c`; malformed map values got 422. Mixed versions with `d89fe6c`, fixtures, Chromium: old page with
new backend 8/8; new page with old backend 8 of 9 (check 9 needs a ranges answer). Not run on WebKit.

### Refresh on `main` `4635cb5` (#45 and #46 merged)

- **Conflicts:** three places in `HANDOFF` and `KNOWN_ISSUES` that recorded #38 and #42 as merged in different words; #45's text is kept
  because it says more. No code conflict.
- **Before #46 was included** (this branch with #45's head `9684821`): field-analysis 9/9 in WebKit, stress and stage 8/8 in Chromium,
  `verify.py --quick` 278 checks, 0 failed. Not run again with #46, which changes only texts and
  tests on the energy and water pages.
- **With `4635cb5`:** backend 1154 passed, 6 skipped; root `tests/` 34 passed; Vitest 385 passed, 3 skipped; type check, lint, build
  clean; browser, fixtures, Chromium: field-analysis 9/9, i18n 12/12, accessibility (27 states, 0 serious). Mixed versions not run again.

### Open questions for the reviewer

1. Are the input ranges marked J in §15.13 reasonable, above all "refilled may be 0–25 % short of full", which can only move
   dates earlier?
2. Is the wording honest for a farmer: does "could start running short between … and …" read as a promise?
3. Is a limit of 24 waiting requests, and 4 days for "cannot tell yet", reasonable? Both are judgements.

### Merge order with the other open pull requests

Heads on 2026-12-22, 07:00 UTC, simulated on `bb48d7e`: #36, #38, #39 and #40 merge with this branch in one stack without
conflicts (backend 922 passed, 6 skipped; Vitest 355 passed); one order was run, and each also merges cleanly with
this branch alone.

- **#42** (backend memory, opened later): merges cleanly with this branch alone; tests of the pair not run.
- **#37** (pilot gaps): merged first; see "Refresh on `main` `d89fe6c`" above for the `run.ts` conflict.
- Branch `claude/project-thread-kczoc7` (My Land fixes, no pull request yet, built on #41), `1ef9524`: merges cleanly; the pair was not tested.
- **#41** (live-test fixes), head `e997975`: now keeps the low and high soil values the ranges need. Merges cleanly with this
  branch alone; the pair passes backend 829, Vitest 369 and the type check; browser suites of the pair not run.

### Not checked

Accuracy on any field; a physical phone; live SoilGrids answers (the service took over 38 s from the container); the Russian
and Kyrgyz wording (drafts, no human reviewer).

## Entry T3 (PR #19) — 2026-12-20, cause and fix of the intermittent Chromium browser job (T-04)

| | |
| --- | --- |
| Branch | `claude/project-thread-1o3852` (draft PR #19), base `main` `e49a6f6` (PR #17 merged) |
| Changed | `frontend/e2e/field-analysis.e2e.mjs`, `frontend/e2e/run-smoke.mjs` (one option), documents. No product code, no CI workflow change in the final diff |
| Status | IMPLEMENTED and TESTED on GitHub's hosted runner (numbers below). UNVERIFIED: long-run failure rate (12 runs is a small sample); WebKit timing was not measured separately |

### What was failing

The Chromium job failed on `80351dd` (PR #17), on `2698d73` and `89292ad` (PR #18), and in 2 of 6 identical
runs of unchanged `main` code on this branch (`0481e5d`, run 50576086013). Signatures: check 6 "Phone layout"
`page.screenshot: Timeout 20000ms exceeded` after "fonts loaded" (four times), and once check 5 `locator.click:
Timeout 20000ms exceeded`.

### How the cause was found

1. `0481e5d` (temporary) ran the Chromium job six times with `DEBUG=pw:api,pw:browser`, which timestamps every
   Playwright call. Per-step durations were read from the job logs.
2. The runner was not generally starved: ordinary clicks became "visible, enabled and stable" in about 0.3 s.
   The slow steps were the ones that need fresh rendered frames from a page that has just loaded or changed:
   | Step (hosted runner, unchanged code, 6 runs) | Duration | Developer container |
   | --- | --- | --- |
   | first desktop screenshot (consent dialog) | 4.7 to 8.2 s | 0.2 s |
   | outage screenshot, check 5 | 3.2 to 11.9 s | 0.25 s |
   | phone screenshots, check 6 | 9.1 to 16 s in passing runs, over 20 s in the two failures | 0.2 to 0.3 s |
   | "Import" click in a new page | 4 to 8 s | 0.7 to 1.4 s |
3. Reason: the suite launches Chromium with `--use-angle=swiftshader`, so the MapLibre map (and the hidden 3D
   stage canvas) are WebGL drawn on the CPU. Cost grows with the number of pixels. The phone context used the
   device's own pixel ratio (Pixel 7: 2.625, iPhone 13: 3), about 6.9 times the pixels per CSS pixel. The first
   page (checks 1 to 4) also stayed open, with its map, a perpetual `requestAnimationFrame` loop
   (`components/stage/StageHost.tsx`) and a CSS pulse animation, while checks 5 and 6 loaded their own pages.
4. Reproduced in the development container by pinning the run to one CPU core (`taskset -c 0`): phone
   screenshot 9.8 s at ratio 2.625 against 2.2 s at ratio 1; browser CPU in the first 15 s of a page 17.0 s
   against 7.5 s. Leaving the first page open raised the slowest wait in check 5 from about 6.6 s to 10 to 12 s.
   Idle `/my-land` page: 60 `requestAnimationFrame` requests per second and about 23 % of one core.

So this was not a random flake. Several steps normally took 50 to 80 % of the 20 s limit on the hosted runner,
and ordinary run-to-run variation pushed them over.

### Fix (test harness only)

| Change | Effect measured on the hosted runner (6 runs each) |
| --- | --- |
| Phone context keeps viewport, user agent and touch but uses `deviceScaleFactor: 1` (`6bdba96`) | phone screenshots 1.5 to 5.6 s (was 9.1 to over 20 s); 6 of 6 passed. A check 5 "Import" click still took 12.7, 17.4 and 19.7 s in three runs |
| First page closed after check 4; step limit 20 s to 60 s (`STEP_MS`) (`e69f739`) | check 5 clicks at most 8.3 s; slowest step in any run 11.0 s (first desktop screenshot); phone screenshots 0.7 to 3.6 s; 6 of 6 passed |

No assertion was removed, skipped or loosened. The phone check asserts horizontal overflow in CSS pixels, which
the pixel ratio does not change; its screenshots are now 412 px wide instead of 1081 px. The step limit only
bounds how long a broken step takes to fail. `run-smoke.mjs` now passes `DEBUG` through to the suite so the same
call log can be obtained again.

### Reproduce

```bash
cd frontend && npm ci && BACKEND_URL=http://127.0.0.1:8000 npm run build
DEBUG=pw:api npm run test:e2e:smoke 2> calls.log          # timestamps for every Playwright call
taskset -c 0 npm run test:e2e:smoke                        # one core: approximates the hosted runner
```
CI evidence: runs for `0481e5d` (baseline, 4 of 6 passed), `6bdba96` (6 of 6), `e69f739` (6 of 6) on PR #19.

### Not done, and limits

- **Product finding, not changed here:** `/my-land` mounts the full-screen 3D terrain scene invisibly and keeps a
  `requestAnimationFrame` loop running on every page (`StageHost`). In the one-core measurement the hidden scene
  added roughly 10 to 25 % to page-load CPU. It also costs real phones battery. Recorded as KNOWN_ISSUES T-05;
  needs the owner's go-ahead because it is product code.
- The other browser suites (`my-land`, `i18n`, `a11y`, `stress`) are not run in CI and were not changed; they
  share the 20 s limit and would show the same behaviour on a hosted runner.
- 12 passing runs do not prove the failure is gone; they show the slowest step is now about a fifth of the limit
  instead of 50 to 100 %.
- Software WebGL is not a real GPU, Playwright WebKit is not Safari, and no physical phone was used.

---

## Entry B1 — 2026-12-20, public name: "by DALA" added (KNOWN_ISSUES DOC-03)

- **Branch:** `claude/project-thread-io66sq`, cut from `main` at `b40ddbb`. Draft, not merged, not deployed.
- **Dependencies:** none in code. Pull request #22 (documents and `scripts/dala/check_docs.py`) was open at the
  same time and is a sibling off the same base: both add entries to this file, `HANDOFF`, `KNOWN_ISSUES`,
  `TESTING` and `PROJECT_CONTEXT`. Rehearsed locally on a throwaway branch, never pushed: `main` `b40ddbb`, then
  #22 at `71ec9f5`, then this branch at `1350a92` merged with no conflict; on the result the backend suite gave
  418 passed, 1 skipped, the frontend unit tests 290 passed, 3 skipped, and `check_docs.py` 0 broken links.
  Repeated after the pre-check fixes (this branch at its following commit): no conflict, backend 419 passed,
  1 skipped, frontend unit tests 293 passed, 3 skipped, 0 broken links. The reverse order was not rehearsed.
  Re-run the rehearsal if either head changes.
- **Owner's request:** choose the public name; apply it everywhere in one change. The owner chose "keep the old
  name, add 'by DALA'" (DECISIONS D-BRAND-01).
- **Changed:** new `frontend/lib/brand.ts` and its test; `frontend/app/layout.tsx` (title, template,
  `applicationName`); `frontend/components/nav/SiteNav.tsx` (logo text and accessible name);
  `frontend/features/explore/Story.tsx` (headline lines only, three lines; no scene code);
  `backend/app/main.py` (FastAPI title); `backend/tests/test_brand.py`; `app.py` (Streamlit page title and
  sidebar line); `frontend/README.md`; documents.
- **Mathematics, data, API contract:** none changed. `BALANCE_SCHEMA`, `PLAN_SCHEMA`, routes and response bodies
  are untouched; only OpenAPI `info.title` differs, and the page does not read it. Frontend and backend can
  deploy in either order.
- **Acceptance checks:** (1) every page's browser title ends "by DALA"; (2) the header logo and home headline
  show it and the logo link's accessible name says it; (3) `GET /openapi.json` reports the new title; (4) the
  old wording without the byline no longer appears in product code; (5) no layout overflow at 390 px.
- **Reproduce:** `cd frontend && npm test && npm run typecheck && npm run lint && npm run build`;
  `cd backend && python -m pytest -q tests/test_brand.py`; then `npx next start` and open `/`, `/water`,
  `/my-land`. Results and what was not run: `docs/TESTING.md`, section of the same date.
- **Limits:** the header, home page and browser titles are English only, so nothing was translated and there is
  no Russian or Kyrgyz text to review in this change. On phone widths the logo text is hidden (unchanged), so
  the byline appears in the headline and browser title only. No Open Graph or manifest metadata exists.
- **Reviewer questions:** is "· by DALA" legible enough in the header at 10.5 px; should the Streamlit app
  keep being updated at all.
- **Self-review:** three passes by the implementing thread (correctness, failure modes, user journey). Not a
  fresh-thread review; none has been run on this branch yet.
- **Pre-check findings** (`dala-reviewer` role started by the implementing thread on `c862d8f`; same model, not
  independent):
  1. Major, fixed: `frontend/lib/brand.test.ts` passed with the byline removed from the header, logo label and
     title. It now asserts each surface uses the bylined wording; seen failing on that mutation. A test for the
     Streamlit titles was added to `backend/tests/test_brand.py`.
  2. Minor, left to #22: `docs/HANDOFF.md` "Current state" says no pull request is open. #22 rewrites that line;
     editing it here too would conflict. Update it after the merges.
  3. Minor, fixed: `ARCHITECTURE.md`, `PROJECT_CONTEXT.md` and the DOC-03 entry described the name as former
     or still current.
  4. Low, open (owner's call): on phones the logo text is hidden, so the byline shows in the headline and title
     only.
  5. Note: the legacy PDF report (`energy_dashboard/reporting.py`) still says "Kyrgyzstan Energy Intelligence
     Dashboard", an older name outside DOC-03; not changed.
- **Fresh-thread review of `e17d755`** (GitHub review, 2026-12-20): verdict ready. Points and outcomes:
  1. Cosmetic, fixed in `57fbe7a`: the logo label read "…Intelligence by DALA, home"; it now reads
     "…Intelligence, by DALA, home", matching the titles. The unit test asserts the new wording.
  2. Already declared out of scope: the legacy PDF name.
  3. Recorded: i18n check 6b fails intermittently, also on `main` (KNOWN_ISSUES T-06). Not caused by this branch.
- **Refresh after #22 and #23 merged:** `main` `135eebf` merged into this branch in `5c4cfc1` (merge commit, no
  rebase). Conflicts only in `CHANGELOG`, `HANDOFF` and `REVIEW_HANDOFF`, each two new entries at the top; both
  kept. The `HANDOFF` "Current state" section still describes the state before #22 and #23 merged; it is left
  for the post-merge update so that it does not conflict with the other open branches. Checks on the merged tree
  are in `docs/TESTING.md`.

**Refresh on `main` `26ec3a9` (after #24 merged), 2026-12-20.** `main` merged in, no rebase. Conflicts only in
CHANGELOG, DECISIONS, TESTING and this file; both sides kept, each entry once. The log entries sit below those of
#24, the pilot plan and #19, so that the open sibling pull requests (#26 to #29) insert at different places and
none conflicts after another merges. KNOWN_ISSUES: `main` already had T-06 for the same intermittent check 6b
(added by #24), so this branch's second T-06 was folded into that entry instead of duplicating the id. No code
change in the refresh. On the merge result: backend 436 passed, 1 skipped (psycopg absent); root 29 passed;
frontend unit 293 passed, 3 skipped; lint, type check and production build clean. Browser suites were run on the
combined rehearsal of all open pull requests, not on this branch alone.

---

## Entry H2 — 2026-12-22, Toktogul volumes are still public (KNOWN_ISSUES HY-02)

- **Branch:** `claude/project-thread-o123ec`, restarted from `main` `d89fe6c` after #44 merged. Draft, not deployed.
- **Why:** finding 1 of the fresh-thread review of #44. Checked again here: ICWC bulletin no. 113 prints 11,374 million m³
  and no. 121 prints 11,400 for the end of September 2025 and 2026.
- **Changed:** wording only, in `analyses.tsx`, `Story.tsx`, `MapOverlay.tsx`, `app.py`, `backend/app/api/water.py`,
  `README.md` and one note in `data/toktogul_volume_reports.csv`. No field, number or chart changed, so page and API work
  in either order. Until both are deployed, one of them still shows the old sentence.
- **Tests:** three checks added to the HY-01 test files; they fail on `d89fe6c`.
- **Pre-check** (`dala-reviewer` role at `4ec1eb0`): no blocker; no number or field changed. It found the old claim in
  `docs/DEVELOPMENT_STATUS.md`, #44 still called a draft in HANDOFF, HY-02 in the present tense and an unsupported note
  in the CSV. All fixed (documents and that note only).
- **Fresh-thread review** at `daf4889`: nothing blocks merging. One low finding: "officials gave" the figures is not true
  of all four (two were published by Electric Stations JSC itself and repeated by the press). Every place that said so now
  says "quoted in the press"; a check in `frontend/lib/flow.test.ts` and one in `backend/tests/test_flow_claims.py` cover it.
- **Not done:** the bulletin volumes are not shown, because their reuse terms were not checked.

---

## Entry H1 — 2026-12-22, no dry or wet labels on modelled river flow (KNOWN_ISSUES HY-01)

- **Branch:** `claude/project-thread-o123ec`, cut from `main` `bb48d7e`. Draft, not merged, not deployed. No dependency
  on another pull request; it can merge in any place among #36 to #43.
- **Owner's request:** go ahead with the recommendation of the label check: remove the dry and wet labels and the "in a
  row" count, say plainly that the flow is modelled and can differ from official inflow, and find every place that
  repeats the claims. The page and the backend deploy separately, so each must work with the other's previous version.
- **Changed:** `backend/app/api/water.py`, `overview.py`, `meta.py` (exports), `models/schemas.py`; `app.py`,
  `energy_dashboard/ui.py`, `water.py`, `derived.py` (`dry_season_streak` deleted); `frontend/lib/flow.ts` (new: the one
  warning sentence), `analyses.tsx`, `Story.tsx`, `WaterPage.tsx`, `MethodologyPage.tsx`, `MetricItem.tsx`,
  `MapOverlay.tsx`, `visualizations/options.ts`, `lib/types.ts`, `lib/format.ts` (`toneFor` deleted); documents.
- **Mathematics:** no calculation changed. The class was a display rule; the anomalies are the same numbers.
- **Kept on purpose:** `classification` and `threshold_pct` in `/water/seasons` for older pages, marked deprecated
  (`docs/DEPLOYMENT.md` gives the reason and the follow-up); the sentence "a dry summer can mean less water for both",
  which explains the river and labels no year; the "Dry year" and "Wet year" electricity scenarios; `docs/VERIFICATION.md`,
  a dated record.
- **Looked at, nothing to change:** the PDF briefing (`energy_dashboard/reporting.py`, `policy.py`) has no river-flow
  figure; the server's CSV exports had no class column.
- **Evidence for the claim:** bulletins of the Interstate Commission for Water Coordination, read on 2026-12-22. The 8 of
  29 result was computed outside this repository and no test here reproduces it. The official values are not committed,
  because their reuse terms were not checked.
- **Tests on `a1301c1`:** backend 707 passed, 6 skipped (in two halves); Streamlit and core 33 passed; frontend unit
  327 passed, 3 skipped; type check, lint and build clean; Chromium suites `stage` 8/8, `a11y` 27 states with no serious
  failure, `my-land` 22/22. The first `my-land` run was cut off by a 280 s limit set on the command; the full run passed.
  The new tests fail on `main` (`docs/TESTING.md`). Old and new page and API crossed in Chromium (`docs/DEPLOYMENT.md`).
- **Merge rehearsal** (`git merge-tree`, heads of 2026-12-22): no conflict with any of #36 to #43, in either order. Among
  the others, #39 with #41 and #37 with #43 conflict with each other whether or not this branch is present.
- **Pre-check** (`dala-reviewer` role at `1de49a5`; not the separate review): no blocker, no number changed, six medium
  findings, all fixed: Overview showed the flow without the warning; a "12 of the last 12 months" count remained; the
  rollout table left out the old API's note; the page tests missed 8 of 13 deliberate breaks (`flowClaims.test.ts` was
  added; the same 8 are now caught); "8 of 29" did not say that it cannot be reproduced from this repository; the API
  reference left out `flow_basis`. Left as is: the heatmap runs from sand to blue, labelled "above" and "below".
- **After those fixes:** Streamlit and core 34 passed; frontend unit 345 passed, 3 skipped; API and document tests 108
  passed; type check, lint and build clean; `stage` 8/8 and `a11y` clean. The rest of the backend suite and `my-land`
  were not rerun locally, because nothing they cover changed; CI runs the backend suite. A first version of the
  Overview sentence pushed two indicators out of view at 1440×900, so it stands below the charts.
- **Not checked:** the live site; Safari or a physical phone; whether monthly differences agree with official values;
  how readers understand the new sentence. The site's water pages are English only, so there is no translation.
- **Fresh-thread review** (at `bf7b61e`, 2026-12-22): nothing blocks merging. It repeated the 8 of 29 and the 8 against 2
  with its own calculation and crossed the old and new page and API again. Findings: the site's claim that reservoir
  volumes are not public is false (older than this branch, recorded as HY-02, not fixed here); the bulletin range and the
  effect of the 20 % limit were missing from HY-01 (both added, documents only); the warning beside monthly figures
  speaks of seasons (left, HY-01 open item 3).
- **For the reviewer:** is any page, download or API text left that calls a season dry or wet from modelled flow? Is
  keeping the deprecated `classification` for one release the right trade?

---

## Entry T2 (PR #17) — 2026-12-19, independent review of `1ce757f`: merge-check hardening, safe test cleanup, three-PR rehearsal

| | |
| --- | --- |
| Branch | `claude/project-thread-9p7m0n` (draft PR #17), base `main` `863d15a` |
| Reviewed head | `1ce757f` |
| **Tested revision** | `d0a575e` for everything below; a later commit changes only failure reporting in `field-analysis.e2e.mjs` (see "Intermittent CI failure") and documents |
| Merged / deployed | **No.** All three open pull requests remain drafts |
| Report | `docs/reports/tooling-2026-12-19/REPORT.md` §9 |

**Finding 1, `scripts/dala/merge_check.py` accepted expectations it could not check.** Reproduced on `1ce757f`
against live GitHub (the reviewed file run inside the repository): `--order 17 --expect 16=0000000`,
`--order 17 --expect 17=` and `--order 17 --expect 17=0000000 --expect 17=<live head>` all exited 0. An
earlier self-review commit (`3710599`) had already closed the first two; the third still exited 0 on it,
because a dictionary kept only the last value. Fix (`d0a575e`): `parse_order` and `parse_expectations` refuse,
with exit 2 and before any git or GitHub call, an expectation for a PR outside `--order`, a SHA that is not 7 to
40 hexadecimal characters, two different SHAs for one PR, and a repeated or non-positive PR number in `--order`.
The same SHA given twice is accepted. Regression tests: `backend/tests/test_dala_merge_check.py`, 22 tests with
git and GitHub replaced by test doubles; 7 failed before the fix (including the conflicting-duplicates case),
22 pass after. Valid expectations still work: short and full-length SHAs run the rehearsal (exit 0), a wrong SHA
reports STALE and does not merge (exit 1), a merge conflict exits 1. Live recheck: the three cases exit 2;
`--order 17 --expect 17=<live head>` exits 0.

**Finding 2, the `dala-test` skill.** It told the reader to run `git checkout -- docs/screenshots` after a suite
and to kill `next-server` by name. The first can discard uncommitted work; the second can stop a process the
run did not start. Both are removed. Every browser suite now runs through `frontend/e2e/run-smoke.mjs`
(`SMOKE_SUITE=<file>`), which writes to a new temporary directory, starts its own two servers on loopback and
signals only their process groups. The skill forbids `git checkout`, `git restore`, `git clean`, `git stash`,
`rm` on tracked paths and `pkill` or `killall`, and says what to do instead (report `git status`; report the
busy port or use another one). The runner's own port message no longer suggests `pkill`. Older entries of
`docs/TESTING.md` that mention those commands are history and were left as written.

**Skills: what kind of check each claim rests on.**

| Kind | Result |
| --- | --- |
| Static validation (`python scripts/dala/validate_skills.py`, also in CI) | 8 skills, 0 problems on `d0a575e` and on the combined tree |
| Steps followed by hand on this branch | all eight; table in the report §3 |
| **Native invocation by Claude Code** | **not achieved. Three attempts, all negative:** the Skill tool in this session answers `Unknown skill: dala-math`; a fresh subagent of this session lists no `dala-*` skill and gets `Unknown skill` for all eight; a new headless `claude -p` session in the checkout cannot start (the CLI is not signed in inside the container). This session began in the parent directory before the files existed, which is the likely reason, not a shown one |

So discovery and invocation remain **unverified**, not passed. Follow-up check: open a new session whose
working directory is this repository on this branch, ask which `dala-` skills are available, then run the
`dala-math` task in `docs/SKILLS.md` and expect 34.72 h, not feasible.

**Results on `d0a575e`** (container: Python 3.13.18, Node 22.23.5, Playwright 1.63.0).

| Suite | Result |
| --- | --- |
| Backend pytest | 288 passed, 1 skipped (266 + 22 new) |
| Root pytest | 29 passed |
| vitest | 288 passed, 3 skipped |
| eslint, `tsc --noEmit`, build | clean, clean, success |
| Browser through the runner, Chromium: `field-analysis` / `a11y` / `i18n` / `stress` / `my-land` | 7/7 / 27 states, 0 serious or critical / 12/12 / PASS (30 steps, seed 7) / 22/22 |
| Browser through the runner, Playwright WebKit on Linux: `field-analysis` | 7/7 |
| `git status` after all runs | clean; no file under `docs/screenshots` changed |

**Rehearsal of #15 → #16 → #17** (GitHub read at 09:34 UTC; `python scripts/dala/merge_check.py --order 15,16,17
--expect 15=626ba0d --expect 16=4f9944d --expect 17=d0a575e --keep`; merge commits; throwaway worktree; nothing
pushed).

| PR | Draft | Base @ SHA | Head | GitHub mergeable (own base) | Rehearsed in order |
| --- | --- | --- | --- | --- | --- |
| #15 | yes | `main` @ `863d15a` | `626ba0d` | yes (clean) | clean |
| #16 | yes | #15 branch @ `626ba0d` | `4f9944d` | yes (clean) | clean |
| #17 | yes | `main` @ `863d15a` | `d0a575e` | not yet computed by GitHub at the read (pushed seconds earlier) | clean, no conflicts |

Combined result (rehearsal commit `c33b266`, local only): backend pytest 384 passed, 1 skipped; root pytest 29
passed; `validate_skills.py` 0 problems; pilot and evaluation leakage tests 44 passed (`test_evaluation.py`,
`test_evaluation_review3.py`, `test_pilot_versions.py`); pilot dry run exits 0; browser smoke 7/7 in Chromium
against the **combined** backend. `frontend/`, `.github/`, `tests/`, `energy_dashboard/` and the scripts are
byte-identical to `d0a575e`, so vitest, lint, type check and build were not repeated. `docs/REVIEW_HANDOFF.md`
holds 20 entries (19 from #16 plus T1 before this entry was written), no conflict markers and no repeated entry
heading in any shared document. Merge order: any; no refresh needed while these heads stand.

**Intermittent CI failure (found after the results above were written).** The `browser (chromium)` job failed
once: on `80351dd`, a commit that changed documents only. Checks 5 and 6 threw `locator.click: Timeout 20000ms`
and `page.screenshot: Timeout 20000ms`; checks 1 to 4 and 7 passed. The same job passed on `1ce757f`, `e5d04e9`,
`d0a575e` and `408357f`, and `browser (webkit)` passed on all five. That is 1 failure in 5 Chromium CI runs, so
the job is **not yet shown to be reliable**. What is known: the failed run was about twice as slow from the
first check (check 1 after 22 s instead of 10 to 12 s; check 2 took 32 s instead of 10 to 19 s), which points at
a slow runner with software WebGL, and check 6 probably failed because check 5's browser context was never
closed after it threw. What is not known: which click timed out, because the suite printed only the first line
of the error. The failure artifact could not be read from here (GitHub's artifact storage host is not
reachable from the container); it is on the run page, run 50469737879. Not reproduced locally in 3 runs pinned
to one CPU core with two busy loops. **No timeout was raised and no check was relaxed.** Changes: a failing
check now prints Playwright's call log (the locator it was waiting for), check 5 always closes its context and
saves a final screenshot, so the next occurrence can be diagnosed and cannot drag check 6 down. Shown on a
disposable broken copy: `FAIL [5] … waiting for locator(…).getByRole('button', { name: 'No such button' })`
and check 6 passes. Tracked as T-04 in `docs/KNOWN_ISSUES.md`.

**Remaining limitations.** The Chromium CI job failed once in five runs for a cause not yet established (above). Native skill discovery unverified (above). Playwright MCP has no tool in this thread.
Render deployment commit unknown (workspace not selected). CI runs one browser suite; the other four are run by
hand through the runner. WebKit on Linux is not Safari; phones are emulation. The merge-check tests use
doubles for git and GitHub, so they prove the argument handling and exit codes, not git itself; the live runs
above cover the real path once. Accessibility observations A11Y-T1 to T3 are open product items.

## Entry S1 — 2026-12-20, the 3D stage only exists while a page has a slot (KNOWN_ISSUES T-05)

| | |
| --- | --- |
| Branch | `claude/project-thread-983zhv` (draft PR), cut from `main` `b40ddbb`. No dependency on another open PR |
| Request | Owner (2026-12-20): fix T-05 so the hidden scene on My Land does not mount or animate. Do not merge or deploy; do not touch site-title or metadata files |
| Changed | `frontend/components/stage/StageHost.tsx`, `frontend/scene/{Scene.tsx,Markers.tsx,runtime.ts}`, new `frontend/e2e/stage.e2e.mjs`, `.github/workflows/ci.yml` (one extra step), documents. Draft PR #28; first head `3d22aa1`, then the commit after the pre-check (see the PR) |
| Status | IMPLEMENTED and TESTED (Chromium and Playwright WebKit, software WebGL, emulated screens). Not measured on a real phone; not deployed; no mathematics changed |

### What was wrong, and the fix

1. **T-05.** `StageHost` (mounted on every route by `components/Providers.tsx`) always rendered `<Scene>` and ran
   its own `requestAnimationFrame` loop, also with no slot. Now it renders nothing in its layer until a
   `<StageSlot>` exists, its loop runs only while a slot exists, and the scene is removed 600 ms after the last
   slot goes (D-STAGE-01). The 2D fallback fetches `/geography` itself; the 3D scene already did.
2. **Frozen map after returning (found while testing, present on `main`).** The loop's `lastVisible` started at
   `true` in every new loop while `visible` state had been set to `false` by the no-slot branch, so `setVisible(true)`
   was never called and the scene's `frameloop` stayed `"never"`. It now starts at `null`.
3. **Label removal error (appeared once the scene could unmount).** drei `<Html>` chooses its parent from
   `events.connected || gl.domElement.parentNode`; a label mounted before the canvas connected was attached to one
   parent and removed from another, and React threw `removeChild … not a child of this node`. Labels now get
   `portal={labelLayer}`, an element `Scene.tsx` renders before the canvas (`absolute inset-0 z-10`).

### Evidence (each a test that failed before the fix)

`frontend/e2e/stage.e2e.mjs`, run through `npm run test:e2e:smoke` (fixture backend, stubbed tiles):

| Check | `main` `b40ddbb` | without fix 3 (labels) | with all fixes |
| --- | --- | --- | --- |
| 1 `/my-land` direct (emulated Pixel 7): no terrain canvas, no three.js, no `/geography`, no textures, ≤ 12 frame requests in 2 s | FAIL (120 frames, three.js loaded, 1 + 5 requests) | PASS | PASS (0 frames; WebKit 1) |
| 2 `/methodology` direct, same (its own height-data figures allowed) | FAIL | PASS | PASS |
| 3 `/electricity` → My Land → `/electricity` → Methodology | FAIL, but by a 60 s timeout: the first suite looked for `data-stage-host`, which `main` lacks (corrected below) | FAIL (page error on the second removal) | PASS |
| 4 Overview → My Land → story → My Land | not run on `main` | FAIL (page error) | PASS |
| 5 no request leaves the machine | PASS | PASS | PASS |

Overview's labels were checked by eye on a screenshot after a trip to My Land and back (placed on the terrain as
before).

### Suites run on the working tree that became this branch's head (base `b40ddbb`)

On `3d22aa1`: backend 409 passed, 1 skipped; shared analytics 29 passed; frontend unit 288 passed, 3 skipped;
lint, type check and production build clean; browser (Chromium): field-analysis 7/7, i18n 12/12, a11y 27 states
with 0 serious or critical, stress PASS, my-land 22/22, stage 5/5; browser (Playwright WebKit): field-analysis 7/7,
stage 5/5. Results on the commit after the pre-check are in the pull request.

### Reproduce

```
bash scripts/dala/bootstrap.sh
cd frontend && BACKEND_URL=http://127.0.0.1:8000 npm run build
SMOKE_SUITE=stage.e2e.mjs npm run test:e2e:smoke            # BROWSER=webkit for WebKit
```
To see the failures, build `main` (`git stash` the product files, or check out `b40ddbb` in a worktree) and run the
same command; keep `stage.e2e.mjs`.

### Pre-check review (same day) and what changed after it

A `dala-reviewer` role started by this thread reviewed `3d22aa1` (a pre-check, not the fresh-thread review). It
found no product defect and reproduced: stage suite 5/5 at head in both engines and 1/5 on `b40ddbb`; the frozen map
on `main` (17 redraws in 3 s, then 0 after My Land and back; head 20 then 22); the 982 KB three.js chunk no longer
downloaded on `/my-land`; the label portal is required (without it checks 3 and 4 hit the `removeChild` error);
labels in the same places; fly transition, reduced motion, 2D quality and no-WebGL correct by hand. Findings and
outcomes:

| # | Finding | Outcome |
| --- | --- | --- |
| F1 | The evidence row for check 3 on `main` stated a reason the suite could not reproduce | Corrected above; the suite now finds the host by `.fixed` when `data-stage-host` is absent |
| F2 | Fly transition, quick return, reduced motion, 2D setting and no-WebGL only checked by hand | Checks 3 (200 ms return), 5, 6 and 7 added |
| F3 | three.js caught only when run, not when downloaded | Checks 1–2 fail if any downloaded script contains `WebGLRenderer` |
| F4 | Console errors and warnings not collected | Collected; known noise filtered by pattern (listed in the suite) |
| F5 | The CI stage step was skipped when the step before failed | `if: ${{ !cancelled() }}` |
| F6 | "Fixed" is not a status word | KNOWN_ISSUES K-04 and T-05 reworded |

Also after `3d22aa1`:
- **CI result on `3d22aa1`:** WebKit passed; Chromium failed check 3 with 15 frame requests in the 2 s after
  arriving on My Land from Electricity (0 locally; 120 when the stage loop runs). A burst, not a loop: the idle check
  now passes when one of five consecutive 2 s windows stays at or under 12, and a failure prints the busiest callers
  of `requestAnimationFrame` so the next one names its source. The cause of the burst on the runner was not
  established.
- **Product change:** with no slot, `StageHost` now waits one frame before fading out and forgetting the active slot.
  A route change can commit the old page's removal before the new page's slot; acting at once could cut the flight
  between them (the old per-frame loop never saw such a gap). This came from reasoning plus the reviewer's 6 vs 7
  distinct positions; a failing case was not isolated, so there is no test that fails without it.

### Fresh-thread review of `9929b9c` (2026-12-20)

A separate fresh Claude thread reviewed `9929b9c` (posted on PR #28 as review 6430867609; separate-context
review, not external validation). Verdict: no defect in the diff. It reproduced checks 1–4 failing on `b40ddbb` and
8/8 passing on the branch, the frozen map on `main` (0 redraws), label removal without errors across rapid toggles
and Back/Forward, my-land 22/22, and the unit, type and lint results. Its one finding is outside the diff: opening
the home page and then My Land still runs about 128 frame requests per 2 s (120 from the GSAP chunk), which is
KNOWN_ISSUES T-07 (T-06 when the review was written); it recommends not calling the battery problem solved until T-07 is fixed. Residual risks it
named: `labelLayer` assumes one scene at a time; no real-phone measurement; merge order against #22–#27 not
rehearsed (append-only documents only).

### T-07 fixed after the fresh-thread review

The owner chose on 2026-12-20 (decision card) to fix T-07 in this pull request. The commit was prepared locally and
pushed after the answer, on top of the refreshed head `fa41ef6`. `features/explore/Story.tsx` enables ScrollTrigger
only while the story is open (`useScrollTriggerWhileOpen`, a layout effect declared before `useGSAP`). Check 4 now
counts frames on My Land after the story (before: 128 per 2 s in all five windows, callers ScrollTrigger's
`_rafBugFix` 120 and its scroll handler 8; after: within the limit) and checks that a chapter's text is still shown
2.5 s after scrolling to it, on the first visit and after returning (a timeline that ScrollTrigger does not drive
plays once in 1 s and ends hidden). A variant build without `ScrollTrigger.enable()` fails that check on both
visits, so it is not vacuous. Local runs on the fixed build: stage 8/8 in Chromium and WebKit; unit 288 passed (3
skipped), lint, type check; field-analysis 7/7, i18n 12/12, a11y 0 serious or critical, stress PASS, my-land 22/22.
Reviewer question: disabling ScrollTrigger is global; `Story.tsx` is its only importer today.

### Fresh-thread review of `b89dee2` and the fixes for its two Low findings

The fresh-thread review of `b89dee2` (GitHub review 6431333894) passed all six acceptance checks and reported two
Low findings. Each was reproduced, given a check that fails on `b89dee2`, and fixed.

| Finding | Reproduction and test | Fix | Result |
| --- | --- | --- | --- |
| L1: each `ScrollTrigger.enable()` re-adds global listeners (an "(orientation: portrait)" media query, three gsap event handlers), so returning to the story piles them up | Check 4 wraps `window.matchMedia` and counts orientation queries over two more story → My Land → story round trips: **3 before, 5 after on `b89dee2` (FAIL)** | ScrollTrigger removed from `features/explore/Story.tsx`. Each chapter text is a paused timeline (same tweens as before); on scroll or resize (and once when the listeners attach), one rAF reads the chapter's rectangle and eases the timeline's progress to `chapterProgress(top, bottom, vh)` over 0.6 s (`expo`, as ScrollTrigger's scrub tween in gsap 3.15). Listeners, the pending rAF and the tweens are removed when the story closes | Window scroll and resize listeners counted too; all unchanged across visits; reveal works on cold load, after Overview, on return and after two more returns |
| L2: "first visit" in check 4 follows `/?view=overview`, which mounts the story briefly, so it is not a first mount | Read from the test; no failing run needed | Check 4 first loads `/` cold in its own page and checks the reveal there; the later assertion is renamed "after Overview" | Passes in Chromium and WebKit |

`chapterProgress` (`features/explore/chapterProgress.ts`) reproduces ScrollTrigger's `start: "top 85%", end:
"bottom 15%"`: progress = clamp((0.85 vh − top) / (bottom − top + 0.7 vh), 0, 1), with top and bottom relative to
the viewport. Its unit test uses values worked by hand from that definition (start and end boundaries, two interior
points, a zero span and NaN), not values produced by the function.

**Found on the way (accessibility).** The a11y suite then failed "home" in three of nine locale and screen states:
two `text-faint` labels in the story's opening at 4.19 : 1. The labels are not new. Under the suite's fixed clock
(`page.clock.setFixedTime`), the opening stayed at opacity 0 while ScrollTrigger was registered (probed: all eight
opening elements `0/hidden` at 0, 2 and 5 s on the `b89dee2` story; `1/visible` without ScrollTrigger), so axe never
scanned it. Both labels now use `text-muted` (KNOWN_ISSUES P6-07 update). The cause of the freeze under the fixed
clock was not investigated further, because ScrollTrigger is gone.

**Pre-check (dala-reviewer role, on local commit `b6cbcd8`).** No product defect. It reproduced the 3 → 5 failure,
checked `chapterProgress` against a model built from absolute scroll positions (2000 random cases, largest
difference 5e-16), and found: L1 the ease was `power3`, not ScrollTrigger's `expo` (now `expo`; the comment says
ScrollTrigger retargets one tween where this starts a new one); L2 the leak check saw only ScrollTrigger's signature,
since a build without the story's own `removeEventListener` calls passed 8/8 (the check now also counts window
scroll and resize listeners; that build fails it, 5 → 7 scroll and 6 → 8 resize); L3 `undefined === undefined` would
pass (counters must now be integers); N2 the label change also reaches Analytics (docs corrected); N3 status wording
ahead of the commit (corrected below). The cold-load check passes on `b89dee2` too; it closes a coverage gap and is
not a regression test.

**Found while fixing L1.** After the ease change the cold-load reveal failed once in each engine. The helper scrolled
relative to the opening section, which put the first chapter in the middle of its fade-in (opacity about 0.7 against
a limit of 0.5), and a scroll made before the listeners attached was not picked up. The helper now places the top of
the chapter that holds the text at 10 % of the viewport (inside the hold), and the hook runs one update when it
attaches. Which of the two caused the failure was not isolated. A build whose scroll handler does nothing fails all
four reveal assertions, so the check is not vacuous.

Runs on the final tree, which is the pushed head (frontend files changed after `b6cbcd8`; backend and shared
analytics unchanged since their runs on `b6cbcd8`'s tree): stage 8/8 in Chromium (twice) and Playwright WebKit; unit
292 passed (3 skipped); lint; type check; field-analysis 7/7; i18n 12/12; a11y 27 states, 0 serious or critical;
stress PASS; my-land PASS (suite exit 0; the count line was not captured) (see the pull request for the head commit). Backend 434 passed, 1 skipped; shared
analytics 29 passed (on `b6cbcd8`'s tree). Not checked: a real phone; how the scroll feels next to the old version;
a dev build under StrictMode.

### Fresh-thread re-review of `257f6df`: H1 (High) and its fix

The re-review (GitHub review 6431979140) passed acceptance checks 2 to 6 and failed check 1 for reduced motion. H1:
with reduced motion on, no chapter text was shown (11 of 11 `0/hidden` on desktop, all 6 displayed on phone; `main`
26ec3a9 showed all). Cause, as the review traced it: the preference is applied in `Providers`' effect after the
story mounts, so the timelines are first built for full motion and set every text to its hidden start; `useGSAP` with
`dependencies` and no `revertOnUpdate` does not revert on update, so when `reduced` became true the callback emptied
the list and returned, leaving the texts hidden and no longer updated.

| Step | Result |
| --- | --- |
| Regression check (stage check 5): load `/` with `reducedMotion: "reduce"`, scroll each chapter into view, require every displayed `[data-reveal]` at opacity 1 and visible, desktop 1280×800 and phone | On the `257f6df` build: **FAIL**, desktop 0 shown and 11 not, phone 0 shown and 6 not |
| Fix (the review's suggestion): `revertOnUpdate: true`, and the context's cleanup kills the progress tweens (made outside the context) | Same check: desktop 11 shown, phone 6 shown; stage 8/8 in Chromium and Playwright WebKit |

Other runs on the fixed tree (Chromium): unit 292 passed (3 skipped), lint, type check, field-analysis 7/7, i18n
12/12, a11y 27 states with 0 serious or critical, stress PASS, my-land 22/22. Backend and shared analytics have no
changes since their runs. The review's minor note on TESTING.md check 4 wording is corrected. Not tested on its own:
switching Settings → Motion while the story is open (same code path); the hero `useGSAP` keeps its no-revert
behaviour (its one-second intro completes either way).

### Not done, and limits

- No battery, CPU or GPU measurement on a real phone; the numbers are frame requests in a desktop engine.
- Returning to a slot page after more than 600 ms rebuilds the scene; the camera restart was not tested.
- Questions for the reviewer: is 600 ms the right linger; is the label portal correct for every label size and
  page; does anything else read `stage` state while no scene exists?

### Merge order

Six other pull requests (#22 to #27) are open, all cut from `main` and all editing the same append-only documents;
only #24 also edits `.github/workflows/ci.yml` (a different step). None touches the 3D stage. Whichever merges
first, the others need `main` merged in, keeping both sides in the documents. Merge method: "Create a merge commit".

### Refresh on `main` `26ec3a9` (after #24 merged), 2026-12-20

`main` merged in, no rebase, by the integration thread (not this pull request's author thread). Conflicts only in
CHANGELOG, HANDOFF and this file; both sides kept, each entry once. The log entries sit below those of #24, the
pilot plan, #19 and #17, so that the open sibling pull requests (#25 to #29) insert at different places and none
conflicts after another merges. The follow-up issue was renumbered T-06 → T-07 in the documents (KNOWN_ISSUES T-07
says why); one code comment still says T-06. `.github/workflows/ci.yml` merged without conflict (this branch's
stage suite step and #24's `backend-image` job; the file parses and lists `backend`, `backend-image`, `frontend`,
`browser`). No code file was edited in the refresh. On the merge result: backend 434 passed, 1 skipped (psycopg
absent); root 29 passed; frontend unit 288 passed, 3 skipped; lint, type check and production build clean;
`SMOKE_SUITE=stage.e2e.mjs` 8/8 (Chromium, software WebGL, emulated screens, fixture backend). The other browser
suites were run on the combined rehearsal of all open pull requests, not on this branch alone.

Later the same day (integration thread, on `d57db9f`, documents only): this branch's new row in the `CLAUDE.md`
"Known recurring mistakes" table is numbered 15 and sits after row 7, because PR #31 adds row 14 at the end of the
table and the two collided; the sentence above the table no longer counts the rows, with the same words on both
branches.

---

## Entry E1 — 2026-12-20, target environment revision 2, session bootstrap and readiness report

Placed below Entry T2 on purpose, to keep clear of another open change at the top of this file.

| | |
| --- | --- |
| Branch | `claude/project-thread-dtvg9k` (draft), base `main` |
| Contains | PR #17 head `1f22482` merged with `main` `d0f6c82` (merge `795b59d`), then this change |
| **Tested revision** | `a989436`; later commits are documents, a merge of `main` after #17 merged (`e49a6f6`, no file changed by it) and `.claude/settings.json` (attribution off; effect unverified) |
| Merge order | #17 first, then this. Merging this alone would also bring in #17, because it contains it |
| Merged / deployed | **No** |
| Product code, CI jobs, browser suites | **unchanged** |

**Request.** The owner asked for the target environment plan to be revised now that ChatGPT is no longer
used, with reasons, the setup automated where possible and the manual steps listed.

**Changed.** `docs/TARGET_ENVIRONMENT.md` (new; revision 2 of the owner's 19 December design);
`scripts/dala/bootstrap.sh`, `scripts/dala/check_environment.py`, `backend/tests/test_dala_environment.py`
(new); `CLAUDE.md`, `docs/SKILLS.md`, `.claude/skills/dala-review/SKILL.md` (reviewer wording); records.
**Mathematical changes:** none. The only number introduced is 0.8^20 ≈ 0.0115, the chance of 20 clean runs
if one run in five still failed (independent runs assumed).

**Observed, not assumed (cloud thread, 2026-12-20, Python 3.13.18, Node 22.23.5, Playwright 1.63.0).**

| Observation | How |
| --- | --- |
| Fresh thread: `fastapi` not importable, `frontend/node_modules` empty, WebKit launch fails, Chromium launches | before any install |
| After `bash scripts/dala/bootstrap.sh --network`: 13 READY, 0 missing, 0 warning | 51 s for the first full run |
| Vercel `BACKEND_URL` has targets `production` and `preview` | Vercel project settings, read only; value not decrypted |
| `main` has no branch protection and no rulesets; repository is public; squash, rebase and merge commits all allowed | GitHub API |
| Render connector: no workspace selected | connector answer |
| The `dala-` skills were not in this thread's skill list at first; after the session restarted on this branch all eight were listed and `dala-math` was invoked natively (12.5 h; 34.72 h not feasible) | KNOWN_ISSUES ENV-05. A brand-new thread from `main` is still unverified |

**Reproduce.**
```bash
bash scripts/dala/bootstrap.sh --network
cd backend && python -m pytest -q tests/test_dala_environment.py     # 13 passed
python scripts/dala/check_environment.py --quik                      # exit 2, unknown argument
```

**Results on `a989436`.**

| Suite | Result |
| --- | --- |
| Backend pytest | 397 passed, 1 skipped (384 on #17 merged with main, + 13 new) |
| Root pytest | 29 passed |
| vitest | 288 passed, 3 skipped |
| eslint, `tsc --noEmit`, build | clean, clean, success |
| `field-analysis` through the runner | Chromium 7/7, Playwright WebKit on Linux 7/7 (fixtures) |
| `python scripts/dala/validate_skills.py` | 8 skills, 0 problems |
| Not rerun | `a11y`, `i18n`, `stress`, `my-land`: no product file changed |

**Mergeability.** GitHub: see the pull request. Simulated: this branch already is `main` + #17 + this
change, so the tested tree is the tree `main` will have after #17 and then this merge, provided neither
#17 nor `main` moves. If either moves (a fix to the browser check is being prepared elsewhere), merge the
new head into this branch and rerun.

**Added after the tested revision, at the owner's request:** eight role files in `.claude/agents/` and
`backend/tests/test_dala_agents.py` (12 tests: exactly eight roles, no `model` or `effort` key, `Agent`
disallowed everywhere, no editing tools on the two review roles, every preloaded skill exists). Backend
suite with them: 409 passed, 1 skipped. After a session restart at `834d780` Claude Code listed all eight roles with the intended tool limits; no role has been run, so behaviour and skill preloading are unverified.

**Self-review only.** No fresh-thread review of this change has been done.

**Known limitations.** The readiness report checks that tools start, not that suites pass. `--network`
asks only each host's front page, so "answered" does not show that an API call would succeed. An HTTP
answer from a filtering proxy would be read as the host answering; in this container a refused host fails
the connection instead and is reported as WARNING (seen with a host outside the allow list). The setup
script line in the owner's manual steps is unverified.

**Questions for the reviewer.** (1) Is the review protocol in §1.1 strict enough about what the reviewer
may read first? (2) Should a missing WebKit be MISSING, not WARNING? (3) Is 20 runs the right bar?

**Deployment.** None. Owner steps are in `docs/TARGET_ENVIRONMENT.md` ("Manual steps for the owner").

## Entry T4 — 2026-12-20, browser suites chose a file before hydration (KNOWN_ISSUES T-08)

| | |
| --- | --- |
| Branch | `claude/project-thread-93x9ja` (draft), cut from `main` `26ec3a9`. No dependency on the open pull requests #25 to #29; it touches no file they touch except the append-only documents, where its entries are placed apart from theirs |
| Changed | `frontend/e2e/lib/choose-file.mjs` (new), `frontend/lib/e2eChooseFile.test.ts` (new), the five suites that import a file (`field-analysis`, `a11y`, `stress`, `i18n`, `my-land`), `frontend/e2e/run-smoke.mjs` (passes `E2E_SLOW_JS_MS` through), documents |
| Maths | none |
| Product code | none. Tests only; nothing to deploy |

**Request.** The owner asked for the open pull requests to be made merge-ready by one integrating thread. After
the refresh, CI's Chromium browser job failed on PR #27's head `b517ade` (run 50642196394, job 156264673630):
checks 1 to 4 timed out, 5 to 7 passed. Project rule: "flake" is not a cause; find it, and never re-run until green.

**What the evidence shows.**
- `git diff origin/main b517ade -- frontend` is empty, and the same job passed on `6b6d30f` (#26), `f474c89`
  (#25), `fa41ef6` (#28) and `dcb17d5` (#29), whose suites and (for #26 and #29) frontends are the same. The
  refresh of #27 merged `main` in and otherwise changed documents only; no frontend file differs from `main`.
  So the failure is not caused by #27.
- The job log's first failure is `importFields`: `getByRole('dialog')` never became visible after
  `setInputFiles`. Checks 2 to 4 reuse that page and fail after it; check 5 opens a new page.
- `/my-land` is server-rendered, so the hidden file input is in the HTML before hydration. A throwaway script
  (not in the repository; the figures cannot be reproduced from the commit, the suite run below can) against a local production build: without delay the input has React's props 290 ms after navigation and the
  dialog opens; with the app's scripts delayed 1.5 s, the input has no React props at `DOMContentLoaded`, the
  file is set, and no dialog opens within 15 s although the input is hydrated by then; waiting for the props
  first, the dialog opens (1.8 s).

**Fix.** `chooseFile(page, file)` waits for the input to be attached and for a `__reactProps…` key on it (React
sets it when it attaches the element's handlers), then calls `setInputFiles`. The 11 call sites use it.

**Reproduce.** `cd frontend && npm run build && E2E_SLOW_JS_MS=1500 npm run test:e2e:smoke`: 7/7. Replace
`chooseFile(page, IMPORT)` in `field-analysis.e2e.mjs` with the old `setInputFiles` line and run it again: 0/7,
checks 1 to 4 with the same messages as the CI job.

**Results (container, Chromium unless stated, fixture backend, on this branch).** Field-analysis 7/7, and 7/7 with
`E2E_SLOW_JS_MS=1500`; Playwright WebKit (not Safari) 7/7; a11y pass; stress pass; i18n 12/12 (one run; T-06 is
intermittent and is not addressed here); my-land 22/22 (`QA_NO_SHIM=1`). Lint clean.
After the pre-check review (below): unit tests 297 passed, 3 skipped; type check and lint clean; field-analysis
7/7 and 7/7 slowed, re-run on the final helper. Backend not rerun locally (no backend file changed); CI runs it.

**Limits and questions for the reviewer.**
1. `__reactProps` is a React internal. If a React upgrade renames it, `chooseFile` fails with an error that
   names hydration and the key, instead of passing wrongly. Is a visible "ready" marker in the page preferable?
2. The cause is inferred: it fits the log and the local run under an artificial delay, but hydration was not
   timed on the runner and a page error on the first load was not ruled out. One failure in two attempts was
   seen on `b517ade` (the integrating thread re-ran the failed job once, after reproducing the race locally;
   attempt 2, job 156272644571, passed). `chooseFile` now prints its wait so later job logs give the timing.
3. Other first actions after `DOMContentLoaded` (clicks on server-rendered buttons) could lose the same race.
   Playwright's click retries do not help if the click lands before the handler exists. Not audited here.

**Pre-check by the `dala-reviewer` role on `411d9f7` (2026-12-20; same model, not external validation; it ran no
browser suite).** Fix judged sound and tests-only. Findings and outcome:

| Finding | Outcome |
| --- | --- |
| F1 Medium: the cause was written as fact; it is inferred from a local simulation (0/7 locally against 3/7 in CI) | Reworded in KNOWN_ISSUES, CHANGELOG, TESTING and here; `chooseFile` prints its wait so job logs give the missing timing |
| F2 Medium: the re-run of the failed job was not recorded here | Recorded (attempt 2 passed; who and when) |
| F3 Medium: nothing in CI failed without the fix | `frontend/lib/e2eChooseFile.test.ts`: fails on a raw `setInputFiles` in any suite (seen failing with a scratch suite file) |
| F4 Low: `E2E_SLOW_JS_MS=abc` was ignored silently, and other suites would ignore the option | `slowScriptsMs` refuses anything but a positive whole number (unit-tested); the runner refuses the option for other suites (seen: exit with the reason for `a11y.e2e.mjs`); a line is printed when the delay is on |
| F5 Low: "clear message" overstated; figures from a script not in the repository | The helper now raises an error naming hydration; the text says the script is not in the repository |
| F6 Low: suites not rerun locally | Unit tests, type check and lint rerun; CI covers the backend |
| F7 Note: #27 cites T-08, which exists only here | #27's text names this branch as the place; if #27 merges first the reference waits for this one |

Not audited: other first actions after `DOMContentLoaded` in the suites (including `stage.e2e.mjs` in #28).

**Fresh-thread review of `316d84b` (2026-12-20, posted on the pull request; separate-context review, not external
validation): fix sound, no blocking finding.** It reproduced the failure on `main` with its own script delay
(Chromium 0/7, WebKit 0/7) and saw 7/7 with the fix. Two wording points, both applied in the helper comment,
KNOWN_ISSUES T-08 and here: (F1) the wait `chooseFile` prints is an upper bound on the risky window, not a
near-miss measure, because React replays a change event once `hydrateRoot` has run; (F2) the trigger is the
app's scripts arriving late, not a slow CPU (CPU throttling ×8 did not reproduce it). Where this entry says "slow
runner" above, read it that way. It did not check the merge rehearsal below.

### Merge rehearsal of the open pull requests #25 to #32 (integration thread, 2026-12-20, `main` `26ec3a9`)

Recorded here because this branch belongs to the integrating thread. The owner asked for one thread to make the
open pull requests merge-ready. Each of #25 to #28 had `main` merged in (no rebase, no force-push) and its log
entries placed below a different existing entry, so that no two insert at the same place; #29's misplaced
KNOWN_ISSUES note and a duplicated id (T-06, now T-07 on #28) were corrected; #27's and #31's entries were moved
once more when #29 and #31 arrived.

| PR | Head tested | Base | Content |
| --- | --- | --- | --- |
| #29 | `05964f8` | `main` | ECMWF weather tiles, production check records |
| #32 | `f8cbb97` (first rehearsed at `92523a1`) | #29's branch (retarget to `main` after #29 merges) | ERA5 past-years baseline; contains #29. Arrived last |
| #26 | `6b6d30f` | `main` | P7-11 irrigation after a forecast |
| #31 | `7a8413a` | #26's branch (retarget to `main` after #26 merges) | P7-13 follow-up; contains #26 |
| #27 | `c68a70e` | `main` | mathematics verification, engine 0.2.1 |
| #25 | `f474c89` | `main` | "by DALA" name |
| #28 | `257f6df` (earlier passes at `b89dee2`) | `main` | 3D stage only with a slot (T-05), story scroll loop (T-07) |
| #30 | `4acee7b` | `main` | this entry's fix (T-08) |

- **Simulated:** `merge_check.py --order 29,26,31,27,25,28,30` on those heads: clean, result tree `21ccd09`; with
  #32, `--order 29,32,26,31,27,25,28,30`: clean, result tree `2af1fd8`. With `git merge-tree`, for the eight
  branches: all 56 ordered pairs and 62 full orders (one order, its reverse, 60 random) merge without conflict
  and give that same tree. The only required orders are #26 before #31 and #29 before #32.
- **Tested on the simulated result of the seven (`21ccd09`):** backend 533 passed, 5 skipped (psycopg 1, eccodes 4: not installed); shared
  analytics 29 passed; `verify.py --quick` 278 checks, 0 failed; frontend unit 303 passed, 3 skipped; lint, type
  check, production build clean; `check_docs.py` 0 broken links; no duplicated heading or issue id in the logs.
  Browser, fixture backend: field-analysis 7/7 on Chromium and on Playwright WebKit (not Safari), stage 8/8, a11y
  pass, stress pass, i18n 11/12 then 12/12 on a second run (check 6b, "Russian shows 12,5": KNOWN_ISSUES T-06, open,
  also seen on `main`), my-land 22/22 (`QA_NO_SHIM=1`).
- **Tested on the simulated result of the eight (`2af1fd8`):** backend 615 passed, 5 skipped; shared analytics 29
  passed; `verify.py --quick` 278 checks, 0 failed; frontend unit 303 passed, 3 skipped; lint, type check, build
  clean; `check_docs.py` 0 broken links; field-analysis 7/7, stage 8/8, i18n 12/12 (Chromium). Not rerun with #32:
  a11y, stress, my-land, WebKit.
- **Repeated with #32 at its final head `f8cbb97` and #30 at `316d84b`** (other heads as in the table): same
  `merge_check.py` order clean, result tree `99bf482`; 56 ordered pairs and 62 full orders without conflict, one
  tree. On it: backend 655 passed, 5 skipped; shared analytics 29; `verify.py --quick` 278 checks, 0 failed;
  frontend unit 316 passed, 3 skipped; lint, type check, build clean; field-analysis 8/8, stage 8/8, i18n 12/12,
  a11y pass (Chromium). Not rerun on this last result: stress, my-land, WebKit.
- **Final pass, #28 at `257f6df` (its review fixes), #32 at `f8cbb97`, #30 at `8bab119`** (other heads as in the
  table): `merge_check.py` order clean, result tree `885de04`; 56 ordered pairs and 62 full orders without
  conflict, one tree. On it: backend 655 passed, 5 skipped; shared analytics 29; `verify.py --quick` 278 checks,
  0 failed; frontend unit 320 passed, 3 skipped; lint, type check, build clean; `check_docs.py` 0 broken links.
  Browser, fixture backend: field-analysis 8/8 on Chromium and on Playwright WebKit, stage 8/8 on both, i18n 12/12,
  a11y pass, stress pass, my-land 22/22 (`QA_NO_SHIM=1`). CI green on all eight heads (read 19:05 UTC). This
  entry's own commit follows `8bab119` and changes this file only.
- **CI:** all five jobs green on each of the eight heads above, `f8cbb97` included (read 2026-12-20, 17:58 UTC). On #27's
  earlier head `b517ade` the Chromium job failed once and passed on one re-run (T-08, this entry).
- **Not checked:** any deployed environment; a real phone; the ECMWF ingest job itself (needs `eccodes`); the
  failure rate of T-06 and T-08 on GitHub's runners. This entry's own commit comes after `4acee7b` and changes
  documents only.
- **After each merge:** nothing needs a refresh as long as the heads above do not move. After all have merged,
  update HANDOFF "Current state", ROADMAP and DEVELOPMENT_STATUS (they still say "open" and "draft").

## Entry D1 — 2026-12-20, documentation audit: every document and instruction file checked against `main`

Placed below Entry E1 on purpose, to keep clear of other open changes at the top of this file.

| | |
| --- | --- |
| Branch | `claude/project-thread-65pexx` (draft), base `main` |
| Contains | pull request #18's head `89292ad` (which contains `main` `e49a6f6`), then this change |
| Merge order | #18 first, then this, with merge commits. Merging this alone would also bring in #18 |
| Changed | documents and `.env.example` (comments only). **No product code, test, CI job or deployment** |
| Merged / deployed | **No** |

**Request.** The owner asked for every documentation and instruction file to be checked against the code,
outdated or wrong content corrected and missing documents added, with the reviewer references updated
now that ChatGPT no longer reviews.

**Method.** (1) Every backticked path and relative link in the 62 tracked Markdown files was resolved
against `git ls-files` by a script; (2) the route list in `docs/API_REFERENCE.md` was compared with the
service's generated OpenAPI document; (3) every environment variable read by `backend/`, `frontend/` and
`scripts/` was listed and compared with `docs/ARCHITECTURE.md` §11 and `.env.example`; (4) documented
versions, constants and limits were compared with the code (`ENGINE_VERSION`, `PLAN_SCHEMA`,
`BALANCE_SCHEMA`, `API_VERSION`, CORS methods, quality gates, scenario multipliers, `RANGE_Z`, baseline
years, service limits); (5) the suites were run for current counts; (6) merge states came from the GitHub
API and the live versions from production, read-only.

**Findings and what was done.**

| # | Finding | Evidence | Action |
| --- | --- | --- | --- |
| 1 | `README.md` described only the Streamlit app, began with a stray line "PAUSED", pointed to a `v2-redesign` branch that merged on 2026-12-18 and linked four screenshot files that never existed | `git blame` (line added 2026-06-23); `ls docs/screenshots` | Rewritten top half; legacy section kept; dead links removed |
| 2 | `docs/API_REFERENCE.md` said GET-only, no authentication, and that the field-analysis and account endpoints did not exist | `app.openapi()` lists 36 route and method pairs, 6 under `/fields/analysis`, 14 under `/land`; `allow_methods=["GET", "POST"]` | Introduction and §1 corrected; §6 headings updated; one wrong route (`GET/POST /land/fields/{id}`) fixed |
| 3 | `docs/ARCHITECTURE.md` did not mention field analysis, accounts, languages, pilot or evaluation, and said CI did not run unit tests | `grep -c 'fieldanalysis\|pilot\|evaluation\|i18n'` gave 0 | §1, §3, §5, §10, §11, §12 updated; §15 added from the module docstrings and code |
| 4 | `PROJECT_CONTEXT`, `DEVELOPMENT_STATUS`, `ROADMAP` said Phases 2–8 were not started or on draft branches | GitHub: pull requests #9–#17 merged | Current tables added; 2026-12-18 detail kept and labelled as a record |
| 5 | Nine environment variables read by the code were in no table and not in `.env.example` | grep of `os.environ` and `process.env` | Added to §11 and, commented out, to `.env.example` |
| 6 | Headers of `TESTING`, `KNOWN_ISSUES`, `DECISIONS`, `DATA_SOURCES`, `MATHEMATICS`, `HANDOFF` described the `feature/my-land` branch as current | file headers | Corrected; `HANDOFF` gained a "Current state" section |
| 7 | No index said which documents are current and which are history | — | `docs/README.md`; rule recorded as D-DOC-01 and in `CLAUDE.md` |
| 8 | Defects in code or configuration noticed on the way | see KNOWN_ISSUES DOC-01 to DOC-04 | Recorded, not fixed (documents-only task) |

Reviewer references: pull request #18 had already replaced ChatGPT with the fresh-thread review in
`CLAUDE.md`, `docs/SKILLS.md`, the `dala-review` skill and `docs/TARGET_ENVIRONMENT.md`. This change adds
the same statement to `README.md`, `docs/README.md`, `PROJECT_CONTEXT`, `HANDOFF` and the header of this
file. Old entries that say "independent reviewer" were left as written; they mean ChatGPT.

**Checked and found correct (no change).** The eight skill files and eight role files
(`python scripts/dala/validate_skills.py`, `backend/tests/test_dala_agents.py`); `docs/SKILLS.md`;
`docs/GEO_DATA.md`; `docs/MATHEMATICS.md` constants spot-checked against the code (Security Index
weights, scenario multipliers, `RANGE_Z` 1.64, flow baseline 1997–2024, quality gates 0.60 / 8 and 4
pixels / 0.30 / 0.05, dry notice at percentile ≤ 20 with n ≥ 20); the endpoint detail in
`docs/API_REFERENCE.md` §2 and §6; `docs/DATA_SOURCES.md` Parts A, B and D; `docs/pilot/`,
`docs/evaluation/METHOD.md`, `docs/i18n/GLOSSARY.md`; `workflows/README.md`; `frontend/AGENTS.md`
(generated by Next.js).

**Not done, and why.**
- `docs/MATHEMATICS.md` was spot-checked, not re-derived. A full check of §15 against the code is a
  `dala-math` task of its own.
- `docs/TARGET_ENVIRONMENT.md` and the `docs/SKILLS.md` sentence about skills being on `main` "only after
  the pull request that adds them is merged" belong to pull request #18's own changes and were left alone.
- `docs/reports/` and the dated entries of the records were not edited.
- The legacy half of `README.md` was checked for paths and commands only; the Streamlit site is not
  reachable from the session, so its live state is unverified.
- `LICENSE`, `docs/MINISTRY_ONE_PAGER.md`: read, no change.

**Tests executed (2026-12-20, on this branch before the documentation edits, `89292ad`).**
`cd backend && python -m pytest -q` → 409 passed, 1 skipped (`test_land_sync.py`: `psycopg` not installed).
`python -m pytest -q tests` → 29 passed. `cd frontend && npm test` → 288 passed, 3 skipped (13 files).
After the edits: `python scripts/dala/validate_skills.py` and
`cd backend && python -m pytest -q tests/test_dala_tooling.py tests/test_dala_agents.py tests/test_dala_environment.py`
(results in the pull request description). Type check, lint, build and browser suites were **not rerun**:
no file they read changed. They run in CI on the pull request.

**Live observations (read-only).** `GET https://kg-energy-dashboard.vercel.app/api/v1/fields/analysis/status`
→ engine `dala-fa-0.2.0`, schema `dala.waterbalance.v2`, `experimentalOptimizer` false. `/my-land` → 200.
Vercel production deployment READY on `main` `e49a6f6`. No analysis was run on production; the API's
deployed commit was not read.

**Known limitations.** The audit is by the thread that wrote the changes, so it is a self-review. Claims
about what each module does in ARCHITECTURE §15 were taken from module docstrings and a read of the
entry points, not from tracing every code path.

**Questions for the reviewer.** (1) Does any sentence in the rewritten `README.md`, `PROJECT_CONTEXT` or
ARCHITECTURE §15 claim more than the cited evidence supports, in particular the words "deployed" and
"TESTED"? (2) Is the reference/record split in `docs/README.md` applied consistently? (3) Compare
ARCHITECTURE §11 with a fresh grep of environment variables. (4) The owner added the README's "PAUSED"
line in June 2026; confirm with the owner that removing it is intended.

**Deployment.** None. `.env.example` gains commented lines only.

**Recommended next steps.** DOC-01 and DOC-02 are one-line code changes for a later pull request; DOC-03
needs the owner's decision on the public name; DOC-04 needs the owner's agreement to run one analysis on
production.

## Entry D2 — 2026-12-20, known recurring mistakes, self-review loop, Markdown link check

| | |
| --- | --- |
| Branch | `claude/project-thread-65pexx`, restarted from `main` `b40ddbb` (after #18–#21 merged). Draft |
| Changed | `CLAUDE.md`; `scripts/dala/check_docs.py` (new); `backend/tests/test_dala_docs.py` (new, 9 tests after the fresh-thread review); documents. **No product code** |
| Merged / deployed | **No** |

**Request.** The owner asked whether role sub-agents and a recurring review exist, and asked for the
project's errors to be written down where every session reads them so they stop recurring, with all files
brought up to date.

**What exists (checked on `b40ddbb`).** Eight role files in `.claude/agents/` and eight skills in
`.claude/skills/`, all on `main`; a session started after the merge lists the eight roles as agent types.
There was no recurring or automatic review. CI runs the suites on every pull request.

**What was added.** `CLAUDE.md` "Known recurring mistakes": thirteen items, each with the rule that
prevents it and a link. `CLAUDE.md` "Self-review loop before every report". `scripts/dala/check_docs.py`
and its tests, so one kind of stale document (a link to a file that does not exist) fails CI.

**What went wrong during this work (now item 13).** The first version was pushed as a second commit
(`bac277c`) to the branch of PR #21 about a minute after the owner had merged that pull request at its
first commit. The commit was therefore in no pull request, no test CI ran on it, and its documents said
"draft PR #21". The reviewer-role pre-check found this. The branch was restarted from `main` and the
commit carried over.

**Pre-check by the `dala-reviewer` role** (started by the implementing thread on `bac277c`, so not the
independent review). Findings and outcome:

| # | Finding | Outcome |
| --- | --- | --- |
| 1 | The commit was in no pull request; four documents named a stale state | New pull request from `main`; documents corrected |
| 2 | `check_docs.py` missed `<…>` targets, single-quoted titles, nested brackets, a link around an image, reference definitions and HTML attributes; reported existing files with parentheses or `%20` as broken; a longer or different fence inside a fence flipped its state | Parser rewritten. Each case is now a test; 3 of the 8 tests fail on the first version |
| 3 | The escape test passed without the escape rule, because its target did not exist; `"dala-review"` matched `dala-reviewer` | Target now exists outside the fictional repository; needles are exact phrases |
| 4 | Five statements in the mistakes list were not supported by the cited entry (a "flake" label, "simulated past the season", "reported from memory", Entry 16 cited for the wrong mistake, the draft item cited to rules that do not mention it) | Reworded to what the entries say; the draft item is marked as the owner's report; the evidence rule moved out of the incident list |
| 5 | Three recorded mistakes were missing (duplicated table from "keep both", capacity rounded up, verdict from zero rows and the 240-hour boundary); T-04 still said "pending merge" | Added to items 1, 3 and 6; T-04 updated |

Not addressed: indented code blocks are still scanned as prose, and links after an unclosed fence are not
checked. Both are stated in the script's docstring.

**Reproduction.** `python scripts/dala/check_docs.py` → 63 files, 0 broken links.
`cd backend && python -m pytest -q tests/test_dala_docs.py` → 8 passed. On the README as it was at
`e49a6f6`, `broken_links` reports the four `docs/screenshots/*-placeholder.png` links that Entry D1 removed
by hand.

**Limits.** The link check does not read prose: it cannot tell that a document describes an old state. The
self-review loop is a rule, not a mechanism (KNOWN_ISSUES DOC-06). The pre-check is the same model as the
implementer.

**Questions for the reviewer.** (1) Is any recurring mistake recorded in this file still missing from the
list? (2) Is the reduced loop for documents-only changes too weak? (3) Should the three-round limit be lower?

**Tests executed:** in the pull request description, with the commit they ran on.

**Fresh-thread review of `71ec9f5` (2026-12-20, posted on PR #22).** Verdict: ready. Two items:
(1) Low: `[^1]: Source text` footnote definitions were reported as broken links, and so were links inside
HTML comments. Reproduced on `71ec9f5` (`(3, 'Source')`, `(4, 'GONE.md')`). Test
`test_footnotes_and_html_comments_are_not_links` failed on `71ec9f5`; the checker now skips footnote
definitions and HTML comments, including comments over several lines; 9 passed. (2) For the owner: the
loop read literally required a sub-agent pre-check from read-only threads. Scoped: steps 3–5 apply to
threads that change the repository or call a pull request ready. The owner can reverse this.

## Entry T1 (PR #17) — 2026-12-19, engineering tooling: eight skills, check scripts, browser test in CI

| | |
| --- | --- |
| Branch | `claude/project-thread-9p7m0n` (draft PR #17), base `main` `863d15a` |
| Depends on | nothing. Independent of #15 and #16 (no shared code files) |
| Commits | `1ce757f` tooling; `3710599` review fixes and records (**tested revision**); then documentation-only commits that add these results |
| Merged / deployed | **No.** Tooling only; no product code changed |
| Report | `docs/reports/tooling-2026-12-19/REPORT.md` (integration table, plugin table, negative cases) |

**Changed.** `.claude/skills/` (eight skills) and `docs/SKILLS.md`; `scripts/dala/` (`irrigation_check.py`,
`merge_check.py`, `validate_skills.py`); `backend/tests/test_dala_tooling.py`; `frontend/package.json` and lockfile
(`playwright` 1.63.0, script `test:e2e:smoke`); `frontend/e2e/run-smoke.mjs`; `frontend/e2e/field-analysis.e2e.mjs`
(local-only guard and check 7, active only with `E2E_LOCAL_ONLY=1`); `.github/workflows/ci.yml` (new `browser`
job; `backend` and `frontend` jobs untouched). This entry sits above the rule on purpose, so that it does not
collide with entries the open pull requests add below it.

**Mathematics.** No model changed. `irrigation_check.py` restates V_net = 10 · d_net · A, V_gross = V_net / η,
hours = V_gross / Q without importing the engine; the test compares it with hand values and with
`irrigation_amount` and `daily_net_capacity_mm` (agreement to 1e-12 on five cases). Arithmetic only.

**Reproduce.**

```bash
pip install -r backend/requirements-dev.txt -r requirements-dev.txt
cd backend && python -m pytest -q                      # includes tests/test_dala_tooling.py
cd ../frontend && npm ci && npx playwright install chromium && npm run build
npm run test:e2e:smoke                                 # BROWSER=webkit after `npx playwright install --with-deps webkit`
cd .. && python scripts/dala/validate_skills.py
python scripts/dala/irrigation_check.py --net-mm 10 --area-ha 1 --efficiency 0.8 --flow-ls 1   # exits 1: 34.72 h
python scripts/dala/merge_check.py --order 15,16 --also origin/claude/project-thread-9p7m0n
```

**Results on `3710599`** (container: Python 3.13.18, Node 22.23.5, Playwright 1.63.0; CI: Python 3.12, Node 22).

| Suite | Result |
| --- | --- |
| Backend pytest | 266 passed, 1 skipped (248 + 18 new; the skip is the PostgreSQL suite, absent here as before) |
| Root pytest | 29 passed |
| vitest | 288 passed, 3 skipped (unchanged) |
| eslint, `tsc --noEmit`, build, `npm ci` with the new lockfile | clean, clean, success, success |
| `npm run test:e2e:smoke` Chromium | 7/7 |
| `BROWSER=webkit npm run test:e2e:smoke` (Playwright WebKit on Linux) | 7/7 |
| `validate_skills.py` | 8 skills, 0 problems |
| CI on `1ce757f` (code identical to `3710599` except the two review fixes) | `backend`, `frontend`, `browser (chromium)`, `browser (webkit)` all success |
| On `1ce757f`, local Chromium: `a11y`, `i18n`, `my-land` | 27 states 0 serious or critical; 12/12; 22/22. Not re-run on `3710599` (no file they use changed) |
| Negative cases (broken assertion, leaked request, non-local build, busy port, stale head) | all fail as intended; see the report §4 |

**Integration with the open stack** (read 2026-12-19 09:16 UTC; rehearsed with `scripts/dala/merge_check.py`,
merge commits, throwaway worktree, nothing pushed).

| PR | Draft | Base @ SHA | Head | GitHub mergeable (own base) | Rehearsed in order |
| --- | --- | --- | --- | --- | --- |
| #15 | yes | `main` @ `863d15a` | `626ba0d` | yes (clean) | clean |
| #16 | yes | #15 branch @ `626ba0d` | `4f9944d` (moved from `5377419` during this session; the tool caught it) | yes (clean) | clean |
| #17 | yes | `main` @ `863d15a` | `3710599` | yes | clean, **no conflicts** in any shared document |

Combined result `main` + #15 + #16 + `3710599`: backend pytest 362 passed, 1 skipped; `validate_skills.py` 0
problems; every shared document holds this entry once and no conflict markers. `frontend/`, `.github/`, `tests/`,
`energy_dashboard/` and `scripts/` in the combined tree are byte-identical to `3710599`, so the frontend and
browser results above apply unchanged; they were not run a second time. #17 merged first and #15 after it
also rehearses clean. **Merge order: any.** #17 does not need a refresh after #15 or #16 merge, and they do
not need one after #17, as long as the heads above do not move. Recheck with the command above if they do.

**Fixtures.** Browser runs use synthetic satellite values (`SYN…`), recorded weather and soil for a fictional
point, stubbed map tiles and two fictional fields. The Data-plugin check used a 10-row fictional log that was
not committed. Nothing live, nothing from a real farm.

**Not run or not verified.** Playwright MCP (enabled for the account, no tool exposed in the thread). Render
(workspace not selected; backend production commit unknown). Native discovery of the skills by Claude Code
(this session predates the files). Safari, iOS, physical phones, screen readers. `stress.e2e.mjs`. Live
providers. Field accuracy.

**Limitations.** Only one browser suite runs in CI (T-01). WebKit on Linux is not Safari (T-02). The local-only
guard is active only through the runner. `merge_check.py` needs `gh` for draft, base and mergeable data.

**Questions for the reviewer.**
1. Is the runner's proof that the API is local sufficient (built rewrite checked, loopback bind, closed proxy
   for the backend, unstubbed hosts blocked), or should the suite also refuse to start without the guard?
2. Do the eight skills give instructions that a model would follow without loosening evidence standards, and
   is anything in them stronger than the repository supports?
3. Are A11Y-T1 to T3 (consent dialog focus and touch targets, KNOWN_ISSUES) worth a product fix now?

**Deployment.** None. No runtime dependency, environment variable or migration. Pushing the branch created a
Vercel preview (expected automation); production was not touched.

**Next.** Owner decision on merging #17 relative to #15 and #16 (order below). Then one new-session check that
the skills are discovered; a nightly job for the longer browser suites.

---

## Entry 16 (PR #16) — 2026-12-19, independent review round 2: comparison verdict and the 240-hour limit

| | |
| --- | --- |
| Branch | `claude/phase7-evaluation-1797630000` (PR #16), base: PR #15 branch at `626ba0d` |
| Reviewed head | `5377419` |
| Merged / deployed | **No.** Draft. PR #15 not edited. Synthetic and generated inputs only. |
| Full report | `docs/reports/pr16-review-2026-12-19/REPORT.md` |

1. **Verdict from compared rows (High).** Reproduced: "scored", `adequate` true, 0 common rows, MAE null.
   Now `splits[i].comparison` and the report's `comparison` are computed from the common set after dropping
   rows without a prediction: `insufficient_data` (< 10), `descriptive_only`, `eligible` (≥ 30 rows, ≥ 5 issue
   dates). `result` is "scored" only when eligible; the label keeps "— NOT EVIDENCE" otherwise. Thresholds
   unchanged; no substitute baseline. Checked at 0, 9, 10, 29, 30, 32 rows, few surviving issue dates, a
   held-out field without a baseline, and the final-period verdict on fixtures.
2. **Age limit (boundary).** Reproduced: 240 h + 1 s, 241 h and 263 h were accepted. Now elapsed time
   ≤ 240 h inclusive; offsets do not matter.

Tests: `backend/tests/test_evaluation_review4.py` (20; 16 failed on `5377419`). Backend 339 → 359 passed.
Synthetic benchmark: no value changed, 21 keys added. Method: `docs/evaluation/METHOD.md` §4 and §4.1.

What to check: (a) is the temporal split the right primary comparison for the report-level status;
(b) should a location split that is `insufficient_data` block "scored" (it does now); (c) the wording of
`result` strings, which downstream readers may match on.

## Entry 15 (PR #16) — 2026-12-19, sequential-merge audit of the remaining stack (#15, then #16)

**Why:** #13, #14 and #15 were sibling branches off #12 that all appended to the same docs. Each was
mergeable against the `main` of the moment, but every merge made the remaining siblings conflict. Entry 14
called the stack ready from per-PR status plus a combined test, without simulating the merges one after
another; that was the gap. Conventions to prevent it are now in `CLAUDE.md` (decision D-PROC-01).

**GitHub state (checked 2026-12-19 ~08:00 UTC):** #12, #13 and #14 merged into `main` (`863d15a`), all as
merge commits. Open: #15 (base `main`) and #16 (base: the #15 branch). Nothing merged or deployed by this work.

**What was done**

- #15 refreshed on `main` `863d15a`: 7 docs conflicted (append-only); both sides kept. `CLAUDE.md` added here.
- #16 refreshed on the new #15 (docs only; both sides kept). #16 therefore contains #15, which contains `main`.
- Simulation (throwaway local branch from `origin/main`, never pushed): merge #15 with a merge commit →
  clean; then merge #16 → clean. The resulting tree is byte-identical to the #16 head, so the tests on that
  tree are the tests of the final `main`.

**Nothing lost (checked on the simulated result)**

| Check | Result |
| --- | --- |
| Frontend (incl. `lib/i18n`) vs `main` | 0 files differ; en/ru/ky catalogues 451 key lines each |
| Field-analysis, accounts and API backend vs `main` | 0 files differ |
| Pilot and evaluation code, scripts, tests and their docs vs #16 before any refresh (`a009e09`) | 0 files differ |
| Docs, line by line, against `main`, old #15 (`747a383`) and old #16 (`a009e09`) | nothing missing except 8 superseded status lines in ROADMAP/ARCHITECTURE ("NOT STARTED", "PROPOSED"), replaced on purpose by the merged PRs |
| REVIEW_HANDOFF entries | all 17 present (1–14 incl. 3b, 3c, 5a), no duplicates, no conflict markers |

**Complete suite on the simulated result**

Backend 339 passed; Streamlit tests 29 passed; reviewer cases identical (21); maths audit 15/15; boundary
matrix 0 invariant failures; strategy comparison values identical (timings only); synthetic evaluation report
regenerated byte-identical; pilot dry run 28 steps, 13 refused as intended; vitest 288 passed (3 skipped: need
the disposable PostGIS stack); tsc, eslint and build clean; e2e my-land 22/22, field-analysis 6/6, i18n 12/12,
a11y 27 states 0 serious, stress PASS. Chromium only.

**Remaining merge order**

1. #15 into `main` ("Create a merge commit").
2. Change the base of #16 to `main` if GitHub has not done it, then merge #16 ("Create a merge commit").

Simulated status: no refresh is needed between the two, because #16 already contains #15. A refresh would be
needed only if something else is merged into `main` first, or if #15 is squashed or rebased instead of merged.
GitHub's own status for each PR is reported separately in the thread; it describes today's base only.

## Entry 14 (PR #16) — 2026-12-19, final pre-merge integration audit of PRs #12–#16

| | |
| --- | --- |
| Heads combined | #12 `32a5550`, #13 `5411b3b`, #14 `5a63348`, #15 `747a383`, #16 this branch (`4c365a6` + this docs commit) |
| How | fresh local branch from #12, then merges of #13, #14 and #16 (which contains #15); not pushed. Only docs conflicted (append-only, both sides kept). |
| Merged / deployed | **No.** |

New since Entry 12: the deployment compatibility fix (Entry 13, on #12) and its Russian and Kyrgyz message
(on #14, drafts). While refreshing #14, an automatic union briefly duplicated the English reason table in
`explain.ts`; it was removed before committing (the reasons come from the catalogues).

### Results on the combined tree

| Check | Result |
| --- | --- |
| Backend `cd backend && python -m pytest -q` | 339 passed |
| Root (Streamlit) `python -m pytest -q tests` | 29 passed |
| Reviewer cases `scripts/fieldanalysis/reviewer_cases.py` | 21 cases identical to `audit2/reviewer_cases_after.json` |
| Maths audit `scripts/fieldanalysis/audit/run_audit.py` | 15/15 PASS |
| Strategy comparison `compare_strategies.py` | `strategies.json` regenerated byte-identical |
| Boundary matrix `boundary_matrix.py` | 343 cases, 0 invariant failures (report byte-identical) |
| Frontend vitest | 288 passed, 3 skipped (need the disposable PostGIS stack; run in Entry 9) |
| `tsc --noEmit`, `eslint .`, `next build` | clean |
| e2e my-land (QA_NO_SHIM=1) | 22/22 |
| e2e field-analysis | 6/6 |
| e2e i18n | 12/12 |
| e2e a11y | 27 states, 0 serious/critical |
| e2e stress (30 steps, seed 7) | PASS, heap 18.1 → 21.2 MB |
| `/api/v1/fields/analysis/status` | `engineVersion` dala-fa-0.2.0, `waterBalanceSchema` dala.waterbalance.v2 |

### Regression check against main (`aec9887`)

main's own browser tests run against the combined build: my-land 21/22, field-analysis 5/6. Both failures are
intended text changes, not regressions: planting date is now shown in the interface language ("15 Apr 2026",
Phase 6), and the section is now "Root-zone water, today and the next 7 days" (time convention v2, audit 2).
Cross-version: main's page with the new backend 6/6; the new page with main's backend shows the version
message in the water balance only (Entry 13).

### Merge order and method

1. #12 into `main`. Then follow `docs/DEPLOYMENT.md` "Rolling out field analysis v2" (backend first, check
   `/status`).
2. #13, #14 and #15 (each contains #12; retarget to `main` after #12 is in). Any order among them.
3. #16 last (contains #15).

Use **"Create a merge commit"**, not squash or rebase: each later branch contains the earlier commits, and a
squash would make them conflict. After each merge the next PR may show doc conflicts (append-only logs); keep
both sides, or ask for the branch to be refreshed on `main`.

### Not verified (unchanged)

Native Russian/Kyrgyz review; WebKit/Safari and real phones; screen readers; live providers (blocked here);
Render build of rasterio/shapely/pyproj (FA-06); real identity provider and hosted database (Phase 5); any
field data or ground truth (FA-01, P7-01).

## Entry 12 (PR #16) — 2026-12-19, morning review findings 3 and 4 (evaluation part), and the combined table

| | |
| --- | --- |
| Branch | `claude/phase7-evaluation-1797630000` (PR #16), base PR #15 branch |
| Reviewed head | `c0cff2a` |
| Commits | `15f73fb` refresh on #15, `7f4b9ab` fix, `e79677d` refresh on corrected #15, this docs commit |
| Merged / deployed | **No.** Synthetic data only; no ground truth; no accuracy claim. |
| Report | `docs/reports/morning-review-2026-12-19/PR16.md` |

Cause of finding 3: eligibility counted records rather than matched pairs, so one unmatched snapshot marked real
turned a synthetic run into "evidence ready" with a FORECAST label, and a custom label replaced the data label.
Fix: synthetic and real inputs together raise `EvidenceError`; eligibility counts only matched, calibrated real
pairs (≥ 2 fields, ≥ 30 test pairs, ≥ 5 issue dates); the label always starts with what the data is; splits
report adequacy (training ≥ 30 pairs); metric groups with n < 10 report no value; leave-one-field-out needs ≥ 3 fields.

Cause of finding 4 (evaluation part): persistence and training used the latest corrected observation. Fix:
persistence uses versions known at issue time, training uses outcomes as known at `train_end`, scoring uses the
latest corrected outcome and records `outcome_version` / `outcome_history`; withdrawn participants are left out.

Tests: `backend/tests/test_evaluation_review3.py` (17; on `c0cff2a` the file fails to import `EvidenceError`).
Backend 321 passed after the merge. Reproduced: unmatched real copy → evidence ready True before, `EvidenceError`
after; correction changed 2 persistence values (23.4 → 102.0 mm) before, 0 after.

### Combined table, all six findings

| # | PR | Failing result (reviewed head) | Corrected result | Test path | Fix commit | Remaining risk |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | #12 | 25 mm recorded + 25 mm plan on 20 Jul: 34.72 h, `deliveryFeasible` true (`520090b`) | false; `pump_hours_exceed_one_day`, 9.5 mm more fits; to add 625 m³ / 17.36 h | `backend/tests/test_fa_review3.py`, `frontend/lib/land/analysis/__tests__/review3.test.ts` | `7bc930a`, `65bd555` | assumes recorded water used the same pump (`recorded_water_same_supply`); no field data |
| 2 | #12 | plan on 26 Jul after season end 22 Jul: dropped, single amount allowed | `excludedEvents` after_season_end; `comparisonComplete` false; single amount withheld | same as 1 | `7bc930a` | none known beyond FA-01 |
| 3 | #16 | one unmatched "real" snapshot: evidence ready true, FORECAST, scored (`c0cff2a`) | `EvidenceError`; real-only unmatched → 0 pairs, not evidence | `backend/tests/test_evaluation_review3.py` | `7f4b9ab` | thresholds are judgement calls; no ground truth |
| 4 | #15, #16 | correction in Oct 2026 changed past persistence 23.4 → 102.0 mm; no "as of" view (`3b256d8`, `c0cff2a`) | 0 persistence changes; `effective_observations(as_of)`; backdated corrections refused | `backend/tests/test_pilot_versions.py`, `backend/tests/test_evaluation_review3.py` | `e49e02b`, `7f4b9ab` | relies on honest `corrected_at` (1 h tolerance) |
| 5 | #13 | 501 empty farms sent in one request (cap 500 → 422) (`f9fa0e1`) | 500 + 1; lost response recovered; version-guarded, repeatable undo | `frontend/lib/land/sync/__tests__/migration.test.ts`, `backend/tests/test_land_sync.py` | `8a60ffd` | real identity provider and hosted DB untested; dialog English only |
| 6 | #14 | "1 2" → 12, "1 2,3 4" → 12.34, "1,234.56" refused (`ea8c59b`) | refused / refused / 1234.56; Kyrgyz shows commas | `frontend/lib/i18n/__tests__/numbers.test.ts`, `frontend/e2e/i18n.e2e.mjs` (6b) | `ed1d447`, `d8af844` | ru/ky wording not natively reviewed; WebKit and phones untested |

## Entry 7 — 2026-12-18, Phase 7 offline evaluation pipeline (no ground truth yet)

**Branch:** `claude/phase7-evaluation-1797630000`, cut from the Phase 8 branch (draft PR #15), which is cut from #12.

**Status:** IMPLEMENTED and TESTED on synthetic data only. **There is no real ground truth, so there is
no accuracy result for DALA.** No model is trained; nothing is farmer-facing.

### 1. What was built

| Item | Where | State |
| --- | --- | --- |
| Pair builder: target D_obs = f_obs × TAW, comparison-date rule, leads 1–7, persistence from information at issue time | `backend/app/evaluation/dataset.py` | implemented, tested |
| Dataset audit with an explicit "evidence ready" verdict (≥ 30 pairs, ≥ 2 real fields) | `dataset.py` | implemented, tested |
| Splits: temporal with purging, leave-one-field-out, sealed final period, integrity check, open-once seal | `splits.py` | implemented, tested |
| Baselines: persistence, climatology (training-only), frozen FAO-56 snapshot; 80 % residual intervals | `models.py` | implemented, tested |
| Metrics on common pairs: bias, MAE, RMSE by lead, coverage, MAE skill vs persistence | `metrics.py` | implemented, tested |
| Pipeline and CLI (audit, run, synthetic) | `pipeline.py`, `scripts/evaluation/evaluate.py` | implemented, smoke-tested |
| SYNTHETIC — NOT EVIDENCE pipeline test with a known injected error | `synthetic.py`, `docs/reports/evaluation/` | run |

### 2. Reproduce

```bash
cd backend && python -m pytest -q tests/test_evaluation.py    # 18 passed
cd backend && python -m pytest -q                             # 221 passed
python scripts/evaluation/evaluate.py synthetic --out docs/reports/evaluation/synthetic_pipeline_test.json
python scripts/evaluation/evaluate.py audit --store /path/to/pilot/store
```

### 3. Synthetic result (pipeline check only)

Injected forecaster bias 3 + 0.5·lead mm. Test-period bias 5.83 mm against 4.98 expected (≈1.9 SE, n = 156);
all-pairs excess +0.48 / −0.45 / +0.09 mm for seeds 7 / 8 / 9; coverage 0.73–0.81 vs 0.80 nominal.
Full table: `docs/reports/evaluation/README.md`.

### 4. What to check

1. Target definition (METHOD §2): is fractional depletion at one sensor depth × TAW a fair target, or
   should a multi-depth profile be required before scoring?
2. Comparison-date rule (12:00 local cut-off).
3. Purging and the open-once seal: any remaining path for test information into training?
4. Climatology from 2–3 fields will be weak; is it still a useful baseline?
5. The `evidence_ready` thresholds (30 pairs, 2 fields) are judgement calls, not derived.

### 5. Limits

P7-01 no ground truth; P7-02 point sensor vs root zone; P7-03 small-sample metrics; P7-04 public in-situ
data not searched; P7-05 the synthetic forecaster is not DALA.

## Entry 11 (PR #15) — 2026-12-19, morning review finding 4 (store part): what was known when

| | |
| --- | --- |
| Branch | `claude/phase8-pilot-1797620000` (PR #15), base PR #12 branch |
| Reviewed head | `3b256d8` (GitHub reported it unmergeable: doc conflicts with later #12 commits) |
| Commits | `3caf373` refresh on #12, `e49e02b` fix, `e796568` refresh on corrected #12, this docs commit |
| Merged / deployed | **No.** Preparation only; no grower contacted; no field data. |
| Report | `docs/reports/morning-review-2026-12-19/PR15.md` |

Cause of finding 4 in the store: `effective_observations()` returned only the latest corrected value with the
original `entered_at`, so a correction recorded in October 2026 looked as if it had been known in May 2025.

Fix: `observation_versions()` keeps every observation's version history (original available from `entered_at`,
each correction from `corrected_at`, retractions as versions). `effective_observations(as_of=t)` applies only
what was recorded by `t`. Corrections must be recorded when made (refused if > 1 h backdated or in the future)
and cannot follow a retraction. New `Withdrawal` record: blocks new records and removes the participant from
every evaluation view; `delete_participant` removes it too.

Tests: `backend/tests/test_pilot_versions.py` (8: correction before and after issue, delayed entry, altered
observation time, retraction, multiple corrections, backdating, withdrawal; all fail on `3b256d8`, where neither
`as_of` nor `Withdrawal` existed). Existing pilot tests 32 passed; dry run unchanged (28 steps, 13 refused).

---

## Entry 6 — 2026-12-18, Phase 8 pilot data capture (preparation only)

**Branch:** `claude/phase8-pilot-1797620000`, cut from the audit-2 fix branch `claude/fa-audit-fixes-1797608817` (draft PR #12).
Independent of Phase 5 (#13) and Phase 6 (#14). Entries 4 and 5 live on those branches; the numbering
is shared so the docs merge in order.

**Status:** IMPLEMENTED and locally TESTED (fictional data only). **This is NOT field validation.** No
grower has been contacted; no real observation exists; nothing here measures DALA's accuracy.

### 1. What was built

| Item | Where | State |
| --- | --- | --- |
| Record schema `dala.pilot.v1` (participant, field, observation, correction, snapshot) | `backend/app/pilot/records.py` | implemented, tested |
| Explicit unit conversion (mm/cm/in, ha/m²/sotka/acre, m³→mm, L/s×min→mm, vol%→m³/m³; gravimetric refused) | `backend/app/pilot/units.py` | implemented, tested |
| Prediction snapshot: frozen water-balance output + sha256 of the canonical request + engine version | `backend/app/pilot/snapshot.py` | implemented, tested |
| Append-only store: repeats, conflicts, consent gating, withdrawal, synthetic/real separation, late-entry and duplicate warnings, late-snapshot refusal, corrections, audit, export, deletion | `backend/app/pilot/store.py` | implemented, tested |
| Separate contacts file (0600), never exported | `ContactBook` in `store.py` | implemented, tested |
| CLI (add, audit, export, delete, snapshot) | `scripts/pilot/pilot.py` | implemented, smoke-tested |
| Synthetic dry run (28 steps) | `backend/app/pilot/dryrun.py`, `scripts/pilot/dry_run.py` | run; report `docs/reports/pilot/DRY_RUN.md` |
| Protocol, consent (English draft), data dictionary, area sheet, feedback questions | `docs/pilot/` | drafts; consent not reviewed; no ky/ru consent yet |

### 2. How to reproduce

```bash
cd backend && python -m pytest -q tests/test_pilot.py     # 31 passed
cd backend && python -m pytest -q                         # 203 passed (172 + 31)
python scripts/pilot/dry_run.py                           # 28 steps, 13 refused as intended
python scripts/pilot/pilot.py audit --store /tmp/emptystore
```

### 3. What to check (reviewer)

1. Snapshot ordering: `PilotStore.add` refuses a snapshot recorded >1 h after `issued_at` when
   soil-moisture outcomes dated after the issue day are already stored. Is that rule strict enough?
   (It does not look at rain/irrigation, which are inputs, not outcomes.)
2. Unit conversions in MATHEMATICS §17 (1 mm on 1 ha = 10 m³; 1 sotka = 100 m²; 1 acre = 0.40468564224 ha).
3. Location minimisation: 0.01° rounding (≈1.1 km N–S, ≈0.8 km E–W at 42° N). Is 1 km enough privacy
   for an isolated plot? (P8-04.)
4. Snapshot content: depletion from the "recorded" start, else "intermediate"; the no-additional-irrigation
   branch only. Phase 7 needs the same choice when scoring.
5. Consent text and protocol for ethics and clarity (owner and native-speaker review required).

### 3a. Self-review fix (math pass)

Irrigation depth now needs `depth_basis` (`gross` or `net`). Flow × time gives gross water, while the
water balance takes net depth; without the label a furrow field's irrigation could be overstated by
1/efficiency in any comparison. Test `test_irrigation_needs_gross_or_net_basis`; pilot tests 31 → 32.

### 4. Limits

- Consent is English only; Kyrgyz and Russian versions deliberately not drafted by machine (P8-02).
- The store is local files, single writer, no encryption at rest (P8-03); where it lives is an owner decision.
- No sensor has been chosen or bought; calibration rules are generic (P8-05).
- No farmer-facing change: the pilot tools are for the field team only.

## Entry 10 (PR #14) — 2026-12-19, morning review finding 6: number entry; Kyrgyz number format

| | |
| --- | --- |
| Branch | `claude/phase6-i18n-1797612127` (PR #14), base PR #12 branch |
| Reviewed head | `ea8c59b` |
| Commits | `d549acb` refresh on #12 (delivery table translated), `ed1d447` parser, `bcad25b` refresh on corrected #12, `d8af844` Kyrgyz numbers + scans, this docs commit |
| Merged / deployed | **No.** Russian and Kyrgyz remain drafts pending native review (P6-01). |
| Report | `docs/reports/morning-review-2026-12-19/PR14.md` |

Reproduced on `ea8c59b` (helper run in Node): `parseLocaleNumber("1 2")` → 12, `"1 2,3 4"` → 12.34,
`"1,234.56"` (what English `formatNumber` shows) → null, `"1,234"` → 1.234 in every language.

Fix: the parser takes the active locale. Digit groups must be exactly three digits, separated by a space,
no-break space or narrow no-break space (or by commas in English, with a decimal point). Malformed groups,
mixed separators, exponents, NaN/Infinity and non-finite results are refused. `"1,234"` is 1.234 in Russian and
Kyrgyz (comma is always decimal there) and refused as ambiguous in English. Inputs show stored values without
grouping or exponent (`inputText`), so every value parses back unchanged in all three languages.

Verified in the browser (i18n e2e check 6b, Chromium 1243, fixture backend): typed and pasted values, refusal
of `"1 2"`, `"0,8,1"`, `"1e1"`, `"NaN"`, `"1 2,3 4"`; the water-balance request carried efficiency 0.8, flow 10,
irrigation 12.5 and the plan 25 unchanged; after reload the inputs showed `0,8` / `12,5`; English showed `0.8` /
`12.5` and Russian `12,5`. Field area is not a typed input (it is measured from the boundary), so it was not part
of this check.

Separate review finding: Chromium has no Kyrgyz number data, so the new delivery sentences showed `12.5 мм` in
Kyrgyz. `formatNumber` now uses the Russian pattern for Kyrgyz (as `lib/land/format.ts` already did); the
browser check asserts decimal commas. The accessibility scan adds a "delivery table" state (27 states, 0
serious or critical violations).

---

## Entry 5a — 2026-12-18, automated accessibility scan (added to the Phase 6 branch)

**What:** `frontend/e2e/a11y.e2e.mjs` runs axe-core 4.14 (WCAG 2.0/2.1 A + AA tags) on 8 states (home, My
Land empty, import dialog, field saved, field details, analysis panel, consent, analysis results) in
en desktop, ky desktop and ru phone = 24 states. It was run on all five draft PRs merged together
locally and then on this branch.

**First run found (all fixed here):**
- `label-content-name-mismatch` (serious) on the site header: brand link and the data-status button had
  aria-labels that did not contain their visible text (pre-existing since v2). Fixed in `SiteNav.tsx`.
- `color-contrast` (serious), 8–10 nodes per analysis state: hint text in `--color-faint` #64748b on
  #0c1117–#18222c = 3.38–3.98 : 1 (< 4.5). The analysis panel now uses `text-muted` #94a3b8 (6.28–7.39 : 1).
  The global token is unchanged, so other pages still use the faint colour (P6-07).
- `label` (critical): two date inputs (applied watering rows, planned watering) had no accessible name.
  Added translated labels `wateringDate` / `plannedDate` in en, ru (draft) and ky (draft).

**After:** 24 states, 0 violations of any impact. e2e on this branch after the change: a11y 24 states clean,
i18n 11/11, field-analysis 6/6, my-land 22/22; vitest 241; tsc and eslint clean.

**Limits:** automated rules find only part of the problems; no screen reader or real phone (P6-06).

---

## Entry 5 — 2026-12-18, Phase 6 interface languages (milestone 3 of the eight-hour assignment)

| | |
| --- | --- |
| Branch | `claude/phase6-i18n-1797612127` |
| Base | `claude/fa-audit-fixes-1797608817` (draft PR #12). Depends on PR #12; independent of Phase 5 (PR #13). |
| Merged / deployed | **No.** Needs the owner's authorization. |
| Translation status | Russian and Kyrgyz are **drafts by Claude, not reviewed by native speakers.** No translator service was used. |
| Evidence | `frontend/lib/i18n/__tests__/i18n.test.ts`, `frontend/e2e/i18n.e2e.mjs` (11 checks), `docs/screenshots/phase6/`, `docs/i18n/GLOSSARY.md` |

(Entry 4 is the Phase 5 accounts work on its own branch; it is not in this branch's history.)

### 1. What changed

- **Typed message catalogues** `frontend/lib/i18n/{en,ru,ky}.ts`. English defines the shape
  (`Messages = typeof en`); TypeScript rejects a Russian or Kyrgyz catalogue that misses a key or
  changes a parameter list. Interpolated texts are functions, so parameters are typed.
- **Locale store** `frontend/lib/i18n/index.ts` (`useI18n`, `setLocale`): module store read with
  `useSyncExternalStore`, persisted in `localStorage["dala.locale"]`, mirrored to `<html lang>`, synced
  across tabs (storage event). Server render is English; the stored choice applies after hydration
  (no hydration warnings in the browser checks).
- **Language picker** `features/my-land/LanguageSwitcher.tsx` (native `<select>`, labelled, keyboard
  and touch friendly) in the My Land panel header, the collapsed phone sheet (compact), and the
  analysis panel header. A visible "draft" marker in ru/ky.
- **Strings moved** out of `MyLandWorkspace.tsx`, `parts.tsx`, `AnalysisPanel.tsx`, `charts.tsx`,
  `LandMap.tsx` (WebGL / context-lost / location marker), and `lib/land/analysis/explain.ts`
  (all explanation functions take `{ t, locale }`, default English, so existing callers and tests are
  unchanged). Validation issues show the translated text for the issue code (English keeps the
  detailed geometry message). Reason codes, skip reasons and crop notes are translated
  (`knownText` matches stored English sentences so older stored results also display translated).
- **Locale-aware numbers** in `lib/land/format.ts` (`setFormatLocale`): ru/ky use a decimal comma
  and no-break-space grouping with Cyrillic units (`1 234,57 га`); coordinates keep a decimal point.
- **Decimal-comma input**: analysis number fields are `type="text" inputMode="decimal"` parsed by
  `parseLocaleNumber` ("0,65" → 0.65); invalid text is flagged with `aria-invalid` and not sent.
  `type="number"` follows the browser's locale, not the page's, so it would drop "0,65" in an English browser.
- **Dates**: `formatDate` — en/ru via Intl; **Kyrgyz numeric `dd.mm.yyyy`** because Chromium has no
  Kyrgyz month names (screenshot showed "August 16, 2025" in a Kyrgyz sentence before the fix).
- **Accessibility**: every chart has a text summary in `aria-label` (balance chart: period, highest
  depletion, first stress date); table headers use `scope`; NDVI/NDMI toggle uses `aria-pressed`;
  the analysis dialog carries `lang`.
- **Low-bandwidth path ("Data saver")**: optional input `dataSaver` asks for no pixel layers, skips
  the earlier-season request and the sensitivity ranking. The water numbers are identical (checked in
  the browser). It is absent by default, so stored results keep their hash. The request now always
  sends `sensitivity` (true unless data saver).
- **Not localized on purpose**: licence/source attributions, index names, and sentences written by
  the server (out-of-season reasons, provider notices, soil caveats, sensitivity measurement hints).
  ru/ky panels say so. Field names, notes, ids and numbers are never translated.

### 2. Requirement → code → test → evidence

| Requirement (brief, Phase 6) | Code | Test | Evidence |
| --- | --- | --- | --- |
| Persistent language switcher | `lib/i18n/index.ts`, `LanguageSwitcher.tsx` | e2e 1, 2, 7 | reload keeps `ky`; `<html lang>` follows; Tab + arrows work |
| My Land, analysis, consent, validation, charts, offline states, help | catalogues + wiring | unit "catalogues"; e2e 3–6, 11 | `ky-desktop-list.png`, `ky-analysis-desktop.png`, `ky-consent-390.png` |
| Typed resources | `Messages = typeof en` | `tsc`; unit "exactly the English keys, same arities" | |
| Preserve names, notes, ids, numbers | catalogues never touch user data | unit round-trip ×3 locales; e2e 4 (browser export) | names with Ө Ү Ң and «» byte-identical |
| Ө Ү Ң, Cyrillic | Geist font covers them (fontTools cmap check: Ө ө Ү ү Ң ң Ё «» № all present) | unit "Kyrgyz-specific letters"; e2e 3 | |
| Decimal commas | `format.ts`, `parseLocaleNumber`, `DecimalInput` | unit numbers; e2e 6 ("0,65" → 0.65 in request) | |
| Dates | `formatDate` | unit dates (time zone + ky numeric) | |
| Plurals | `plural()` with `Intl.PluralRules` | unit plurals (1/2/5/11/21/22) | |
| Units | `units` namespace, `format.ts` | unit + e2e 3 (`га`) | |
| Import/export round trip | unchanged GeoJSON code | unit ×3 locales + e2e 4 | |
| Glossary, drafts flagged | `docs/i18n/GLOSSARY.md`, `TRANSLATION_STATUS` | unit "marked as draft" | visible "долбоор"/"черновик" |
| 320/375/390/768/desktop | Tailwind layout + fixes (nowrap, min-w-0 selects) | e2e 8 (15 combinations), 11 | `ky-320.png`, `ru-375.png`, `ky-768.png`, `ky-analysis-390.png` |
| Text enlargement | page zoom | e2e 9 (200 % zoom, ru) | `ru-zoom200.png`; see P6-04 for the browser font-size setting |
| Slow network | — | e2e 10 (≈400 kbit/s, 400 ms) | Kyrgyz page usable after ≈10 s, ≈454 KB |
| Keyboard, touch, chart summaries, screen-reader labels | native select; chart `aria-label` summaries | e2e 5, 7 | |
| Low-bandwidth path | `dataSaver` | unit "data saver"; e2e 6 | 31 KB vs 36 KB on fixtures (map tiles excluded) |
| Never cache private server responses | unchanged: analysis results stay in the browser's IndexedDB; Phase 5 sync responses are `no-store` | — | no service worker or shared cache added |

### 3. Commands and results (this tree)

```
cd frontend && npx tsc --noEmit -p .        # 0 errors
npx eslint .                                # clean
npx vitest run                              # 241 passed (212 before; +29 i18n)
npm run build                               # OK
python scripts/fieldanalysis/fixture_backend.py --port 8000 &  npx next start -p 3200 &
node e2e/i18n.e2e.mjs                       # 11/11
node e2e/field-analysis.e2e.mjs             # 6/6
QA_NO_SHIM=1 node e2e/my-land.e2e.mjs       # 22/22 (check 7 now expects the localized planting date "15 Apr 2026")
```

### 4. Status of each feature

| Feature | Status |
| --- | --- |
| Language mechanics (switch, persist, html lang, typed catalogues) | locally tested (unit + Chromium) |
| Russian and Kyrgyz wording | **draft, unverified by native speakers** |
| Layout at 320–1440 px in three languages | locally tested (Chromium only) |
| Safari / iPhone, Android Chrome on a real device | **not tested** |
| Screen reader (VoiceOver / TalkBack) | **not tested** (labels checked programmatically only) |
| Data saver | locally tested on fixtures |
| Server-written sentences in ru/ky | **not done** (English, labelled) |

### 5. Checks for the reviewer

1. `npx vitest run lib/i18n` — 29 tests; read the "exactly the English keys" test.
2. Run `e2e/i18n.e2e.mjs`; open `docs/screenshots/phase6/*.png` and look for clipped Kyrgyz labels.
3. Switch to Kyrgyz, type `0,3` and `0.3` in "Field capacity" (manual soil): both should give 0.3.
4. Confirm no translated string interpolates user data except names shown verbatim (search the
   catalogues for `${name}`).
5. Ask a native Kyrgyz speaker to review `docs/i18n/GLOSSARY.md` before any grower sees the UI.

### 6. Known issues added

P6-01 (drafts not reviewed), P6-02 (server sentences English), P6-03 (native date picker follows the
browser language), P6-04 (px font sizes ignore the browser font-size setting), P6-05 (rest of the site
English), P6-06 (Safari/real phones and screen readers untested). See KNOWN_ISSUES §6.

## Entry 9 (PR #13) — 2026-12-19, morning review finding 5: large account copies

| | |
| --- | --- |
| Branch | `claude/phase5-accounts-1797610894` (PR #13), base PR #12 branch |
| Reviewed head | `f9fa0e1` (GitHub reported it unmergeable: doc conflicts with later #12 commits) |
| Commits | `ee13290` refresh on #12, `8a60ffd` fix, `97bd91a` refresh on corrected #12, this docs commit |
| Merged / deployed | **No.** Sync stays off by default and is not deployable (P5-01). |
| Report | `docs/reports/morning-review-2026-12-19/PR13.md` |

Reproduced on `f9fa0e1`: 501 empty farms went in one import request (501 farms) and a rollback with 501
created farms sent 501 ids in one request; the API caps each array at 500, so both would be refused. Also found
while fixing: a farm whose fields spanned two batches was sent twice and counted once as "unchanged"; a lost
import response left created records out of the receipt, so undo could not remove them; rollback deleted a
record even if it had been edited in the account after the copy, and refused (409) the whole request when a farm
still had other fields.

Fix: farms without fields go in chunks of ≤ 500; each farm is sent once, in the first batch with one of its
fields (≤ 100 fields per batch); rollback deletes every field first, then farms, in chunks of ≤ 500. The copy reads
the account's ids first and saves in-flight ids before each request, so a retry after a lost response still claims
its own records and never claims pre-existing ones; an interrupted copy continues from its receipt. Rollback sends
each record's copied `updatedAt`; the server keeps records edited since and farms that still have other fields,
reports both, and a repeated rollback is harmless.

Tests: vitest `migration.test.ts` (499/500/501/1,001 farms, mixed, interrupted, lost response, edited, interrupted
rollback: 10 failed on `f9fa0e1`), PostGIS API tests (`test_land_sync.py`, 15 passed), and against the disposable
stack (`scripts/land/dev_stack.py`): 1,001 farms + 250 fields copied and rolled back with an edited field kept
(23 passed with `LAND_IT_TOKENS`). Sync stays off by default.

---

## Entry 4 — 2026-12-18, Phase 5 accounts and optional sync (development flag)

| | |
| --- | --- |
| Branch | `claude/phase5-accounts-1797610894` |
| Base | `claude/fa-audit-fixes-1797608817` at `38018e9` (PR #12). Retarget to `main` after #12 merges. |
| Depends on | PR #12 only for history; no code dependency on its changes. |
| Merged / deployed | **No.** Off by default; not deployable (KNOWN_ISSUES P5-01). |

### 1. What exists now

- **Database:** reversible migrations `0001_land_schema`, `0002_row_level_security` (runner
  `python -m app.land.migrate`). Users keyed on verified (issuer, subject). Composite owner foreign
  key so a field cannot reference another owner's farm. Non-owner role `dala_app` with policies on
  farm/field (`FORCE ROW LEVEL SECURITY`) and no right to change `owner_id`.
- **Auth:** OIDC JWT verification against a JWKS (RS256/ES256, issuer, audience, expiry, subject).
  Test identities only via inline JWKS and only when `DALA_ENV` is development/test.
- **API:** `/api/v1/land/*` (API_REFERENCE §6.2a): CRUD, move with a new farm in one transaction,
  412 on stale edits, all-or-nothing idempotent import with conflict reporting, rollback by ids,
  export, delete my data. 503 `sync_unavailable` whenever anything is missing; the API starts without
  the optional packages.
- **Browser:** `createHttpRepository` (same `LandRepository` interface), opt-in copy
  (`lib/land/sync/migration.ts`: preview with counts/areas and exclusions, backup first, batches of
  100, cancel between batches, safe retry, undo by receipt), OIDC PKCE sign-in adapter, and a
  "Cloud sync" dialog rendered only with `NEXT_PUBLIC_LAND_SYNC=1`.

### 2. Evidence

| Requirement | Test |
| --- | --- |
| Two owners + signed out: list, create, read, update, move, export, import, delete | `test_land_sync.py::test_owner_b_cannot_see_or_touch_owner_a`, `test_crud_move_conflict_and_cascade`, `test_signed_out_expired_and_forged_tokens` |
| Real DB policy tests as non-owner role | `test_database_policies_as_application_role` |
| Expired sessions, forged/none-alg tokens, test identities refused in production | `test_signed_out_expired_and_forged_tokens`, `test_test_identities_refused_in_production` |
| Interrupted writes leave nothing | `test_import_is_atomic_idempotent_and_reports_conflicts`, `test_move_into_new_farm_is_one_transaction` |
| Stale edits / conflicts | 412 in `test_crud_move_conflict_and_cascade`; import conflicts not overwritten |
| Reversible migrations | `test_migrations_are_reversible` |
| Geometry revalidated on the server | `test_server_revalidates_geometry`, `test_coordinates_normalised_so_retry_is_unchanged` |
| Preview, backup first, cancel, retry, rollback, local original kept, nothing sent before consent | `lib/land/sync/__tests__/migration.test.ts` |
| Second empty profile gets the right fields (Kyrgyz letters, notes excluded), other owner sees none | integration block of the same file against `scripts/land/dev_stack.py` |
| Sign-in adapter (PKCE S256, state, issuer mix-up, expiry, sign-out) | `lib/land/sync/__tests__/oidc.test.ts` |
| Fail closed in the UI | `docs/screenshots/phase5/cloud-sync-fail-closed.png` |

### 3. What is untested or missing

A real identity provider and hosted database; RP-initiated logout; two-way sync; connection pooling;
WebKit. Deletion was exercised only on fictional records in a disposable database.

### 4. Checks for the reviewer

1. Read `0002_row_level_security.up.sql`: can `dala_app` see or write another owner's rows by any path
   (FK, function, column)? 2. Run `pytest backend/tests/test_land_sync.py` with PostGIS installed.
3. Confirm `DALA_ENV` unset refuses `DALA_AUTH_TEST_JWKS`. 4. Confirm `app.main` imports without
psycopg/PyJWT. 5. Run the integration block against `dev_stack.py`.

## Entry 13 (PR #12) — 2026-12-19, deployment compatibility: v2 page with the v1 backend

| | |
| --- | --- |
| Branch | `claude/fa-audit-fixes-1797608817` (PR #12), base `main` `aec9887` |
| Reported by | independent reviewer: the new frontend rejects `dala.waterbalance.v1` with `invalid_response` |
| Commit | `2dd0ca4` fix, this docs commit |
| Merged / deployed | **No.** |

Reproduced: main's backend (`aec9887`, fixture providers, port 8001) called by this branch's `runAnalysis`:
observations, history, weather and soil `ok`; balance `error invalid_response` ("incomplete water balance
result"). Cause: v1 bodies have no `quality` block, which `checkBalance` requires.

Decision (D-FA-14): do not render v1. It lacks the per-day pump limit and excluded-event report fixed in this
PR, so showing it would bring the morning-review findings back. Instead:

- `checkBalance` checks `schema` first; anything but `dala.waterbalance.v2` → `service_version` with a plain
  explanation ("different version … try again later") plus the received and expected versions.
- `freshResult` never re-shows a stored balance of another version (stored v1 results were already
  invalidated by `ANALYSIS_MODEL_VERSION` 0.1.0 → 0.2.0).
- `/api/v1/fields/analysis/status` adds `waterBalanceSchema` so a rollout can be checked with one `curl`.
- Contract test: frontend `BALANCE_SCHEMA` and `WaterBalanceResponse.schema` equal backend `PLAN_SCHEMA`.

Verified (Chromium, fixture backends):

| Frontend | Backend | Result |
| --- | --- | --- |
| this branch | main v1 | field-analysis e2e 5/6: only check 2 (water balance content) fails, as intended; the section reads "Unavailable: The analysis service is on a different version from this page … (The analysis service answered with dala.waterbalance.v1; this page needs dala.waterbalance.v2.)" |
| main | this branch v2 | main's field-analysis e2e 6/6 |
| this branch | this branch | see the final integration entry (PR #16 branch) |

Tests: `frontend/lib/land/analysis/__tests__/audit2.test.ts` "response version" (4; uses a real v1 body from
main, trimmed, `__tests__/fixtures/waterbalance_v1_main.json`); one older test now sends a v2 body so it still
tests a malformed v2 shape. `backend/tests/test_schema_contract.py` (3). Backend 248 passed; vitest 224 passed.

Rollout steps: `docs/DEPLOYMENT.md` "Rolling out field analysis v2". Remaining risk: the Render build of
the new dependencies is unverified (FA-06); a stored result with the version error stays until the user
runs the analysis again.

## Entry 8 (PR #12) — 2026-12-19, morning review findings 1 and 2, plus the rounding review

| | |
| --- | --- |
| Branch | `claude/fa-audit-fixes-1797608817` (PR #12), base `main` at `aec9887` |
| Reviewed head | `520090b` |
| Commits | `7bc930a` daily limit + excluded events, `65bd555` round remaining capacity down, this docs commit |
| Merged / deployed | **No.** |
| Report | `docs/reports/morning-review-2026-12-19/PR12.md` |

**Finding 1 — daily pumping limit.** Reproduced on `520090b` with the reviewer's request
(`control(area_ha=2, efficiency=0.8, flow_l_s=10, irrigation_log={"2025-07-20": 25}, schedules={"your_plan": {"2025-07-20": 25}})`):
`your_plan` 50 mm net, 1,250 m³, 34.7222 h, `deliveryFeasible` true, no issues. Cause: `_delivery` checked the
additional event alone. Fix: the pump check is per calendar date on recorded + additional water (assumption
`recorded_water_same_supply` is reported); per-event caps stay per event; refill rules and the experimental
optimiser use what is left of the day; the brute-force check no longer calls `day_cap` (its own grid, then an
hours sum through `irrigation_amount`). Totals now carry `additional`, `recordedToday` and `total` amounts; the
table's volume and hours are "to add" only. After: `deliveryFeasible` false, issue
`pump_hours_exceed_one_day` with 34.72 h and 9.56 mm remaining; 9.55 and 9.56 mm fit, 9.57 and 25 mm do not;
the baseline shows 0 m³ to add while 625 m³ were applied.

**Finding 2 — water scheduled after the season.** Reproduced: season end 22 Jul, event 26 Jul, empty
`your_plan`, `singlePrescriptionAllowed` true. Fix: every submitted event that is not simulated is returned
in `excludedEvents` with `after_season_end` (with the season end) or `no_weather_for_date`; the branch has
`comparisonComplete: false`; the quality reason `scheduled_events_not_simulated` withholds the single amount;
the panel lists each excluded event. Nothing is simulated past the season.

**Rounding review.** The remaining capacity (9.56 mm) was displayed as 9.6 mm; entering 9.6 would fail. Shown
capacities now round down to 0.1 mm.

Tests: `backend/tests/test_fa_review3.py` (59; 32 failed on `520090b`), vitest
`lib/land/analysis/__tests__/review3.test.ts`. Unchanged after the fix: the 21 reviewer cases
(identical to `reviewer_cases_after.json`), math audit (15/15), strategy comparison (all values identical; only
timings differ), boundary matrix (0 invariant failures). The uncertainty run sets no flow, so it is unaffected.

---

## Entry 3c — 2026-12-18, boundary-case matrix

`scripts/fieldanalysis/audit/boundary_matrix.py` sends 343 water-balance requests through the API (no
network): an all-pairs design over 8 factors (3 crops × 6 season points × 3 calendars incl. 29 Feb 2028 and
the 2026→2027 year end × 4 soils × 5 initial states × 6 weather patterns × 4 water-access set-ups × 3 climates;
41 cases cover all 500 level pairs), 300 seeded random cases and 2 single-fault cases (unsupported crops).
Invariants: never 5xx; 0 ≤ D ≤ TAW; 0 ≤ Ks ≤ 1; ETa ≤ ETc; residual < 1e-6 mm; consecutive dates; single
prescription only when status is ok; no recommendation when history or projection is incomplete.

**Finding (FA-17, fixed here):** an implausible profile (θFC 0.150, θWP 0.149) was accepted with status ok
and daily refill amounts. Now flagged and the single amount is withheld (invariant I6). Before the fix the
matrix reports I6 failures; after it, 0 invariant failures. Outcomes: ok 74, out_of_season 82,
incomplete_history 18, partial_projection 19, 422 refusals 150 (initial date before planting 73, initial
depletion above TAW 75, unsupported crop 2). Output: `docs/reports/fieldanalysis/audit2/boundary_matrix.json`.
Tests: `test_implausible_soil_capacity_is_flagged_and_withholds_the_single_amount`, vitest
`implausible soil capacity is explained`. Backend 186 passed, vitest 214 passed, field-analysis e2e 6/6.

Not covered by the matrix: satellite statistics, live providers, regions other than through climate inputs
(the balance takes weather as input; region only matters through it).

---

## Entry 3b — 2026-12-18, mutation check (later the same night)

27 deliberate one-line bugs across field analysis, pilot capture, evaluation and the frontend were applied one
at a time in a disposable worktree with all five draft PRs merged locally. 18 of the first 24 were caught.
Of the 6 survivors, 2 were equivalent mutants (no behaviour change) and 4 were real test gaps (percentile ties,
Theil–Sen with an outlier, the five-season history request, and the evaluation bias sign in PR #16). Replacing
one equivalent mutant with a non-equivalent one exposed a fifth gap (cloud-buffer classes). New tests: `backend/tests/test_fa_mutation_gaps.py` (13), one vitest in `audit2.test.ts`.
Every non-equivalent mutation tried is now detected. Report: `docs/reports/fieldanalysis/audit2/MUTATION.md`.

---

## Entry 3 — 2026-12-18, audit 2 fixes (milestone 1 of the eight-hour assignment)

| | |
| --- | --- |
| Branch | `claude/fa-audit-fixes-1797608817` |
| Base | `main` at `aec9887` (PR #11 merge). No dependency on other open work. |
| Commits | `1c01495` planner/soil/sensitivity, `5058198` frontend, this commit (scheduler, audit, docs) |
| Merged / deployed | **No.** Needs the owner's authorization. |
| Evidence | `docs/reports/fieldanalysis/audit2/` (README.md + JSON outputs) |

### 1. What changed

- **Time convention v2** (D-FA-09): local Bishkek days; the current depletion is the state at the
  start of today; today is the first, partial, projected day; the projection is today + 7 future
  days (8 rows). The initial observation describes the start of its date and must not be after today.
  Rows before the start are discarded. Kc climate adjustment uses a trailing mean (≤ 30 days) from the
  start to each day, so future wind or humidity can no longer change past states.
- **Completeness is a status, not a footnote**: `incomplete_history` (no current state, no branches,
  last reliable date given), `partial_projection` (branches up to the first gap, coverage reported,
  single amount withheld), `ok`. `quality` lists missing dates.
- **Validation instead of silent repair**: soil profile must be continuous from 0 with no overlap,
  gap or repeat (1e-6 m); theta below WP or > 0.65 refused; theta readings paired and sorted with
  their layers; initial depletion must be within 0..TAW at its date; root depth may not decrease;
  schedules must be inside today..horizon, finite, ≤ 300 mm and not use reserved names; recorded
  irrigation may not be in the future; rain-fed fields cannot carry irrigation.
- **Delivery feasibility** reported separately from stress feasibility (per-event cap, rotation days,
  ≤ 24 pump hours per day).
- **Rain-aware refill benchmark** next to the original greedy rule, with "if forecast rain fails".
- **Sensitivity** can no longer break a valid base result; variants that are impossible for their own
  soil are skipped with reasons; output is `{status, ranked, skipped, parameterization}`.
- **Root growth across a layer boundary** integrates each layer's slice (40 mm, not 30).
- **API**: blocking work runs in the thread pool (`run_in_threadpool`).
- **Frontend**: > 500 ha refused (no clamp); 2 m wind passed; plan and log dropped for rain-fed;
  hash includes land class and irrigation; same-date waterings summed, contradictory rain refused;
  Bishkek dates, strict ISO parsing, window ≤ 120 days, history window inside the chosen window;
  zero requests after cancel; satellite and water chains in parallel; malformed bodies become section
  errors; partial results shown as sections arrive; storage read/write/remove failures explained;
  a clear during an in-flight write removes the late record.
- **Experimental constrained scheduler** (off by default, server flag + request flag), exact on its
  grid, brute-force verified. Not shown in the UI.
- **Independent oracle**, 10k Monte Carlo, strategy comparison and local performance measurement.

### 2. Requirement → code → test → evidence

| Reviewer case | Code | Test | Evidence |
| --- | --- | --- | --- |
| A: null rain / missing day / null ET0 in forecast | `planner.plan` history + projection loops | `test_fa_audit2.py::test_history_gap_withholds_current_state`, `test_projection_gap_at_every_position` | `reviewer_cases_after.json` missing_jul19, null_rain_jul19, null_et0_jul23 |
| A: future wind / humidity rewrite past | `planner._climate_means` (trailing) | `test_future_weather_cannot_rewrite_current_state`, `test_adding_future_rows_never_changes_history` | future_wind/humidity: changed false |
| A: future initial date; old initialisation | `plan` validation, history completeness | `test_future_initial_date_rejected_and_today_allowed`, `test_old_observation_without_weather_is_incomplete_not_silent` | future_init_date rejected; old_init_small incomplete_history |
| A: rotation events empty | `_refill_rule` events + reconciliation assert | `test_rotation_branch_events_reconcile_with_rows` | rotation_events sum = applied |
| A: reserved schedule name; rain-fed with schedule | `plan` validation | `test_reserved_names_rejected`, `test_rain_fed_contradictions_rejected` | rejected |
| 1 Sensitivity breaks base result | `planner.sensitivity`, API try/except | `test_sensitivity_never_breaks_and_respects_variant_capacity`, `test_api_sensitivity_on_and_off_keeps_base` | sensitivity_breaks_base: base kept |
| 2 Layer overlap / gap / repeat | `waterbalance.validate_profile` | `test_layer_overlap_gap_and_duplicate_rejected` | layer_overlap rejected |
| 3 Layer order with theta | `depletion_from_theta` pairs + sorts | `test_theta_pairs_follow_their_layers` | 152.5 both orders |
| 4 Root growth across a boundary | `capacity_between` in `simulate` | `test_root_growth_across_layer_boundary` | 40.0 mm |
| 5 Theta below WP; root decrease | `depletion_from_theta`, `simulate` | `test_theta_below_wilting_point_rejected_not_clipped`, `test_root_decrease_and_too_small_max_rejected` | rejected |
| 6 Old initialisation | history completeness | `test_old_observation_without_weather_is_incomplete_not_silent` | incomplete_history |
| 7 Contradictory schedules and caps; 1736 h | schedule validation, `_delivery` | `test_schedule_domain_amounts_and_delivery_limits` | event_outside rejected; hours 1736.1 |
| 8 Refill + rain same day | `_refill_rule(rain_aware=True)` | `test_refill_benchmark_and_rain_aware_variant` | 147.33 → 107.33 mm, same end state, no drainage |
| 9 Lost applications | `payload.sumByDate`, `rainByDate` | `audit2.test.ts` lost applications | vitest |
| 10 600 ha; u2; rain-fed candidate; hash | `payload.waterBalanceRequest`, `inputsHash` | `audit2.test.ts` area, wind, stale settings | vitest |
| 11 Calendar (Jan 10 2027, year-long window, Feb 29, 01:30 Bishkek, 7 future days) | `run.ts` date helpers, `FORECAST_DAYS = 8` | `audit2.test.ts` calendar and horizon | vitest; e2e forecastDays = 8 |
| 12 Cancellation, soil `{}`, IndexedDB failures | `run.ts` halt/sec/check*, `AnalysisPanel` storage handling | `audit2.test.ts` cancellation; e2e 6/6 | vitest, e2e |
| Five-season trend reachable | `HISTORY_YEARS_BACK = 5` (+ current = 6) | `run.ts` constant | — |
| Async endpoints blocking | `fields._run` thread pool | `perf.py` | `perf.json` |

### 3. Commands and results (this tree)

```
python -m pytest -q                              # repo root: 201 passed (backend 172 + core 29; the root run includes backend)
cd backend && python -m pytest -q                # 172 passed
cd frontend && npx vitest run                    # 212 passed (191 before + 21 audit2)
cd frontend && npx tsc --noEmit && npx eslint lib features/my-land   # clean
cd frontend && npm run build                     # ok
python scripts/fieldanalysis/fixture_backend.py --port 8000 & npx next start -p 3200 &
node frontend/e2e/field-analysis.e2e.mjs         # 6/6 (Chromium)
QA_NO_SHIM=1 node frontend/e2e/my-land.e2e.mjs   # 22/22 (Chromium)
python scripts/fieldanalysis/reviewer_cases.py --json docs/reports/fieldanalysis/audit2/reviewer_cases_after.json
python scripts/fieldanalysis/audit/run_audit.py  # 0 failures
python scripts/fieldanalysis/audit/monte_carlo.py      # 3/3 cases converged, 6.6 s
python scripts/fieldanalysis/audit/compare_strategies.py
python scripts/fieldanalysis/audit/perf.py       # needs the fixture backend
```

PR #11 reported 81 backend and 110 repo tests: the 110 included the 81 backend tests (the root run
collects `backend/tests`), so the comparable numbers are 172 and 201 now. WebKit/Safari and a
physical iPhone were **not** tested (container cannot download WebKit).

### 4. Status of each feature

| Feature | Status |
| --- | --- |
| Planner fixes and time convention v2 | locally tested (unit + API + fixture browser) |
| Frontend fixes | locally tested (vitest + Chromium e2e on fixtures) |
| Live providers with the new request (8 forecast days) | **unverified** (blocked in container) |
| Constrained scheduler | locally tested, experimental, disabled, not in UI |
| Monte Carlo, strategy comparison | offline synthetic analysis, illustrative only |
| Field accuracy | **not validated** |

### 5. Checks for the reviewer

1. `python scripts/fieldanalysis/reviewer_cases.py` and compare with `reviewer_cases_before_aec9887.json`.
2. `python scripts/fieldanalysis/audit/run_audit.py`: oracle imports nothing from `backend/`; confirm
   by reading `oracle.py`. Expect 0 failures, the round-and-carry hypothesis marked unsupported and the day-10 full-refill check passing.
3. `pytest backend/tests/test_fa_scheduler.py -k brute` — scheduler equals brute force on 30 instances.
4. Strategy table in `audit2/README.md` §3: check the wheat case (15 mm vs 60 mm, 4 vs 2 stress days if rain fails).
5. In the browser (fixture stack), set a weather gap (edit the fixture) and confirm the water section
   shows the missing dates and no amounts.

### 6. Known issues added

FA-13 (Example 38 day-10 gap explained by full-refill irrigation; closed), FA-14 (130 KB water-balance body), FA-15 (scheduler trusts
forecast rain), FA-16 (live providers not re-verified with the 8-day request). See KNOWN_ISSUES §4.

---

## Entry 2 — 2026-12-18, end of overnight session (release candidate, draft)

| | |
| --- | --- |
| Branch | `claude/project-thread-1o3852` |
| Base | `main` at `fa4476b` (PR #10 merge) |
| Tested commit | `4a65098` (all suites in §4 ran on this tree; later commits change docs only) |
| Draft PR | [#11](https://github.com/Suiunibraev/kg-energy-dashboard/pull/11) |
| Merged / deployed | **No.** Needs the owner's authorization. |

### 1. Summary

A farmer opens a saved field in My Land and taps **Analyze field**. After an explicit consent dialog,
the browser sends that field's boundary, a date window, a point rounded to 0.01° and the crop/soil
inputs to the DALA API. The API returns, as independent sections:

1. **Latest clear Sentinel-2 pass** with NDVI (10 m) and NDMI (20 m) as separate results, each with
   its own status, reason codes, area-weighted statistics, pixel support, and a pixel PNG layer.
2. **Same window in earlier seasons** (up to 6 years), common-mask change vs each year, Theil–Sen
   trend only with ≥ 5 seasons.
3. **Weather** (Open-Meteo, 60 past + 7 forecast days), own FAO-56 ET₀ alongside the provider's,
   30-day rainfall percentile against ERA5 1991–(Y−1).
4. **Soil** prior (ISRIC SoilGrids, 33 kPa and 10 kPa FC variants) or the user's own values.
5. **Root-zone water, next 7 days**: FAO-56 single-Kc balance with RAW/TAW, wet/intermediate/dry
   scenarios when today's soil water is unknown (no single prescription then), irrigation branches
   (none / user's plan / refill at RAW / rotation), volumes and hours only when efficiency and flow are
   given, and a ranked "what measurement would improve this most".

Any provider failing yields an explained "Unavailable" section; the rest still renders; the field
stays editable. Results are stored per field in IndexedDB (`dala-analysis`), hidden as stale when the
boundary, crop, planting date, soil, irrigation or model version change, and removed when the field or
its farm is deleted. Late responses after switching field are discarded (session tokens).

### 2. Per phase

**Phase 2 — satellite indices.** Files: `backend/app/fieldanalysis/{indices,zonal,satellite,png,geometry}.py`,
`providers/{sentinel,raster,http}.py`. Method: MATHEMATICS.md §15.1–15.3. Reproduce offline:
`cd backend && python -m pytest -q tests/test_fa_indices.py tests/test_fa_service.py tests/test_fa_audit.py`.
Reproduce live (needs network to the Earth Search S3 bucket, which the container has):
`python scripts/fieldanalysis/spatial_audit.py --fetch` (writes `docs/reports/fieldanalysis/spatial_audit.json`).

**Phase 3 — history.** Files: `history.py`, `stats.py`, `service.field_history`. Method §15.4.
Seasons with no archive items (e.g. 43TDH 2017 and 2022 in `sentinel-2-c1-l2a`) are reported as
`no_scene`, not skipped silently.

**Phase 4 — weather, drought, soil, water balance.** Files: `fao56.py`, `crops.py`, `waterbalance.py`,
`planner.py`, `weather.py`, `drought.py`, `soil.py`, `providers/openmeteo.py`. Method §15.5–15.10.

**API.** `backend/app/api/fields.py`: `POST /api/v1/fields/analysis/{observations,history,weather,soil,water-balance}`,
`GET /api/v1/fields/analysis/status`. Pydantic models forbid extra fields (names, ids are rejected),
256 KB body cap, `Cache-Control: no-store`, validation errors never echo input. Limits: area 100 m²–500 ha,
≤ 2000 vertices, Kyrgyzstan-region bbox (66–82 E, 36–46 N; catches lat/lon swaps), ≤ 120-day
window, ≤ 8 scenes, ≤ 6 history years, 2 concurrent analyses, 4 read workers, 400×400-pixel window cap,
timeouts and retries with backoff on 429/5xx, host allowlist. Public-data caches only (weather 3 h,
baseline 7 d, soil 30 d, keyed by rounded point); boundaries are never cached or logged.

**UI.** `frontend/lib/land/analysis/*` (contracts, payload, client, store, run, explain) and
`frontend/features/my-land/analysis/{AnalysisPanel,charts}.tsx`; button in `MyLandWorkspace.tsx`
FieldDetails; device notice updated in `parts.tsx`.

### 3. Equations, units, assumptions

See `docs/MATHEMATICS.md` §15 (complete list with equation numbers). Key assumptions to challenge:
- SoilGrids retention values are treated as fine-earth values and reduced by (1 − cfvo). Unverified.
- Root depth grows linearly to end of development; Kc single coefficient (no dual Kc, no evaporation
  layer); Kc mid/end adjusted with window-mean u₂ and RHmin.
- Runoff 0, capillary rise 0, new subsoil at field capacity unless the user changes them (API only).
- Rain and irrigation count early in the day; snow is not liquid input.
- Quality-gate thresholds (§15.3) are engineering choices backed by the gate-sensitivity sweep.

### 4. Commands run and results (this session, container, Linux, Python 3.11, Node 22)

| Suite | Command | Result |
| --- | --- | --- |
| Backend pytest | `cd backend && python -m pytest -q` | 81 passed (21 pre-existing + 60 new) |
| Repo pytest (core + backend) | `python -m pytest -q` (repo root) | 110 passed (needs `plotly`; World Bank host blocked → packaged fallback) |
| Frontend unit | `cd frontend && npm ci && npx vitest run` | 191 passed (178 pre-existing + 13 new) |
| Typecheck | `npx tsc --noEmit` | clean |
| Lint | `npm run lint` | clean |
| Build | `npm run build` | success |
| Analysis e2e (Chromium) | fixture backend :8000 + `next start -p 3200`, `node frontend/e2e/field-analysis.e2e.mjs` | 6/6 passed |
| Phase 1 e2e (Chromium) | `QA_NO_SHIM=1 node frontend/e2e/my-land.e2e.mjs` | 22/22 passed (regression incl. new device-notice text) |
| WebKit | `BROWSER=webkit …` | **not run**: WebKit binary download host blocked in the container |

Skipped: physical phone testing; Safari; live Open-Meteo/SoilGrids from the container (blocked; the
recorded fixtures were captured live through the owner's browser on 2026-12-18).

### 5. Validation evidence

`docs/reports/fieldanalysis/VALIDATION.md` (summary), `spatial_audit.json`, `gate_sensitivity.json/.svg`,
`uncertainty.json`. Headline numbers: Example 18 ET₀ 3.8803 vs 3.88; Example 38 ≤ 0.75 mm/day;
water-balance residual < 1e-6 mm on 3000 random sequences; independent spatial audit |Δmean| ≤ 2e-5;
own vs Open-Meteo ET₀ on 92 ERA5 days MAE 0.14 mm/day.

Component status:

| Component | Status |
| --- | --- |
| FAO-56 ET₀, Kc, balance | known-answer tested; not field-validated |
| Sentinel-2 discovery + COG reads | live-tested in container (S3 inventory path); STAC API path fixture-tested only (host blocked) |
| NDVI/NDMI stats + gates | live-tested on a real pinned scene + independent audit |
| History | live-tested (3 seasons); trend path unit-tested only (needs ≥ 5 seasons) |
| Open-Meteo weather/baseline | recorded-fixture tested; live only via owner's browser |
| SoilGrids | recorded-fixture tested; SoilGrids REST is labelled beta/paused by ISRIC |
| UI + privacy | unit + Chromium e2e with fixture backend |
| Deployed behaviour (Render/Vercel) | **untested** |

### 6. Independent checks for the reviewer (expected results)

1. `cd backend && python -m pytest -q tests/test_fa_fao56.py -k example18` → passes; print
   `et0_penman_monteith(...)` from the test inputs → 3.8803 mm/day.
2. By hand (test `test_synthetic_water_checks`): one layer θFC 0.30, θWP 0.15, Zr 0.6 m → TAW 90 mm;
   p 0.5 → RAW 45; D 60 → Ks (eq. 84) = (90−60)/(90−45) = 2/3. Day with D_start 35, rain 8, runoff 25 %,
   ET₀ 5, Kc 1 → RO 2, ETa 5, D_end 34.
3. Irrigation arithmetic: net 30 mm, η 0.75, 2 ha, 15 L/s → gross 40 mm, 800 m³, 14.81 h.
4. NDVI for ρ_red 0.10, ρ_nir 0.30 → 0.5. With DN: (3000, 4000) and offset −0.1, scale 1e-4 →
   ρ = 0.2, 0.3 → NDVI 0.2 (offset applied once).
5. Re-run `python scripts/fieldanalysis/uncertainty.py` (and with argument 4000) → same numbers as
   `uncertainty.json` (seed 20261218).
6. Run `python scripts/fieldanalysis/spatial_audit.py` (no `--fetch`, uses stored windows) → same JSON.
7. Privacy: in the e2e, the neighbour field's coordinates (74.70 E) and the note `SECRET-NOTE-123` never
   appear in any request body.
8. Verify the gate table (§15.3) against `zonal.py` constants.
9. Check the claim that the Open-Meteo forecast API returns no model run time (we show retrieval time).

### 7. Known issues and next steps

Known issues: `docs/KNOWN_ISSUES.md` §4 (field analysis). Most important:
- No field validation; pilot protocol proposed in VALIDATION.md §8.
- Winter wheat (the main Kyrgyz cereal) is refused: needs vernalisation/GDD staging.
- Only the tile covering most of the field is used per pass (no mosaicking across tile seams).
- History requests take ~30 s live; Vercel proxies external rewrites for up to 120 s
  (vercel.com/changelog/cdn-origin-timeout-increased-to-two-minutes) and Render allows long responses,
  but deployed timing is untested. A Render free instance also sleeps when idle (cold start).
- Open-Meteo's free API and the EOX basemap are for non-commercial use; a commercial launch needs paid
  terms.

Next steps: (1) owner review of this PR and a deployed preview check; (2) start the field pilot
(soil moisture + rain gauge) before trusting any irrigation number; (3) add winter wheat with GDD.

Tested commit: `4a65098`.

---

## Entry 1 — 2026-12-18 14:50 UTC (in progress; kept as history)

- **Branch:** `claude/project-thread-1o3852`. **Base:** `main` at `fa4476b` (PR #10 merge).
- **Baseline on the base commit:** backend pytest 21 passed; core pytest 29 passed (needs `plotly`
  installed; World Bank blocked in the container, packaged fallback used); frontend vitest 178 passed;
  typecheck and lint clean.
- **Done so far:** FAO-56 ET₀ engine (`backend/app/fieldanalysis/fao56.py`), crop coefficients
  (`crops.py`), root-zone balance and irrigation arithmetic (`waterbalance.py`), known-answer tests
  (`backend/tests/test_fa_fao56.py`, 13 passed).
- **Example 18 (Uccle):** ET₀ = 3.8803 mm/day from raw inputs (10 km/h at 10 m, n = 9.25 h) vs
  published 3.88. Every printed intermediate matches to its printed precision. Note: the published
  example writes N = 16.1 h but then divides by 16.3; the code uses the computed N (16.09 h) and still
  gets Rs = 22.07 as published.
- **Example 38:** daily balance reproduced from the published columns (Kc from column 11, so this
  checks the balance, not the coefficient engine). Largest end-of-day difference 0.75 mm (table
  rounds to whole mm). Drainage is computed before ET, as in the example's DP column.
- **Recorded fixtures** (fictional demo point 42.8 N 74.6 E, live responses captured on 2026-12-18
  through the owner's browser because the container cannot reach these hosts):
  Open-Meteo forecast, ERA5 archive Jun–Aug 2025, ERA5 17 Jul–15 Aug window 1991–2025, SoilGrids.
