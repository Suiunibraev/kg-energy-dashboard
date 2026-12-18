# DALA review handoff (Claude → independent reviewer)

Shared progress record for the Phases 2–4 build. Newest entry first. Earlier entries are kept as
history. **Nothing here is field-validated.** All field geometries are fictional.

---

## Entry 2 — 2026-12-18, end of overnight session (release candidate, draft)

| | |
| --- | --- |
| Branch | `claude/project-thread-1o3852` |
| Base | `main` at `fa4476b` (PR #10 merge) |
| Tested commit | see "Tested commit" line in §7 (the commit that adds this entry contains only docs on top of it) |
| Draft PR | linked from the PR list on GitHub (`Suiunibraev/kg-energy-dashboard`, head `claude/project-thread-1o3852`) |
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

Tested commit: recorded in the PR description and in §4 of `docs/TESTING.md` (field analysis).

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
