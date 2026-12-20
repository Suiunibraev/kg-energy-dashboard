# DALA development conventions

Read `docs/HANDOFF.md` and the newest entry of `docs/REVIEW_HANDOFF.md` before starting. This file records
how branches and pull requests are managed; `frontend/AGENTS.md` covers Next.js specifics, and
`docs/README.md` lists every document and says which describe the current system and which are dated records.

## Pull requests and branches

1. **Prefer one consolidated PR for closely related phases.** Split only when the parts are reviewed or
   released separately.
2. **When several PRs are needed, plan the merge order from the start** and write it in
   `docs/REVIEW_HANDOFF.md`.
   - Prefer a linear chain: each branch is cut from, and contains, the previous one. A chain merges in order
     with no refresh. Sibling branches off the same base all append to the same docs and will conflict as
     soon as one of them merges.
   - If sibling branches are unavoidable, refresh every remaining branch on the new `main` after each merge,
     before reporting it as ready.
3. **Never call a stack merge-ready from individual green checks.** Before reporting:
   - fetch the current GitHub state and list what is already merged;
   - simulate the exact remaining merge order locally (throwaway branch from `origin/main`, merge each PR
     head in order, never pushed);
   - run the complete test suite on the simulated result (backend, Streamlit tests, maths scripts, frontend
     unit tests, type check, lint, build, browser suites);
   - check that nothing was lost: features, calculations, translations and documentation entries.
4. **Report two things separately:** GitHub's current status (mergeable against today's base) and the
   simulated status (what happens after the earlier PRs merge). Say which branches will need a refresh after
   each merge.
5. **Merge method for stacked branches is "Create a merge commit".** Squash or rebase breaks every branch
   that contains the earlier commits.
6. **Conflicts in the append-only docs** (`CHANGELOG`, `REVIEW_HANDOFF`, `HANDOFF`, `TESTING`,
   `KNOWN_ISSUES`, `DECISIONS`, `MATHEMATICS`) are resolved by keeping both sides. Check a blind
   "keep both" on any code file by hand: it can duplicate declarations.
7. **Never force-push, merge or deploy without the owner's authorization.** Refresh a branch by merging the
   base into it, not by rebasing.

## Setup and independent review

`docs/TARGET_ENVIRONMENT.md` describes the intended setup and the reason for each choice. Prepare a
checkout with `bash scripts/dala/bootstrap.sh`; it ends with a readiness report.

Role files for sub-agents are in `.claude/agents/`. The lead thread alone is the default; start a role only
with a written brief, and only the lead edits the shared records in `docs/`.

The thread that wrote a change never acts as its independent reviewer. Independent review is a separate
thread started fresh for the pull request, given the exact commit, the owner's request and the acceptance
checks, and not the implementer's conclusions. It changes nothing and returns findings with a
reproduction. Reproduce each finding, add a test that fails on the reviewed commit, fix it and record the
outcome in `docs/REVIEW_HANDOFF.md`. Call it a fresh-thread review, never external validation.

## Frontend and backend versions

The page shows water balances only for the response version in `BALANCE_SCHEMA`
(`frontend/lib/land/analysis/payload.ts`), which must equal `PLAN_SCHEMA`
(`backend/app/fieldanalysis/planner.py`); `backend/tests/test_schema_contract.py` enforces it. When the
response version changes, test old page + new backend and new page + old backend, and write the rollout
order in `docs/DEPLOYMENT.md`.

## Documentation at the end of every session

Update `docs/HANDOFF.md`, `REVIEW_HANDOFF.md`, `CHANGELOG.md`, `KNOWN_ISSUES.md`, `DECISIONS.md`,
`TESTING.md`, `MATHEMATICS.md`, `ROADMAP.md`, `DEPLOYMENT.md`, `ARCHITECTURE.md` and `API_REFERENCE.md` as
relevant, in the same commits as the code. Mark each item with the status words in `docs/SKILLS.md`
(IMPLEMENTED, TESTED, INTEGRATION VERIFIED, LIVE VERIFIED, FIELD VALIDATED, BLOCKED, PLANNED). Keep earlier
entries in the dated records and correct them with a new entry; edit the reference documents in place.
When a pull request merges, update the "Current state" section of `docs/HANDOFF.md` and the status tables
in `docs/ROADMAP.md` and `docs/DEVELOPMENT_STATUS.md`, so no document goes on saying "not merged".

## Data and claims

All data must be real and sourced; test data must be labelled fictional or synthetic. No accuracy claims
without independent field observations. Experimental optimisation and cloud sync stay off by default.
