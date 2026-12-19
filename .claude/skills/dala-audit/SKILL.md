---
name: dala-audit
description: Trace one DALA change or behaviour end to end across the browser UI, the API, storage and external providers, and report defects with severity, path, reproducible evidence, impact and a proposed regression test. Use when asked to audit a feature, a pull request or a data flow, or to check failure handling, privacy, version compatibility or performance of something specific.
---

# DALA audit

Shared rules (status words, evidence, input kinds, safety, when to stop): [docs/SKILLS.md](../../../docs/SKILLS.md).

## Inputs

- What to audit: a diff, a pull request number, or one user journey (for example "analyse a field").
- The commit to audit. Default: the current `HEAD`; record its SHA first.

## Steps

1. Read `docs/ARCHITECTURE.md` and `docs/KNOWN_ISSUES.md` for the area, so known items are not re-reported as new.
2. Write the path the data takes, naming the file at each hop:
   - UI: `frontend/features/`, `frontend/components/`, `frontend/lib/land/`
   - request building and response checks: `frontend/lib/land/analysis/` (payload, client)
   - API: `backend/app/api/` (`fields.py`, `land.py`), validation in `backend/app/main.py`
   - calculations: `backend/app/fieldanalysis/`
   - storage: browser IndexedDB (`frontend/lib/land/storage/`), optional sync (`backend/app/land/`, off by default)
   - providers: `backend/app/fieldanalysis/providers/`
3. At each hop, check the five questions below and collect evidence by running something, not by reading alone:
   - **Failure handling**: provider down, timeout, malformed response, cancelled request, failed write. Does the user see a reason, and does the field stay usable?
   - **Privacy**: what leaves the device, and only after consent? No names, notes, ids or other fields' coordinates in requests or logs; validation errors must not echo inputs.
   - **Compatibility**: response schema versions (`BALANCE_SCHEMA` in the frontend equals `PLAN_SCHEMA` in the backend); old page with new API and new page with old API.
   - **Integrity**: nothing dropped silently, unavailable never shown as zero, units stated.
   - **Performance**: request count per action, payload size, repeated provider calls, caps (500 farms or fields per sync request).
4. For each suspected defect, try to reproduce it with the smallest command or test. Mark it **reproduced** or **hypothesis**.
5. Do not fix product code. Propose the regression test that would fail today.

## Evidence required

Commit SHA, command or file:line, observed output, input kind. A screenshot or log excerpt may support a finding but does not replace the command.

## Stop when

Every hop has an answer for the five questions, or a hop cannot be exercised (say why). Stop before any change outside the working branch.

## Result format

| ID | Severity | Path (file:line) | Evidence | Reproduced? | Impact | Proposed regression test |
| --- | --- | --- | --- | --- | --- | --- |

Severity: critical (wrong numbers shown as valid, data loss, private data leaves), high, medium, low.
Then: hops not exercised and why; known issues confirmed; residual risks.
