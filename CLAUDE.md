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

## Known recurring mistakes

Each of these happened in this project, some more than once. Read the list before starting and check your
work against it before reporting. When a new kind of mistake is found, add it here in the same pull request
as its fix, with a link to the detail.

| # | What went wrong | Do this instead | Detail |
| --- | --- | --- | --- |
| 1 | **Sibling pull requests conflicted after every merge** (#12–#16), and a stack was called ready from individual green checks | One consolidated PR, or a linear chain. Rehearse the exact merge order with `python scripts/dala/merge_check.py --order …` and test the combined result (rules 1–5 above) | `docs/REVIEW_HANDOFF.md` Entries 14 and 15; skill `dala-merge-check` |
| 2 | **A new page refused the old backend's response** (`dala.waterbalance.v1`), found only at integration | Version every response; test old page + new backend and new page + old backend; write the rollout order | "Frontend and backend versions" below; `docs/DEPLOYMENT.md`; Entry 13 |
| 3 | **Irrigation plans that a pump could not deliver**: the daily limit was checked per event, not per calendar day across recorded and additional water | Check capacity per date over all events and every scenario, against a calculation that does not import the engine (`scripts/dala/irrigation_check.py`) | Entry 8; `docs/MATHEMATICS.md` §15; skill `dala-math` |
| 4 | **Events outside the crop season were dropped silently**, and a simulation ran past the season | List every excluded event with its reason and mark the comparison incomplete. Never discard a user's record | Entry 8 |
| 5 | **Synthetic and real records were mixed**: one unmatched "real" snapshot marked a synthetic run "evidence ready"; a later correction changed a past baseline | Count only matched, qualified real pairs. Label synthetic output. Use only values known at issue time, and version corrections | Entries 11, 12 and 16; `docs/evaluation/METHOD.md` |
| 6 | **A browser check failed intermittently** and was first described as a flake | "Flake" is not a cause. Print the failing step, measure, find the cause, then fix. Do not raise a timeout or re-run until green | Entry T3; `docs/KNOWN_ISSUES.md` T-04 |
| 7 | **Documents went on describing a branch after it merged** ("draft, not merged", "not started", an API reference without the endpoints) | Edit reference documents in place in the same PR as the code. After a merge, update the `docs/HANDOFF.md` "Current state" section and the status tables. Run `python scripts/dala/check_docs.py` | `docs/README.md`; Entry D1; `docs/DECISIONS.md` D-DOC-01 |
| 8 | **A fresh thread had no packages**, so tests were skipped or reported from memory | `bash scripts/dala/bootstrap.sh` first. A check that did not run is reported as not run, never as passed | `docs/KNOWN_ISSUES.md` ENV-03; `docs/TESTING.md` |
| 9 | **The owner could not merge a pull request** because it was still a draft, or its branch was behind `main` | Pull requests are opened as drafts. In the report, say that it is a draft and that "Ready for review" comes before "Create a merge commit". Before reporting, confirm on GitHub that it has no conflict with today's `main` | rules 3 and 4 above |
| 10 | **A check accepted input it could not verify** and exited 0 (a stale commit id) | A check refuses what it cannot verify. Test the refusal as well as the pass | Entry T2 |
| 11 | **A claim went beyond its evidence**: "verified" for a mocked run, emulation described as a phone, agreement on reviewer cases described as accuracy | Use the status words in `docs/SKILLS.md`, name the commit, command and input kind, and say what was not checked | `docs/SKILLS.md`; "Data and claims" below |
| 12 | **Unsafe cleanup in instructions**: `git checkout`, `git clean`, or stopping processes by name | Write test output to a temporary directory and stop only the processes the run started | Entry T2 |

## Self-review loop before every report

Mandatory for every thread. The owner should see a result that has already been checked, not the first
draft. Run the loop, fix what it finds, and run the affected steps again, before reporting anything as done.

1. **Run the suites that cover the change**, chosen with the `dala-test` skill. Any change to code, tests,
   CI or dependencies runs all of them: backend, shared analytics, frontend unit tests, type check, lint,
   build, and the browser suites that cover the change. A change to documents only runs
   `python scripts/dala/check_docs.py`, `python scripts/dala/validate_skills.py` and
   `cd backend && python -m pytest -q tests/test_dala_*.py`; say in the report that the other suites were
   not rerun and why.
2. **Check the change against "Known recurring mistakes"**, line by line.
3. **Run the `dala-review` skill** on the final diff: re-run the highest-risk claim, list omissions, and flag
   every statement that goes beyond its evidence.
4. **Start the `dala-reviewer` role as a pre-check** (`.claude/agents/dala-reviewer.md`) with the pull
   request, the head commit, the owner's request and the acceptance checks, and without your conclusions.
   Add `dala-math` for a change to a calculation and `dala-security` for a change that touches user data,
   accounts, logging or outbound requests. This is a pre-check: it does not replace the fresh-thread review
   in "Setup and independent review".
5. **Fix every finding** that is a defect: reproduce it, add a test that fails, fix, re-run. Then repeat
   steps 1–4 for what changed. Stop after three rounds; if findings remain, report them as open with their
   reproduction instead of continuing.
6. **Confirm the pull request on GitHub**: head commit, CI result on that commit, no conflict with `main`.
7. **Report** what ran and on which commit, what was fixed in the loop, what is still open, and what was not
   checked. Never report a finding as fixed without the test that shows it.

The loop cannot make a result correct on its own. It is the same model checking its own work, so translations,
field accuracy and release decisions still need people (`docs/KNOWN_ISSUES.md` ENV-02).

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
