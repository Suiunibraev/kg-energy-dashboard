# Mutation check — 2026-12-18

Purpose: check that the tests would notice a real one-line bug. Each mutation was applied alone to a
disposable worktree (all five draft PRs merged locally, never pushed), the full backend suite (`pytest -x`) or
vitest (`--bail 1`) was run, and the file was restored. Production code in the PRs never contained a mutation;
`git status` in the worktree showed only the copied test files afterwards.

Runner: `/tmp/mutate.py` (not committed; the table below is its full output).

## First run: 24 mutations, 18 detected

| # | Mutation | File | Detected by |
| --- | --- | --- | --- |
| 1 | FAO-56 ET0 aerodynamic constant 900→90 | `backend/app/fieldanalysis/fao56.py` | tests/test_fa_fao56.py:24: AssertionError |
| 2 | FAO-56 wind term 0.34→0.24 | `backend/app/fieldanalysis/fao56.py` | tests/test_fa_fao56.py:24: AssertionError |
| 3 | Rnl Kelvin 273.16→263.16 | `backend/app/fieldanalysis/fao56.py` | tests/test_fa_fao56.py:24: AssertionError |
| 4 | TAW m→mm factor 1000→100 | `backend/app/fieldanalysis/waterbalance.py` | FAILED tests/test_fa_audit2.py::test_control_hand_value - app.fieldanalysis.f... |
| 5 | Ks threshold <= raw → < 0.9 raw | `backend/app/fieldanalysis/waterbalance.py` | **not detected** |
| 6 | p adjustment 0.04→0.4 | `backend/app/fieldanalysis/crops.py` | tests/test_fa_audit2.py:39: AssertionError |
| 7 | Kc climate adjust sign of RH term | `backend/app/fieldanalysis/crops.py` | tests/test_fa_fao56.py:153: AssertionError |
| 8 | Normalized difference a-b → b-a | `backend/app/fieldanalysis/indices.py` | tests/test_fa_indices.py:16: AssertionError |
| 9 | SCL: keep cloud class 8 as valid | `backend/app/fieldanalysis/indices.py` | **not detected** |
| 10 | Percentile <= → < | `backend/app/fieldanalysis/drought.py` | **not detected** |
| 11 | Theil-Sen median → mean | `backend/app/fieldanalysis/stats.py` | **not detected** |
| 12 | Pilot: inch 25.4→2.54 | `backend/app/pilot/units.py` | E       AssertionError: assert (2.54 == 25.4) |
| 13 | Pilot: sotka 0.01→0.001 | `backend/app/pilot/units.py` | tests/test_pilot.py:73: AssertionError |
| 14 | Pilot: 1 mm on 1 ha = 10 m3 → 100 | `backend/app/pilot/units.py` | tests/test_pilot.py:74: AssertionError |
| 15 | Pilot: late-entry warning 3→30 days | `backend/app/pilot/store.py` | tests/test_pilot.py:49: AssertionError |
| 16 | Eval: noon cut-off 12→11 | `backend/app/evaluation/dataset.py` | E       AssertionError: assert datetime.date(2026, 6, 5) == datetime.date(2026, 6, 4) |
| 17 | Eval: persistence uses entered_at after issue | `backend/app/evaluation/dataset.py` | tests/test_evaluation.py:75: AssertionError |
| 18 | Eval: no purge (straddlers to train) | `backend/app/evaluation/splits.py` | tests/test_evaluation.py:101: AssertionError |
| 19 | Eval: bias sign obs−pred | `backend/app/evaluation/metrics.py` | **not detected** |
| 20 | Eval: interval residual sign | `backend/app/evaluation/models.py` | tests/test_evaluation.py:216: AssertionError |
| 21 | Area m²→ha 1e4→1e3 | `frontend/lib/land/geometry.ts` | × 100 m × 100 m geodesic square ≈ 1.0000 ha with 400 m perimeter 13ms |
| 22 | Forecast horizon 8→7 days | `frontend/lib/land/analysis/run.ts` | × asks for today plus seven complete future days 10ms |
| 23 | History 5→4 seasons | `frontend/lib/land/analysis/run.ts` | **not detected** |
| 24 | Decimal comma not parsed | `frontend/lib/i18n/core.ts` | × parses a decimal comma or point, rejects junk 7ms |

## Follow-up

| Survivor | Diagnosis | New test | Re-run |
| --- | --- | --- | --- |
| Ks threshold `<= raw` → `<= 0.9 raw` | **Equivalent mutant**: between 0.9 RAW and RAW the linear formula gives > 1 and is clipped to 1.0, so behaviour is identical. Replaced by a non-equivalent mutant (denominator `taw − raw` → `taw`). | `test_ks_is_one_up_to_raw_and_linear_to_taw` | denominator mutant detected (also by `test_fa_fao56.py:93`) |
| SCL class 8 counted as valid | **Equivalent mutant**: class 8 is also in the cloud set, which removes it. Replaced by "class 8 dropped from the cloud set", which only changes the buffer around clouds; that was not detected either. | `test_cloud_classes_are_never_valid_and_buffer_their_neighbours` (class list written in the test, not read from the code) | detected |
| Percentile `<=` → `<` | Ties were never tested. | `test_percentile_counts_ties_as_at_or_below` | detected |
| Theil–Sen median → mean | No test with an outlier. | `test_theil_sen_resists_an_outlier_and_median_is_a_median` | detected |
| Evaluation bias sign | Tests checked bias = 0 or relative values only. | `test_bias_is_prediction_minus_observation` (PR #16) | detected |
| History seasons 5 → 4 | Only the constant was documented. | vitest `asks for five earlier seasons so a six-season trend is possible` | detected |

Result: every non-equivalent mutation tried is now detected. Two equivalent mutants are recorded as such.
This is a sample of 27 mutations, not exhaustive mutation testing.
