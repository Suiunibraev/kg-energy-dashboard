#!/usr/bin/env python3
"""Export DALA project context for external review.

Produces, in the output folder (default: <repo>/exports, which is git-ignored):

  DALA_PROJECT_CONTEXT.md   all core docs consolidated into one Markdown file (HANDOFF first)
  DALA_PROJECT_REVIEW.zip   a review bundle built from a deliberate allowlist, with MANIFEST.md

Every file that goes into either output is scanned for secrets first. If anything matches,
the findings are printed and the script exits with status 1 without writing the outputs
(use --allow-findings to write them anyway, e.g. after confirming a false positive).

Python 3 standard library only. Run from anywhere:

    python3 scripts/export_project_context.py [--out DIR] [--allow-findings]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import fnmatch
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MAX_FILE_BYTES = 3 * 1024 * 1024          # nothing larger than 3 MB is ever included
MAX_FIXTURE_JSON_BYTES = 200 * 1024       # test fixtures above this are skipped

# Order of the consolidated context document.
CONTEXT_DOCS = [
    "HANDOFF.md",
    "PROJECT_CONTEXT.md",
    "DEVELOPMENT_STATUS.md",
    "ROADMAP.md",
    "ARCHITECTURE.md",
    "DECISIONS.md",
    "MATHEMATICS.md",
    "DATA_SOURCES.md",
    "API_REFERENCE.md",
    "TESTING.md",
    "KNOWN_ISSUES.md",
    "CHANGELOG.md",
]

# Deliberate allowlist for the review zip: (glob relative to repo root, recursive?, extra filter).
ALLOWLIST: list[tuple[str, bool]] = [
    ("docs/*.md", False),
    ("docs/reports/**/*", True),
    ("docs/screenshots/*.png", False),
    ("package.json", False),
    ("frontend/package.json", False),
    ("backend/requirements*.txt", False),
    ("requirements*.txt", False),
    ("render.yaml", False),
    ("frontend/next.config.ts", False),
    ("frontend/vitest.config.mts", False),
    ("frontend/lib/land/**/*.ts", True),
    ("frontend/lib/land/**/*.json", True),            # fixtures, size-limited below
    ("frontend/features/my-land/**/*.ts", True),
    ("frontend/features/my-land/**/*.tsx", True),
    ("frontend/features/my-land/**/*.css", True),
    ("frontend/app/my-land/page.tsx", False),
    ("frontend/components/nav/SiteNav.tsx", False),
    ("frontend/features/water/WaterPage.tsx", False),
    ("frontend/e2e/*.mjs", False),
    ("tools/land/*.py", False),
    ("scripts/export_project_context.py", False),
]

# Exclusion rules, enforced on every candidate even if allowlisted.
EXCLUDED_NAME_PATTERNS = [
    ".env*", "*.pem", "*.key", "id_rsa*", "credentials*", "secrets*",
    "*.tif", "*.tiff", "*.jp2", "*.bin", "*.npy",
]
EXCLUDED_DIRS = {
    "node_modules", ".venv", "venv", ".git", ".next", "build", "dist",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache",
    ".turbo", "coverage", "exports",
}
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".bin", ".npy",
    ".tif", ".tiff", ".jp2", ".woff", ".woff2", ".ttf", ".otf", ".pbf", ".mp4", ".mov",
}

# Secret patterns. The private-key header is assembled so this file does not match itself.
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("AWS access key id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("private key header", re.compile("-----BEGIN" + r" (?:[A-Z0-9]+ )*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("sk- style API key", re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("generic credential assignment",
     re.compile(r"""(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['"][^'"]{8,}""")),
    ("JWT-like token", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}")),
]


# ───────────────────────────── helpers ─────────────────────────────

def run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    """Run a command in the repo; never raises. Returns (exit code, combined output)."""
    try:
        p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + (p.stderr if p.returncode else "")).strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]}: not available"
    except subprocess.TimeoutExpired:
        return 124, f"{' '.join(cmd)}: timed out after {timeout}s"


