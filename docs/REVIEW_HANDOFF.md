# DALA review handoff (Claude → independent reviewer)

Shared progress record, one entry per piece of work, begun with the Phases 2–4 build. Newer entries are
towards the top, but entries of pull requests that were open at the same time were placed apart on
purpose, so read the dates. Earlier entries are kept as history: their "draft" and "not merged" lines
describe the day they were written (all pull requests up to #17 have merged). The reviewer is a separate
fresh Claude thread (`docs/TARGET_ENVIRONMENT.md` §1.1); before 2026-12-20 it was ChatGPT.
**Nothing here is field-validated.** All field geometries are fictional.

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
