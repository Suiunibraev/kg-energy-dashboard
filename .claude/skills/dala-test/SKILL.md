---
name: dala-test
description: Choose and run the DALA test suites that match a change (unit, integration, browser and regression) and report exactly what ran, on which commit, with which browser engine and fixtures, and what is still not covered. Use before reporting a change as tested, when asked which tests apply, or when setting a baseline before work.
---

# DALA testing

Shared rules: [docs/SKILLS.md](../../../docs/SKILLS.md). Commands, fixtures and past results: [docs/TESTING.md](../../../docs/TESTING.md). Use the existing suites; do not add a second framework.

## Inputs

- The change (diff or description) and the commit under test.
- Whether a baseline on the base branch is needed (yes whenever a failure must be attributed).

## Steps

1. Record `git rev-parse HEAD` and `git status --short`. Run the baseline first if failures might predate the change.
2. Choose suites by what changed:

   | Changed | Run |
   | --- | --- |
   | `backend/` | `cd backend && python -m pytest -q` |
   | `energy_dashboard/`, `app.py`, `tests/` | `python -m pytest -q tests` (makes live calls with a packaged fallback) |
   | `frontend/` (any) | `cd frontend && npm ci && npm test && npm run lint && npx tsc --noEmit && npm run build` |
   | consent, analysis panel, API client, stale results | `cd frontend && npm run test:e2e:smoke` |
   | map editing, undo, save and reload, import deduplication, failed writes, phone flow | suite `my-land.e2e.mjs` |
   | languages, EN/RU/KY number entry | suite `i18n.e2e.mjs` and `cd frontend && npx vitest run lib/i18n` |
   | accessibility-relevant markup | suite `a11y.e2e.mjs` |
   | concurrency, cancel, double click | suite `stress.e2e.mjs` |
   | maths | see the `dala-math` skill |

   Run every browser suite through the runner, which starts its own fixture backend and frontend on loopback, writes screenshots to a new temporary directory and stops only the two servers it started:
   `cd frontend && SMOKE_SUITE=i18n.e2e.mjs npm run test:e2e:smoke` (likewise `a11y.e2e.mjs`, `stress.e2e.mjs`; for My Land `QA_NO_SHIM=1 SMOKE_SUITE=my-land.e2e.mjs SMOKE_SUITE_MS=1500000 npm run test:e2e:smoke`).
   - Do not run a suite directly without `SHOT_DIR` set to a new temporary directory: two of them default to `docs/screenshots` and would overwrite tracked files.
   - Never clean up with `git checkout`, `git restore`, `git clean`, `git stash` or `rm` on tracked paths: uncommitted work may be there. If a run did change tracked files, stop and report `git status`.
   - Never stop processes by name (`pkill`, `killall`). If the runner says a port is in use, a process this run did not start owns it: report it, or use another port (`SMOKE_FRONTEND_PORT`). Rebuild only after the runner from this run has exited.
3. Browser engine: Chromium by default; `BROWSER=webkit` where WebKit can launch. WebKit on Linux is not Safari and not a physical iPhone. Phone layouts are emulation.
4. For a bug fix, the regression test must fail on the old code and pass on the new. Show both.
5. After a failure, re-run only what failed while fixing. Never weaken an assertion, skip a test or edit an expected value to get a pass.
6. List what no suite covers for this change (see "not verified" in `docs/TESTING.md`).

## Evidence required

Commit SHA, each command, pass/fail/skip totals copied from the output, browser engine and version, input kind for each suite (synthetic satellite values, recorded weather and soil, stubbed map tiles, live), and where output was written.

## Stop when

Every suite matching the change has run once on the final code, or is reported as not run with the exact reason (missing binary, blocked host, missing database).

## Result format

| Suite | Command | Commit | Engine | Inputs | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- | --- | --- | --- |

Then: failures with first error line; not run and why; coverage missing for this change.
