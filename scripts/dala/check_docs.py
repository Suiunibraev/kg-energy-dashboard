"""Check that relative links in the repository's Markdown files point at files that exist.

Static and read-only. It catches one kind of stale documentation: a link to a file that was moved,
renamed or never committed. It does not check that prose is true; that needs a reader
(see CLAUDE.md, "Known recurring mistakes", item 7).

  python scripts/dala/check_docs.py            # exit 0 when every link resolves, 1 otherwise

Checked: inline links and images `[text](target)` in every tracked `.md` file. Ignored: absolute URLs,
`mailto:`, pure `#anchor` links, and anything inside a fenced code block. Anchors are not verified.
Runs in CI through backend/tests/test_dala_docs.py.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
EXTERNAL = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//|#)")


def markdown_files(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "*.md"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    return sorted(root / p for p in out.split("\0") if p and (root / p).is_file())


def broken_links(path: Path, root: Path) -> list[tuple[int, str]]:
    """(line number, target) for every relative link in `path` that does not resolve inside `root`."""
    found: list[tuple[int, str]] = []
    fenced = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        for target in LINK.findall(re.sub(r"`[^`]*`", "", line)):
            if EXTERNAL.match(target):
                continue
            target_path = target.split("#", 1)[0].split("?", 1)[0]
            if not target_path:
                continue
            base = root if target_path.startswith("/") else path.parent
            resolved = (base / target_path.lstrip("/")).resolve()
            if root.resolve() not in (resolved, *resolved.parents) or not resolved.exists():
                found.append((number, target))
    return found


def main() -> int:
    files = markdown_files(ROOT)
    problems = [(f, n, t) for f in files for n, t in broken_links(f, ROOT)]
    for f, n, t in problems:
        print(f"{f.relative_to(ROOT)}:{n}: link target not found: {t}")
    print(f"{len(files)} Markdown files checked, {len(problems)} broken relative link(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
