---
name: dala-debug
description: Debug a reported DALA defect by capturing expected versus actual behaviour, reducing it to a minimal reproduction, finding the root cause and proposing a failing regression test. Use for any bug report, failing test or unexpected number. Implements a product fix only when the current task explicitly includes one, then verifies the original failure and nearby cases.
---

# DALA debugging

Shared rules: [docs/SKILLS.md](../../../docs/SKILLS.md). No fix before a root cause. No root cause before a reproduction.

## Inputs

- The report: what was done, what was expected, what happened, where (page, API route, commit, browser).
- Whether a product fix is in scope. If the task does not say so, it is not.

## Steps

1. **State** expected and actual behaviour in one sentence each, with units where numbers are involved.
2. **Reproduce** on a recorded commit with fictional data. If it cannot be reproduced, say so and list what was tried; the report stays a hypothesis.
3. **Minimize**: the smallest input, the single request, or the one function call that still fails. Prefer a unit test over a browser test when both reproduce it.
4. **Root cause**: follow the data back from the wrong output to the first place it is wrong. Read the exact error. Check `git log` for the last change to that code. Change one thing at a time. After three failed fix attempts, stop and question the design.
5. **Regression test**: write the test that fails now for the right reason. Put it beside the existing tests for that module (`backend/tests/`, `frontend/lib/**/__tests__/`, or a check in the matching `frontend/e2e/` suite).
6. **Fix only if in scope**: the smallest permanent change at the root cause. Then show the regression test failing before and passing after, re-run the suites for that area (see the `dala-test` skill), and check nearby cases: the same pattern in sibling functions, the other languages, the other storage implementation, phone layout.
7. If a fix is out of scope: deliver the reproduction, root cause, failing test (not committed into a passing suite) and a suggested fix for a separate decision.

## Never

Silence an error, loosen an assertion, change an expected value to match the output, or add a retry or timeout to hide a cause.

## Evidence required

Commit SHA, reproduction command and its output, file:line of the root cause, the regression test's failing output, and after an authorized fix its passing output.

## Stop when

The root cause is shown and a failing regression test exists (fix out of scope), or the fix is verified on the original failure and nearby cases (fix in scope), or reproduction failed and that is reported.

## Result format

- Expected / Actual
- Reproduction (command, commit, inputs)
- Root cause (file:line, why)
- Regression test (name, failing output)
- Fix (applied or proposed) and verification
- Nearby cases checked
- Remaining risk
