# DALA project skills

Eight Claude Code skills live in `.claude/skills/<name>/SKILL.md`. Each guides one kind of engineering
work on this repository. This page is the single source for the rules they share, so the skill files
stay short. Calculations and assertions belong in tests and scripts, not in skill prose.

Skills are loaded by Claude Code from the checked-out revision. They are on `main` (merged 2026-12-20), so
any thread started from a current checkout has them. `CLAUDE.md` ("Self-review loop before every report")
says when `dala-test`, `dala-review` and the `dala-reviewer` role must be run.

## Starting a session

`bash scripts/dala/bootstrap.sh` installs what the lock files name and prints a readiness report;
`python scripts/dala/check_environment.py` prints the report alone. MISSING means a suite cannot run here,
WARNING is optional, SKIPPED was not checked and is never a pass. The intended setup as a whole, with the
reason for each choice, is in `docs/TARGET_ENVIRONMENT.md`.

## Shared rules

### Status words

Use exactly these, and never a stronger one than the evidence supports.

| Word | Means |
| --- | --- |
| IMPLEMENTED | the code exists |
| TESTED | named tests passed on a named commit |
| INTEGRATION VERIFIED | the combined components passed together |
| LIVE VERIFIED | checked in the deployed environment |
| FIELD VALIDATED | compared with independent real-world observations |
| BLOCKED | a named dependency stops progress |
| PLANNED | not implemented |

A skipped, mocked, blocked or unexecuted check is reported as such, never as a pass. Numerical
correctness (the arithmetic matches an independent calculation) is a different claim from field
accuracy (the result matches what happened on a farm).

### Evidence

Every claim carries: the commit SHA it was observed on, the exact command or the file and line, the
observed result (pass, fail and skip counts), and the kind of input. A finding is either
**reproduced** (you ran it and saw it) or a **hypothesis** (you inferred it). Say which.

### Input kinds

Label every input as one of: **synthetic** (generated, e.g. scene ids starting `SYN`), **recorded**
(a stored real provider response for a fictional point), **live** (fetched during the run), **user
input**, or **model estimate**. Synthetic results are never field evidence. A missing measurement is
"unavailable", never zero.

### Safety

- Fictional fields and test accounts only. No real farm geometry, names, notes, credentials or raw
  logs in fixtures, reports or third-party queries.
- No merge, deployment, force-push, release, infrastructure, permission or paid-service change.
  Skills that read GitHub, Vercel or Render use read operations only.
- No product change unless the current task explicitly includes it. Record defects with a
  reproduction and a suggested fix.
- If a permission or tool is missing, record the gap and continue with what is available. Optional
  plugins (Superpowers, Anthropic Engineering, Data, Design, Context7) may help; no skill needs one.

### Self-review and independent review

A review by the thread that wrote the change is a self-review and is labelled as one. The independent
review is a separate thread started fresh for the pull request, given the commit, the owner's request and
the acceptance checks, and not the implementer's conclusions (`docs/TARGET_ENVIRONMENT.md` §1.1). It is
the same model family as the implementer: report it as a fresh-thread review, never as external
validation.

### Stop and report when

- the evidence is sufficient (do not repeat identical runs);
- a step would change something outside the working branch;
- a base or head SHA changes during the work (start the affected check again);
- a required input is unavailable (say which, and what was done instead).

## Catalogue

| Skill | Use it to | Shared scripts and tests |
| --- | --- | --- |
| `dala-audit` | trace one change across UI, API, storage and providers | existing suites |
| `dala-math` | check formulas, units and reference values | `scripts/dala/irrigation_check.py`, `backend/tests/test_fa_fao56.py`, `scripts/fieldanalysis/audit/` |
| `dala-test` | choose and run the right suites | `docs/TESTING.md`, `frontend/e2e/run-smoke.mjs` |
| `dala-merge-check` | rehearse a PR merge order locally | `scripts/dala/merge_check.py` |
| `dala-release` | write a read-only release readiness report | `docs/DEPLOYMENT.md` |
| `dala-debug` | reproduce a bug and find its root cause | existing suites |
| `dala-data` | trace provider data, masks, gaps and labels | `backend/tests/test_fa_indices.py`, `test_fa_service.py` |
| `dala-review` | review a final diff and write the reviewer handoff | `docs/REVIEW_HANDOFF.md` |

`python scripts/dala/validate_skills.py` checks the eight files (names, descriptions, required
sections, links and referenced paths). It runs in CI through `backend/tests/test_dala_tooling.py`.
`python scripts/dala/check_docs.py` checks that every relative link in the repository's Markdown files
points at a file that exists; it runs in CI through `backend/tests/test_dala_docs.py`.

## Representative tasks

One task per skill with the outcome a correct run produces. Use them to check that a skill still
works after it is edited.

| Skill | Task | Expected outcome |
| --- | --- | --- |
| `dala-audit` | "Audit what leaves the browser when a field is analysed." | A table of findings with severity, path, evidence and a proposed regression test; the request bodies carry geometry only (no names, notes or ids); each item marked reproduced or hypothesis. |
| `dala-math` | "1 ha, 10 mm net, 80 % efficiency, 10 m³/h: volume and hours?" then "…and at 1 L/s?" | 100 m³ net, 125 m³ gross, 12.5 h, feasible. At 1 L/s (3.6 m³/h): 34.72 h, **not feasible** within one day. Stated as arithmetic, not field accuracy. |
| `dala-test` | "Which suites cover a change to the consent dialog, and do they pass?" | The field-analysis browser suite and unit tests are named, run and reported with engine, fixtures, pass/fail/skip counts and the coverage that is missing. |
| `dala-merge-check` | "Can #15 then #16 merge?" and "CI was green on `0000000`." | Live SHAs, draft state, GitHub flag and rehearsal result reported separately; the stale SHA is refused because it is not the live head. Nothing pushed. |
| `dala-release` | "Is main ready to release?" | A read-only report matching tested commit, build, deployment and API version; every unknown marked UNKNOWN; no service changed. |
| `dala-debug` | "Declining consent still sends a request" (a deliberately broken copy of the suite). | Expected vs actual, the smallest reproduction, root cause, and a failing regression test proposed. No product fix unless asked. |
| `dala-data` | "A scene is fully cloudy. What does the field see?" | Status `unavailable` with reason `no_valid_pixels`; no index value and no zero; inputs labelled synthetic. |
| `dala-review` | "Review this branch against the request." | Findings ordered by risk, the highest-risk claim re-run, omissions and residual risks listed, and a `docs/REVIEW_HANDOFF.md` entry; any statement beyond its evidence flagged. |
