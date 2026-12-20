# Engineering tooling: skills, verification of the setup, browser test in CI (2026-12-19)

Draft PR #17, branch `claude/project-thread-9p7m0n`, base `main` `863d15a`. Tooling only: no product
code changed. Written for the independent reviewer. Everything below was observed on the commits
named; nothing is estimated. Self-review by the authoring model is labelled as such.

## 1. Baseline (before any change)

| Item | Observed (2026-12-19 08:44–08:50 UTC) | Source |
| --- | --- | --- |
| Repository | `Suiunibraev/kg-energy-dashboard`, default branch `main`, public | GitHub REST API through `gh api` |
| `main` | `863d15a` (merge of #14) | `git fetch` and the API agree |
| Working tree | clean, on `main` at `863d15a`; branch created from it | `git status` |
| #15 | draft, base `main` @ `863d15a`, head `626ba0d` | API |
| #16 | draft, base `claude/phase8-pilot-1797620000` @ `626ba0d`, head `5377419` at 08:44; **moved to `4f9944d` during this session** (another session pushed) | API |
| `CLAUDE.md` | not on `main`; arrives with #15. Not added here, to avoid a duplicate | `git show` |
| CI before | two jobs on pull requests and pushes to `main`: `backend` (Python 3.12, `backend` pytest, root pytest) and `frontend` (Node 22, `npm ci`, vitest, eslint, `tsc --noEmit`, build). No browser test | `.github/workflows/ci.yml` |
| Manual only before | all five `frontend/e2e/*.e2e.mjs` suites; maths audit scripts | `docs/TESTING.md` |
| Playwright before | not in `frontend/package.json`; suites tried the project package, then fell back to `/opt/node-tools` (absent on a clean runner) | source |

Baseline results on `863d15a` in the container (Python 3.13.18, Node 22.23.5): backend pytest 248
passed, 1 skipped; root pytest 29 passed; vitest 288 passed, 3 skipped; eslint clean; `tsc` clean;
build succeeded. CI on `main` uses Python 3.12; the container's Python differs, so CI is the
authority for 3.12.

## 2. What this thread can actually use

"Listed" = shown as enabled for the account. "Callable" = a tool or skill could be invoked here.
"Exercised" = it ran and the result was checked.

| Integration | Listed | Callable | Result | Minimum evidence |
| --- | --- | --- | --- | --- |
| GitHub (git + `gh api` REST) | n/a | yes | **exercised** | repo identity, PR bases and heads above; check runs read per head SHA. `gh pr`, GraphQL: not available here. No separate GitHub connector tools are exposed in this thread, so every GitHub fact is a git or `gh api` result |
| Superpowers | yes | yes | **exercised** | `verification-before-completion` loaded and followed for the final claims (§7) |
| Anthropic Engineering | yes | yes | **exercised** | `code-review` loaded; one focused review of this diff. Two findings fixed (§6). Same model as the author: self-review |
| Anthropic Data | yes | yes | **exercised** | `explore-data` on a 10-row fictional irrigation log with planted defects: found 2 missing volumes (20 %) and one row in litres (ratio 1000 to the value implied by depth × area). Corrected total 1,270 m³ matches a separate plain-Python sum and the hand sum 100+120+300+200+400+40+60+50. Naive sum would have been 201,070 |
| Anthropic Design | yes | yes | **exercised**, findings only | `accessibility-review` on the local consent dialog at phone size (§5) |
| frontend-design | yes | yes (listed as a skill) | **deliberately untested** | reserved for a requested visual change; nothing was redesigned |
| Context7 | yes | yes | **exercised** | asked for Playwright 1.63.0 CI install guidance; answer cites `docs/src/ci.md` at tag `v1.63.0` (`npx playwright install --with-deps`). Checked against the installed package: `npx playwright install --help` lists `--with-deps`; the command then worked in CI |
| Playwright MCP | yes | **no** | **unavailable** | the plugin is enabled, but no Playwright MCP tool is exposed in this thread (tool search returns none). Not substituted. The repository's own Playwright scripts were run instead and are a separate check (§4) |
| Vercel | yes | yes | **exercised, read-only** | one team, one project `kg-energy-dashboard`. Latest production deployment: READY, `main` `863d15a`. Preview for this branch: READY, `1ce757f` |
| Render | yes | partly | **blocked** | no workspace is selected and the tool requires the owner to choose one. Not worked around. Backend production commit is therefore UNKNOWN. Indirect read-only evidence: the public status route through the production site answers `engineVersion` `dala-fa-0.2.0`, `waterBalanceSchema` `dala.waterbalance.v2`, `experimentalOptimizer` false (09:00 UTC) |
| Sentry | — | — | out of scope | not touched |

No write operation was used to test a permission. No database, log export or service change.

## 3. The eight skills

Files: `.claude/skills/<name>/SKILL.md`; shared rules in `docs/SKILLS.md`. Each has a unique name, a
description saying what it does and when to use it, inputs, repository-specific steps, evidence
required, stop conditions and a result format. No hooks, no tool grants, no chained skill calls, no
required plugin. Body length 460–590 words.

How each was checked. **Static** = `python scripts/dala/validate_skills.py` (8 skills, 0 problems; also
run in CI by `backend/tests/test_dala_tooling.py`, which includes a negative case proving the validator
fails on a broken skill). **Followed** = the skill's steps were carried out by hand on this branch and
the representative task in `docs/SKILLS.md` gave the expected outcome. **Native invocation** = Claude
Code discovered and loaded the skill by name.

| Skill | Static | Followed by hand | Result | Native invocation |
| --- | --- | --- | --- | --- |
| `dala-audit` | pass | partly: the "what leaves the browser" journey is the smoke suite's checks 1, 2 and 7 | request bodies carry geometry only; 14 analysis requests, all loopback | unverified |
| `dala-math` | pass | yes | 1 ha, 10 mm, 0.8, 10 m³/h → 100 m³ net, 125 m³ gross, 12.5 h, feasible. At 1 L/s → 34.72 h, **not feasible**, exit code 1. FAO-56 tests 13 passed. Engine and independent script agree to 1e-12 on 5 cases | unverified |
| `dala-test` | pass | yes | §4 table | unverified |
| `dala-merge-check` | pass | yes, including a real negative case | `--expect 16=5377419` was refused because #16's live head had moved to `4f9944d` during this session; rehearsal in §7 | unverified |
| `dala-release` | pass | yes, read-only | §8 table: one UNKNOWN (Render commit), so not "ready" | unverified |
| `dala-debug` | pass | yes, on a deliberately broken copy of the suite | expected 0 requests after declining, assertion changed to 1 in a disposable copy → FAIL [1], exit 1; copy deleted, never committed | unverified |
| `dala-data` | pass | partly | `test_all_cloud_scene_returns_reason_not_value` passes; mask, alignment and gate tests 33 passed (`test_fa_indices.py`, `test_fa_service.py`). Pilot and evaluation steps are conditional: that code is not on `main` | unverified |
| `dala-review` | pass | yes | §6 and the `docs/REVIEW_HANDOFF.md` entry | unverified |

**Discovery is unverified.** This session started before the files existed, so Claude Code here did
not load them. Exact follow-up check: start a new session on branch `claude/project-thread-9p7m0n`
(or on `main` after merge), ask "which project skills are available?", and confirm the eight `dala-*`
names are listed; then ask "use dala-math: 1 ha, 10 mm net, 80 % efficiency, 1 L/s" and expect
34.72 h, not feasible. The skills are not available on `main` until this PR is merged.

## 4. Browser testing

Added: `playwright` 1.63.0 as an exact dev dependency with a consistent lockfile (`npm ci` passes
locally and in CI); `frontend/e2e/run-smoke.mjs` (`npm run test:e2e:smoke`); an `E2E_LOCAL_ONLY`
guard and check 7 in `frontend/e2e/field-analysis.e2e.mjs`; a `browser` CI job. The existing suite is
reused; no second framework. The suites already try the project package first and only then
`/opt/node-tools`; with the dev dependency the fallback is no longer reached.

The runner: checks that the build's `/api/v1` rewrite points at its own loopback backend and refuses
otherwise; refuses busy ports; starts `scripts/fieldanalysis/fixture_backend.py` and `next start` bound
to 127.0.0.1 with a minimal environment (no tokens or deployment variables; the backend's proxy
variables point at a closed loopback port so it cannot reach a provider); waits at most 90 s per
server; runs the suite with a 10-minute limit and screenshots in a scratch directory; stops both
process groups; returns the suite's exit code. Each Playwright context is a fresh profile.

What the suite covers: declining consent sends nothing (privacy); an accepted run sends only the
selected field's geometry and renders all five sections with sources and units (user journey);
results persist, reload and go stale on an input change; deleting a field deletes its analysis; a
full API outage shows reasons and keeps the field editable (failure); phone layout; no request to a
host outside the stubs.

**Inputs are fixtures.** Satellite values are synthetic (scene ids `SYN…`). Weather and soil are
recorded provider responses for a fictional point. Map tiles and search are stubs. Nothing was live.

| Run | Commit | Engine | Result |
| --- | --- | --- | --- |
| Local `node frontend/e2e/run-smoke.mjs` | working tree = `1ce757f` | Chromium (Playwright 1.63.0, build 1243, headless, SwiftShader) | 7/7, exit 0, 34 s |
| Local `BROWSER=webkit …` first attempt | same | WebKit build 2359 | **failed to launch**: 11 missing system libraries (`libgtk-4.so.1`, `libgraphene-1.0.so.0`, `libevent-2.1.so.7`, `libgstgl-1.0.so.0`, `libgstcodecparsers-1.0.so.0`, `libavif.so.16`, `libwayland-server.so.0`, `libmanette-0.2.so.0`, `libenchant-2.so.2`, `libsecret-1.so.0`, `libGLESv2.so.2`) |
| Local WebKit after `npx playwright install-deps webkit` | same | WebKit build 2359 (iPhone 13 emulation for the phone check) | 7/7, exit 0 |
| CI `browser (chromium)` | `1ce757f` | Chrome Headless Shell 153.0.8010.12 as downloaded by Playwright 1.63.0 on the runner | 7/7, success |
| CI `browser (webkit)` | `1ce757f` | WebKit 26.6 (Playwright build 2359) | 7/7, success |
| Local other suites (servers started by hand, project Playwright, Chromium) | `1ce757f` | Chromium | `a11y` 27 states, 0 serious or critical; `i18n` 12/12; `my-land` (`QA_NO_SHIM=1`) 22/22 |

This is the first WebKit pass recorded for this project. **It is Playwright's WebKit on Linux with
device emulation. It is not Safari, not iOS and not a physical iPhone.**

Negative cases (all restored or deleted; none committed):

| Case | Expected | Observed |
| --- | --- | --- |
| Assertion "no request after declining" changed to expect 1, in a disposable copy | non-zero exit | FAIL [1], 6/7, exit 1 |
| A page `fetch` to `https://example.org` added in a disposable copy | check 7 fails | FAIL [7] "blocked: https://example.org", exit 1 |
| Build manifest edited to forward `/api/v1` to `https://api.example.invalid` (then restored) | refuse | "Refusing to run", exit 2 |
| Port 3200 busy | refuse | exit 2 |
| `E2E_LOCAL_ONLY=1 BASE_URL=https://example.invalid` | refuse | exit 2 |
| Backend cannot start (`PYTHON=/bin/false`) | bounded failure, no orphan | exit 2, no processes left |

CI coverage before and after:

| Check | Before | After |
| --- | --- | --- |
| Backend pytest (Python 3.12) | 248 passed, 1 skipped | 266 passed, 1 skipped (18 new tooling tests) |
| Root pytest | 29 passed | 29 passed |
| vitest, eslint, `tsc`, build | yes | unchanged |
| Skill validation | — | yes (inside backend pytest) |
| Independent irrigation arithmetic vs engine | — | yes (inside backend pytest) |
| Browser: consent, analysis, persistence, outage, phone, local-only | manual | CI, Chromium and WebKit, about 3 minutes each |
| `my-land`, `i18n`, `a11y`, `stress` browser suites | manual | still manual (about 10 minutes for `my-land`); candidates for a nightly job |

The job has `permissions: contents: read`, a 20-minute limit, no secrets, and uploads the scratch
screenshots (fictional data) only when it fails. The two existing jobs are unchanged.

## 5. Product observations (recorded, not fixed)

Reproduced on `1ce757f`, Chromium, Pixel 7 emulation, fixture backend, consent dialog of the analysis
panel. Measured with a throwaway Playwright script; the existing axe scan reports 0 serious or
critical violations for the same state, so these are outside what axe detects.

| ID | Severity | Observation | Evidence | Suggested fix and test |
| --- | --- | --- | --- | --- |
| A11Y-T1 | Medium | The consent `alertdialog` has `aria-modal="true"` but focus is not moved into it and Tab leaves it | focus on open: the "Analyze field" button behind the dialog; Tab order: checkbox, "Don't send", then "Skip to content" and the page navigation | move focus to the dialog on open, trap Tab, return focus to the trigger on close; add the check to `a11y.e2e.mjs` (the My Land confirm dialog already does this: `my-land` check 18) |
| A11Y-T2 | Low to medium (phones) | Small touch targets | checkbox 13×13 px (label row 338×20), close button 32×32, language select 54×28, dialog buttons 40 px high | at least 24×24 (WCAG 2.2 AA), preferably 44×44 on phones; assert sizes in the phone check |
| A11Y-T3 | Low | The dialog has `aria-labelledby` but no `aria-describedby` | attribute read | point it at the explanatory text |

These need the owner's decision as a separate change. Screen readers were not tested.

## 6. Self-review (same model as the author)

One focused review with the Engineering `code-review` procedure. Fixed: (1) `merge_check.py --expect
15=` with an empty or very short prefix matched any head, a false pass; now at least 7 hexadecimal
characters and a PR from `--order` are required, exit 2 otherwise; (2) `run-smoke.mjs` exited 1
instead of 2 on a malformed numeric option. Checked and left: third-party actions are pinned by tag
like the existing jobs, not by commit SHA; the local-only guard is on only when the runner sets it, so
running a suite directly against another `BASE_URL` remains possible, as before.

Diff review: 0 files under `frontend/app`, `frontend/components`, `frontend/features`, `frontend/lib`,
`backend/app` or `energy_dashboard`; no secrets, no absolute local paths in committed files, no
generated files; no file touched by #15 or #16 except shared documents, which merge without conflict (§7).

## 7. Final verification and integration

Tested revision `3710599`; totals, the rehearsal of #15 → #16 → this branch on live SHAs and the
combined test result are in `docs/REVIEW_HANDOFF.md` Entry T1. Summary: every existing suite passes
with unchanged counts, 18 tooling tests added, the browser smoke test passes 7/7 in Chromium and in
Playwright WebKit, the three-way rehearsal merges without conflicts and the combined backend suite
gives 362 passed, 1 skipped. The commit after `3710599` only adds these results to the documents.

## 8. Release readiness snapshot (read-only, from following `dala-release`)

| Check | Expected | Observed | Source | Verdict |
| --- | --- | --- | --- | --- |
| Frontend production commit | tip of `main` | `863d15a`, READY | Vercel deployment list | READY |
| Backend production version | `dala.waterbalance.v2`, `dala-fa-0.2.0` | same | public status route through the production site | READY |
| Backend production commit | tip of `main` | not readable | Render workspace not selected | UNKNOWN |
| Schema contract | frontend = backend | `test_schema_contract.py` 3 passed | pytest | READY |
| This PR | no runtime effect | adds dev dependency, tests, CI job, docs | diff | READY to review, not a release |

Nothing was deployed, merged or changed.

## 9. Second pass after the independent review of `1ce757f`

Tested revision `d0a575e`. Details and tables: `docs/REVIEW_HANDOFF.md` Entry T2. This section corrects
earlier sections where they are now out of date.

- **`merge_check.py`.** The three reviewer cases were reproduced on `1ce757f` (exit 0 each) and now exit 2
  before any git call. 22 regression tests (`backend/tests/test_dala_merge_check.py`); 7 failed before the fix.
- **`dala-test`.** The instructions to restore `docs/screenshots` with `git checkout` and to kill
  `next-server` by name are removed. §3 and §4 above describe the first version; the skill now sends every
  browser suite through the runner.
- **Browser suites through the runner** (Chromium, `d0a575e`): `field-analysis` 7/7, `a11y` 27 states with 0
  serious or critical, `i18n` 12/12, `stress` PASS, `my-land` 22/22; `field-analysis` in Playwright WebKit 7/7.
  This supersedes the "servers started by hand" row in §4. The CI row is unchanged: one suite in CI.
- **Native skill invocation: attempted, not achieved.** The "unverified" column in §3 stands, now with
  evidence: `Unknown skill: dala-math` from this session's Skill tool; a fresh subagent sees none of the eight;
  `claude -p` in the checkout is not signed in. Static validation and following the steps by hand are the only
  two kinds of skill evidence in this report.
- **Rehearsal** of #15 (`626ba0d`) → #16 (`4f9944d`) → #17 (`d0a575e`): clean; combined backend 384 passed,
  1 skipped; browser smoke 7/7 against the combined backend.
- **CI reliability, correction to §4.** The `browser (chromium)` job failed once in five runs (on `80351dd`,
  documents only; checks 5 and 6 timed out on a slow runner). Cause not established; diagnostics added, no
  timeout raised. "Reliable" is therefore not yet shown. Details: Entry T2 and KNOWN_ISSUES T-04.
- **Backend pytest** is now 288 passed, 1 skipped (was 266 in §4's table).
