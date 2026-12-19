# DALA review handoff (Claude → independent reviewer)

Shared progress record for the Phases 2–4 build. Newest entry first. Earlier entries are kept as
history. **Nothing here is field-validated.** All field geometries are fictional.

---

## Entry 12 (PR #16) — 2026-12-19, morning review findings 3 and 4 (evaluation part), and the combined table

| | |
| --- | --- |
| Branch | `claude/phase7-evaluation-1797630000` (PR #16), base PR #15 branch |
| Reviewed head | `c0cff2a` |
| Commits | `15f73fb` refresh on #15, `7f4b9ab` fix, `e79677d` refresh on corrected #15, this docs commit |
| Merged / deployed | **No.** Synthetic data only; no ground truth; no accuracy claim. |
| Report | `docs/reports/morning-review-2026-12-19/PR16.md` |

Cause of finding 3: eligibility counted records rather than matched pairs, so one unmatched snapshot marked real
turned a synthetic run into "evidence ready" with a FORECAST label, and a custom label replaced the data label.
Fix: synthetic and real inputs together raise `EvidenceError`; eligibility counts only matched, calibrated real
pairs (≥ 2 fields, ≥ 30 test pairs, ≥ 5 issue dates); the label always starts with what the data is; splits
report adequacy (training ≥ 30 pairs); metric groups with n < 10 report no value; leave-one-field-out needs ≥ 3 fields.

Cause of finding 4 (evaluation part): persistence and training used the latest corrected observation. Fix:
persistence uses versions known at issue time, training uses outcomes as known at `train_end`, scoring uses the
latest corrected outcome and records `outcome_version` / `outcome_history`; withdrawn participants are left out.

Tests: `backend/tests/test_evaluation_review3.py` (17; on `c0cff2a` the file fails to import `EvidenceError`).
Backend 321 passed after the merge. Reproduced: unmatched real copy → evidence ready True before, `EvidenceError`
after; correction changed 2 persistence values (23.4 → 102.0 mm) before, 0 after.

### Combined table, all six findings

| # | PR | Failing result (reviewed head) | Corrected result | Test path | Fix commit | Remaining risk |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | #12 | 25 mm recorded + 25 mm plan on 20 Jul: 34.72 h, `deliveryFeasible` true (`520090b`) | false; `pump_hours_exceed_one_day`, 9.5 mm more fits; to add 625 m³ / 17.36 h | `backend/tests/test_fa_review3.py`, `frontend/lib/land/analysis/__tests__/review3.test.ts` | `7bc930a`, `65bd555` | assumes recorded water used the same pump (`recorded_water_same_supply`); no field data |
| 2 | #12 | plan on 26 Jul after season end 22 Jul: dropped, single amount allowed | `excludedEvents` after_season_end; `comparisonComplete` false; single amount withheld | same as 1 | `7bc930a` | none known beyond FA-01 |
| 3 | #16 | one unmatched "real" snapshot: evidence ready true, FORECAST, scored (`c0cff2a`) | `EvidenceError`; real-only unmatched → 0 pairs, not evidence | `backend/tests/test_evaluation_review3.py` | `7f4b9ab` | thresholds are judgement calls; no ground truth |
| 4 | #15, #16 | correction in Oct 2026 changed past persistence 23.4 → 102.0 mm; no "as of" view (`3b256d8`, `c0cff2a`) | 0 persistence changes; `effective_observations(as_of)`; backdated corrections refused | `backend/tests/test_pilot_versions.py`, `backend/tests/test_evaluation_review3.py` | `e49e02b`, `7f4b9ab` | relies on honest `corrected_at` (1 h tolerance) |
| 5 | #13 | 501 empty farms sent in one request (cap 500 → 422) (`f9fa0e1`) | 500 + 1; lost response recovered; version-guarded, repeatable undo | `frontend/lib/land/sync/__tests__/migration.test.ts`, `backend/tests/test_land_sync.py` | `8a60ffd` | real identity provider and hosted DB untested; dialog English only |
| 6 | #14 | "1 2" → 12, "1 2,3 4" → 12.34, "1,234.56" refused (`ea8c59b`) | refused / refused / 1234.56; Kyrgyz shows commas | `frontend/lib/i18n/__tests__/numbers.test.ts`, `frontend/e2e/i18n.e2e.mjs` (6b) | `ed1d447`, `d8af844` | ru/ky wording not natively reviewed; WebKit and phones untested |

## Entry 7 — 2026-12-18, Phase 7 offline evaluation pipeline (no ground truth yet)

**Branch:** `claude/phase7-evaluation-1797630000`, cut from the Phase 8 branch (draft PR #15), which is cut from #12.

**Status:** IMPLEMENTED and TESTED on synthetic data only. **There is no real ground truth, so there is
no accuracy result for DALA.** No model is trained; nothing is farmer-facing.

### 1. What was built

| Item | Where | State |
| --- | --- | --- |
| Pair builder: target D_obs = f_obs × TAW, comparison-date rule, leads 1–7, persistence from information at issue time | `backend/app/evaluation/dataset.py` | implemented, tested |
| Dataset audit with an explicit "evidence ready" verdict (≥ 30 pairs, ≥ 2 real fields) | `dataset.py` | implemented, tested |
| Splits: temporal with purging, leave-one-field-out, sealed final period, integrity check, open-once seal | `splits.py` | implemented, tested |
| Baselines: persistence, climatology (training-only), frozen FAO-56 snapshot; 80 % residual intervals | `models.py` | implemented, tested |
| Metrics on common pairs: bias, MAE, RMSE by lead, coverage, MAE skill vs persistence | `metrics.py` | implemented, tested |
| Pipeline and CLI (audit, run, synthetic) | `pipeline.py`, `scripts/evaluation/evaluate.py` | implemented, smoke-tested |
| SYNTHETIC — NOT EVIDENCE pipeline test with a known injected error | `synthetic.py`, `docs/reports/evaluation/` | run |

### 2. Reproduce

```bash
cd backend && python -m pytest -q tests/test_evaluation.py    # 18 passed
cd backend && python -m pytest -q                             # 221 passed
python scripts/evaluation/evaluate.py synthetic --out docs/reports/evaluation/synthetic_pipeline_test.json
python scripts/evaluation/evaluate.py audit --store /path/to/pilot/store
```

### 3. Synthetic result (pipeline check only)

Injected forecaster bias 3 + 0.5·lead mm. Test-period bias 5.83 mm against 4.98 expected (≈1.9 SE, n = 156);
all-pairs excess +0.48 / −0.45 / +0.09 mm for seeds 7 / 8 / 9; coverage 0.73–0.81 vs 0.80 nominal.
Full table: `docs/reports/evaluation/README.md`.

### 4. What to check

1. Target definition (METHOD §2): is fractional depletion at one sensor depth × TAW a fair target, or
   should a multi-depth profile be required before scoring?
2. Comparison-date rule (12:00 local cut-off).
3. Purging and the open-once seal: any remaining path for test information into training?
4. Climatology from 2–3 fields will be weak; is it still a useful baseline?
5. The `evidence_ready` thresholds (30 pairs, 2 fields) are judgement calls, not derived.

### 5. Limits

P7-01 no ground truth; P7-02 point sensor vs root zone; P7-03 small-sample metrics; P7-04 public in-situ
data not searched; P7-05 the synthetic forecaster is not DALA.

## Entry 11 (PR #15) — 2026-12-19, morning review finding 4 (store part): what was known when

| | |
| --- | --- |
| Branch | `claude/phase8-pilot-1797620000` (PR #15), base PR #12 branch |
| Reviewed head | `3b256d8` (GitHub reported it unmergeable: doc conflicts with later #12 commits) |
| Commits | `3caf373` refresh on #12, `e49e02b` fix, `e796568` refresh on corrected #12, this docs commit |
| Merged / deployed | **No.** Preparation only; no grower contacted; no field data. |
| Report | `docs/reports/morning-review-2026-12-19/PR15.md` |

Cause of finding 4 in the store: `effective_observations()` returned only the latest corrected value with the
original `entered_at`, so a correction recorded in October 2026 looked as if it had been known in May 2025.

Fix: `observation_versions()` keeps every observation's version history (original available from `entered_at`,
each correction from `corrected_at`, retractions as versions). `effective_observations(as_of=t)` applies only
what was recorded by `t`. Corrections must be recorded when made (refused if > 1 h backdated or in the future)
and cannot follow a retraction. New `Withdrawal` record: blocks new records and removes the participant from
every evaluation view; `delete_participant` removes it too.

Tests: `backend/tests/test_pilot_versions.py` (8: correction before and after issue, delayed entry, altered
observation time, retraction, multiple corrections, backdating, withdrawal; all fail on `3b256d8`, where neither
`as_of` nor `Withdrawal` existed). Existing pilot tests 32 passed; dry run unchanged (28 steps, 13 refused).

---

## Entry 6 — 2026-12-18, Phase 8 pilot data capture (preparation only)

**Branch:** `claude/phase8-pilot-1797620000`, cut from the audit-2 fix branch `claude/fa-audit-fixes-1797608817` (draft PR #12).
Independent of Phase 5 (#13) and Phase 6 (#14). Entries 4 and 5 live on those branches; the numbering
is shared so the docs merge in order.

**Status:** IMPLEMENTED and locally TESTED (fictional data only). **This is NOT field validation.** No
grower has been contacted; no real observation exists; nothing here measures DALA's accuracy.

### 1. What was built

| Item | Where | State |
| --- | --- | --- |
| Record schema `dala.pilot.v1` (participant, field, observation, correction, snapshot) | `backend/app/pilot/records.py` | implemented, tested |
| Explicit unit conversion (mm/cm/in, ha/m²/sotka/acre, m³→mm, L/s×min→mm, vol%→m³/m³; gravimetric refused) | `backend/app/pilot/units.py` | implemented, tested |
| Prediction snapshot: frozen water-balance output + sha256 of the canonical request + engine version | `backend/app/pilot/snapshot.py` | implemented, tested |
| Append-only store: repeats, conflicts, consent gating, withdrawal, synthetic/real separation, late-entry and duplicate warnings, late-snapshot refusal, corrections, audit, export, deletion | `backend/app/pilot/store.py` | implemented, tested |
| Separate contacts file (0600), never exported | `ContactBook` in `store.py` | implemented, tested |
| CLI (add, audit, export, delete, snapshot) | `scripts/pilot/pilot.py` | implemented, smoke-tested |
| Synthetic dry run (28 steps) | `backend/app/pilot/dryrun.py`, `scripts/pilot/dry_run.py` | run; report `docs/reports/pilot/DRY_RUN.md` |
| Protocol, consent (English draft), data dictionary, area sheet, feedback questions | `docs/pilot/` | drafts; consent not reviewed; no ky/ru consent yet |

### 2. How to reproduce

```bash
cd backend && python -m pytest -q tests/test_pilot.py     # 31 passed
cd backend && python -m pytest -q                         # 203 passed (172 + 31)
python scripts/pilot/dry_run.py                           # 28 steps, 13 refused as intended
python scripts/pilot/pilot.py audit --store /tmp/emptystore
```

### 3. What to check (reviewer)

1. Snapshot ordering: `PilotStore.add` refuses a snapshot recorded >1 h after `issued_at` when
   soil-moisture outcomes dated after the issue day are already stored. Is that rule strict enough?
   (It does not look at rain/irrigation, which are inputs, not outcomes.)
2. Unit conversions in MATHEMATICS §17 (1 mm on 1 ha = 10 m³; 1 sotka = 100 m²; 1 acre = 0.40468564224 ha).
3. Location minimisation: 0.01° rounding (≈1.1 km N–S, ≈0.8 km E–W at 42° N). Is 1 km enough privacy
   for an isolated plot? (P8-04.)
4. Snapshot content: depletion from the "recorded" start, else "intermediate"; the no-additional-irrigation
   branch only. Phase 7 needs the same choice when scoring.
5. Consent text and protocol for ethics and clarity (owner and native-speaker review required).

### 3a. Self-review fix (math pass)

Irrigation depth now needs `depth_basis` (`gross` or `net`). Flow × time gives gross water, while the
water balance takes net depth; without the label a furrow field's irrigation could be overstated by
1/efficiency in any comparison. Test `test_irrigation_needs_gross_or_net_basis`; pilot tests 31 → 32.

### 4. Limits

- Consent is English only; Kyrgyz and Russian versions deliberately not drafted by machine (P8-02).
- The store is local files, single writer, no encryption at rest (P8-03); where it lives is an owner decision.
- No sensor has been chosen or bought; calibration rules are generic (P8-05).
- No farmer-facing change: the pilot tools are for the field team only.

## Entry 13 (PR #12) — 2026-12-19, deployment compatibility: v2 page with the v1 backend

| | |
| --- | --- |
| Branch | `claude/fa-audit-fixes-1797608817` (PR #12), base `main` `aec9887` |
| Reported by | independent reviewer: the new frontend rejects `dala.waterbalance.v1` with `invalid_response` |
| Commit | `2dd0ca4` fix, this docs commit |
| Merged / deployed | **No.** |

Reproduced: main's backend (`aec9887`, fixture providers, port 8001) called by this branch's `runAnalysis`:
observations, history, weather and soil `ok`; balance `error invalid_response` ("incomplete water balance
result"). Cause: v1 bodies have no `quality` block, which `checkBalance` requires.

Decision (D-FA-14): do not render v1. It lacks the per-day pump limit and excluded-event report fixed in this
PR, so showing it would bring the morning-review findings back. Instead:

- `checkBalance` checks `schema` first; anything but `dala.waterbalance.v2` → `service_version` with a plain
  explanation ("different version … try again later") plus the received and expected versions.
- `freshResult` never re-shows a stored balance of another version (stored v1 results were already
  invalidated by `ANALYSIS_MODEL_VERSION` 0.1.0 → 0.2.0).
- `/api/v1/fields/analysis/status` adds `waterBalanceSchema` so a rollout can be checked with one `curl`.
- Contract test: frontend `BALANCE_SCHEMA` and `WaterBalanceResponse.schema` equal backend `PLAN_SCHEMA`.

Verified (Chromium, fixture backends):

| Frontend | Backend | Result |
| --- | --- | --- |
| this branch | main v1 | field-analysis e2e 5/6: only check 2 (water balance content) fails, as intended; the section reads "Unavailable: The analysis service is on a different version from this page … (The analysis service answered with dala.waterbalance.v1; this page needs dala.waterbalance.v2.)" |
| main | this branch v2 | main's field-analysis e2e 6/6 |
| this branch | this branch | see the final integration entry (PR #16 branch) |

Tests: `frontend/lib/land/analysis/__tests__/audit2.test.ts` "response version" (4; uses a real v1 body from
main, trimmed, `__tests__/fixtures/waterbalance_v1_main.json`); one older test now sends a v2 body so it still
tests a malformed v2 shape. `backend/tests/test_schema_contract.py` (3). Backend 248 passed; vitest 224 passed.

Rollout steps: `docs/DEPLOYMENT.md` "Rolling out field analysis v2". Remaining risk: the Render build of
the new dependencies is unverified (FA-06); a stored result with the version error stays until the user
runs the analysis again.

## Entry 8 (PR #12) — 2026-12-19, morning review findings 1 and 2, plus the rounding review

| | |
| --- | --- |
| Branch | `claude/fa-audit-fixes-1797608817` (PR #12), base `main` at `aec9887` |
| Reviewed head | `520090b` |
| Commits | `7bc930a` daily limit + excluded events, `65bd555` round remaining capacity down, this docs commit |
| Merged / deployed | **No.** |
| Report | `docs/reports/morning-review-2026-12-19/PR12.md` |

**Finding 1 — daily pumping limit.** Reproduced on `520090b` with the reviewer's request
(`control(area_ha=2, efficiency=0.8, flow_l_s=10, irrigation_log={"2025-07-20": 25}, schedules={"your_plan": {"2025-07-20": 25}})`):
`your_plan` 50 mm net, 1,250 m³, 34.7222 h, `deliveryFeasible` true, no issues. Cause: `_delivery` checked the
additional event alone. Fix: the pump check is per calendar date on recorded + additional water (assumption
`recorded_water_same_supply` is reported); per-event caps stay per event; refill rules and the experimental
optimiser use what is left of the day; the brute-force check no longer calls `day_cap` (its own grid, then an
hours sum through `irrigation_amount`). Totals now carry `additional`, `recordedToday` and `total` amounts; the
table's volume and hours are "to add" only. After: `deliveryFeasible` false, issue
`pump_hours_exceed_one_day` with 34.72 h and 9.56 mm remaining; 9.55 and 9.56 mm fit, 9.57 and 25 mm do not;
the baseline shows 0 m³ to add while 625 m³ were applied.

**Finding 2 — water scheduled after the season.** Reproduced: season end 22 Jul, event 26 Jul, empty
`your_plan`, `singlePrescriptionAllowed` true. Fix: every submitted event that is not simulated is returned
in `excludedEvents` with `after_season_end` (with the season end) or `no_weather_for_date`; the branch has
`comparisonComplete: false`; the quality reason `scheduled_events_not_simulated` withholds the single amount;
the panel lists each excluded event. Nothing is simulated past the season.

**Rounding review.** The remaining capacity (9.56 mm) was displayed as 9.6 mm; entering 9.6 would fail. Shown
capacities now round down to 0.1 mm.

Tests: `backend/tests/test_fa_review3.py` (59; 32 failed on `520090b`), vitest
`lib/land/analysis/__tests__/review3.test.ts`. Unchanged after the fix: the 21 reviewer cases
(identical to `reviewer_cases_after.json`), math audit (15/15), strategy comparison (all values identical; only
timings differ), boundary matrix (0 invariant failures). The uncertainty run sets no flow, so it is unaffected.

---

## Entry 3c — 2026-12-18, boundary-case matrix

`scripts/fieldanalysis/audit/boundary_matrix.py` sends 343 water-balance requests through the API (no
network): an all-pairs design over 8 factors (3 crops × 6 season points × 3 calendars incl. 29 Feb 2028 and
the 2026→2027 year end × 4 soils × 5 initial states × 6 weather patterns × 4 water-access set-ups × 3 climates;
41 cases cover all 500 level pairs), 300 seeded random cases and 2 single-fault cases (unsupported crops).
Invariants: never 5xx; 0 ≤ D ≤ TAW; 0 ≤ Ks ≤ 1; ETa ≤ ETc; residual < 1e-6 mm; consecutive dates; single
prescription only when status is ok; no recommendation when history or projection is incomplete.

**Finding (FA-17, fixed here):** an implausible profile (θFC 0.150, θWP 0.149) was accepted with status ok
and daily refill amounts. Now flagged and the single amount is withheld (invariant I6). Before the fix the
matrix reports I6 failures; after it, 0 invariant failures. Outcomes: ok 74, out_of_season 82,
incomplete_history 18, partial_projection 19, 422 refusals 150 (initial date before planting 73, initial
depletion above TAW 75, unsupported crop 2). Output: `docs/reports/fieldanalysis/audit2/boundary_matrix.json`.
Tests: `test_implausible_soil_capacity_is_flagged_and_withholds_the_single_amount`, vitest
`implausible soil capacity is explained`. Backend 186 passed, vitest 214 passed, field-analysis e2e 6/6.

Not covered by the matrix: satellite statistics, live providers, regions other than through climate inputs
(the balance takes weather as input; region only matters through it).

---

## Entry 3b — 2026-12-18, mutation check (later the same night)

27 deliberate one-line bugs across field analysis, pilot capture, evaluation and the frontend were applied one
at a time in a disposable worktree with all five draft PRs merged locally. 18 of the first 24 were caught.
Of the 6 survivors, 2 were equivalent mutants (no behaviour change) and 4 were real test gaps (percentile ties,
Theil–Sen with an outlier, the five-season history request, and the evaluation bias sign in PR #16). Replacing
one equivalent mutant with a non-equivalent one exposed a fifth gap (cloud-buffer classes). New tests: `backend/tests/test_fa_mutation_gaps.py` (13), one vitest in `audit2.test.ts`.
Every non-equivalent mutation tried is now detected. Report: `docs/reports/fieldanalysis/audit2/MUTATION.md`.

---

## Entry 3 — 2026-12-18, audit 2 fixes (milestone 1 of the eight-hour assignment)

| | |
| --- | --- |
| Branch | `claude/fa-audit-fixes-1797608817` |
| Base | `main` at `aec9887` (PR #11 merge). No dependency on other open work. |
| Commits | `1c01495` planner/soil/sensitivity, `5058198` frontend, this commit (scheduler, audit, docs) |
| Merged / deployed | **No.** Needs the owner's authorization. |
| Evidence | `docs/reports/fieldanalysis/audit2/` (README.md + JSON outputs) |

### 1. What changed

- **Time convention v2** (D-FA-09): local Bishkek days; the current depletion is the state at the
  start of today; today is the first, partial, projected day; the projection is today + 7 future
  days (8 rows). The initial observation describes the start of its date and must not be after today.
  Rows before the start are discarded. Kc climate adjustment uses a trailing mean (≤ 30 days) from the
  start to each day, so future wind or humidity can no longer change past states.
- **Completeness is a status, not a footnote**: `incomplete_history` (no current state, no branches,
  last reliable date given), `partial_projection` (branches up to the first gap, coverage reported,
  single amount withheld), `ok`. `quality` lists missing dates.
- **Validation instead of silent repair**: soil profile must be continuous from 0 with no overlap,
  gap or repeat (1e-6 m); theta below WP or > 0.65 refused; theta readings paired and sorted with
  their layers; initial depletion must be within 0..TAW at its date; root depth may not decrease;
  schedules must be inside today..horizon, finite, ≤ 300 mm and not use reserved names; recorded
  irrigation may not be in the future; rain-fed fields cannot carry irrigation.
- **Delivery feasibility** reported separately from stress feasibility (per-event cap, rotation days,
  ≤ 24 pump hours per day).
- **Rain-aware refill benchmark** next to the original greedy rule, with "if forecast rain fails".
- **Sensitivity** can no longer break a valid base result; variants that are impossible for their own
  soil are skipped with reasons; output is `{status, ranked, skipped, parameterization}`.
- **Root growth across a layer boundary** integrates each layer's slice (40 mm, not 30).
- **API**: blocking work runs in the thread pool (`run_in_threadpool`).
- **Frontend**: > 500 ha refused (no clamp); 2 m wind passed; plan and log dropped for rain-fed;
  hash includes land class and irrigation; same-date waterings summed, contradictory rain refused;
  Bishkek dates, strict ISO parsing, window ≤ 120 days, history window inside the chosen window;
  zero requests after cancel; satellite and water chains in parallel; malformed bodies become section
  errors; partial results shown as sections arrive; storage read/write/remove failures explained;
  a clear during an in-flight write removes the late record.
- **Experimental constrained scheduler** (off by default, server flag + request flag), exact on its
  grid, brute-force verified. Not shown in the UI.
- **Independent oracle**, 10k Monte Carlo, strategy comparison and local performance measurement.

### 2. Requirement → code → test → evidence

| Reviewer case | Code | Test | Evidence |
| --- | --- | --- | --- |
| A: null rain / missing day / null ET0 in forecast | `planner.plan` history + projection loops | `test_fa_audit2.py::test_history_gap_withholds_current_state`, `test_projection_gap_at_every_position` | `reviewer_cases_after.json` missing_jul19, null_rain_jul19, null_et0_jul23 |
| A: future wind / humidity rewrite past | `planner._climate_means` (trailing) | `test_future_weather_cannot_rewrite_current_state`, `test_adding_future_rows_never_changes_history` | future_wind/humidity: changed false |
| A: future initial date; old initialisation | `plan` validation, history completeness | `test_future_initial_date_rejected_and_today_allowed`, `test_old_observation_without_weather_is_incomplete_not_silent` | future_init_date rejected; old_init_small incomplete_history |
| A: rotation events empty | `_refill_rule` events + reconciliation assert | `test_rotation_branch_events_reconcile_with_rows` | rotation_events sum = applied |
| A: reserved schedule name; rain-fed with schedule | `plan` validation | `test_reserved_names_rejected`, `test_rain_fed_contradictions_rejected` | rejected |
| 1 Sensitivity breaks base result | `planner.sensitivity`, API try/except | `test_sensitivity_never_breaks_and_respects_variant_capacity`, `test_api_sensitivity_on_and_off_keeps_base` | sensitivity_breaks_base: base kept |
| 2 Layer overlap / gap / repeat | `waterbalance.validate_profile` | `test_layer_overlap_gap_and_duplicate_rejected` | layer_overlap rejected |
| 3 Layer order with theta | `depletion_from_theta` pairs + sorts | `test_theta_pairs_follow_their_layers` | 152.5 both orders |
| 4 Root growth across a boundary | `capacity_between` in `simulate` | `test_root_growth_across_layer_boundary` | 40.0 mm |
| 5 Theta below WP; root decrease | `depletion_from_theta`, `simulate` | `test_theta_below_wilting_point_rejected_not_clipped`, `test_root_decrease_and_too_small_max_rejected` | rejected |
| 6 Old initialisation | history completeness | `test_old_observation_without_weather_is_incomplete_not_silent` | incomplete_history |
| 7 Contradictory schedules and caps; 1736 h | schedule validation, `_delivery` | `test_schedule_domain_amounts_and_delivery_limits` | event_outside rejected; hours 1736.1 |
| 8 Refill + rain same day | `_refill_rule(rain_aware=True)` | `test_refill_benchmark_and_rain_aware_variant` | 147.33 → 107.33 mm, same end state, no drainage |
| 9 Lost applications | `payload.sumByDate`, `rainByDate` | `audit2.test.ts` lost applications | vitest |
| 10 600 ha; u2; rain-fed candidate; hash | `payload.waterBalanceRequest`, `inputsHash` | `audit2.test.ts` area, wind, stale settings | vitest |
| 11 Calendar (Jan 10 2027, year-long window, Feb 29, 01:30 Bishkek, 7 future days) | `run.ts` date helpers, `FORECAST_DAYS = 8` | `audit2.test.ts` calendar and horizon | vitest; e2e forecastDays = 8 |
| 12 Cancellation, soil `{}`, IndexedDB failures | `run.ts` halt/sec/check*, `AnalysisPanel` storage handling | `audit2.test.ts` cancellation; e2e 6/6 | vitest, e2e |
| Five-season trend reachable | `HISTORY_YEARS_BACK = 5` (+ current = 6) | `run.ts` constant | — |
| Async endpoints blocking | `fields._run` thread pool | `perf.py` | `perf.json` |

### 3. Commands and results (this tree)

```
python -m pytest -q                              # repo root: 201 passed (backend 172 + core 29; the root run includes backend)
cd backend && python -m pytest -q                # 172 passed
cd frontend && npx vitest run                    # 212 passed (191 before + 21 audit2)
cd frontend && npx tsc --noEmit && npx eslint lib features/my-land   # clean
cd frontend && npm run build                     # ok
python scripts/fieldanalysis/fixture_backend.py --port 8000 & npx next start -p 3200 &
node frontend/e2e/field-analysis.e2e.mjs         # 6/6 (Chromium)
QA_NO_SHIM=1 node frontend/e2e/my-land.e2e.mjs   # 22/22 (Chromium)
python scripts/fieldanalysis/reviewer_cases.py --json docs/reports/fieldanalysis/audit2/reviewer_cases_after.json
python scripts/fieldanalysis/audit/run_audit.py  # 0 failures
python scripts/fieldanalysis/audit/monte_carlo.py      # 3/3 cases converged, 6.6 s
python scripts/fieldanalysis/audit/compare_strategies.py
python scripts/fieldanalysis/audit/perf.py       # needs the fixture backend
```

PR #11 reported 81 backend and 110 repo tests: the 110 included the 81 backend tests (the root run
collects `backend/tests`), so the comparable numbers are 172 and 201 now. WebKit/Safari and a
physical iPhone were **not** tested (container cannot download WebKit).

### 4. Status of each feature

| Feature | Status |
| --- | --- |
| Planner fixes and time convention v2 | locally tested (unit + API + fixture browser) |
| Frontend fixes | locally tested (vitest + Chromium e2e on fixtures) |
| Live providers with the new request (8 forecast days) | **unverified** (blocked in container) |
| Constrained scheduler | locally tested, experimental, disabled, not in UI |
| Monte Carlo, strategy comparison | offline synthetic analysis, illustrative only |
| Field accuracy | **not validated** |

### 5. Checks for the reviewer

1. `python scripts/fieldanalysis/reviewer_cases.py` and compare with `reviewer_cases_before_aec9887.json`.
2. `python scripts/fieldanalysis/audit/run_audit.py`: oracle imports nothing from `backend/`; confirm
   by reading `oracle.py`. Expect 0 failures, the round-and-carry hypothesis marked unsupported and the day-10 full-refill check passing.
3. `pytest backend/tests/test_fa_scheduler.py -k brute` — scheduler equals brute force on 30 instances.
4. Strategy table in `audit2/README.md` §3: check the wheat case (15 mm vs 60 mm, 4 vs 2 stress days if rain fails).
5. In the browser (fixture stack), set a weather gap (edit the fixture) and confirm the water section
   shows the missing dates and no amounts.

### 6. Known issues added

FA-13 (Example 38 day-10 gap explained by full-refill irrigation; closed), FA-14 (130 KB water-balance body), FA-15 (scheduler trusts
forecast rain), FA-16 (live providers not re-verified with the 8-day request). See KNOWN_ISSUES §4.

---

## Entry 2 — 2026-12-18, end of overnight session (release candidate, draft)

| | |
| --- | --- |
| Branch | `claude/project-thread-1o3852` |
| Base | `main` at `fa4476b` (PR #10 merge) |
| Tested commit | `4a65098` (all suites in §4 ran on this tree; later commits change docs only) |
| Draft PR | [#11](https://github.com/Suiunibraev/kg-energy-dashboard/pull/11) |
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

Tested commit: `4a65098`.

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