def git(*args: str) -> str | None:
    code, out = run(["git", *args])
    return out if code == 0 else None


def is_excluded(rel: str) -> str | None:
    """Return the reason a repo-relative path is excluded, or None."""
    parts = Path(rel).parts
    for d in parts[:-1]:
        if d in EXCLUDED_DIRS:
            return f"excluded directory '{d}'"
    name = parts[-1]
    for pat in EXCLUDED_NAME_PATTERNS:
        if fnmatch.fnmatch(name.lower(), pat):
            return f"excluded name pattern '{pat}'"
    return None


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def png_text(data: bytes) -> str:
    """Text stored in PNG metadata chunks (tEXt, zTXt, iTXt). Pixel data is not text."""
    out: list[str] = []
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data.decode("latin-1", "replace")
    pos = 8
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8: pos + 8 + length]
        pos += 12 + length
        try:
            if ctype == b"tEXt":
                out.append(chunk.decode("latin-1"))
            elif ctype == b"zTXt":
                key, _, rest = chunk.partition(b"\x00")
                out.append(key.decode("latin-1") + " " + zlib.decompress(rest[1:]).decode("latin-1"))
            elif ctype == b"iTXt":
                key, _, rest = chunk.partition(b"\x00")
                flag, method = rest[0], rest[1]
                rest = rest[2:]
                _lang, _, rest = rest.partition(b"\x00")
                _tkey, _, text = rest.partition(b"\x00")
                if flag == 1:
                    text = zlib.decompress(text)
                out.append(key.decode("latin-1") + " " + text.decode("utf-8", "replace"))
        except Exception as e:  # a malformed chunk is reported as text so it is still scanned
            out.append(f"<unreadable {ctype!r} chunk: {e}>")
        if ctype == b"IEND":
            break
    return "\n".join(out)


def scan(name: str, data: bytes) -> list[str]:
    if name.lower().endswith(".png"):
        text = png_text(data)
    elif Path(name).suffix.lower() in BINARY_EXTS:
        text = data.decode("latin-1", "replace")
    else:
        text = data.decode("utf-8", "replace")
    findings = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for label, pat in SECRET_PATTERNS:
            m = pat.search(line)
            if m:
                snippet = m.group(0)
                shown = snippet[:6] + "…" + f"({len(snippet)} chars)"
                findings.append(f"{name}:{line_no}: {label}: {shown}")
    return findings


# ───────────────────────────── generated content ─────────────────────────────

def git_info() -> dict[str, str]:
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    head = git("rev-parse", "HEAD")
    status = git("status", "--porcelain")
    return {
        "branch": branch or "unknown (git not available)",
        "head": head or "unknown (git not available)",
        "dirty": "unknown" if status is None else ("yes (uncommitted changes)" if status else "no"),
    }


def build_context_md(info: dict[str, str], now: str) -> str:
    docs = [(n, REPO / "docs" / n) for n in CONTEXT_DOCS]
    present = [(n, p) for n, p in docs if p.is_file()]
    missing = [n for n, p in docs if not p.is_file()]
    lines = [
        "# DALA project context (generated)",
        "",
        "| Item | Value |",
        "| --- | --- |",
        f"| Generated (UTC) | {now} |",
        f"| Git branch | `{info['branch']}` |",
        f"| HEAD commit | `{info['head']}` |",
        f"| Working tree dirty | {info['dirty']} |",
        "| Generator | `scripts/export_project_context.py` |",
        "",
        "Generated from the files in `docs/`. Do not edit this file; edit the sources and re-run the script.",
        "",
        "## Table of contents",
        "",
    ]
    for i, (n, _) in enumerate(present, 1):
        anchor = f"doc-{i}-{n.lower().replace('.md', '').replace('_', '-')}"
        lines.append(f"{i}. [{n}](#{anchor})")
    if missing:
        lines += ["", "Missing source documents: " + ", ".join(missing)]
    for i, (n, p) in enumerate(present, 1):
        anchor = f"doc-{i}-{n.lower().replace('.md', '').replace('_', '-')}"
        lines += ["", "---", "", f'<a id="{anchor}"></a>', "", f"<!-- source: docs/{n} -->", ""]
        lines.append(p.read_text(encoding="utf-8").rstrip())
    return "\n".join(lines) + "\n"


