"""Documentation checks (no product code): relative links in Markdown resolve, and CLAUDE.md keeps the two
sections every session relies on. The checker is exercised on small fictional files first, so a pass on the
repository means something. Cases marked "pre-check" were found by the reviewer role on the first version."""

from __future__ import annotations

import importlib.util
import re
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


def _repo(tmp_path: Path, text: str) -> tuple[Path, Path]:
    """A fictional repository `tmp_path/repo` with docs/PAGE.md, and a file outside it."""
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "REAL.md").write_text("# real\n", encoding="utf-8")
    (root / "docs" / "a_(b).md").write_text("# parentheses\n", encoding="utf-8")
    (root / "docs" / "my file.md").write_text("# space\n", encoding="utf-8")
    (tmp_path / "OUTSIDE.md").write_text("# exists, but outside the repository\n", encoding="utf-8")
    page = root / "docs" / "PAGE.md"
    page.write_text(text, encoding="utf-8")
    return page, root


def _broken(tmp_path: Path, text: str) -> list[tuple[int, str]]:
    page, root = _repo(tmp_path, text)
    return docs.broken_links(page, root)


def test_missing_target_is_reported_with_its_line(tmp_path):
    text = "intro\n\n![shot](screenshots/placeholder.png)\n[gone](GONE.md#part)\n"
    assert _broken(tmp_path, text) == [(3, "screenshots/placeholder.png"), (4, "GONE.md#part")]


def test_existing_targets_urls_and_anchors_are_not_reported(tmp_path):
    text = (
        "[ok](REAL.md) [anchor](REAL.md#x) [query](REAL.md?plain=1) [self](#top) [web](https://example.org/a.md)\n"
        "[mail](mailto:a@example.org) [root](/docs/REAL.md) [up](../docs/REAL.md) [titled](REAL.md \"t\")\n"
    )
    assert _broken(tmp_path, text) == []


def test_missing_targets_in_other_link_forms_are_reported(tmp_path):  # pre-check: all were missed
    text = (
        "[a](<no file.md>)\n"
        "[a](GONE1.md 'title')\n"
        "[a [b]](GONE2.md)\n"
        "[![alt](REAL.md)](GONE3.md)\n"
        "[r]: GONE4.md\n"
        '<a href="GONE5.md">x</a> <img src=\'GONE6.png\'>\n'
    )
    assert _broken(tmp_path, text) == [
        (1, "no file.md"), (2, "GONE1.md"), (3, "GONE2.md"), (4, "GONE3.md"), (5, "GONE4.md"),
        (6, "GONE5.md"), (6, "GONE6.png"),
    ]


def test_parentheses_and_percent_encoding_in_existing_targets(tmp_path):  # pre-check: were false positives
    text = "[p](a_(b).md) [s](my%20file.md) [angle](<my file.md>) [ref]: <my file.md>\n"
    assert _broken(tmp_path, text) == []


def test_code_is_not_scanned_and_fences_close_only_on_a_matching_fence(tmp_path):
    text = (
        "`[in code](NOPE.md)` ``[double `tick`](NOPE.md)``\n"
        "```\n[in fence](NOPE.md)\n```\n"
        "~~~\n[in tilde fence](NOPE.md)\n```\n[still in the tilde fence](NOPE.md)\n~~~\n"
        "````\n```\n[inside the four-tick fence](NOPE.md)\n```\n[still inside](NOPE.md)\n````\n"
        "[after every fence](GONE.md)\n"
    )
    assert _broken(tmp_path, text) == [(16, "GONE.md")]


def test_link_to_an_existing_file_outside_the_repository_is_reported(tmp_path):
    # The target exists, so only the "inside the repository" rule can report it.
    assert _broken(tmp_path, "[out](../../OUTSIDE.md)\n") == [(1, "../../OUTSIDE.md")]


def test_repository_markdown_has_no_broken_relative_link():
    files = docs.markdown_files(ROOT)
    assert len(files) > 40, "expected the documentation set, found too few files"
    problems = [(str(f.relative_to(ROOT)), n, t) for f in files for n, t in docs.broken_links(f, ROOT)]
    assert problems == []


def test_claude_md_keeps_the_mistakes_list_and_the_self_review_loop():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    mistakes = text.split("## Known recurring mistakes", 1)[1].split("\n## ", 1)[0]
    loop = text.split("## Self-review loop before every report", 1)[1].split("\n## ", 1)[0]
    assert len(re.findall(r"^\| \d+ \|", mistakes, flags=re.M)) >= 10
    for needle in ("`dala-test` skill", "`dala-review` skill", "`dala-reviewer` role", "check_docs.py", "three rounds"):
        assert needle in loop, needle
    # every script the two sections name exists
    for script in set(re.findall(r"scripts/dala/[a-z_]+\.(?:py|sh)", mistakes + loop)):
        assert (ROOT / script).is_file(), script


def test_footnotes_and_html_comments_are_not_links(tmp_path):  # fresh-thread review of 71ec9f5
    text = (
        "Text with a note.[^1]\n"
        "[^1]: Source text here\n"
        "[^long-note]: GONE.md is mentioned in prose, not linked\n"
        "<!-- [old](GONE1.md) --> [kept](GONE2.md)\n"
        "<!-- a comment over\n[two lines](GONE3.md)\n-->\n"
        "[after the comment](GONE4.md)\n"
    )
    assert _broken(tmp_path, text) == [(4, "GONE2.md"), (8, "GONE4.md")]
