"""Versioned, reversible SQL migrations for the land schema.

    python -m app.land.migrate up            # apply all pending
    python -m app.land.migrate down [n]      # revert the latest n (default 1)
    python -m app.land.migrate status

Uses DALA_LAND_MIGRATION_URL (an owner role), never the application role. Each step runs in its
own transaction together with its bookkeeping row, so an interrupted step leaves no trace.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import psycopg

DIR = Path(__file__).parent / "migrations"
NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.(up|down)\.sql$")


def steps() -> list[tuple[int, str]]:
    found = {}
    for p in DIR.iterdir():
        m = NAME.match(p.name)
        if m:
            found.setdefault((int(m.group(1)), m.group(2)), set()).add(m.group(3))
    for key, kinds in found.items():
        if kinds != {"up", "down"}:
            raise RuntimeError(f"migration {key} needs both up and down files")
    return sorted(found)


def _ensure(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS land_schema_migrations (version int PRIMARY KEY, name text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())")


def applied(conn) -> list[int]:
    _ensure(conn)
    return [r[0] for r in conn.execute("SELECT version FROM land_schema_migrations ORDER BY version")]


def up(url: str) -> list[int]:
    done = []
    with psycopg.connect(url, autocommit=True) as conn:
        have = set(applied(conn))
        for version, name in steps():
            if version in have:
                continue
            sql = (DIR / f"{version:04d}_{name}.up.sql").read_text()
            with conn.transaction():
                conn.execute(sql)
                conn.execute("INSERT INTO land_schema_migrations (version, name) VALUES (%s, %s)", (version, name))
            done.append(version)
    return done


def down(url: str, n: int = 1) -> list[int]:
    undone = []
    names = dict(steps())
    with psycopg.connect(url, autocommit=True) as conn:
        for version in list(reversed(applied(conn)))[:n]:
            sql = (DIR / f"{version:04d}_{names[version]}.down.sql").read_text()
            with conn.transaction():
                conn.execute(sql)
                conn.execute("DELETE FROM land_schema_migrations WHERE version = %s", (version,))
            undone.append(version)
    return undone


def main(argv: list[str]) -> int:
    url = os.environ.get("DALA_LAND_MIGRATION_URL")
    if not url:
        print("Set DALA_LAND_MIGRATION_URL to an owner connection string.", file=sys.stderr)
        return 2
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "up":
        print("applied:", up(url))
    elif cmd == "down":
        print("reverted:", down(url, int(argv[2]) if len(argv) > 2 else 1))
    else:
        with psycopg.connect(url, autocommit=True) as conn:
            print("applied:", applied(conn), "available:", [v for v, _ in steps()])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
