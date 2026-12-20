#!/usr/bin/env python3
"""Validate the DALA project skills in .claude/skills (static check; runs in CI through pytest).

Checks, per skill: the directory holds SKILL.md; YAML front matter has exactly `name` and
`description`; the name equals the directory name; the description says what the skill does and when
to use it; the required sections exist; relative links resolve; repository paths and scripts quoted in
backticks exist; no hooks, tool grants or instructions to call other skills in a chain.

This proves the files are well formed and point at real things. It does not prove that Claude Code
discovers or follows them: that needs a session on a checkout that contains them.

Usage: python scripts/dala/validate_skills.py [--json]      Exit code 0 valid, 1 problems found.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / ".claude" / "skills"
EXPECTED = ("dala-audit", "dala-data", "dala-debug", "dala-math", "dala-merge-check", "dala-release", "dala-review", "dala-test")
SECTIONS = ("## Inputs", "## Steps", "## Evidence required", "## Stop when", "## Result format")
ALLOWED_KEYS = {"name", "description"}  # no allowed-tools, hooks or model overrides: skills grant nothing
PATH_ROOTS = ("backend/", "frontend/", "scripts/", "docs/", "tests/", ".github/", "energy_dashboard/", ".claude/")
# Named in the skills as "if present": these arrive with pull requests that are still open.
CONDITIONAL = {"backend/app/pilot/", "backend/app/evaluation/"}
MAX_WORDS = 700  # keep skills short; shared rules live in docs/SKILLS.md
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def parse(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        raise ValueError("no YAML front matter")
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        raise ValueError("front matter is not closed")
    meta: dict[str, str] = {}
    for line in head.splitlines():
        if not line.strip():
            continue
        key, colon, value = line.partition(":")
        if not colon or line[0].isspace():
            raise ValueError(f"front matter line is not `key: value`: {line!r}")
        meta[key.strip()] = value.strip()
    return meta, body


def repo_paths(body: str) -> set[str]:
    """Repository paths quoted in backticks, including the path arguments of quoted commands."""
    found = set()
    for code in re.findall(r"`([^`\n]+)`", body):
        cd = re.match(r"cd (\S+) && ", code)
        prefix = cd.group(1).rstrip("/") + "/" if cd else ""
        for token in code.split():
            token = token.strip("\"'(),;")
            if any(c in token for c in "<>*{}$"):
                continue
            if prefix and token.startswith(("tests/", "lib/", "e2e/")):
                token = prefix + token
            if token.startswith(PATH_ROOTS):
                found.add(token.split("::")[0].rstrip(":."))
    return found - CONDITIONAL


def check_skill(name: str) -> list[str]:
    errors: list[str] = []
    path = SKILLS / name / "SKILL.md"
    if not path.is_file():
        return [f"{name}: SKILL.md is missing"]
    try:
        meta, body = parse(path.read_text(encoding="utf-8"))
    except ValueError as e:
        return [f"{name}: {e}"]
    extra = set(meta) - ALLOWED_KEYS
    if extra:
        errors.append(f"{name}: front matter keys not allowed here: {sorted(extra)}")
    if meta.get("name") != name:
        errors.append(f"{name}: front matter name {meta.get('name')!r} does not equal the directory name")
    if not NAME_RE.match(name) or len(name) > 64:
        errors.append(f"{name}: name must be lowercase letters, digits and hyphens, at most 64 characters")
    desc = meta.get("description", "")
    if not 80 <= len(desc) <= 1024:
        errors.append(f"{name}: description must be 80 to 1024 characters (is {len(desc)})")
    if "Use " not in desc:
        errors.append(f"{name}: description must say when to use the skill ('Use when ...')")
    if "<" in desc or ">" in desc:
        errors.append(f"{name}: description must not contain angle brackets")
    for s in SECTIONS:
        if s not in body:
            errors.append(f"{name}: section missing: {s}")
    if "docs/SKILLS.md" not in body:
        errors.append(f"{name}: must link the shared rules in docs/SKILLS.md")
    words = len(body.split())
    if words > MAX_WORDS:
        errors.append(f"{name}: body has {words} words (limit {MAX_WORDS}); move shared text to docs/SKILLS.md")
    for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", body):
        if "://" in target:
            continue
        if not (path.parent / target).resolve().exists():
            errors.append(f"{name}: broken relative link: {target}")
    for rel in sorted(repo_paths(body)):
        if not (ROOT / rel).exists():
            errors.append(f"{name}: path does not exist in this checkout: {rel}")
    lowered = body.lower()
    for bad in ("allowed-tools", "skill(", "hooks:", "--dangerously", "bypasspermissions"):
        if bad in lowered:
            errors.append(f"{name}: must not contain {bad!r}")
    for npm_script in re.findall(r"npm run ([\w:.-]+)", body):
        scripts = json.loads((ROOT / "frontend" / "package.json").read_text())["scripts"]
        if npm_script not in scripts:
            errors.append(f"{name}: `npm run {npm_script}` is not a script in frontend/package.json")
    return errors


def validate() -> dict:
    errors: list[str] = []
    present = sorted(p.name for p in SKILLS.iterdir() if p.is_dir()) if SKILLS.is_dir() else []
    if tuple(present) != EXPECTED:
        errors.append(f"skill directories are {present}, expected {list(EXPECTED)}")
    descriptions: dict[str, str] = {}
    for name in present:
        errors += check_skill(name)
        try:
            descriptions[name] = parse((SKILLS / name / "SKILL.md").read_text(encoding="utf-8"))[0].get("description", "")
        except (OSError, ValueError):
            pass
    if len(set(descriptions.values())) != len(descriptions):
        errors.append("two skills share the same description")
    shared = ROOT / "docs" / "SKILLS.md"
    if not shared.is_file():
        errors.append("docs/SKILLS.md (shared rules) is missing")
    else:
        text = shared.read_text(encoding="utf-8")
        for name in EXPECTED:
            if text.count(f"`{name}`") < 2:
                errors.append(f"docs/SKILLS.md must list {name} in the catalogue and in the representative tasks")
        for rel in sorted(repo_paths(text)):
            if not (ROOT / rel).exists():
                errors.append(f"docs/SKILLS.md: path does not exist in this checkout: {rel}")
    return {"skills": present, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    result = validate()
    if "--json" in argv:
        print(json.dumps(result, indent=2))
    else:
        for e in result["errors"]:
            print(f"ERROR {e}")
        print(f"{len(result['skills'])} skills checked, {len(result['errors'])} problems")
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
