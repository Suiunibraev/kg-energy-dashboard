# Evaluation reports

## Real data

None. No pilot has been run (see `docs/evaluation/METHOD.md` §1). `evaluate.py audit` on any existing
store reports `ground_truth_available: false`.

## SYNTHETIC — NOT EVIDENCE: pipeline test

`synthetic_pipeline_test.json`, reproduce with `python scripts/evaluation/evaluate.py synthetic --out …`.

Three fictional fields, seasons May–Sep 2025 and 2026, readings every 3 days, snapshots every 4 days.
The "dala_fao56" slot holds a **synthetic forecaster** = truth + (3 + 0.5·lead) mm + N(0, 4 mm);
sensor noise 4 mm. So the numbers below test the pipeline, not DALA. Train: outcomes before
2026-01-01; test: 2026-01-01 → 2026-08-01; final period (99 pairs) sealed and not looked at.

| Split | Model | n | Bias (mm) | MAE (mm) | RMSE (mm) | 80 % coverage |
| --- | --- | --- | --- | --- | --- | --- |
| temporal | persistence | 156 | −2.18 | 24.41 | 27.59 | 0.74 |
| temporal | climatology | 156 | −1.47 | 15.97 | 18.76 | 0.78 |
| temporal | synthetic forecaster | 156 | 5.83 | 6.56 | 7.92 | 0.78 |

Leave-one-field-out (52 test pairs each): synthetic-forecaster bias 6.35, 5.22, 5.92 mm.

**Recovery check.** Expected test bias = 3 + 0.5 × mean lead (3.97) = 4.98 mm; observed 5.83 mm
(difference 0.85 mm ≈ 1.9 standard errors at n = 156). Over all 522 pairs the excess over the injected
bias is +0.48 mm (seed 7), −0.45 mm (seed 8), +0.09 mm (seed 9). Expected RMSE by lead 6.65 → 8.62 mm;
observed 6.91 → 10.06 mm (≈ 21–24 pairs per lead). Coverage 0.73–0.81 against nominal 0.80.
The pipeline recovers the error that was put in, within sampling noise.
