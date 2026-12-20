"""Documentation checks (no product code): relative links in Markdown resolve, and CLAUDE.md keeps the two
sections every session relies on. The checker is exercised on small fictional files first, so a pass on the
repository means something."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("check_docs", ROOT / "scripts" / "dala" / "check_docs.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_docs"] = mod
    spec.loader.exec_module(mod)
    return mod


docs = _load()


def _write(tmp_path: Path, text: str) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "REAL.md").write_text("# real\n", encoding="utf-8")
    page = tmp_path / "docs" / "PAGE.md"
    page.write_text(text, encoding="utf-8")
    return page


def test_missing_target_is_reported_with_its_line(tmp_path):
    page = _write(tmp_path, "intro\n\n![shot](screenshots/placeholder.png)\n[gone](GONE.md#part)\n")
    assert docs.broken_links(page, tmp_path) == [(3, "screenshots/placeholder.png"), (4, "GONE.md#part")]


def test_existing_targets_urls_anchors_and_code_are_not_reported(tmp_path):
    page = _write(
        tmp_path,
        "[ok](REAL.md) [anchor](REAL.md#x) [self](#top) [web](https://example.org/a.md) [mail](mailto:a@example.org)\n"
        "`[in code](NOPE.md)`\n```\n[in fence](NOPE.md)\n```\n[root](/docs/REAL.md) [up](../docs/REAL.md)\n",
    )
    assert docs.broken_links(page, tmp_path) == []


def test_link_that_leaves_the_repository_is_reported(tmp_path):
    page = _write(tmp_path, "[out](../../etc/hosts)\n")
    assert docs.broken_links(page, tmp_path) == [(1, "../../etc/hosts")]


def test_repository_markdown_has_no_broken_relative_link():
    files = docs.markdown_files(ROOT)
    assert len(files) > 40, "expected the documentation set, found too few files"
    problems = [(str(f.relative_to(ROOT)), n, t) for f in files for n, t in docs.broken_links(f, ROOT)]
    assert problems == []


def test_claude_md_keeps_the_mistakes_list_and_the_self_review_loop():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "## Known recurring mistakes" in text
    assert "## Self-review loop before every report" in text
    for skill in ("dala-test", "dala-review", "dala-reviewer"):
        assert skill in text
