# DALA | Target engineering environment

**Owner:** Suiun · **Design baseline:** 19 December 2026 · **Revision 2:** 20 December 2026 ·
**Repository:** [Suiunibraev/kg-energy-dashboard](https://github.com/Suiunibraev/kg-energy-dashboard)

This document describes the intended setup, what exists today, and why each choice was made. Use the
repository and the latest tests to determine what actually exists. A new session should be able to start
from a clean checkout, reproduce a result, review an isolated change and identify the exact version
running for farmers.

Status words follow `docs/SKILLS.md`: IMPLEMENTED, TESTED, INTEGRATION VERIFIED, LIVE VERIFIED, FIELD
VALIDATED, BLOCKED, PLANNED. **DEFERRED** here means decided against for now, with the condition that
reopens it.

## What changed in revision 2, and why

| # | Decision | Reason |
| --- | --- | --- |
| 1 | **ChatGPT is no longer the independent reviewer.** Review is done by a separate Claude review thread that starts with no memory of the implementation (§1.1). | The owner stopped using ChatGPT on 20 December 2026 (plan limits). Without a replacement, "independent review" would be the implementer checking its own work. |
| 2 | **Acceptance checks are written by the lead thread before implementation** and confirmed against the owner's request by the review thread. | That step was ChatGPT's. It must still happen before the code exists, or the checks get fitted to the result. |
| 3 | **Staging costs nothing for now:** the CI browser job (built frontend with a fixture backend) for behaviour, and a Vercel preview for appearance (§4). | A separate backend, database and storage need paid plans, and the owner has declined adding a card. The limits of this are written down in §4. |
| 4 | **Monitoring, PostGIS and incident tooling are DEFERRED** until a pilot (§5, §7). | No farmer uses the product yet. The baseline's own rule is "only when justified". Each has a named trigger. |
| 5 | **No required checks on `main` until the browser check is reliable** (§3.2). | The Chromium browser job failed once in five runs (`docs/KNOWN_ISSUES.md` T-04). A required check that fails at random blocks every merge and teaches people to ignore red. |
| 6 | **The model table is guidance only. No automatic routing.** | There is no measurement yet that routing saves time or usage, and it adds a moving part. |
| 7 | **One-command setup and a readiness report** (`scripts/dala/bootstrap.sh`, `scripts/dala/check_environment.py`, §3.1). | A fresh cloud thread starts with no project packages installed and WebKit unable to launch. That was found by running it, not assumed. |
| 8 | **Claude attribution is switched off in `.claude/settings.json`.** | The owner removes those lines by hand today. Unverified until a new thread commits with the file on `main`. |

## Operating model

Suiun owns product decisions, spending, access and release approval. Claude implements, computes, tests
and documents changes. A separate Claude review thread checks code, numerical reasoning and behaviour
from the code and the request, and returns reproducible findings. GitHub preserves the code, decisions
and evidence each of them needs. No work depends on any assistant remembering a previous conversation.

## 1. People, agents and responsibilities

Use one lead implementation thread per change. Split work only when assignments have separate outputs
and a clear benefit. Give each assignment a purpose, allowed files, input version, acceptance test and
stopping condition. Assign one writer to any shared file.

| Role | Deliverable |
| --- | --- |
| Lead engineer | Scope, acceptance checks, dependency order, integration, final diff and handoff |
| Backend engineer | API contracts, storage, failure handling and migration checks |
| Frontend engineer | Field mapping and analysis flows on desktop and mobile in English, Russian and Kyrgyz |
| Mathematics specialist | Independent reference calculations, assumptions, physical bounds and uncertainty |
| Data engineer | Satellite, weather and soil pipelines with dates, source, units and missing-data rules |
| QA engineer | Reproductions, automated tests, browser evidence and regressions |
| Infrastructure engineer | Reproducible environments, release checks, performance and recovery |
| Security reviewer | Defensive review of permissions, private data handling, secrets and isolation |
| Independent reviewer | A fresh review thread (§1.1): findings with a minimal reproduction and the expected behaviour |

These are roles. One Claude thread can cover several, except that the thread that wrote a change never
acts as its independent reviewer. Label self-review as self-review.

### 1.1 Independent review without ChatGPT

**What it is.** A new thread in this project, started for one pull request, that has not seen the
implementation conversation. It is given:

1. the repository, the pull request number and the exact head commit;
2. the owner's original request, in the owner's words;
3. the acceptance checks written before implementation.

It is **not** given the implementer's summary, conclusions or test results as facts. It may read the pull
request description and `docs/REVIEW_HANDOFF.md` to learn what is claimed, and treats each claim as
something to check.

**What it does.** Reads the diff and the code, runs the suites itself on the named commit, recomputes the
highest-risk numbers by a method that does not call the code under review (a hand calculation, a
published example or a separate script), and tries inputs the author did not. It changes nothing: no
commit, push, merge or deployment. It returns findings ordered by risk, each with the commit, the command,
the observed result and the expected one, and a list of what it could not check.

**What happens next.** The lead thread reproduces each finding, writes a test that fails on the reviewed
commit, fixes it, and records the outcome in `docs/REVIEW_HANDOFF.md`. A changed head needs a new review
of the change.

**What it is not.** The reviewer is the same model family as the implementer, so the two can share a
blind spot that a different vendor's model or a person might not. The review is independent of the
implementation's context, not of the model. Report it as "fresh-thread review", never as external
validation. Three things still need people and cannot be replaced by any thread: Russian and Kyrgyz
wording (a native speaker), agricultural accuracy (independent field observations) and release approval
(the owner).

**When to use it.** Changes to calculations, data handling, privacy, API contracts or deployment, and
any pull request the owner asks about. Documentation-only changes can skip it and say so.

### 1.2 Role files

The eight roles above exist as sub-agent definitions in `.claude/agents/` (`dala-backend`,
`dala-frontend`, `dala-math`, `dala-data`, `dala-qa`, `dala-infra`, `dala-security`, `dala-reviewer`),
added at the owner's request on 20 December 2026.

- **No role sets a model.** Each inherits the model of the thread that starts it, so the files add no
  routing (decision 6).
- **No role can start further agents**, and none may merge, deploy or push to `main`.
- **`dala-security` and `dala-reviewer` have no editing tools.** They keep the shell to run tests, so
  "changes nothing" there rests on their instructions, not on a technical lock.
- **Only the lead thread edits the shared records.** A role returns text for the lead to place.
- **The lead thread alone is still the default.** A role starts with no context and uses allowance of
  its own. Use one when the work has a separate output and a written brief (purpose, allowed files, input
  commit, acceptance test, stopping condition).
- **`dala-reviewer` started by the thread that wrote the change is a pre-check.** That thread writes its
  brief, so it is less independent than the fresh thread in §1.1, which remains the independent review.

`backend/tests/test_dala_agents.py` holds these limits in CI. Observed on 20 December 2026 at
`834d780`: after a session restart on this branch, Claude Code listed all eight roles with the intended
tool limits (six with everything except starting agents; the two review roles with Read, Grep, Glob, Bash
and Skill only). **Unverified:** an actual run of any role, and whether skill preloading works.

## 2. Model and tool selection (guidance, not automation)

| Work | Starting approach | Escalation rule |
| --- | --- | --- |
| Difficult numerical reasoning, cross-system design, unresolved defects | The strongest model available to the thread | Ask for a reference derivation and an independently checkable test |
| Scoped implementation and routine tests | The thread's default model | Escalate when a reproduced defect remains unresolved or requirements conflict |
| Formatting and routine summaries | A lighter model where available | Review changes to scientific meaning, translations and units |
| Calculations, comparisons and repeatable checks | Versioned Python, Node and CI scripts | Investigate unexpected results before updating expected values |
| Independent review | A fresh review thread working from the pull request revision and the acceptance checks (§1.1) | Return a minimal reproduction and the expected behaviour |

The owner chooses a thread's model. Nothing switches models automatically. Before adding routing,
compare elapsed time, usage, retries, missed defects and quality on similar tasks.

**Plugins and connectors, as observed in a project thread on 20 December 2026.**

| Tool | State | Use |
| --- | --- | --- |
| Superpowers | available | debugging, test-first work, verification before a completion claim |
| Engineering | available | architecture records, deployment checklists, documentation |
| Design, frontend-design | available | usability and accessibility review; requested visual changes |
| Data | available | analysis and validation checks |
| Context7 | connected | current documentation for public libraries |
| GitHub | available through the `gh` command, this repository only | branches, pull requests, CI results |
| Vercel | connected | read deployments, settings and logs. Changes stay with the owner |
| Render | connected, **no workspace selected** | not usable until the owner names the workspace. The live backend version is readable without it at `/api/v1/fields/analysis/status` on the production site |
| Playwright plugin | enabled on the account; its tools appear only through the owner's linked computer, not in the cloud checkout | not needed: browser evidence comes from the repository's own suites (`docs/TESTING.md`) |

Nothing else needs installing. Do not call every plugin on every task; a skill is used when the activity
matches it. Verify availability inside a new thread before depending on a tool, and never report a tool
as used when it was not.

## 3. Repository and automated checks

### 3.1 Starting a session

```bash
bash scripts/dala/bootstrap.sh                 # install what the lock files name, then report
python scripts/dala/check_environment.py       # report only; --quick skips browsers, --network probes provider hosts
```

The report marks each item READY, MISSING (required: exit code 1), WARNING (optional) or SKIPPED (not
checked, never a pass). It reads and installs nothing itself. Observed on a fresh cloud thread on 20
December 2026 before the bootstrap: backend packages and `frontend/node_modules` absent, Chromium present,
WebKit unable to launch. After it: all READY.

### 3.2 Skills and checks

The eight DALA skills live in `.claude/skills/<name>/SKILL.md`; shared rules are in `docs/SKILLS.md`.

| Skill | Question it must answer |
| --- | --- |
| `/dala-audit` | Which components can this change break, and how would we know? |
| `/dala-math` | Are the formulas, units, limits and reference values correct? |
| `/dala-test` | Which automated and browser cases actually passed on this revision? |
| `/dala-debug` | What reproduces the defect and what regression test prevents it? |
| `/dala-data` | Are sources, observation times, coverage and missing values trustworthy? |
| `/dala-merge-check` | Will the proposed pull request order integrate against current main? |
| `/dala-release` | Is there enough evidence to recommend a release for owner approval? |
| `/dala-review` | What is still unproven, and can another reviewer reproduce the claims? |

Discovery and invocation were observed once on 20 December 2026 (`docs/KNOWN_ISSUES.md` ENV-05): after
a session restarted on a checkout that contained the skills, all eight were listed and `dala-math` ran
when invoked, giving 12.5 h and 34.72 h, not feasible. A session that starts before the files exist does
not see them. Still unverified: a brand-new thread started from `main`.

On each pull request CI runs the backend and root tests, the frontend unit tests, lint, type check and
build, and the browser job (Chromium and Playwright WebKit against fixtures). Record skipped cases
explicitly. Keep deterministic fixture tests separate from optional live-provider checks. Scheduled
dependency and performance checks are DEFERRED until there is a release cadence to protect.

For dependent pull requests follow `CLAUDE.md`: record target branches and commits, rehearse the actual
merge method in disposable local state (`scripts/dala/merge_check.py`), and retest the combined tree.

**Branch protection (recommended to the owner, not applied).** The repository is public, so protection
is available at no cost. Today `main` has none. Recommended order:

1. Now: nothing required. The browser check is being repaired (T-04).
2. After the repair: wait for 20 consecutive green runs of both browser jobs. If the true failure rate
   were still one in five, 20 clean runs in a row would happen about 1 % of the time (0.8²⁰ ≈ 0.012).
3. Then, in GitHub → Settings → Branches → Add rule for `main`: require a pull request before merging;
   require the status checks `backend`, `frontend`, `browser (chromium)` and `browser (webkit)`; block
   force pushes and deletion. Do **not** require approvals (a single owner cannot approve their own pull
   request) and leave "Do not allow bypassing" off, so the owner can still merge if a check breaks. That
   bypass is the recovery path.
4. Optional: Settings → General → Pull Requests, untick squash and rebase merging. Stacked branches need
   merge commits (`CLAUDE.md` rule 5) and both other methods are currently allowed.

## 4. Development, staging and production

| Environment | What it is today | Data and access | Exit condition |
| --- | --- | --- | --- |
| Development | A cloud thread's checkout or a laptop, prepared by `scripts/dala/bootstrap.sh` | Fixtures, no production credentials | A clean checkout reproduces the bug and verifies the fix |
| Staging, behaviour | The CI `browser` job: the built frontend and `scripts/fieldanalysis/fixture_backend.py` on loopback | Fictional field, synthetic satellite values, recorded weather and soil. The runner refuses any non-loopback destination | A complete user journey and a provider-outage case pass in Chromium and WebKit on the exact commit |
| Staging, appearance | The Vercel preview of the pull request | Must not reach the production API (see below) | Layout, languages and the field-mapping page look right on a phone and a desktop |
| Production | Vercel (frontend) and Render (backend), deployed from `main` | Owner-approved revision | Frontend commit, backend version, API health and one safe user journey verified after release |

**Open gap, needs the owner (manual step 1).** The Vercel variable `BACKEND_URL` is set once for both
Production and Preview, so every pull request preview calls the production backend
(`docs/DEPLOYMENT.md` says the same). That fails the isolation requirement. Fix: restrict `BACKEND_URL` to
Production. A preview then has no backend: the field-mapping page works (it runs in the browser), and
sections that need the API show their "unavailable" state. That is the intended meaning of "appearance
only".

**What free staging cannot show.** There is no deployed staging backend, so these stay unverified until
production: the Render build of the backend's native dependencies (`docs/KNOWN_ISSUES.md` FA-06), cold
starts, real provider calls from the server, and a rehearsed rollback on real infrastructure. Version
compatibility between old and new frontend and backend is covered on fixtures (`docs/DEPLOYMENT.md`).

**When to pay for real staging (owner decision).** Before the first real farmer's data is stored on a
server, or before the first database migration, whichever comes first. From then a mistake costs
someone's data, not a redeploy.

Inspect automatic deployment triggers before merging: a merge to `main` can deploy both services without a further step.
Deployment and rollback decisions stay with Suiun. Record which revision to restore and whether database
changes are reversible.

## 5. Monitoring and incident response — DEFERRED until a pilot

Nothing is added now. Available today at no cost: the Vercel and Render dashboards, and the live backend
version at `/api/v1/fields/analysis/status`.

Trigger: the first pilot grower is invited. Then, in this order: uptime and error tracking for the
backend, frontend error reporting, provider failure and stale-forecast counts, cost tracking. Before
anything is switched on in production, inspect outgoing event payloads for coordinates, field shapes,
notes, identifiers, request bodies and credentials, and exclude them. Establish baselines before alert
thresholds. A healthy server returning unusable data is not a healthy analysis. Approve production
monitoring separately. Every incident records owner, user impact, timeline, cause, fix, regression case
and recovery evidence.

## 6. Scientific and mathematical validation

Unchanged from the baseline.

- **Numerical correctness.** Keep reference examples independent of the production calculation. Check
  units, conservation, soil bounds, missing values and impossible schedules. A 1 ha field needing 10 mm
  net requires 100 m³ net, 125 m³ gross at 80 % efficiency, and 12.5 hours at 10 m³/h. A 34.72-hour
  requirement cannot fit in one day (`scripts/dala/irrigation_check.py`).
- **Data quality.** Preserve source, timestamp, location precision, units, calibration, cloud mask and
  coverage. Zero usable pixels means unavailable. Separate synthetic data, recorded provider responses,
  live integrations and independent measurements.
- **Forecast evaluation.** Freeze inputs and predictions at issue time. Retain corrections with their
  availability dates. Separate forecasts from hindcasts. Hold out later periods and independent fields.
  Compare models on common usable observations and report dropped counts and reasons. Apply sample
  thresholds after filtering. The persistence baseline limit is exactly 240 hours under the current
  method (`docs/evaluation/METHOD.md`).
- **Uncertainty and model comparison.** Compare against persistence and climatology. Report bias, MAE,
  RMSE, interval coverage and width by forecast horizon. Use seeded simulations with a convergence
  criterion. Measure sensitivity to input errors. Report missing or unrepresentative groups.
- **Field evidence.** Obtain consent and collect independent dated readings, measured irrigation, crop
  stage and site conditions. Preserve a final evaluation set. Record the limits of any accuracy claim.
  A successful synthetic run cannot establish agricultural accuracy. No field evidence exists yet.

Track dataset versions, code revisions, model settings, random seeds and results with reproducible
manifests. Specialist experiment or data versioning tools are DEFERRED until they solve a measured problem.

## 7. Data infrastructure, privacy and recovery

**Today.** Fields are stored in the browser (IndexedDB). The pilot store is append-only files
(`docs/pilot/`). Accounts and cloud sync exist in code and are off by default; they cannot be deployed
until a sign-in provider and a database exist.

**Managed PostgreSQL with PostGIS is DEFERRED.** Trigger: the owner approves the pilot and the spending
for it. Reason: a shared database is the first component that holds other people's data and the first
that costs money every month; neither is justified before there are users.

When it is adopted: separate pilot and production data, least-privilege service accounts, separate
credentials per environment, explicit consent, role-based access, documented retention and deletion,
encrypted backups with a restore tested in isolation, and a test that one participant cannot read
another's records. Version historical environmental inputs, respect commercial licences (the Open-Meteo
free tier and the EOX basemap are non-commercial only), cache repeated reads, and add queues only when
observed load requires them.

