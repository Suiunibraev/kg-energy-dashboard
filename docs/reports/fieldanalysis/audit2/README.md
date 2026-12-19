# Audit 2 — reviewer cases, independent math, uncertainty and scheduler (2026-12-18)

Branch `claude/fa-audit-fixes-1797608817`, base `main` at `aec9887` (PR #11 merge).
Everything here ran in the development container (Linux, Python 3.13.18, Node 22.23.5) on
fixture or synthetic data. **Nothing here is field validation.**

| File | Produced by | What it shows |
| --- | --- | --- |
| `reviewer_cases_before_aec9887.json` | `scripts/fieldanalysis/reviewer_cases.py` on `aec9887` | every reviewer planner case reproduced before the fix |
| `reviewer_cases_after.json` | same script after the fix | each case rejected, flagged or corrected |
| `math_audit.json` | `scripts/fieldanalysis/audit/run_audit.py` | oracle vs published FAO-56 values and vs the engine |
| `monte_carlo.json` | `scripts/fieldanalysis/audit/monte_carlo.py` | 10 000 draws × 3 seeds × 3 cases, nested checkpoints |
| `strategies.json` | `scripts/fieldanalysis/audit/compare_strategies.py` | six irrigation strategies from the same start state |
| `perf.json` | `scripts/fieldanalysis/audit/perf.py` against the local fixture backend | latency, payload size, event-loop responsiveness |

## 1. Independent oracle (`scripts/fieldanalysis/audit/oracle.py`)

Written from the FAO-56 text with the standard library only. It imports nothing from `backend/`.
Tolerances were fixed in `run_audit.py` before comparisons: engine vs oracle 1e-9 mm; published
values half of their last printed digit; Example 38 table 1 mm.

| Check | Result |
| --- | --- |
| Example 18 intermediates P, γ, es, ea, Δ, Ra, u₂ | all within half the last printed digit |
| Example 18 ET₀, oracle from raw inputs | 3.88026 mm/day vs published 3.88 |
| Example 18 ET₀, engine given the oracle's Rs | 3.88026, difference < 1e-15 |
| Example 38, exact oracle vs printed table | differences −0.505 … +0.749 mm, no trend over days 1–9 (slope reported in JSON) |
| Example 38, engine vs oracle | 0.0 mm |
| 3000 seeded random sequences (1–3 layers, root growth, subsoil fraction 0/0.5/1, runoff, capillary rise, heavy rain) | worst |ΔD_end| 2.8e-14 mm, worst residual 2.1e-14 mm |
| Kc curve (eq. 66) all crops, every day incl. out of season | identical |
| p adjustment (Table 22), Kc_mid (eq. 62) | identical |
| 30 mm net, 75 %, 2 ha, 15 L/s | 40 mm gross, 800 m³, 14.815 h (oracle = engine) |
| Reviewer's 25 mm, 80 %, 2 ha, 0.1 L/s | 1736.1 h |

**Correction to Entry 2.** Entry 2 attributed the 0.75 mm Example 38 gap to table rounding. The
audit tested the stronger hypothesis "the table rounds D to whole mm each day and carries it"; that
does **not** reproduce the table (days 2, 3, 5, 6 differ by 1 mm). Reading the example again
(https://www.fao.org/4/x0490e/x0490e0e.htm, Example 38, read 2026-12-18) resolved the largest gap:
the day-10 irrigation "refills the root zone" (DP 0), so the applied depth is the day-9 depletion
(27.46 mm), printed as 27. With that, every day is within 0.505 mm of the printed whole-mm value,
which is display rounding of values the table carries with unprinted precision. The gap does not
accumulate. The table's initial Dr is printed as 23 mm (78 × 0.3 = 23.4); day 1's 40 mm irrigation
makes the start value irrelevant after day 1.

**Drainage order.** Running ET before inputs instead of after changed the first RAW crossing day in
0.8 % of 2000 random 8-day cases (informational).

**Dual Kc.** Not implemented: soil-evaporation inputs (TEW, REW, few) are not available per field;
the single-Kc model is kept (D-FA-05 stands).

## 2. Monte Carlo (illustrative, not calibrated)

Ranges stated in `monte_carlo.py` before running: FC 0.22–0.36; WP = FC × 0.40–0.60 (joint);
root depth ±20 %; ET₀·Kc ×0.85–1.15 (triangular); projected rain ×0.5–1.5 on the same days;
start depletion 0–1.2 × control RAW. Weather trajectories are scaled as a whole, preserving their
daily shape. No draws are rejected. Convergence criterion: |P50(10k) − P50(4k)| < 0.01 and share
change < 0.01 for every seed, seed spread at 10k < 0.02.

| Case | P50 end depletion / RAW (seeds 1,2,3) | Share crossing RAW in 8 days | Top inputs (Spearman) | Converged |
| --- | --- | --- | --- | --- |
| maize mid-season, dry week | 1.293, 1.298, 1.304 | 0.735–0.741 | start depletion, FC, WP ratio | yes |
| potato, shallow roots | 2.151–2.157 | 1.00 | FC, start depletion, WP ratio | yes |
| spring wheat, 30 mm forecast rain | 0.728–0.740 | 0.304–0.310 | start depletion, FC, WP ratio | yes |

Threshold reversal: for the maize case, starting 0.1 % below the start depletion that just avoids a
crossing, lowering field capacity by 5 % turns "no shortage within 7 days" into "short on day 7".
The starting soil water and field capacity dominate every case, which supports asking growers for
a soil-water reading and a texture test before trusting any single answer.

## 3. Constrained scheduler (`backend/app/fieldanalysis/scheduler.py`, experimental, off)

Minimises gross water on a grid of event sizes (default 5 mm) subject to Ks = 1 every day, canal
access days, per-event cap, ≤ 24 pump hours a day and a terminal requirement
`D_end ≤ min(max(D0, ETc_last), RAW_last)`. Exact on its grid by a Pareto dynamic programme (the
one-day map is monotone on the feasible set); verified against brute-force enumeration on 30 seeded
random instances (`test_fa_scheduler.py`). Status values: `optimal_on_grid`, `infeasible`,
`unknown` (limits), `not_run`. It needs `experimentalOptimizer: true` in the request **and**
`DALA_EXPERIMENTAL_OPTIMIZER=1` on the server; the UI never asks for it.

Strategy comparison (`strategies.json`, control soil FC 0.30 / WP 0.15, efficiency 0.7, 2 ha,
15 L/s, cap 60 mm):

- Where every rule is stress-free, greedy refill to field capacity uses up to 4× the water of the
  scheduler (spring wheat starting at RAW: 60 mm vs 15 mm).
- The scheduler's saving comes from trusting forecast rain: if that rain fails, its plan has 4
  stress days against 2 for greedy refill. It is therefore **not** recommended to growers; any
  future use must show the "if the rain fails" line beside it.
- Greedy refill sometimes ends drier than the terminal requirement (maize starting at RAW ends at
  90 mm vs 87.7 allowed); the scheduler then uses 5 mm more to meet it. Comparisons therefore report
  end depletion and storage drawdown, not water alone.

## 4. Performance (local fixture backend, not the deployed stack)

| Request | n | p50 | p95 | Body |
| --- | --- | --- | --- | --- |
| water balance, sensitivity on | 30 | 47 ms | 52 ms | 132 KB |
| water balance, sensitivity off | 30 | 9 ms | 12 ms | 130 KB |
| weather (fixture provider) | 30 | 2.7 ms | 4.0 ms | 24 KB |

`/status` p50 0.9 ms idle and 116 ms (max 262 ms) while 8 water balances ran in parallel; the
thread pool keeps the event loop free and the remaining delay is CPU contention. Backend RSS with
fixtures loaded: 223 MB. The 130 KB water-balance body (replay rows for three scenarios) is large
for a slow mobile link (KNOWN_ISSUES FA-14).
