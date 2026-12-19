"""Regression tests for scripts/dala/merge_check.py (tooling; no product code, no network, no real git).

Independent review of 1ce757f found three argument combinations that exited 0 although the stale-head
check they asked for could not have been performed:
  --order 17 --expect 16=0000000                      (expectation for a PR that is not being checked)
  --order 17 --expect 17=                             (empty SHA: a prefix that matches every head)
  --order 17 --expect 17=0000000 --expect 17=1ce757f  (two different expectations; the last one won)
"""

from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("merge_check", ROOT / "scripts" / "dala" / "merge_check.py")
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)

HEAD_17 = "1ce757f05beb8c395a05b878e58e392636be4f51"
BASE = "863d15a3bc775f62be88715280dee1025934464d"


@pytest.fixture
def fake_git(monkeypatch):
    """Replace every git and GitHub call. Records the calls; every merge 'succeeds'."""
    calls: list[list[str]] = []

    def run(args, cwd=None, check=True):
        calls.append(list(args))
        out = ""
        if args[:2] == ["git", "rev-parse"]:
            out = BASE if calls[-2][:3] == ["git", "fetch", "--quiet"] and calls[-2][-1] == "main" else HEAD_17
        if args[:3] == ["git", "symbolic-ref", "--short"]:
            out = "origin/main"
        if args[:3] == ["git", "remote", "get-url"]:
            out = "https://github.com/example/repo.git"
        return types.SimpleNamespace(returncode=0, stdout=out + "\n", stderr="")

    def pr_info(slug, number):
        return {"number": number, "source": "test double", "draft": True, "state": "open", "base": "main", "baseSha": BASE, "head": "branch", "headSha": HEAD_17, "mergeable": True, "mergeableState": "clean"}

    monkeypatch.setattr(mc, "run", run)
    monkeypatch.setattr(mc, "pr_info", pr_info)
    return calls


@pytest.mark.parametrize("argv", [
    ["--order", "17", "--expect", "16=0000000"],
    ["--order", "17", "--expect", "17="],
    ["--order", "17", "--expect", "17=0000000", "--expect", f"17={HEAD_17[:7]}"],
], ids=["pr-outside-order", "empty-sha", "conflicting-duplicates"])
def test_reviewer_cases_are_refused_before_any_git_call(argv, fake_git, capsys):
    assert mc.main(argv) == 2
    assert fake_git == [], "a refused expectation must not reach git or GitHub"
    assert "--expect" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["17", "17=abc", "17=zzzzzzz", "17=0000000=1", "x=0000000", "=0000000", "17=" + "0" * 41, "-17=0000000", "0=0000000"])
def test_malformed_expectations_are_refused(value, fake_git):
    assert mc.main(["--order", "17", f"--expect={value}"]) == 2
    assert fake_git == []


@pytest.mark.parametrize("order", ["", "17,17", "17,x", "0", "-3"])
def test_bad_order_is_refused(order, fake_git):
    assert mc.main(["--order", order]) == 2
    assert fake_git == []


def test_parse_expectations_accepts_valid_forms():
    assert mc.parse_expectations([15, 16], ["15=626BA0D", "16=4f9944d1"]) == {15: "626ba0d", 16: "4f9944d1"}
    # the same expectation given twice is redundant, not a conflict
    assert mc.parse_expectations([17], ["17=1ce757f", "17=1CE757F"]) == {17: "1ce757f"}
    assert mc.parse_expectations([17], []) == {}


def test_matching_expectation_runs_the_rehearsal(fake_git, capsys):
    assert mc.main(["--order", "17", "--expect", f"17={HEAD_17[:7]}"]) == 0
    out = capsys.readouterr().out
    assert "clean: PR #17" in out and "Nothing was pushed" in out
    assert not any(c[:2] == ["git", "push"] for c in fake_git)
    assert any(c[:3] == ["git", "worktree", "add"] for c in fake_git)


def test_full_length_expectation_matches(fake_git):
    assert mc.main(["--order", "17", "--expect", f"17={HEAD_17}"]) == 0


def test_stale_expectation_fails_and_does_not_merge(fake_git, capsys):
    assert mc.main(["--order", "17", "--expect", "17=0000000"]) == 1
    assert "STALE" in capsys.readouterr().out
    assert not any(c[:3] == ["git", "worktree", "add"] for c in fake_git), "no rehearsal on a moved head"


def test_conflict_exits_1(monkeypatch, fake_git, capsys):
    real = mc.run

    def run(args, cwd=None, check=True):
        if "merge" in args and "--no-ff" in args:
            fake_git.append(list(args))
            return types.SimpleNamespace(returncode=1, stdout="CONFLICT", stderr="")
        return real(args, cwd, check)

    monkeypatch.setattr(mc, "run", run)
    assert mc.main(["--order", "17"]) == 1
    assert "CONFLICT" in capsys.readouterr().out