def dependency_summary() -> str:
    out = ["# Dependency summary (generated)", ""]
    pkg_path = REPO / "frontend" / "package.json"
    if pkg_path.is_file():
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        out += ["## Frontend (declared in frontend/package.json, installed from frontend/node_modules)", "",
                "| Package | Kind | Declared | Installed |", "| --- | --- | --- | --- |"]
        for kind in ("dependencies", "devDependencies"):
            for name, declared in sorted(pkg.get(kind, {}).items()):
                p = REPO / "frontend" / "node_modules" / name / "package.json"
                try:
                    installed = json.loads(p.read_text(encoding="utf-8")).get("version", "?")
                except Exception:
                    installed = "not installed"
                out.append(f"| {name} | {kind} | `{declared}` | {installed} |")
    out += ["", "## Python (declared in requirements files, installed in the interpreter running this script)", "",
            f"Interpreter: Python {sys.version.split()[0]}", "",
            "| Requirement file | Requirement | Installed |", "| --- | --- | --- |"]
    try:
        from importlib import metadata
    except Exception:  # pragma: no cover
        metadata = None
    for req_file in sorted(list(REPO.glob("requirements*.txt")) + list((REPO / "backend").glob("requirements*.txt"))):
        for raw in req_file.read_text(encoding="utf-8").splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            name = re.split(r"[<>=!~\[; ]", line, maxsplit=1)[0]
            try:
                version = metadata.version(name) if metadata else "?"
            except Exception:
                version = "not installed"
            out.append(f"| {req_file.relative_to(REPO)} | `{line}` | {version} |")
    return "\n".join(out) + "\n"


def repo_tree() -> str:
    tracked = git("ls-files")
    untracked = git("ls-files", "--others", "--exclude-standard")
    if tracked is None:
        return "# Repository file tree (generated)\n\ngit is not available; tree not generated.\n"
    rows = ["# Repository file tree (generated)", "",
            "From `git ls-files` (tracked) and `git ls-files --others --exclude-standard` (untracked, marked U).",
            "Binary files, files over 3 MB and excluded paths are omitted.", "", "```"]
    omitted = 0
    for marker, listing in (("  ", tracked), ("U ", untracked or "")):
        for rel in listing.splitlines():
            p = REPO / rel
            if is_excluded(rel) or Path(rel).suffix.lower() in BINARY_EXTS:
                omitted += 1
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            if size > MAX_FILE_BYTES:
                omitted += 1
                continue
            rows.append(f"{marker}{rel}  ({size:,} B)")
    rows += ["```", "", f"Omitted (binary, too large or excluded): {omitted} files."]
    return "\n".join(rows) + "\n"


def git_summary() -> str:
    parts = ["# Git change summary (generated)", ""]
    for title, args in (
        ("git log --oneline -30", ["log", "--oneline", "-30"]),
        ("git diff --stat main...HEAD", ["diff", "--stat", "main...HEAD"]),
        ("git diff --stat main (includes uncommitted changes to tracked files)", ["diff", "--stat", "main"]),
        ("git status --short", ["status", "--short"]),
    ):
        out = git(*args)
        parts += [f"## {title}", "", "```", out if out is not None else "(not available)", "```", ""]
    return "\n".join(parts)


