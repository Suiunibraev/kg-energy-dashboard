#!/usr/bin/env python3
"""Report whether this checkout can run DALA's checks (read-only; installs and changes nothing).

Answers "can a new session run the tests here, and if not, what is missing?" before any work starts.
`scripts/dala/bootstrap.sh` installs what this reports as missing.

Statuses:
  READY    observed working in this run
  MISSING  required and not working: the exit code is 1
  WARNING  optional and not working: say so in reports, the exit code stays 0
  SKIPPED  not checked in this run: never a pass

Usage: python scripts/dala/check_environment.py [--quick] [--network] [--json]
  --quick    do not launch the browsers (reported as SKIPPED)
  --network  also ask each data provider's host for its front page (no field data is sent). A host
             that cannot be reached is a WARNING: the fixture-based suites do not need it.
Exit code 0 when nothing required is missing, 1 otherwise.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
READY, MISSING, WARNING, SKIPPED = "READY", "MISSING", "WARNING", "SKIPPED"
MIN_PYTHON = (3, 12)  # the version CI uses (.github/workflows/ci.yml)
MIN_NODE = 22
BACKEND_MODULES = ("fastapi", "uvicorn", "httpx", "pytest", "rasterio", "shapely", "pyproj")
INSTALL = "bash scripts/dala/bootstrap.sh"
# Hosts the live providers and the production site are served from. Front page only.
PROVIDER_HOSTS = (
    "api.open-meteo.com",
    "archive-api.open-meteo.com",
    "earth-search.aws.element84.com",
    "rest.isric.org",
    "kg-energy-dashboard.vercel.app",
)
LAUNCH_JS = (
    "const pw=require('playwright');(async()=>{const out={};"
    "for(const n of ['chromium','webkit']){try{const b=await pw[n].launch();await b.close();out[n]='ok'}"
    "catch(e){out[n]=String(e).split('\\n').slice(0,3).join(' ').replace(/\\s+/g,' ').slice(0,160)}}console.log(JSON.stringify(out))})()"
)


def item(name: str, status: str, detail: str, fix: str = "") -> dict[str, str]:
    return {"name": name, "status": status, "detail": detail, "fix": fix}


def major(version: str) -> int | None:
    """Leading major number of a version string such as 'v22.23.5'; None when there is none."""
    m = re.match(r"\s*v?(\d+)", version or "")
    return int(m.group(1)) if m else None


def run(cmd: list[str], cwd: Path, timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def check_python(version: tuple[int, ...] = sys.version_info[:3]) -> dict[str, str]:
    text = ".".join(map(str, version))
    if tuple(version[:2]) >= MIN_PYTHON:
        return item("python", READY, text)
    return item("python", MISSING, f"{text}; need {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer", "install a newer Python")


def check_node(version_text: str | None = None) -> dict[str, str]:
    if version_text is None:
        code, version_text = run(["node", "--version"], ROOT)
        if code != 0:
            return item("node", MISSING, "node not found", f"install Node {MIN_NODE}")
    got = major(version_text)
    if got is not None and got >= MIN_NODE:
        return item("node", READY, version_text.strip())
    return item("node", MISSING, f"{version_text.strip() or 'unknown'}; need {MIN_NODE} or newer", f"install Node {MIN_NODE}")


def check_backend_packages(modules: tuple[str, ...] = BACKEND_MODULES) -> dict[str, str]:
    absent = [m for m in modules if importlib.util.find_spec(m) is None]
    if absent:
        return item("backend packages", MISSING, "not installed: " + ", ".join(absent), INSTALL)
    return item("backend packages", READY, f"{len(modules)} modules importable")


def check_frontend_packages(frontend: Path = FRONTEND) -> dict[str, str]:
    try:
        pinned = json.loads((frontend / "package.json").read_text(encoding="utf-8"))["devDependencies"]["playwright"]
    except (OSError, KeyError, ValueError):
        return item("frontend packages", MISSING, "frontend/package.json has no playwright pin", "check the checkout")
    if not (frontend / "node_modules" / "next" / "package.json").is_file():
        return item("frontend packages", MISSING, "frontend/node_modules is not installed", INSTALL)
    try:
        got = json.loads((frontend / "node_modules" / "playwright" / "package.json").read_text(encoding="utf-8"))["version"]
    except (OSError, KeyError, ValueError):
        return item("frontend packages", MISSING, "playwright is not installed", INSTALL)
    if got != pinned:
        return item("frontend packages", MISSING, f"playwright {got} installed, {pinned} pinned", INSTALL)
    return item("frontend packages", READY, f"installed; playwright {got} as pinned")


def check_skills() -> dict[str, str]:
    path = ROOT / "scripts" / "dala" / "validate_skills.py"
    spec = importlib.util.spec_from_file_location("validate_skills", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    result = mod.validate()
    if result["errors"]:
        return item("project skills (files)", MISSING, f"{len(result['errors'])} problems", "python scripts/dala/validate_skills.py")
    return item("project skills (files)", READY, f"{len(result['skills'])} skill files valid; says nothing about whether the session loaded them")


def check_browsers(quick: bool, launch_output: tuple[int, str] | None = None) -> list[dict[str, str]]:
    names = ("chromium", "webkit")
    if quick:
        return [item(f"browser {n}", SKIPPED, "not launched (--quick)") for n in names]
    code, out = launch_output if launch_output is not None else run(["node", "-e", LAUNCH_JS], FRONTEND, timeout=120)
    try:
        result = json.loads(out.splitlines()[-1]) if code == 0 and out else {}
    except ValueError:
        result = {}
    rows = []
    for n in names:
        if result.get(n) == "ok":
            rows.append(item(f"browser {n}", READY, "launched headless" + (" (Playwright WebKit, not Safari)" if n == "webkit" else "")))
        else:
            # Chromium is the required engine; WebKit also runs in CI, so a local gap is a warning.
            status = MISSING if n == "chromium" else WARNING
            rows.append(item(f"browser {n}", status, result.get(n) or out[:160] or "could not run the launch check", INSTALL))
    return rows


def check_git() -> dict[str, str]:
    code, head = run(["git", "rev-parse", "--short", "HEAD"], ROOT)
    if code != 0:
        return item("git", WARNING, "not a git checkout: results cannot be tied to a commit")
    _, branch = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], ROOT)
    _, dirty = run(["git", "status", "--porcelain"], ROOT)
    changed = len([line for line in dirty.splitlines() if line.strip()])
    return item("git", READY, f"{branch} @ {head}, {changed} uncommitted change(s)")


def check_host(host: str, opener=urllib.request.urlopen) -> dict[str, str]:
    try:
        opener(urllib.request.Request(f"https://{host}/", method="GET"), timeout=15).close()
    except urllib.error.HTTPError as e:
        return item(f"host {host}", READY, f"answered (HTTP {e.code})")  # any answer from the host itself
    except (urllib.error.URLError, OSError) as e:
        return item(f"host {host}", WARNING, f"not reachable from here: {str(getattr(e, 'reason', e))[:100]}", "use the recorded fixtures; live checks need the owner to allow the host")
    return item(f"host {host}", READY, "answered")


def collect(quick: bool = False, network: bool = False) -> list[dict[str, str]]:
    rows = [check_python(), check_node(), check_backend_packages(), check_frontend_packages(), check_skills()]
    if quick or rows[3]["status"] == READY:
        rows += check_browsers(quick)
    else:
        rows += [item(f"browser {n}", SKIPPED, "frontend packages are missing") for n in ("chromium", "webkit")]
    rows.append(check_git())
    if network:
        rows += [check_host(h) for h in PROVIDER_HOSTS]
    else:
        rows.append(item("provider hosts", SKIPPED, "not checked (pass --network)"))
    return rows


def exit_code(rows: list[dict[str, str]]) -> int:
    return 1 if any(r["status"] == MISSING for r in rows) else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    unknown = [a for a in argv if a not in ("--quick", "--network", "--json")]
    if unknown:
        print(f"unknown argument: {unknown[0]}", file=sys.stderr)
        return 2
    rows = collect(quick="--quick" in argv, network="--network" in argv)
    if "--json" in argv:
        print(json.dumps({"items": rows, "exitCode": exit_code(rows)}, indent=2))
    else:
        for r in rows:
            fix = f"   -> {r['fix']}" if r["fix"] and r["status"] in (MISSING, WARNING) else ""
            print(f"{r['status']:<8} {r['name']:<24} {r['detail']}{fix}")
        counts = {s: sum(r["status"] == s for r in rows) for s in (READY, MISSING, WARNING, SKIPPED)}
        print(", ".join(f"{n} {s.lower()}" for s, n in counts.items()))
    return exit_code(rows)


if __name__ == "__main__":
    sys.exit(main())