**The repository is public.** Raw farmer information, real field geometry, credentials and private
notes never go into GitHub, test fixtures, reports or third-party tools.

## 8. Engineering knowledge and continuity

Start at `docs/`. Read the working branch for unmerged changes. Keep shared documents concise and move
detailed evidence to revision-specific reports under `docs/reports/`.

| Record | Purpose |
| --- | --- |
| `CLAUDE.md`, `docs/SKILLS.md`, this file | Standing conventions, skill usage, the intended setup |
| `docs/HANDOFF.md`, `docs/REVIEW_HANDOFF.md` | Current work, reproduction steps and the review record |
| `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` | System boundaries, alternatives and reasons for decisions |
| `docs/MATHEMATICS.md`, `docs/TESTING.md` | Equations, sources, tolerances, checks and limitations |
| `docs/KNOWN_ISSUES.md`, `docs/CHANGELOG.md`, `docs/ROADMAP.md` | Risks, history and priorities |
| `docs/DEPLOYMENT.md` | Rollout order, version checks and rollback |

**Three places hold standing knowledge, in this order of authority:** the repository (code, tests and
these documents), the project instructions the owner sets in Claude, and the project memory shared by
Claude threads. Memory holds working notes and is checked against the repository before use.

**Importing ChatGPT's memory.** It arrives as unverified notes about a past state. Each item is either
already in the repository, a preference of the owner's (kept in project memory), or a claim to check
before anyone relies on it. Nothing imported overrides the repository, and no credentials, farm
coordinates or personal details of other people are imported.