def openapi_schema() -> tuple[str, str]:
    """Return (filename, content). Imports the FastAPI app in a subprocess so failures are contained."""
    code = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(REPO / 'backend')!r})\n"
        "from app.main import app\n"
        "schema = app.openapi()\n"
        "schema.pop('servers', None)\n"
        "print(json.dumps(schema, indent=2, sort_keys=True))\n"
    )
    try:
        p = subprocess.run([sys.executable, "-c", code], cwd=REPO / "backend",
                           capture_output=True, text=True, timeout=120)
    except Exception as e:
        return "OPENAPI_UNAVAILABLE.md", f"# OpenAPI schema not generated\n\n{type(e).__name__}: {e}\n"
    if p.returncode == 0 and p.stdout.strip().startswith("{"):
        return "openapi.json", p.stdout
    err = (p.stderr or p.stdout).strip().splitlines()[-15:]
    return "OPENAPI_UNAVAILABLE.md", ("# OpenAPI schema not generated\n\nImporting `backend/app/main.py` failed:\n\n```\n"
                                      + "\n".join(err) + "\n```\n")


def indexeddb_schema() -> str:
    arch = REPO / "docs" / "ARCHITECTURE.md"
    if arch.is_file():
        text = arch.read_text(encoding="utf-8")
        m = re.search(r"^## \d+\. My Land storage\n.*?(?=^## )", text, flags=re.S | re.M)
        if m:
            return "# IndexedDB schema (extracted from docs/ARCHITECTURE.md)\n\n" + m.group(0).split("\n", 1)[1]
    src = REPO / "frontend" / "lib" / "land" / "storage" / "indexeddb.ts"
    body = src.read_text(encoding="utf-8") if src.is_file() else "(source not found)"
    return "# IndexedDB schema (source of frontend/lib/land/storage/indexeddb.ts)\n\n```ts\n" + body + "\n```\n"


# ───────────────────────────── collection ─────────────────────────────

def collect_allowlisted() -> tuple[list[str], list[tuple[str, str]]]:
    chosen: list[str] = []
    skipped: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pattern, _recursive in ALLOWLIST:
        for p in sorted(REPO.glob(pattern)):
            if not p.is_file():
                continue
            rel = p.relative_to(REPO).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            reason = is_excluded(rel)
            size = p.stat().st_size
            if reason is None and size > MAX_FILE_BYTES:
                reason = f"larger than {MAX_FILE_BYTES // (1024 * 1024)} MB ({size:,} B)"
            if reason is None and rel.startswith("frontend/lib/land/") and rel.endswith(".json") \
                    and size > MAX_FIXTURE_JSON_BYTES:
                reason = f"fixture larger than {MAX_FIXTURE_JSON_BYTES // 1024} KB ({size:,} B)"
            if reason:
                skipped.append((rel, reason))
            else:
                chosen.append(rel)
    return chosen, skipped


def manifest(entries: list[tuple[str, bytes]], skipped: list[tuple[str, str]], scan_result: str,
             info: dict[str, str], now: str) -> str:
    lines = [
        "# MANIFEST — DALA_PROJECT_REVIEW.zip",
        "",
        f"- Generated (UTC): {now}",
        f"- Git branch: `{info['branch']}`; HEAD: `{info['head']}`; working tree dirty: {info['dirty']}",
        "- Generator: `scripts/export_project_context.py` (Python standard library only)",
        "",
        "## Contents",
        "",
        "| Path | Bytes | SHA-256 |",
        "| --- | ---: | --- |",
    ]
    for name, data in entries:
        lines.append(f"| {name} | {len(data):,} | `{sha256(data)}` |")
    lines += [
        "",
        "Files under `_generated/` were produced by the script; all other paths are copies of repository files.",
        "This manifest itself is not listed above.",
        "",
        "## Inclusion and exclusion rules",
        "",
        "- Only an explicit allowlist is included: " + ", ".join(f"`{p}`" for p, _ in ALLOWLIST) + ".",
        "- Always excluded, even if allowlisted: names matching " + ", ".join(f"`{p}`" for p in EXCLUDED_NAME_PATTERNS)
        + "; anything inside " + ", ".join(f"`{d}/`" for d in sorted(EXCLUDED_DIRS)) + f"; any file over {MAX_FILE_BYTES // (1024 * 1024)} MB; "
        f"test-fixture JSON over {MAX_FIXTURE_JSON_BYTES // 1024} KB.",
        "- Not included at all: `frontend/package-lock.json` (too large; see `_generated/DEPENDENCIES.md` for installed versions), application source outside the listed My Land files, data files, environment files.",
        "",
        "## Skipped candidates",
        "",
    ]
    lines += [f"- `{rel}`: {why}" for rel, why in skipped] or ["- none"]
    lines += [
        "",
        "## Secret scan",
        "",
        "Every file in this archive and `DALA_PROJECT_CONTEXT.md` was scanned for: AWS access key ids, private key headers, "
        "GitHub tokens (`ghp_`/`gho_`/`ghu_`/`ghs_`/`ghr_`, `github_pat_`), `sk-` style keys, generic `api_key/secret/token/password = \"…\"` "
        "assignments, and JWT-like tokens. PNG files are scanned in their text metadata chunks.",
        "",
        f"Result: {scan_result}",
        "",
        "## Personal and location data",
        "",
        "The only field or farm geometry in the repository is synthetic test geometry (for example around 42.80° N, 74.40° E, "
        "and the generated geodesic fixtures). No real farm boundaries or user data are stored in the repository; real user "
        "fields live only in users' browsers (IndexedDB). Other coordinates in the repository are public reference points "
        "(power plants, the GloFAS cell, regional reference points). Screenshots use synthetic stub map tiles.",
        "",
    ]
    return "\n".join(lines)


