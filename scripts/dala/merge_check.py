#!/usr/bin/env python3
"""Rehearse a pull-request merge order in a throwaway worktree (used by the dala-merge-check skill).

Read-only towards GitHub: it fetches, never pushes, and never touches your branches or working tree.
The rehearsal happens on a detached HEAD in a temporary worktree that is removed afterwards.

  python scripts/dala/merge_check.py --order 15,16
  python scripts/dala/merge_check.py --order 15,16 --also HEAD            # then merge a local ref too
  python scripts/dala/merge_check.py --order 15,16 --expect 15=626ba0d    # fail if the head moved
  python scripts/dala/merge_check.py --order 15,16 --keep                 # keep the worktree for tests

What it reports, per PR: draft state, base branch, live head and base SHA, GitHub's own mergeable
flag (against the PR's current base), then the result of merging each head, in the given order, onto
the live default branch with a merge commit. GitHub's flag and the rehearsal answer different
questions and are printed separately. A clean rehearsal is not a test result: run the combined
suites in the kept worktree (--keep) before calling a stack ready.

Needs `git` and, for PR metadata, the `gh` CLI. Without `gh` it falls back to refs/pull/<n>/head and
reports draft, base and mergeable as unknown (never as passing).
Exit code: 0 clean, 1 conflict or a moved head, 2 usage or environment problem (including an --expect
for a PR outside --order, an empty or short SHA, or two different SHAs for one PR).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(args: list[str], cwd: Path = ROOT, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(args, cwd=cwd, text=True, capture_output=True)
    if check and p.returncode:
        raise RuntimeError(f"{' '.join(args)} failed:\n{p.stderr.strip() or p.stdout.strip()}")
    return p


def repo_slug() -> str | None:
    url = run(["git", "remote", "get-url", "origin"], check=False).stdout.strip()
    tail = url.removesuffix(".git").replace(":", "/").split("/")[-2:]
    return "/".join(tail) if len(tail) == 2 and all(tail) else None


def pr_info(slug: str | None, number: int) -> dict:
    """Live PR metadata from the GitHub API; unknown fields stay None."""
    info = {"number": number, "source": "git refs only", "draft": None, "state": None, "base": None, "baseSha": None, "head": None, "headSha": None, "mergeable": None, "mergeableState": None}
    if slug and shutil.which("gh"):
        p = run(["gh", "api", f"repos/{slug}/pulls/{number}"], check=False)
        if p.returncode == 0:
            d = json.loads(p.stdout)
            info.update(source="GitHub API", draft=d["draft"], state=d["state"], base=d["base"]["ref"], baseSha=d["base"]["sha"], head=d["head"]["ref"], headSha=d["head"]["sha"], mergeable=d.get("mergeable"), mergeableState=d.get("mergeable_state"))
    return info


def parse_order(text: str) -> list[int]:
    """PR numbers in merge order: positive integers, each at most once."""
    order = []
    for part in text.split(","):
        part = part.strip()
        if not part.isdecimal() or int(part) < 1:
            raise ValueError(f"--order takes positive PR numbers separated by commas, got {text!r}")
        order.append(int(part))
    if len(set(order)) != len(order):
        raise ValueError(f"--order lists a PR more than once: {text!r}")
    return order


def parse_expectations(order: list[int], items: list[str]) -> dict[int, str]:
    """Validate ``--expect N=SHA`` values. Anything that could let a stale head pass is refused:

    * N must be one of the PRs in ``--order`` (an expectation for a PR that is not checked proves nothing);
    * SHA must be 7 to 40 hexadecimal characters (an empty or short prefix matches every head);
    * two different SHAs for the same PR are a contradiction, not "last one wins".
    The same SHA repeated for a PR is accepted once.
    """
    expect: dict[int, str] = {}
    for item in items:
        number, sep, sha = item.partition("=")
        number, sha = number.strip(), sha.strip().lower()
        if not sep or not number.isdecimal():
            raise ValueError(f"--expect {item!r}: use N=SHA with a PR number N")
        n = int(number)
        if n not in order:
            raise ValueError(f"--expect {item!r}: PR #{n} is not in --order {order}, so its head would never be checked")
        if not 7 <= len(sha) <= 40 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError(f"--expect {item!r}: the SHA must be 7 to 40 hexadecimal characters")
        if n in expect and expect[n] != sha:
            raise ValueError(f"--expect gives two different SHAs for PR #{n}: {expect[n]} and {sha}")
        expect[n] = sha
    return expect


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rehearse a PR merge order locally. Never pushes.")
    ap.add_argument("--order", required=True, help="PR numbers in the intended merge order, e.g. 15,16")
    ap.add_argument("--also", action="append", default=[], help="extra local ref to merge last (repeatable)")
    ap.add_argument("--base", default=None, help="branch to start from (default: the remote default branch)")
    ap.add_argument("--expect", action="append", default=[], help="N=SHA: fail if PR N's live head does not start with SHA")
    ap.add_argument("--keep", action="store_true", help="keep the worktree and print its path")
    ap.add_argument("--json", default=None, help="write the report to this file")
    a = ap.parse_args(argv)
    try:
        order = parse_order(a.order)
        expect = parse_expectations(order, a.expect)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2

    slug = repo_slug()
    base = a.base
    if not base:
        head = run(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], check=False).stdout.strip()
        base = head.split("/", 1)[1] if "/" in head else "main"
    try:
        run(["git", "fetch", "--quiet", "origin", base])
        base_sha = run(["git", "rev-parse", "FETCH_HEAD"]).stdout.strip()
        prs = []
        for n in order:
            info = pr_info(slug, n)
            run(["git", "fetch", "--quiet", "origin", f"refs/pull/{n}/head"])
            fetched = run(["git", "rev-parse", "FETCH_HEAD"]).stdout.strip()
            if info["headSha"] and info["headSha"] != fetched:
                print(f"PR #{n}: the API head {info['headSha'][:7]} and the fetched ref {fetched[:7]} differ; the head moved during the check. Run again.", file=sys.stderr)
                return 1
            info["headSha"] = fetched
            prs.append(info)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 2

    report = {"repository": slug, "base": base, "baseSha": base_sha, "method": "merge commit (--no-ff)", "pullRequests": prs, "steps": [], "pushed": False}
    print(f"Repository {slug}; base {base} at {base_sha[:7]}; rehearsal method: merge commit\n")
    stale = False
    for p in prs:
        print(f"PR #{p['number']} [{p['source']}]: state {p['state']}, draft {p['draft']}, base {p['base']} @ {(p['baseSha'] or 'unknown')[:7]}, head {p['headSha'][:7]}, GitHub mergeable {p['mergeable']} ({p['mergeableState']})")
        want = expect.get(p["number"])
        if want and not p["headSha"].startswith(want):
            stale = True
            print(f"  STALE: expected head {want}, live head is {p['headSha'][:7]}. Earlier test or CI evidence does not apply to this head.")
        if p["state"] not in (None, "open"):
            print(f"  NOTE: PR #{p['number']} is {p['state']}; it should not be in the remaining order.")
    report["stale"] = stale
    if stale:
        if a.json:
            Path(a.json).write_text(json.dumps(report, indent=2))
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="dala-merge-check-"))
    wt = tmp / "wt"
    ident = ["-c", "user.name=merge-rehearsal", "-c", "user.email=merge-rehearsal@localhost", "-c", "commit.gpgsign=false"]
    ok = True
    try:
        run(["git", "worktree", "add", "--quiet", "--detach", str(wt), base_sha])
        steps = [(f"PR #{p['number']}", p["headSha"]) for p in prs]
        for ref in a.also:
            steps.append((ref, run(["git", "rev-parse", ref]).stdout.strip()))
        for label, sha in steps:
            m = run(["git", *ident, "merge", "--no-ff", "--no-edit", sha], cwd=wt, check=False)
            if m.returncode:
                files = run(["git", "diff", "--name-only", "--diff-filter=U"], cwd=wt, check=False).stdout.split()
                report["steps"].append({"merge": label, "sha": sha, "clean": False, "conflicts": files})
                print(f"\nCONFLICT merging {label} ({sha[:7]}): {', '.join(files) or m.stdout.strip()}")
                print("Stopped here. Later steps were not attempted, so nothing is known about them.")
                ok = False
                break
            tip = run(["git", "rev-parse", "HEAD"], cwd=wt).stdout.strip()
            report["steps"].append({"merge": label, "sha": sha, "clean": True, "result": tip})
            print(f"clean: {label} ({sha[:7]}) -> rehearsal commit {tip[:7]}")
        if ok:
            print("\nRehearsal merged cleanly. This is not a test result: run the combined suites on it before reporting readiness.")
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 2
    finally:
        if a.keep and ok:
            report["worktree"] = str(wt)
            print(f"Worktree kept at {wt} (detached; remove with: git worktree remove --force {wt})")
        else:
            run(["git", "merge", "--abort"], cwd=wt, check=False)
            run(["git", "worktree", "remove", "--force", str(wt)], check=False)
            shutil.rmtree(tmp, ignore_errors=True)
        if a.json:
            Path(a.json).write_text(json.dumps(report, indent=2))
    print("Nothing was pushed; no branch was changed.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
