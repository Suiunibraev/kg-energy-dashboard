"""Disposable Phase 5 stack for local integration tests (never for production).

Starts a throwaway PostgreSQL + PostGIS cluster, applies the land migrations, creates the
least-privilege login role, generates a test OpenID Connect key with tokens for two fictional
owners, writes them to --tokens, and runs the API on --port with DALA_ENV=test. Ctrl-C (or SIGTERM)
stops the API and deletes the cluster.

    python scripts/land/dev_stack.py --port 8010 --tokens /tmp/dala-land-tokens.json
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "tests"))
from land_pg import AUDIENCE, ISSUER, Cluster, TestIssuer  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--tokens", default="/tmp/dala-land-tokens.json")
    a = ap.parse_args()
    import psycopg
    import uvicorn

    from app.land import migrate

    c = Cluster()
    try:
        migrate.up(c.url("dala_owner"))
        with psycopg.connect(c.url("dala_owner"), autocommit=True) as conn:
            conn.execute("CREATE ROLE dala_api LOGIN NOSUPERUSER NOINHERIT")
            conn.execute("GRANT dala_app TO dala_api")
        iss = TestIssuer()
        Path(a.tokens).write_text(json.dumps({"base": f"http://127.0.0.1:{a.port}/api/v1/land",
                                              "ownerA": iss.token("fictional-owner-a", ttl=7200),
                                              "ownerB": iss.token("fictional-owner-b", ttl=7200),
                                              "expiredA": iss.token("fictional-owner-a", ttl=-600)}))
        os.environ.update(DALA_LAND_SYNC="1", DALA_LAND_DATABASE_URL=c.url("dala_api"), DALA_AUTH_ISSUER=ISSUER,
                          DALA_AUTH_AUDIENCE=AUDIENCE, DALA_AUTH_TEST_JWKS=json.dumps(iss.jwks), DALA_ENV="test")
        os.chdir(ROOT / "backend")
        from app.main import app
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=a.port, log_level="warning"))
        server.install_signal_handlers = lambda: None  # we own SIGINT/SIGTERM so cleanup always runs

        def stop(*_):
            server.should_exit = True
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        server.run()
    finally:
        c.stop()
        Path(a.tokens).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
