# Verification

*Record of the version 2 rebuild (PR #7, 2026-12-18), kept as written.* The test counts below are those of
that day: the backend suite then held only `test_api.py`. For current suites, commands and results see
`docs/TESTING.md`; for what was observed on production see `docs/DEPLOYMENT.md`. On 2026-12-20
`backend/tests/test_api.py` still has 21 tests and `tests/` 29, and both pass; the whole backend suite is
now 409 passed and 1 skipped.

## Numbers

`backend/tests/test_api.py` (21 tests) runs offline against the packaged data and checks that
the API returns exactly what the legacy app computes with the same functions:

- Security Index score, label, reserve margin and the four component scores for all three scenarios
- Scenario comparison table (index and net balance)
- 18-month dry-year forecast values
- Home indicators: domestic coverage, net imports, growing-season anomaly, dry-season streak
- Flow anomalies, growing-season classification (±20%), carry-over correlation and n
- Regional totals and per-capita values
- Error handling (unknown scenario → 422, unknown export → 404, PDF disabled on fallback → 503)
- CSV exports for all five datasets

The existing 29 tests for the shared core (`tests/`) still pass.

```bash
cd backend && python -m pytest -q      # 21 passed
python -m pytest -q tests              # 29 passed (from the repo root)
```

With live data on 18 Dec 2026 the API reported: growing season 2026 −32% vs the 1997–2024
average (8 below-average seasons in a row), November 2026 Naryn flow −17% vs usual, 82% of 2025
electricity made at home, 3.5 TWh net imports, and a Security Index of 39/100 (High Risk) for
December 2026 to November 2027. These come from the same functions as the legacy Home page.

## Frontend

- `npm run lint`, `npx tsc --noEmit` and `npm run build` pass.
- Checked in headless Chromium (software WebGL) at 1440 × 900 and 390 × 844: hero, each story
  chapter, Overview, Analytics, Water & Agriculture, Electricity (all tabs) and Methodology.
- View switching measured in the browser: a headline metric travels from the hero strip to its
  Overview position over the 0.95 s Flip transition.
- Known: in software rendering the frame rate is low, so camera easing looks slower than on real
  hardware. Real-GPU performance has not been profiled yet.
