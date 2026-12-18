# Overnight report — 2026-12-18 (audit 2 fixes and Phases 5–8)

Nothing is merged or deployed. main is unchanged at `aec9887`. All five PRs are drafts assigned to Suiun.

## 1. Pull requests and dependencies

| PR | Branch | Base | Depends on | Readiness |
| --- | --- | --- | --- | --- |
| #12 audit-2 fixes | `claude/fa-audit-fixes-1797608817` | main | — | ready for review; locally tested; live providers unverified |
| #13 Phase 5 accounts | `claude/phase5-accounts-1797610894` | #12 | #12 (history only) | development only; off by default; not deployable (no IdP, no hosted DB) |
| #14 Phase 6 languages + a11y | `claude/phase6-i18n-1797612127` | #12 | #12 | ready for review; ru/ky need native review |
| #15 Phase 8 pilot capture | `claude/phase8-pilot-1797620000` | #12 | #12 | preparation only; consent needs owner + native review |
| #16 Phase 7 evaluation | `claude/phase7-evaluation-1797630000` | #15 | #15 → #12 | pipeline only; no ground truth |

Merge order if approved: #12 → #13 / #14 / #15 (any order) → #16. Docs conflict only in appended
sections (CHANGELOG, HANDOFF, REVIEW_HANDOFF, TESTING, DECISIONS, KNOWN_ISSUES, MATHEMATICS): keep both sides.

## 2. Final integration check (all five heads merged locally, not pushed)

Heads tested together: #12 `8b7f5c1` (later commits on #12 add only docs and the stress script), #13 `f9fa0e1`, #14 `ea8c59b`, #15 `3b256d8`, #16 `b9dcba9`.

| Suite | Result |
| --- | --- |
| Backend pytest (incl. PostGIS policy tests on local PostgreSQL 16) | 250 passed |
| Frontend vitest | 254 passed, 2 skipped |
| tsc, eslint, next build | clean |
| e2e my-land / field-analysis / i18n | 22/22, 6/6, 11/11 |
| axe-core scan, 24 states | 0 violations (first run: 8 serious/critical, fixed on #14) |
| Boundary-case matrix (343 API cases) | 0 invariant failures |
| Pilot dry run; synthetic evaluation | 28 steps / 13 refused as intended; injected bias recovered |

## 3. Requirement → code → test → evidence

| Requirement (brief) | Code | Test | Evidence | Status |
| --- | --- | --- | --- | --- |
| Fix every reviewer case | `backend/app/fieldanalysis/planner.py`, `waterbalance.py`, `frontend/lib/land/analysis/*` | `test_fa_audit2.py`, `audit2.test.ts` | REVIEW_HANDOFF Entry 3 §2, `docs/reports/fieldanalysis/audit2/` | locally tested |
| Independent math audit | `scripts/fieldanalysis/audit/oracle.py` (no production imports) | oracle vs engine | audit2 README | locally tested |
| Monte Carlo 10k | `scripts/fieldanalysis/audit/` | run | audit2 JSON | synthetic, illustrative |
| Constrained scheduler, off by default | `scheduler.py` + env + request flag | `test_fa_audit2.py` | Entry 3 | locally tested, disabled |
| Phase 5 accounts | `backend/app/land/`, `lib/land/sync/` | `test_land_sync.py` (13), `migration.test.ts`, `oidc.test.ts` | Entry 4 | locally tested; not deployable |
| Phase 6 ky/ru/en | `frontend/lib/i18n/` | `i18n.test.ts` (29), `i18n.e2e.mjs` (11) | Entry 5, `docs/screenshots/phase6/` | locally tested; translations draft |
| Accessibility | `SiteNav.tsx`, analysis panel | `a11y.e2e.mjs` | Entry 5a | locally tested (automated only) |
| Mobile | responsive layouts | i18n e2e 8, 11; field-analysis e2e 6 | screenshots | locally tested (Chromium emulation only) |
| Performance | data saver, lazy chunks | i18n e2e 6, 10; my-land e2e 19 | e2e output | locally tested |
| Phase 8 pilot workflow and data capture | `backend/app/pilot/`, `docs/pilot/` | `test_pilot.py` (32), dry run | Entry 6, `docs/reports/pilot/DRY_RUN.md` | fixture-only (synthetic) |
| Phase 7 evaluation pipeline | `backend/app/evaluation/` | `test_evaluation.py` (18) | Entry 7, `docs/reports/evaluation/` | fixture-only (synthetic); no ground truth |

## 4. Self-review passes and early-finish work

| Pass | Scope | Findings | Action |
| --- | --- | --- | --- |
| 1. Math wrong | units, target, metrics, quantiles, splits | Irrigation depth had no gross/net label; flow × time is gross but the balance takes net (error up to 1/efficiency). Quantile checked against numpy on 500 random cases (equal to 1e-12). Synthetic recovery of an injected bias within sampling noise. | `depth_basis` required (#15, D-P8-06) |
| 2. User failure | field team CLI, grower UI, screen-reader users | Two date inputs without names; hint text below 4.5 : 1; header names not matching visible text. Decimal parsing refuses ambiguous "1.234,5" and ",5" (safe refusal; minor friction). | fixed on #14; ",5" noted |
| 3. Regression | all five branches merged together | No test failures; main untouched; no Streamlit files changed. Phase 6 screenshots predate the contrast change (hint text slightly lighter now). | none needed |
| Extra: mutation check | 27 one-line bugs in a disposable copy | 5 real test gaps (percentile ties, Theil–Sen outlier, cloud buffer classes, five-season request, bias sign); 2 equivalent mutants | tests added (#12, #16); `docs/reports/fieldanalysis/audit2/MUTATION.md` |
| Extra: stress sequence | 30 seeded analyze/cancel/close/switch/double-submit/reload steps with random server delays (`frontend/e2e/stress.e2e.mjs`, #12) | none: no wrong-field result, no duplicate run, nothing left running, heap 17.5 → 21.1 MB | — |
| Extra: boundary matrix | 8 factors, all level pairs + 300 random | A profile with θFC − θWP ≈ 0.001 (typing error) gave status ok and daily refill amounts | flagged, single amount withheld (FA-17, #12; translated on #14) |

## 5. Not verified

Live Sentinel/Open-Meteo/SoilGrids with the new 8-day request (FA-16, hosts blocked here; no device
connected tonight); Safari/WebKit; real phones; screen readers; a real identity provider; any field data.
