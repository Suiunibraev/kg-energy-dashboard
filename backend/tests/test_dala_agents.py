"""The role files in .claude/agents are well formed and stay within the agreed limits: no fixed model
(the owner chose no model routing), no role may start further agents, the two review roles cannot write,
and every preloaded skill exists. Static check only: it does not show that Claude Code loads the files."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / ".claude" / "agents"
EXPECTED = ("dala-backend", "dala-data", "dala-frontend", "dala-infra", "dala-math", "dala-qa", "dala-reviewer", "dala-security")
READ_ONLY = ("dala-reviewer", "dala-security")


def parse(name: str) -> tuple[dict[str, str], list[str], str]:
    text = (AGENTS / f"{name}.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    head, sep, body = text[4:].partition("\n---\n")
    assert sep, "front matter is not closed"
    meta: dict[str, str] = {}
    skills: list[str] = []
    for line in head.splitlines():
        if line.startswith("  - "):
            skills.append(line[4:].strip())
        else:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip().strip('"')
    return meta, skills, body


def names(value: str) -> set[str]:
    return {v.strip() for v in value.split(",") if v.strip()}


def test_exactly_the_eight_roles():
    assert tuple(sorted(p.stem for p in AGENTS.glob("*.md"))) == EXPECTED


@pytest.mark.parametrize("name", EXPECTED)
def test_role_file(name):
    meta, skills, body = parse(name)
    assert meta["name"] == name
    assert len(meta["description"]) > 60 and "Use " in meta["description"]
    assert "model" not in meta and "effort" not in meta  # no routing: the thread's model is inherited
    assert set(meta) <= {"name", "description", "tools", "disallowedTools", "skills"}  # no hooks, permission modes or servers
    assert "Agent" in names(meta["disallowedTools"])
    assert skills, "each role preloads at least one project skill"
    for skill in skills:
        assert (ROOT / ".claude" / "skills" / skill / "SKILL.md").is_file(), skill
    assert "Never merge, deploy" in body and "docs/SKILLS.md" in body


@pytest.mark.parametrize("name", READ_ONLY)
def test_review_roles_cannot_write(name):
    meta, _, body = parse(name)
    assert not names(meta["tools"]) & {"Edit", "Write", "NotebookEdit", "Agent"}
    assert {"Edit", "Write"} <= names(meta["disallowedTools"])
    assert "change nothing" in body


def test_reviewer_is_not_called_external_validation():
    _, _, body = parse("dala-reviewer")
    assert "not external validation" in body and "pre-check" in body