Extend existing records first. Create a dedicated file only where that improves navigation or prevents
conflicting edits.

## End-to-end workflow

```mermaid
flowchart TD
    Owner["Suiun sets the goal"] --> Spec["Lead thread writes acceptance checks"]
    Spec --> Lead["Lead thread scopes the work"]
    Lead --> Build["Engineering changes"]
    Lead --> Math["Scientific checks when relevant"]
    Lead --> QA["Test design and failure cases"]
    Build --> PR["One draft PR and handoff"]
    Math --> PR
    QA --> PR
    PR --> CI{"Automated checks pass, including the fixture browser job?"}
    CI -->|No| Lead
    CI -->|Yes| Preview["Check the Vercel preview for appearance"]
    Preview --> Review{"Fresh review thread: findings resolved?"}
    Review -->|No| Lead
    Review -->|Yes| Decision{"Suiun authorizes release?"}
    Decision -->|Wait| Hold["Keep the draft or revise scope"]
    Decision -->|Yes| Deploy["Merge: backend first, then frontend"]
    Deploy --> Live["Verify live version and health"]
    Live --> Pilot["Later: consented field observations and monitoring"]
    Pilot --> Spec
```

For documentation-only changes, say why the preview, the review thread or field checks do not apply.
Recheck any changed revision before release. Distinguish implemented, tested, integrated, live verified
and field validated in every report.

