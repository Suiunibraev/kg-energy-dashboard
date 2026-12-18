# Phase 7 evaluation method — `dala-eval-0.1.0`

**Status:** pipeline IMPLEMENTED and TESTED on synthetic data. **No real ground truth exists**, so no
accuracy figure for DALA exists. Nothing here is farmer-facing, and no machine-learning model is
trained or shown to growers (brief: "No farmer-facing ML").

Code: `backend/app/evaluation/` · tests: `backend/tests/test_evaluation.py` · CLI:
`scripts/evaluation/evaluate.py`.

## 1. Data audit (current state, 2026-12-18)

| Source | Exists? |
| --- | --- |
| Pilot store with real participants | No. Phase 8 tools are ready (PR #15) but no session has been held. |
| Real soil-moisture readings | None. |
| Real prediction snapshots | None. |
| Public in-situ soil-moisture data for Kyrgyz fields | Not searched in this session. The International Soil Moisture Network is a candidate to check for a hindcast (KNOWN_ISSUES P7-04). |

`evaluate.py audit --store DIR` prints the same audit for any store; `evidence_ready` stays false until
there are ≥ 30 matched pairs from ≥ 2 real fields.

## 2. Target

Root-zone depletion D (mm) at the end of the comparison date, leads 1–7 days after the issue date.

    f_obs = (θ_FC − θ_obs) / (θ_FC − θ_WP)      θ_FC, θ_WP of the snapshot's soil layer at the sensor depth
    D_obs = f_obs × TAW(date)                     TAW from the snapshot for that date

For a uniform profile this is (θ_FC − θ_obs)·Z_r·1000. It assumes the sensor represents the whole root
zone (P7-02) and uses the snapshot's own soil values, so it tests the water-balance dynamics, not the
soil prior. A reading before 12:00 Asia/Bishkek is compared with the previous day's end-of-day value;
a later reading with the same day's. Uncalibrated readings are excluded unless `--include-uncalibrated`.

## 3. Leakage rules

1. **Issue time ≠ outcome time.** A pair needs `observed_at > issued_at` and lead 1–7 (lead 0, the
   partly observed issue day, is skipped and counted).
2. **Forecast vs hindcast.** Snapshots from the pilot store are forecasts (the store refuses a snapshot
   written after its outcomes). Anything replayed later is run with `--hindcast`, labelled HINDCAST, and
   never pooled with forecasts (integrity check).
3. **Information at issue time.** Persistence uses only readings observed *and entered* by `issued_at`.
4. **Temporal split with purging.** Train = outcome before `train_end`; test = issued ≥ `train_end`
   and outcome before `final_start`; pairs straddling a boundary are dropped.
5. **Grouping.** No snapshot or observation appears in two partitions.
6. **Held-out locations.** Leave-one-field-out on top of the temporal split.
7. **Training-only preprocessing.** Climatology tables and interval quantiles are fitted on training
   pairs only (a test proves test outcomes do not change them).
8. **Untouched final period.** Sealed by default; `--open-final --seal FILE` opens it once per
   configuration; a different configuration afterwards is refused.
9. **Synthetic and real never mixed.**

## 4. Models compared

| Name | Prediction |
| --- | --- |
| persistence | latest known fractional depletion × TAW(date), if ≤ 10 days old |
| climatology | training mean fractional depletion within ±15 days of the day of year (≥ 3 points, else overall training mean) × TAW(date) |
| dala_fao56 | the frozen FAO-56 no-additional-irrigation prediction for the date |

All models are scored on the **same** pairs (those where every model has a value); dropped pairs are counted.

## 5. Metrics

bias = mean(pred − obs) (positive = predicted drier than measured), MAE, RMSE, by lead and overall;
MAE skill vs persistence = 1 − MAE/MAE_persistence; 80 % empirical interval from training residual
quantiles (type 7) per lead (pooled if < 10 residuals), with observed coverage on test. Negative or
null results are reported as they come.

## 6. What a result will and will not mean

With 2–3 pilot fields over one season, the result describes those fields only. It cannot be called
national accuracy. Sensor calibration error enters D_obs directly (MATHEMATICS §17).
