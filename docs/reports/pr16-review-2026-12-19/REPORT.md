# PR #16 independent review, second round (2026-12-19)

Reviewed head `5377419` (base: PR #15 at `626ba0d`). All inputs generated in memory; where the synthetic flag
is false it only exercises the code path for real observations. No farm data, no accuracy evidence.

## 1. Readiness verdict counted rows that were never compared

Probe: 2 fictional fields, 16 training and 16 test issue dates, one next-day outcome each; prediction 55 mm,
observed (0.30 − 0.20)/(0.30 − 0.10) × 100 = 50 mm, so MAE 5 mm. Issuing every 12 days leaves the last
reading 11 days old, so persistence is missing and every row is dropped from the common comparison.

| Compared test rows of 32 | `5377419` | After fix |
| --- | --- | --- |
| 0 | "scored", adequate, MAE null | "not scored: insufficient data: …", `insufficient_data`, not adequate |
| 9 | "scored", adequate, MAE null | same as 0 |
| 10 | "scored", adequate, MAE 5.0 | "scored, but NOT evidence: …", `descriptive_only`, MAE 5.0 |
| 29 | "scored", adequate, MAE 5.0 | same as 10 |
| 30 | "scored", adequate, MAE 5.0 | "scored", `eligible`, MAE 5.0 |
| 32 | "scored", adequate, MAE 5.0 | "scored", `eligible`, MAE 5.0 |
| 4-day control (32 of 32) | "scored", MAE 5.0 | unchanged |
| synthetic flag, 0 compared | "scored, but NOT evidence: all data is synthetic…" | "not scored: insufficient data: all data is synthetic…" |

Cause: `_adequacy` used `len(split.test)` and its issue dates; `evaluate_models` then scored only rows where
every model predicts. Fix: one common set drives the scored rows and the verdict (`pipeline._comparison`);
training requirements stay separate; thresholds unchanged (10 for a metric, 30 pairs and 5 issue dates for
eligibility). Each split reports `pairs_dropped` and `dropped_because` per model. The label is upgraded from
"— NOT EVIDENCE" only when the comparison is eligible, so a passing input audit no longer reads as a
successful comparison; the CLI `audit` output carries a note saying so.

Also covered: 64 raw test pairs with only 4 issue dates surviving (16 compared → `descriptive_only`); a
held-out field with no baseline (that split `insufficient_data`, report not "scored"); final-period verdict
on fixtures (`final_comparison`), never on real data.

## 2. Ten-day limit admitted readings up to 263 hours old

| Reading age at issue | `5377419` | After fix |
| --- | --- | --- |
| 239 h, 240 h | used | used |
| 240 h + 1 s, 241 h, 263 h | **used** | refused |
| 264 h | refused | refused |

Cause: `(issued − observed).days <= 10` compares the whole-day part. Fix: `issued − observed <=
timedelta(days=10)`. Same instants written with UTC, −11:00 and +14:00 offsets give the same answer. A
reading entered after issue time is still not used. No test helper duplicated the old rule.

## Tests

`backend/tests/test_evaluation_review4.py`: 20 tests; on `5377419`, 16 failed and 4 passed (239 h, 240 h,
264 h and the entered-after-issue case, which were already right).

| Command | Before | After |
| --- | --- | --- |
| `cd backend && python -m pytest -q tests/test_evaluation_review4.py` | 16 failed, 4 passed | 20 passed |
| `… tests/test_evaluation.py tests/test_evaluation_review3.py tests/test_pilot.py tests/test_pilot_versions.py` (+ review4) | — | 96 passed |
| `cd backend && python -m pytest -q` | 339 passed | 359 passed |
| `python scripts/evaluation/evaluate.py synthetic --out docs/reports/evaluation/synthetic_pipeline_test.json` | — | no existing value changed; 21 new keys (`comparison`, `pairs_dropped`, `dropped_because`, `issue_dates_common`, `fields_common`); 522 pairs with persistence before and after (no synthetic baseline was 240–264 h old) |
| `python scripts/pilot/dry_run.py` | 28 steps, 13 refused | unchanged |

Not rerun: frontend unit and browser suites (no frontend file changed; the frontend is identical to `main`).
No sealed final period was opened on real data; none exists.

## Remaining risk

Thresholds are still judgement calls (P7-08). The split-level status describes size only; a synthetic run can
have `eligible` splits while the report itself is `descriptive_only` and labelled SYNTHETIC — NOT EVIDENCE.
