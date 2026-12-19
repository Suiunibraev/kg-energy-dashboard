---
name: dala-release
description: Produce a read-only DALA release readiness report that matches the tested commit to build, deployment and API version evidence and checks frontend and backend compatibility, migrations, privacy, known limitations and rollback readiness. Use when asked whether something is ready to release or deploy, or what is live. Never deploys, merges or changes a service.
---

# DALA release readiness

Shared rules: [docs/SKILLS.md](../../../docs/SKILLS.md). Rollout order, version checks and rollback: [docs/DEPLOYMENT.md](../../../docs/DEPLOYMENT.md). This skill reads and reports. The owner decides and acts.

## Inputs

- The commit proposed for release (default: the tip of `main`; record the SHA).
- Access that already exists. If a deployment or log reader is unavailable, write UNKNOWN; do not request wider access and do not test a permission with a write.

## Steps

1. **Tested commit**: which SHA do the latest test results in `docs/TESTING.md` and `docs/REVIEW_HANDOFF.md` refer to, and which SHA has green CI? If the release SHA differs from either, that is a mismatch.
2. **Build and deployment evidence** (read-only): the commit of the latest frontend production deployment, the latest backend deployment, and any preview. Keep preview, frontend production and backend production separate. A merged pull request is not proof of deployment.
3. **API version**: the public status route reports the running backend: `GET /api/v1/fields/analysis/status` gives `engineVersion` and `waterBalanceSchema`. Compare with `PLAN_SCHEMA` (`backend/app/fieldanalysis/planner.py`) and `BALANCE_SCHEMA` (`frontend/lib/land/analysis/payload.ts`) at the release SHA; `cd backend && python -m pytest -q tests/test_schema_contract.py` enforces that the two agree.
4. **Compatibility**: was old page with new API, and new page with old API, tested for this change? State the rollout order (backend first unless shown otherwise) and what a user sees mid-rollout.
5. **Migrations and flags**: any database migration, new dependency or environment variable. Experimental optimizer and cloud sync must stay off by default.
6. **Privacy**: no new data leaves the device without consent; no secrets or real farm data in the diff.
7. **Known limitations**: open items in `docs/KNOWN_ISSUES.md` that affect this release; anything not verified (Safari, real phones, live providers, field accuracy, native review of Russian and Kyrgyz).
8. **Rollback**: the previous deployment of each service is identified and the steps are written.

## Never

Deploy, promote, roll back, merge, change environment variables, restart or otherwise mutate any service.

## Evidence required

For each row: the SHA or version string, where it was read (command, API route or tool) and when. No value from memory.

## Stop when

Every row is READY, MISMATCH or UNKNOWN with its source.

## Result format

| Check | Expected | Observed | Source | Verdict (READY / MISMATCH / UNKNOWN) |
| --- | --- | --- | --- | --- |

Then: rollout order, rollback steps, decisions for the owner. One UNKNOWN or MISMATCH means the report cannot say "ready".
