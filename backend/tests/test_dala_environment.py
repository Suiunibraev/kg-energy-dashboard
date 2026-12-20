"""scripts/dala/check_environment.py: the readiness report must not call something ready that was not
observed. Tool and network calls are replaced by test doubles; one run uses the real checkout."""

from __future__ import annotations

import importlib.util
import json
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_environment", ROOT / "scripts" / "dala" / "check_environment.py")
env = importlib.util.module_from_spec(spec)
spec.loader.exec_module(env)


def _frontend(tmp_path: Path, pinned: str | None, installed: str | None, with_next: bool = True) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    dev = {"playwright": pinned} if pinned else {}
    (tmp_path / "package.json").write_text(json.dumps({"devDependencies": dev}))
    if with_next:
        (tmp_path / "node_modules" / "next").mkdir(parents=True)
        (tmp_path / "node_modules" / "next" / "package.json").write_text("{}")
    if installed:
        (tmp_path / "node_modules" / "playwright").mkdir(parents=True)
        (tmp_path / "node_modules" / "playwright" / "package.json").write_text(json.dumps({"version": installed}))
    return tmp_path


@pytest.mark.parametrize("text,expected", [("v22.23.5", 22), ("20.1.0", 20), ("", None), ("node", None)])
def test_major(text, expected):
    assert env.major(text) == expected


def test_python_and_node_minimums():
    assert env.check_python((3, 12, 0))["status"] == env.READY
    assert env.check_python((3, 11, 9))["status"] == env.MISSING
    assert env.check_node("v22.0.0")["status"] == env.READY
    assert env.check_node("v20.19.0")["status"] == env.MISSING
    assert env.check_node("garbage")["status"] == env.MISSING


def test_absent_backend_module_is_missing():
    row = env.check_backend_packages(("json", "dala_no_such_module"))
    assert row["status"] == env.MISSING and "dala_no_such_module" in row["detail"]
    assert env.check_backend_packages(("json",))["status"] == env.READY


def test_frontend_packages(tmp_path):
    assert env.check_frontend_packages(_frontend(tmp_path / "a", "1.63.0", "1.63.0"))["status"] == env.READY
    wrong = env.check_frontend_packages(_frontend(tmp_path / "b", "1.63.0", "1.62.0"))
    assert wrong["status"] == env.MISSING and "1.62.0" in wrong["detail"]
    assert env.check_frontend_packages(_frontend(tmp_path / "c", "1.63.0", None))["status"] == env.MISSING
    assert env.check_frontend_packages(_frontend(tmp_path / "d", "1.63.0", "1.63.0", with_next=False))["status"] == env.MISSING
    assert env.check_frontend_packages(_frontend(tmp_path / "e", None, "1.63.0"))["status"] == env.MISSING


def test_browsers_skipped_is_not_ready():
    rows = env.check_browsers(quick=True)
    assert [r["status"] for r in rows] == [env.SKIPPED, env.SKIPPED]


def test_browsers_chromium_required_webkit_optional():
    both = env.check_browsers(False, (0, json.dumps({"chromium": "ok", "webkit": "ok"})))
    assert [r["status"] for r in both] == [env.READY, env.READY]
    assert "not Safari" in both[1]["detail"]
    no_webkit = env.check_browsers(False, (0, json.dumps({"chromium": "ok", "webkit": "Error: missing libraries"})))
    assert [r["status"] for r in no_webkit] == [env.READY, env.WARNING]
    crashed = env.check_browsers(False, (1, "Cannot find module 'playwright'"))
    assert [r["status"] for r in crashed] == [env.MISSING, env.WARNING]
    unparseable = env.check_browsers(False, (0, "not json"))
    assert unparseable[0]["status"] == env.MISSING


def test_host_reachability():
    class Ok:
        def close(self):
            pass

    def refused(req, timeout):
        raise urllib.error.URLError("Tunnel connection failed: 403 Forbidden")

    def not_found(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)

    assert env.check_host("example.invalid", lambda req, timeout: Ok())["status"] == env.READY
    assert env.check_host("example.invalid", not_found)["status"] == env.READY  # the host itself answered
    blocked = env.check_host("example.invalid", refused)
    assert blocked["status"] == env.WARNING and "403" in blocked["detail"]


def test_exit_code_only_fails_on_missing():
    ready, warn, skip, miss = (env.item("x", s, "") for s in (env.READY, env.WARNING, env.SKIPPED, env.MISSING))
    assert env.exit_code([ready, warn, skip]) == 0
    assert env.exit_code([ready, miss]) == 1


def test_unknown_argument_is_refused(capsys):
    assert env.main(["--quik"]) == 2
    assert "unknown argument" in capsys.readouterr().err


def test_real_checkout_quick_report(capsys):
    code = env.main(["--quick", "--json"])
    report = json.loads(capsys.readouterr().out)
    by_name = {r["name"]: r for r in report["items"]}
    assert code == report["exitCode"]
    assert by_name["python"]["status"] == env.READY
    assert by_name["project skills (files)"]["status"] == env.READY
    assert by_name["browser chromium"]["status"] == env.SKIPPED
    assert by_name["provider hosts"]["status"] == env.SKIPPED
