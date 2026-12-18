# DALA review handoff (Claude → independent reviewer)

Shared progress record for the Phases 2–4 build. Newest entry first. Earlier entries are kept as
history. Nothing here is field-validated.

## Entry 1 — 2026-12-18 14:50 UTC (in progress)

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

The full handoff replaces this entry at the end of the session.