# ───────────────────────────── main ─────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(REPO / "exports"), help="output folder (default: <repo>/exports)")
    ap.add_argument("--allow-findings", action="store_true", help="write outputs even if the secret scan finds matches")
    args = ap.parse_args()
    out_dir = Path(args.out).expanduser().resolve()

    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    info = git_info()

    context_md = build_context_md(info, now).encode("utf-8")

    files, skipped = collect_allowlisted()
    entries: list[tuple[str, bytes]] = [(rel, (REPO / rel).read_bytes()) for rel in files]
    oa_name, oa_body = openapi_schema()
    generated = [
        ("_generated/DEPENDENCIES.md", dependency_summary()),
        ("_generated/REPO_TREE.md", repo_tree()),
        ("_generated/GIT_SUMMARY.md", git_summary()),
        (f"_generated/{oa_name}", oa_body),
        ("_generated/INDEXEDDB_SCHEMA.md", indexeddb_schema()),
    ]
    entries += [(n, b.encode("utf-8")) for n, b in generated]

    findings = scan("DALA_PROJECT_CONTEXT.md", context_md)
    for name, data in entries:
        findings += scan(name, data)

    if findings:
        print("SECRET SCAN: possible secrets found:", file=sys.stderr)
        for f in findings:
            print("  " + f, file=sys.stderr)
        if not args.allow_findings:
            print("Nothing was written. Fix the files, or re-run with --allow-findings after review.", file=sys.stderr)
            return 1
        scan_result = f"{len(findings)} finding(s), written anyway with --allow-findings:\n\n" + "\n".join(f"- {f}" for f in findings)
    else:
        scan_result = f"PASS — no matches in {len(entries) + 1} files."

    out_dir.mkdir(parents=True, exist_ok=True)
    ctx_path = out_dir / "DALA_PROJECT_CONTEXT.md"
    zip_path = out_dir / "DALA_PROJECT_REVIEW.zip"
    ctx_path.write_bytes(context_md)

    man = manifest(entries, skipped, scan_result, info, now).encode("utf-8")
    man_findings = scan("MANIFEST.md", man)
    if man_findings and not args.allow_findings:
        print("SECRET SCAN: the generated manifest matched a pattern:", *man_findings, sep="\n  ", file=sys.stderr)
        ctx_path.unlink(missing_ok=True)
        return 1

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("MANIFEST.md", man)
        for name, data in entries:
            z.writestr(name, data)
    zip_path.write_bytes(buf.getvalue())

    print(f"Secret scan: {scan_result.splitlines()[0]}")
    print(f"Files in zip: {len(entries) + 1} (including MANIFEST.md); skipped candidates: {len(skipped)}")
    print(f"{ctx_path}  {ctx_path.stat().st_size:,} bytes")
    print(f"{zip_path}  {zip_path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