## Automation boundaries

| Automated today | Delegated to Claude within a defined task | Kept with Suiun |
| --- | --- | --- |
| CI on every pull request: tests, lint, types, build, fixture browser job, skill file validation | Investigate failures, write regression tests, propose fixes, prepare a draft pull request | Authorize a merge, deployment, rollback or new production service |
| Session setup and readiness report (`scripts/dala/bootstrap.sh`) | Rehearse merge orders, run the review thread's findings to ground | Grant permissions, sign in, approve costs, handle secrets, change branch protection |
| Independent irrigation arithmetic and merge rehearsal scripts | Investigate unexpected results and state limitations | Approve farmer participation, data sharing and product accuracy claims |

Not automated on purpose: model routing, scheduled dependency reports, monitoring, deployment.

## Manual steps for the owner

| # | Step | Why | Where |
| --- | --- | --- | --- |
| 1 | Restrict `BACKEND_URL` to Production | Previews currently call the production backend | Vercel → project `kg-energy-dashboard` → Settings → Environment Variables → edit `BACKEND_URL` → untick Preview → Save |
| 2 | Replace the ChatGPT line in the project instructions | They still name ChatGPT as reviewer | Claude → Project settings → Instructions. Suggested text: "A separate Claude review thread, started fresh for each pull request and given the code and the request but not the implementer's conclusions, independently reviews implementation, mathematics, architecture and product decisions. It is a fresh-thread review, not external validation." |
| 3 | Paste ChatGPT's memory export into the project chat | So its context is not lost | In ChatGPT ask for everything it remembers about DALA and about how you like to work, then paste the answer. Remove any password, key or real farm location first |
| 4 | Add one line to the cloud environment's setup script, after this file is on `main` | New threads then start with packages installed and WebKit working | Claude → Project settings → Environment → Setup script, append: `[ -f scripts/dala/bootstrap.sh ] && bash scripts/dala/bootstrap.sh --quick \|\| true`. Unverified: whether the script runs inside the checkout. If it does not, a thread runs the bootstrap itself in under a minute |
| 5 | Name the Render workspace when a thread asks | Only needed to read Render deployments directly | In a thread |
| 6 | Branch protection, later | See §3.2 for the conditions and the exact settings | GitHub → Settings → Branches |
| 7 | Find a native Russian and a native Kyrgyz reader | Translations stay drafts until a person reviews them | Outside the tools |

**Definition of ready.** A new thread can locate the right revision, run the bootstrap and the checks,
and explain their limits. A reviewer can reproduce a failed case, verify the correction, see what remains
untested and identify the deployed version. A failed check prevents a premature release. A production
incident or field observation leads to a tracked improvement.
