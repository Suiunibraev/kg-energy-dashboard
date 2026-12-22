# DALA documentation index

Which document answers which question, and how far each can be trusted as a description of today's code.
Checked on 2026-12-20 against `main` at `e49a6f6` plus pull request #18, which has since merged.

GitHub is the source of truth. If a document and the code disagree, the code is right and the document
needs a correction.

## Two kinds of document

**Reference documents** describe the system as it is. They are edited in place when the code changes.

**Records** are append-only logs. Each entry describes one piece of work at one commit and is never
rewritten, so an old entry can say "draft, not merged" about work that has since merged. Read the newest
entry first, and treat branch names and merge states in older entries as history.

## Reference documents

| Document | Answers | Notes |
| --- | --- | --- |
| [`../README.md`](../README.md) | What DALA is, how to run it | The second half describes the legacy Streamlit app |
| [`../CLAUDE.md`](../CLAUDE.md) | Rules for branches, pull requests, review and documentation | Read first in every session |
| [`PROJECT_CONTEXT.md`](PROJECT_CONTEXT.md) | One-page orientation: purpose, users, rules, phases, glossary | |
| [`DEVELOPMENT_STATUS.md`](DEVELOPMENT_STATUS.md) | What exists per phase and at what level of evidence | The per-feature tables for Phases 0 and 1 are a record of 2026-12-18 |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | How the system is built | §1–§14 were written for Phase 1; §15 covers everything added since |
| [`API_REFERENCE.md`](API_REFERENCE.md) | Every backend endpoint | |
| [`MATHEMATICS.md`](MATHEMATICS.md) | Every formula, with units, assumptions and how it was checked | |
| [`DATA_SOURCES.md`](DATA_SOURCES.md) | Every external dataset and service, with licence and limits | Part C is a superseded proposal, kept as history |
| [`DEPLOYMENT.md`](DEPLOYMENT.md) | How to run locally, deploy, roll out a schema change and roll back | |
| [`MOBILE_APP.md`](MOBILE_APP.md) | How the iPhone farmer app is built, installed and checked | Test build; never run on a phone |
| [`TESTING.md`](TESTING.md) | How to run each suite | §1–§3 are reference; the dated sections above and below them are records |
| [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) | Open defects, limits and risks, by id | Entries are kept after they are resolved, with the resolution added |
| [`ROADMAP.md`](ROADMAP.md) | Phases 0–8: objectives, status, remaining work | |
| [`GEO_DATA.md`](GEO_DATA.md) | The 3D terrain and map assets and how to rebuild them | |
| [`SKILLS.md`](SKILLS.md) | The eight project skills and the rules they share (status words, evidence, safety) | |
| [`TARGET_ENVIRONMENT.md`](TARGET_ENVIRONMENT.md) | The intended engineering setup and the owner's manual steps | A plan with reasons, not a description of what is deployed |
| [`evaluation/METHOD.md`](evaluation/METHOD.md) | How forecasts will be scored against pilot measurements | No real data has been scored |
| [`pilot/`](pilot/) | Pilot protocol, consent draft and its legal reading (`CONSENT_LAW_REVIEW.md`, not legal advice), data dictionary, feedback questions, and the one-season plan (`PILOT_PLAN.md`) | No pilot session has been held; the plan is a draft with proposed thresholds |
| [`i18n/GLOSSARY.md`](i18n/GLOSSARY.md) | English, Russian and Kyrgyz terms | Russian and Kyrgyz are unreviewed drafts |
| [`../frontend/README.md`](../frontend/README.md), [`../frontend/AGENTS.md`](../frontend/AGENTS.md) | Frontend folders; Next.js rules for coding agents | `AGENTS.md` is rewritten by `next dev` |
| [`../.claude/skills/`](../.claude/skills/), [`../.claude/agents/`](../.claude/agents/) | Skill and role files loaded by Claude Code | Checked by `scripts/dala/validate_skills.py` and `backend/tests/test_dala_agents.py` |
| [`../workflows/README.md`](../workflows/README.md) | The Render Workflows learning example | Not part of the product |

## Records

| Document | Holds |
| --- | --- |
| [`HANDOFF.md`](HANDOFF.md) | What the next session must know. The "Current state" section at the top is kept up to date; the sections below it are dated |
| [`REVIEW_HANDOFF.md`](REVIEW_HANDOFF.md) | One entry per piece of work for the reviewer: commits, what changed, how to reproduce, results, open questions |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed, newest first |
| [`DECISIONS.md`](DECISIONS.md) | Why things were built the way they were, with alternatives and trade-offs |
| [`VERIFICATION.md`](VERIFICATION.md) | Checks made during the version 2 rebuild (2026-12-18) |
| [`MY_LAND_VERIFICATION.md`](MY_LAND_VERIFICATION.md) | The review brief used for pull request #10 (merged 2026-12-18) |
| [`MINISTRY_ONE_PAGER.md`](MINISTRY_ONE_PAGER.md) | A non-technical summary of the electricity dashboard |
| [`reports/`](reports/) | Dated review, audit and test reports with their data files |
| [`screenshots/`](screenshots/) | Screenshots taken by the browser suites (synthetic map tiles and fictional fields) |

## Who reviews

The thread that writes a change does not review it. Review is done by a separate Claude thread started
fresh for the pull request and given the commit, the owner's request and the acceptance checks, not the
implementer's conclusions (`TARGET_ENVIRONMENT.md` §1.1). Until 2026-12-20 this was done with ChatGPT, so
entries before that date that say "independent reviewer" mean ChatGPT. Neither is external validation,
and neither replaces field observations.

## Status words

Use the words defined in [`SKILLS.md`](SKILLS.md): IMPLEMENTED, TESTED, INTEGRATION VERIFIED, LIVE VERIFIED,
FIELD VALIDATED, BLOCKED, PLANNED. Documents written on 2026-12-18 use an older set (NOT STARTED,
IN PROGRESS, IMPLEMENTED, VERIFIED, BLOCKED), where VERIFIED means "an automated test or recorded check is
cited"; it never meant field validation.
