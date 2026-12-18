# Field analysis validation report (Phases 2–4)

Date: 2026-12-18. Branch `claude/project-thread-1o3852`, engine `dala-fa-0.1.0`.
Scope: what was checked, against what, with which result. **No field validation has been done.**
Nothing here shows that DALA's numbers match soil moisture, crop condition or water needs on a real
Kyrgyz farm. All geometries are fictional (demo point 42.8 N 74.6 E, open land in the Chuy valley).

Labels used below: **known-answer** (published example), **independent** (second implementation),
**recorded** (real provider response saved as a fixture), **live** (real provider reached during the
session), **synthetic** (fictional data built to have a known answer).

## 1. FAO-56 (known-answer)

| Check | Result | Tolerance | Test |
| --- | --- | --- | --- |
| Example 18 ET₀ (Uccle, 6 July) | 3.8803 vs 3.88 mm/day | ±0.05 | `test_fa_fao56.py::test_example18_*` |
| Example 18 intermediates (u₂, P, Δ, γ, es, ea, Ra, Rs, Rso, Rns, Rnl, Rn) | all match printed precision | printed digits | same |
| Example 38 daily balance (from published columns) | max \|ΔD_end\| 0.75 mm (day 10), DP day 1 16.6 vs 17 | 0.8 mm | `test_example38_*` |
| Eq. 62 Kc_mid climate adjustment, Table 22 p adjustment | match hand calculation | 1e-9 | `test_fa_fao56.py` |

Note: Example 18 prints N = 16.1 h but divides by 16.3; DALA uses computed N (16.09 h) and still
reproduces Rs = 22.07.

## 2. Water balance stress (synthetic)

3000 seeded random sequences (`test_fa_stress.py`, seed fixed): residual of
D_end = D_start − (P − RO) − I − CR + ETa + DP below 1e-6 mm every day; 0 ≤ D ≤ TAW; Ks in [0, 1];
ETa ≤ ETc. Monotonic responses on 300 further random cases: +10 mm rain on one day never makes any
later day drier, +2 mm ET₀ never makes any later day wetter. 12 tests pass.

## 3. Sentinel-2 pipeline

- **Live read (container, 2026-12-18):** real COGs for tile 43TDH read through windowed HTTP range
  requests from `e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com` (the STAC API host is
  blocked in the container, so the S3 inventory fallback was used). 7.27 ha demo polygon, July 2025:
  17 items found, 16 after de-duplication; NDVI ≈ 0.19–0.20, NDMI ≈ −0.07 to −0.09 (bare/sparse land);
  about 2 s per scene; 6-pass observation call 10 s; 3-season history 30 s; peak RSS 168 MB.
- **Archive gaps (live):** `sentinel-2-c1-l2a` has no 43TDH items in 2017 or 2022 and only a few
  in 2018 (July). History reports these seasons as `no_scene` with a reason.
- **Spatial audit (independent, pinned real scene):** `spatial_audit.json`. Scene
  S2A_T43TDH_20250705T055255_L2A, windows pinned with multihash checksums and stored under
  `backend/tests/fixtures/fieldanalysis/audit/`. Second implementation with 20×20 supersampling and
  scipy dilation. Production minus independent: |Δmean| ≤ 2e-5, median/P10/P90/min/max identical,
  |Δvalid-area fraction| ≤ 1e-4, pixel counts within 3 (supersampling edge effect).
  - tiny 0.06 ha plot → NDVI `mixed_edge_pixels`, NDMI `no_interior_pixels` (correctly refused);
  - narrow irregular 1.1 ha → shown; half-pixel-shift means 0.266–0.268;
  - large 48 ha → shown; shift means 0.254.
- **Gate sensitivity (real window):** `gate_sensitivity.json/.svg`, 25 random squares per size, seed
  20261218. P90 shift spread 0.054 (15 m), 0.070 (20 m), 0.064 (30 m), 0.037 (50 m), 0.019 (100 m),
  0.012 (200 m), 0.005 (300 m). Supports the 0.05 gate and the interior-area gate.
- **Synthetic scenes** (`test_fa_service.py`): ramp field with known mean, clouds with edge buffer,
  nodata edges, water/snow flags, coordinate swap rejection, de-duplication of reprocessed items.

## 4. Weather, ET₀ comparison, drought (recorded)

- Own daily ET₀ vs Open-Meteo `et0_fao_evapotranspiration` on 92 recorded ERA5 days (Jun–Aug 2025):
  mean difference −0.11, MAE 0.14, max 0.40 mm/day. Expected order of magnitude for daily vs hourly
  computation. Test bound: |mean| < 0.6, MAE < 0.8.
- 30-day rainfall percentile on the recorded 1991–2025 ERA5 window: computed in
  `test_drought_baseline_from_recorded_era5_window` against a hand count.
- ERA5 at the demo point shows light rain on most summer days (likely drizzle bias of reanalysis);
  rain-gauge data would be needed to check this. Listed in KNOWN_ISSUES.

## 5. Uncertainty (synthetic parameters, recorded weather)

`uncertainty.json`, seed 20261218: 1000 vs 4000 draws agree (day-7 depletion P50 130 vs 131 mm,
P90 194 vs 197 mm), so 1000 draws are enough for display. Fractions are scenario spreads, not
probabilities. Sensitivity ranking: starting soil water > root depth ≈ field capacity ≈ ET₀/Kc > rain.

## 6. Privacy (browser + API tests)

- `frontend/lib/land/analysis/__tests__/analysis.test.ts` (13): payload contains geometry and dates
  only; no names, notes, ids, farm; weather/soil point rounded to 0.01°; another field's coordinates
  never appear; a late response after switching field is discarded.
- `frontend/e2e/field-analysis.e2e.mjs` (6 checks, Chromium): declining consent sends nothing; an
  accepted run sends only the analysed field; the neighbour field and the note text never leave;
  results persist and are hidden when inputs change; deleting the field removes the stored analysis;
  a full API outage leaves the field usable.
- Backend: validation errors do not echo coordinates or names; logs checked for coordinates in the
  outage test.

## 7. What is not validated

- Soil-water estimates vs measured soil moisture (no probe data).
- Irrigation volumes vs measured canal deliveries.
- NDVI/NDMI vs crop condition on the ground.
- SoilGrids values vs lab texture or retention tests at any Kyrgyz field.
- Open-Meteo forecast skill in Kyrgyz valleys.
- Any WebKit/Safari behaviour (WebKit binary download blocked in the container).

## 8. Proposed pilot protocol (planned, not started)

For 3–5 volunteer fields of maize or potato in Chuy oblast, one season:
1. Record boundary, planting date, irrigation dates and depths (farmer log), and inflow at the field
   head if a flume or bucket timing is possible.
2. Weekly soil moisture at 20 and 50 cm (gravimetric samples or a calibrated probe), plus one texture
   sample per field at the start.
3. A tipping-bucket or manual rain gauge at the field.
4. Compare: DALA depletion vs measured (FC − θ) × depth; report bias and MAE per field; compare
   NDVI timing with farmer-reported stages.
5. Success criteria to agree before starting (example: depletion MAE < 25 mm over the season).
Farmer quotes or numbers must only come from these records.
