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

Every item except 9 is taken from the review entries cited in the last column; item 9 is from the owner's
report on 2026-12-20. Read the list before starting and check your work against it before reporting. When a
new kind of mistake is found, add it here in the same pull request as its fix, with a link to the detail.
"Entry N" means that entry of `docs/REVIEW_HANDOFF.md`.

| # | What went wrong | Do this instead | Detail |
| --- | --- | --- | --- |
| 1 | **Sibling pull requests conflicted after every merge** (#12–#16). A stack was called ready from individual green checks, and an automatic "keep both" duplicated a table in a code file | One consolidated PR, or a linear chain. Rehearse the exact merge order with `python scripts/dala/merge_check.py --order …` and test the combined result. Check any "keep both" on a code file by hand (rules 1–6 above) | Entries 14 and 15; skill `dala-merge-check` |
| 2 | **A new page refused the old backend's response** (`dala.waterbalance.v1`), found only at integration | Version every response; test old page + new backend and new page + old backend; write the rollout order | "Frontend and backend versions" below; `docs/DEPLOYMENT.md`; Entry 13 |
| 3 | **Irrigation plans that a pump could not deliver**: the daily limit was not applied per calendar day across recorded and additional water, and a capacity was shown rounded up | Check capacity per date over all events and every scenario, against a calculation that does not import the engine (`scripts/dala/irrigation_check.py`). Round for display only, and never in the direction that makes a plan look feasible | Entry 8; `docs/MATHEMATICS.md` §15; skill `dala-math` |
| 21 | **A model's number was turned into a verdict that nobody had checked** (river seasons called dry or wet from modelled flow; 8 of 29 were wrong against the official record) | Before a page names a class, a colour of alarm or a count, compare it with an independent record over all available years. Without that, show the number, say it is modelled and name what it can differ from | Entry H1; `docs/KNOWN_ISSUES.md` HY-01 |
| 4 | **Irrigation events outside the modelled crop season were dropped silently** | List every excluded event with its reason and mark the comparison incomplete. Never discard a user's record | Entry 8 |
| 5 | **Synthetic and real records were mixed**: one unmatched "real" snapshot marked a synthetic run "evidence ready"; a later correction changed a past baseline | Count only matched, qualified real pairs. Label synthetic output. Use only values known at issue time, and version corrections | Entries 11 and 12; `docs/evaluation/METHOD.md` |
| 6 | **A verdict was reported from nothing**: "scored" with zero compared rows, and a 240-hour limit that accepted 241 hours | Compute a verdict from the rows actually compared and say "insufficient data" below the threshold. Test each limit at, just below and just above its boundary | Entry 16 |
| 7 | **A browser check failed intermittently and its cause was not known** | "Flake" is not a cause. Print the failing step, measure, find the cause, then fix. Change a time limit only after the measurements show what the step needs, and never re-run until green | Entry T3; `docs/KNOWN_ISSUES.md` T-04 |
| 16 | **An empty state claimed what had not happened** ("Nothing about this field has left your device"), and was shown after a result was hidden, cleared or cancelled | When a change hides or removes something, read the text shown in its place, in every state that leads there. State only what is true in all of them | Entry E1 |
| 17 | **An outside service was asked too often** (four requests at once to Copernicus), and the test stand-in hid that the client library repeats a refused request by itself | Look up the provider's rules on request rate first. Send sequentially unless they allow more. Test retries through the real client library with a fake connection, counting what is sent | Entry W3; `docs/KNOWN_ISSUES.md` WX-11 |
| 19 | **A value from one model was ranked against another model's history** (ECMWF rain against ERA5), so a difference between models would have appeared to farmers as a dry period | Rank only against the same source or a pair shown to be comparable on observations, by place and season. A caveat in a note is not enough | `docs/KNOWN_ISSUES.md` WX-12; Entry W4 |
| 15 | **A rewritten animation hid all of the story's text under reduced motion**: the preference is applied after mount, and the full-motion start state stayed. The tests only ran full motion | Run every changed animation or visual state with reduced motion on as well (and with the setting changed after load where it can be), and assert the content is shown, not only that it animates | Entry S1 (re-review of `257f6df`); `docs/KNOWN_ISSUES.md` T-07 |
| 8 | **Documents went on describing a branch after it merged** ("draft, not merged", "not started", an API reference without the endpoints) | Edit reference documents in place in the same PR as the code. After a merge, update the `docs/HANDOFF.md` "Current state" section and the status tables. Run `python scripts/dala/check_docs.py` | `docs/README.md`; Entry D1; `docs/DECISIONS.md` D-DOC-01 |
| 9 | **The owner could not merge a pull request** because it was still a draft (owner's report; not recorded in a review entry) | Pull requests are opened as drafts. In the report, say that it is a draft and that "Ready for review" comes before "Create a merge commit". Before reporting, confirm on GitHub that it has no conflict with today's `main` | rules 3–5 above |
| 22 | **A suite passed while the screen was broken**: it checked that text appeared, but the map drew nothing and a file was missing | For a map or picture, count its pixels away from anything of the same colour, and fail on every missing file. Prove it by breaking the thing once | Entry A1 |
| 10 | **A fresh thread had no project packages**, so no suite could run until they were installed | `bash scripts/dala/bootstrap.sh` first. A check that did not run is reported as not run, never as passed | `docs/KNOWN_ISSUES.md` ENV-03; `docs/TESTING.md` |
| 20 | **A missing input fell back to a default that looked like a result** (no temperature for today gave 0.15 m roots and 15 mm depletion instead of 102 mm) | For every input that can be absent, test the answer with it absent today, in the past and in the forecast, and compare it with the complete case. Carry the last known state or refuse; never use a constructor default | Entry WW1, finding A |
| 11 | **A check accepted input it could not verify** and exited 0 (an expected commit for a pull request that was not being checked) | A check refuses what it cannot verify. Test the refusal as well as the pass | Entry T2 |
| 12 | **Instructions cleaned up unsafely**: `git checkout`, `git clean`, or stopping processes by name | Write test output to a temporary directory and stop only the processes the run started | Entry T2 |
| 13 | **Work was pushed to a branch whose pull request had just merged**, so the new commit was in no pull request and its documents named the wrong state | Before every push, read the pull request's state from GitHub. If it merged, restart the branch from `main` and open a new pull request | Entry D2 |
| 14 | **"Known at issue" was decided from when a record was stored, not from what the frozen forecast was given**, so water missing from the request was scored as forecast error | Decide what a prediction knew from its own frozen inputs; use storage times only when the inputs do not say | Entry P3; `docs/evaluation/METHOD.md` §3 rule 10 |
| 18 | **A statement about "all" was made from a limited sample**: "no clear image" after the newest 6 of 11 satellite passes | When a limit, a cut-off search or a failed read leaves something out, count what was found and what was checked, and say "none" only when they are equal. Test the case where the answer lies just beyond the limit | Entry L1; `docs/KNOWN_ISSUES.md` LT-01 |
| 24 | **What a person typed lived only in the open panel** and was lost on closing it, and a failed run was stored over a good saved result | For each input and saved result, check what survives closing, reloading, another tab and a run with no connection. Never store a run that brought nothing over one that did | Entry K1 |
| 23 | **A time limit on reading saved data let the next save replace that data** (a slow browser store opened the form with defaults, and saving wiped recorded waterings) | "Not read" is not "empty". Never write over a stored record that was not read first. Test slow storage as well as storage that fails or never answers | Entry L1, re-check of `551e578`; `docs/KNOWN_ISSUES.md` LT-12 |

A standing rule that is not tied to one incident: never state more than the evidence shows. Use the status
words in `docs/SKILLS.md`, name the commit, the command and the kind of input, and say what was not checked
("Data and claims" below).

## Self-review loop before every report

Mandatory for every thread that changes the repository or reports a pull request as ready. The owner should
see a result that has already been checked, not the first draft. Run the loop, fix what it finds, and run the
affected steps again, before reporting anything as done. A thread that only reads or answers a question
skips steps 3–5 (each reviewer run costs a full sub-agent run), but still checks its answer against "Known
recurring mistakes" and states what it did not check.

1. **Run the suites that cover the change**, chosen with the `dala-test` skill. Any change to code, tests,
   CI or dependencies runs all of them: backend, shared analytics, frontend unit tests, type check, lint,
   build, and the browser suites that cover the change. A change to documents only runs
   `python scripts/dala/check_docs.py`, `python scripts/dala/validate_skills.py` and
   `cd backend && python -m pytest -q tests/test_dala_*.py`; say in the report that the other suites were
   not rerun and why.
2. **Check the change against "Known recurring mistakes"**, item by item.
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
6. **Confirm the pull request on GitHub**: it is open, its head is the commit you tested, CI passed on that
   commit, and it has no conflict with `main`.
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

When `ENGINE_VERSION` (`backend/app/fieldanalysis/__init__.py`) changes, change `ANALYSIS_MODEL_VERSION` in
`payload.ts` in the same pull request; the same test enforces it. Otherwise devices go on showing results
saved from the old engine (`docs/KNOWN_ISSUES.md` FA-22).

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
