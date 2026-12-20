---
name: dala-math
description: Check a DALA formula or numerical result for definitions, units, assumptions, boundary behaviour and agreement with an independent reference value. Use for FAO-56 evapotranspiration, the root-zone water balance, irrigation volume, efficiency and pump-hour arithmetic, geodesic area, satellite index statistics, or any change to docs/MATHEMATICS.md or backend/app/fieldanalysis.
---

# DALA mathematics check

Shared rules: [docs/SKILLS.md](../../../docs/SKILLS.md). Numerical correctness and field accuracy are separate claims; this skill only establishes the first.

## Inputs

- The formula, function or result in question, and the commit.
- The reference: a published worked example, a hand calculation, or an independent implementation. The code under test must not produce its own expected answer.

## Steps

1. **Define** every variable with its unit and find its section in `docs/MATHEMATICS.md`. A formula with an undefined symbol or unit is a finding.
2. **Units**: follow each quantity through the code. Check conversions happen exactly once. Efficiency is a fraction in (0, 1], never a percentage. 1 mm over 1 ha = 10 m³. 1 L/s = 3.6 m³/h.
3. **Reference values** (run, do not recall):
   - FAO-56 worked examples and their tolerances: `cd backend && python -m pytest -q tests/test_fa_fao56.py` (Example 18 ET₀, Example 38 daily balance; tolerances are stated in the tests and in `docs/MATHEMATICS.md` §15).
   - Independent oracle and invariants: `python scripts/fieldanalysis/audit/run_audit.py`, `python scripts/fieldanalysis/audit/boundary_matrix.py`, `python scripts/fieldanalysis/reviewer_cases.py`.
   - Irrigation arithmetic, independent of the engine: `python scripts/dala/irrigation_check.py --net-mm 10 --area-ha 1 --efficiency 0.8 --flow-m3h 10` must give 100 m³ net, 125 m³ gross and 12.5 h.
4. **Conservation**: for the root-zone balance, D_end = D_start − (P − RO) − I − CR + ETa + DP must hold each day within `MASS_BALANCE_TOLERANCE_MM`, and 0 ≤ D ≤ TAW (`backend/tests/test_fa_stress.py`).
5. **Feasibility**: pump hours are summed per calendar date over recorded plus additional water. More than the hours available on that date is infeasible and must be reported so. Example: 125 m³ gross at 1 L/s needs 34.72 h, so `python scripts/dala/irrigation_check.py --net-mm 10 --area-ha 1 --efficiency 0.8 --flow-ls 1` exits 1.
6. **Boundaries**: zero, negative, missing (unavailable is not zero), extreme and out-of-season inputs; near-zero soil capacity (θFC − θWP < 0.02).
7. **Tolerance**: every comparison uses a tolerance with a stated reason (table rounding, floating point). Keep full precision until display.
8. If code or documentation disagree with the reference, report it. Change product maths only when the task includes it; then add the reference case as a test first.

## Evidence required

For each check: formula and source, inputs with units, expected value and where it came from, computed value, difference, tolerance and its reason, commit SHA.

## Stop when

Each formula in scope has at least one independent reference check and its boundary cases, or no independent reference exists (say so; do not substitute the implementation for one).

## Result format

| Quantity | Formula and source | Inputs (units) | Reference | Computed | Difference | Tolerance | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |

Then: unit or definition gaps, infeasible cases found, and one line stating what was **not** shown (field accuracy, live data).
