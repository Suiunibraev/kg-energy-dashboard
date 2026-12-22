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
   written after its outcomes). **Since 2026-12-22:** a snapshot read from a file saved on the web page carries
   `frozen_at`; a reading taken by then is skipped as `measured_before_freeze` and counted, because a soil core is
   entered long after it is taken and the store cannot see it when the snapshot is written. A core dried outside
   100–110 °C or under 24 h, or with more water than pore space by over 0.03 m³/m³, is skipped as `core_not_reliable`. Anything replayed later is run with `--hindcast`, labelled HINDCAST, and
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
10. **The forecast's scenario must still hold (2026-12-20, P7-11).** The frozen DALA prediction is the
    no-additional-irrigation branch. A reading is not an outcome of a forecast if an irrigation record for the
    field, with a positive depth, ends after `issued_at` and starts at or before the reading's `observed_at`;
    it is skipped as `irrigation_after_issue` and counted. The latest effective version of the irrigation
    record decides (a retracted event excludes nothing; a re-dated one uses its corrected start, and its end
    moves by the same amount, keeping the recorded duration). An event without an end time is treated as
    instantaneous at its start. Water applied before `issued_at` that the forecast could not have known (no
    version of the record available by `issued_at`, or the version then available had a different start) is
    skipped as `irrigation_unknown_at_issue`, with no time limit, because unseen water changes the state the
    forecast started from. **Since 2026-12-20 (P7-13)** "could have known" is read from the forecast's own
    request when it carries `irrigationLog`: an event before `issued_at`, on a local date inside the simulated
    period with no positive log entry on that date is skipped as `irrigation_not_in_forecast_inputs`. The
    simulated period follows the planner (for winter wheat not before recorded flowering, or spring growth after a winter rest): for a recorded state it starts at the start of `initialDate` (or of
    `today` when no date was given); otherwise at the earlier of the first weather day and `today`, not before
    `plantingDate` unless a stage override shifts the season; with no weather days listed, no lower bound.
    Log dates are parsed as the planner parses them. **Since the review of #31:** depths are compared too. On
    each logged local date inside the simulated period, the store's net depth (current versions, summed; a
    gross record times the request's `efficiency`) must lie within max(5 mm, 20 % of the logged value) of the
    log's, or the reading is skipped as `irrigation_depth_differs_from_forecast_inputs`; a gross record with no
    `efficiency` in the request cannot be compared and is skipped as `irrigation_depth_unverifiable`. A request
    with **no** `irrigationLog` says nothing about what the forecast knew: a reading after any recorded water
    (inside the simulated period) is skipped as `irrigation_log_missing_from_inputs`, and the store-time rule
    `irrigation_unknown_at_issue` above is no longer used (CLAUDE.md known mistake 14). An event whose depth changed after issue by more than max(5 mm, 20 % of the depth known at
    issue) is skipped as `irrigation_corrected_after_issue` (a judgement, D-P7-08); this includes a change to
    0 mm or a retraction, and, with a log, a record first written after issue compared with its first version. The audit reports
    `irrigation_observations` and `irrigation_log_dates_without_record` (logged water with no store record,
    counted, not skipped). Irrigation rows count in the
    synthetic/real check, so a synthetic event cannot remove a real pair.
    The same rule removes the pair for every model, so persistence and climatology are compared on the same
    dry-down pairs. Pairs after irrigation are lost, not rescored; a hindcast replay with the recorded
    irrigation is a possible later addition, labelled HINDCAST.

## 4. Models compared

| Name | Prediction |
| --- | --- |
| persistence | latest known fractional depletion × TAW(date), if the reading is at most 240 hours old at issue time (elapsed time, inclusive; 240 h 0 min 1 s is refused) |
| climatology | training mean fractional depletion within ±15 days of the day of year (≥ 3 points, else overall training mean) × TAW(date) |
| dala_fao56 | the frozen FAO-56 no-additional-irrigation prediction for the date |

All models are scored on the **same** pairs (those where every model has a value); dropped pairs are counted.

### 4.1 Three separate verdicts (2026-12-19)

| Verdict | Where | Computed from | Meaning |
| --- | --- | --- | --- |
| Input eligibility | `audit.evidence_ready` | matched, calibrated real pairs (fields, pairs, issue dates) | the records could support a comparison; says nothing about whether one succeeded |
| Split adequacy | `splits[i].comparison`, `splits[i].adequate` | training pairs and fields, plus the **compared** test rows (common set) | whether this split's comparison is large enough |
| Metric availability | `…overall.insufficient`, `by_lead[L].insufficient` | rows in that group (n ≥ 10) | whether a single descriptive number is reported |

`comparison.status` for the test rows of a split (thresholds unchanged, applied after dropping rows that lack
a prediction from any model):

| Compared rows | Issue dates among them | Status |
| --- | --- | --- |
| < 10 | any | `insufficient_data` (no metric exists) |
| 10–29, or < 5 dates | — | `descriptive_only` |
| ≥ 30 | ≥ 5 | `eligible` |

**Late retractions (2026-12-22).** A retracted forecast is not scored. If any was retracted after a later moisture reading
of its field existed, no comparison, the final period included, is better than `descriptive_only`, the input audit is not
ready, and `because` and `result` say so: dropping forecasts whose outcome is known can improve a score. `retractions`
in the report lists every id, field, reason and time.

The report's own `comparison.status` is the temporal split's status, lowered to `descriptive_only` if the input
audit is not ready or any split is inadequate. `result` is "scored" only when it is `eligible`; "not scored:
insufficient data: …" when nothing could be compared. The label loses "— NOT EVIDENCE" only in the `eligible`
case and never for synthetic data. No other baseline is substituted when persistence is missing. An opened
final period gets the same verdict as `final_comparison`. Raw split sizes (`test_pairs`, `pairs_in_test`) and
`dropped_because` (per model) stay in the report for diagnostics.

## 5. Metrics

bias = mean(pred − obs) (positive = predicted drier than measured), MAE, RMSE, by lead and overall;
MAE skill vs persistence = 1 − MAE/MAE_persistence; 80 % empirical interval from training residual
quantiles (type 7) per lead (pooled if < 10 residuals), with observed coverage on test. Negative or
null results are reported as they come.

## 6. What a result will and will not mean

With 2–3 pilot fields over one season, the result describes those fields only. It cannot be called
national accuracy. Sensor calibration error enters D_obs directly (MATHEMATICS §17).
