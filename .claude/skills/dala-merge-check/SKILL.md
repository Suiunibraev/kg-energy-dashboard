---
name: dala-merge-check
description: Check whether one or more DALA pull requests can merge in a stated order by reading live base and head SHAs, draft state, conflicts and CI from GitHub, then rehearsing the exact merge order in a throwaway local worktree and testing the combined result. Use before calling any pull request or stack merge-ready, after any head or base changes, or when asked about merge order. Makes no remote changes.
---

# DALA merge check

Shared rules: [docs/SKILLS.md](../../../docs/SKILLS.md). A green pull request proves only that its own head passed against its own base. It never proves that a stack merges.

## Inputs

- The pull request numbers in the intended merge order, and the merge method (this repository uses merge commits for stacked branches; squash or rebase breaks dependants).
- Any earlier evidence to be reused, with the SHA it was observed on.

## Steps

1. Read the live state. For each pull request: number, draft, base branch and SHA, head SHA, GitHub's mergeable flag, and the check runs **for that head SHA** (`gh api repos/<owner>/<repo>/commits/<head-sha>/check-runs`). Checks on any other SHA are stale: say so and do not count them.
2. Rehearse the order: `python scripts/dala/merge_check.py --order <n1>,<n2> --keep`. Add `--expect <n>=<sha>` for each SHA that earlier evidence relies on; the script exits 1 if a head has moved. Add `--also <ref>` to include a local branch.
3. On a conflict, stop. Report the files. Resolve nothing on the real branches. Append-only docs (`CHANGELOG`, `REVIEW_HANDOFF`, `HANDOFF`, `TESTING`, `KNOWN_ISSUES`, `DECISIONS`, `MATHEMATICS`) are resolved by keeping both sides; a blind "keep both" on code can duplicate declarations, so read it.
4. On a clean rehearsal, test the combined result in the kept worktree with the suites the `dala-test` skill selects for the union of the changes. Check that shared docs kept every entry exactly once.
5. Remove the worktree (`git worktree remove --force <path>`). Confirm `git status` and the branch list are unchanged.
6. Before reporting, read the head and base SHAs again. If any changed, repeat from step 1 for the affected pull requests.

## Never

Push, merge, retarget, rebase, force-push, close, or edit a pull request or anyone's branch.

## Evidence required

Time of the read, each SHA, the script output, the rehearsal commit, test totals on the rehearsal commit.

## Stop when

The order is rehearsed and tested on live SHAs, or the first conflict or moved head is found.

## Result format

| PR | Draft | Base @ SHA | Head SHA | GitHub mergeable (own base) | CI on this head | Rehearsed in order | Combined tests |
| --- | --- | --- | --- | --- | --- | --- | --- |

Report GitHub's status and the rehearsal as separate columns. Then: merge order and method, branches needing a refresh after each merge, anything unknown.
