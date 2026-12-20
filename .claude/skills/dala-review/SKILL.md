---
name: dala-review
description: Review a finished DALA diff against the original request and the current commit, reproduce the highest-risk claim, list omissions and residual risks, flag every statement that goes beyond its evidence, and write the independent review handoff entry. Use at the end of a task before reporting completion or asking for external review.
---

# DALA final review

Shared rules: [docs/SKILLS.md](../../../docs/SKILLS.md). This is a self-review by the same model that may have written the code. Say so in the handoff. It does not replace the independent review, which is a separate fresh thread that was not part of the implementation (`docs/TARGET_ENVIRONMENT.md` §1.1).

## Inputs

- The request or specification, the base and head commits (`git merge-base`, `git rev-parse HEAD`), and the report or pull request text that makes the claims.

## Steps

1. Read the request again and list each requirement. Read `git diff <base>...HEAD --stat`, then the diff.
2. Map every requirement to the change and the evidence for it. A requirement with no change, or a change with no requirement, is a finding.
3. Check the diff for: product changes outside the scope, secrets, absolute local paths, generated files, real farm data, edits that overlap open pull requests, weakened assertions and skipped tests.
4. Pick the **one** highest-risk claim (the one that would do most harm if false) and reproduce it yourself on the head commit. Do not re-run everything; do not invoke the other DALA skills in a chain. Use one only if a specific finding needs it.
5. Read every claim in the report against its evidence. Flag any that says more than was observed: "works" for "tests pass", "verified" for "mocked", "Safari" for "WebKit on Linux", "accurate" for "arithmetically correct", results quoted for a different SHA than the head.
6. If a commit follows the tested one (for example documentation only), name both SHAs and say what changed between them.
7. Write the handoff: a new entry at the top of `docs/REVIEW_HANDOFF.md`, earlier entries untouched. Keep it short and put long results in a report under `docs/reports/`.

## Handoff entry contents

Branch and commits; base and dependencies; changed components; mathematical changes (or "none"); commands to reproduce; tests run with totals; tests skipped and why; fixtures and input kinds; known limitations; open questions for the reviewer; deployment considerations; next steps.

## Evidence required

Head SHA, the reproduced claim with command and output, and a file:line for every finding.

## Stop when

Every requirement is mapped, the highest-risk claim is reproduced (or shown false), and the handoff entry is written. Fix findings within the task's scope, re-run the affected tests and update the entry.

## Result format

| Requirement | Change | Evidence | Verdict (met / partial / missing / overstated) |
| --- | --- | --- | --- |

Then: findings by severity with file:line; the reproduced claim; omissions; residual risks; overstated statements corrected; what remains unverified.
