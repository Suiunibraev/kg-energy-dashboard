"""Check that relative links in the repository's Markdown files point at files that exist.

Static and read-only. It catches one kind of stale documentation: a link to a file that was moved,
renamed or never committed. It does not check that prose is true; that needs a reader
(see CLAUDE.md, "Known recurring mistakes").

  python scripts/dala/check_docs.py            # exit 0 when every link resolves, 1 otherwise

Files: every `.md` file that git tracks, plus new ones that are not ignored (so a document is checked
before its first commit).

Checked in each file, outside fenced code blocks and inline code spans:
  * inline links and images, `[text](target)`, `![alt](target "title")`, `[text](<target with spaces>)`,
    including a link wrapped around an image and targets that contain balanced parentheses;
  * reference definitions, `[label]: target`;
  * HTML `href="…"` and `src="…"` attributes.
Percent-encoding in a target is decoded. A target must resolve to an existing path inside the repository.

Skipped on purpose: footnote definitions (`[^1]: text`) and anything inside an HTML comment
(`<!-- … -->`, also over several lines), because neither is rendered as a link.

Not checked: absolute URLs, `mailto:` and other schemes, pure `#anchor` links, whether an anchor exists,
indented (four-space) code blocks, which are scanned like prose, and anything after a code fence that is
never closed (Markdown treats the rest of the file as code).
Runs in CI through backend/tests/test_dala_docs.py.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
EXTERNAL = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//|#)")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
REFERENCE = re.compile(r"^ {0,3}\[(?!\^)[^\]]+\]:\s*(?:<([^>]*)>|(\S+))")  # `[^n]:` is a footnote
COMMENT = re.compile(r"<!--.*?-->")
HTML_ATTR = re.compile(r"""\b(?:href|src)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)+?\1")


def markdown_files(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "*.md"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    return sorted(root / p for p in out.split("\0") if p and (root / p).is_file())


def _inline_targets(line: str) -> list[str]:
    """Destinations of every `](…)` in the line: `<…>` form, or bare with balanced parentheses."""
    targets: list[str] = []
    start = 0
    while (at := line.find("](", start)) != -1:
        i = at + 2
        while i < len(line) and line[i] in " \t":
            i += 1
        if i < len(line) and line[i] == "<":
            end = line.find(">", i)
            if end != -1:
                targets.append(line[i + 1:end])
        else:
            depth, j = 0, i
            while j < len(line):
                c = line[j]
                if c == "\\" and j + 1 < len(line):
                    j += 2
                    continue
                if c in " \t" or (c == ")" and depth == 0):
                    break
                depth += (c == "(") - (c == ")")
                j += 1
            if j > i:
                targets.append(line[i:j])
        start = at + 2
    return targets


def link_targets(text: str) -> list[tuple[int, str]]:
    """(line number, raw target) for every link found outside code."""
    found: list[tuple[int, str]] = []
    fence: tuple[str, int] | None = None
    in_comment = False
    for number, line in enumerate(text.splitlines(), 1):
        if in_comment:
            if "-->" not in line:
                continue
            line, in_comment = line.split("-->", 1)[1], False
        m = FENCE.match(line)
        if fence is None and m:
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip():
                fence = None
            continue
        line = COMMENT.sub("", CODE_SPAN.sub("", line))
        if "<!--" in line:
            line, in_comment = line.split("<!--", 1)[0], True
        ref = REFERENCE.match(line)
        if ref:
            found.append((number, ref.group(1) if ref.group(1) is not None else ref.group(2)))
            continue
        found += [(number, t) for t in _inline_targets(line)]
        found += [(number, a or b) for a, b in HTML_ATTR.findall(line)]
    return found


def broken_links(path: Path, root: Path) -> list[tuple[int, str]]:
    """(line number, target) for every relative link in `path` that does not resolve inside `root`."""
    root = root.resolve()
    broken: list[tuple[int, str]] = []
    for number, target in link_targets(path.read_text(encoding="utf-8")):
        if not target or EXTERNAL.match(target):
            continue
        target_path = unquote(target.split("#", 1)[0].split("?", 1)[0])
        if not target_path:
            continue
        base = root if target_path.startswith("/") else path.parent
        resolved = (base / target_path.lstrip("/")).resolve()
        if root not in (resolved, *resolved.parents) or not resolved.exists():
            broken.append((number, target))
    return broken


def main() -> int:
    files = markdown_files(ROOT)
    problems = [(f, n, t) for f in files for n, t in broken_links(f, ROOT)]
    for f, n, t in problems:
        print(f"{f.relative_to(ROOT)}:{n}: link target not found: {t}")
    print(f"{len(files)} Markdown files checked, {len(problems)} broken relative link(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
