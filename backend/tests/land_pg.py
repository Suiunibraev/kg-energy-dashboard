"""Disposable PostgreSQL + PostGIS cluster for the Phase 5 tests, plus locally generated OpenID
Connect test identities. Nothing here touches a shared or production database.

The cluster lives in a fresh temporary directory, listens only on a Unix socket, and is removed
after the test session. If PostgreSQL or PostGIS is not installed, the tests are skipped with the
reason (see docs/TESTING.md for the exact packages).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

PG_BIN = Path(os.environ.get("DALA_TEST_PG_BIN", "/usr/lib/postgresql/16/bin"))
ISSUER = "https://test-issuer.invalid/"
AUDIENCE = "dala-api-test"


def _as_pg_user(cmd: list[str]) -> list[str]:
    if os.geteuid() == 0:  # postgres refuses to run as root
        return ["runuser", "-u", "postgres", "--", *cmd]
    return cmd


class Cluster:
    def __init__(self):
        if not (PG_BIN / "initdb").exists():
            raise RuntimeError(f"PostgreSQL binaries not found in {PG_BIN}")
        self.dir = Path(tempfile.mkdtemp(prefix="dala-pg-"))
        if os.geteuid() == 0:
            shutil.chown(self.dir, "postgres", "postgres")
        self.data = self.dir / "data"
        self.port = 54000 + (os.getpid() % 900)
        subprocess.run(_as_pg_user([str(PG_BIN / "initdb"), "-D", str(self.data), "-U", "dala_owner", "--auth=trust", "-E", "UTF8"]),
                       check=True, capture_output=True)
        subprocess.run(_as_pg_user([str(PG_BIN / "pg_ctl"), "-D", str(self.data), "-l", str(self.dir / "log"), "-w", "start",
                                    "-o", f"-p {self.port} -k {self.dir} -c listen_addresses=''"]), check=True, capture_output=True)
        self.db = "dala_test"
        subprocess.run(_as_pg_user([str(PG_BIN / "createdb"), "-h", str(self.dir), "-p", str(self.port), "-U", "dala_owner", self.db]),
                       check=True, capture_output=True)

    def url(self, user: str) -> str:
        return f"postgresql://{user}@/{self.db}?host={self.dir}&port={self.port}"

    def stop(self):
        subprocess.run(_as_pg_user([str(PG_BIN / "pg_ctl"), "-D", str(self.data), "-m", "immediate", "stop"]), capture_output=True)
        shutil.rmtree(self.dir, ignore_errors=True)


class TestIssuer:
    __test__ = False

    """An RSA key pair and JWKS created for one test session (never a real account)."""

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        import jwt

        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = uuid.uuid4().hex
        pub = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        self.jwks = {"keys": [{**pub, "kid": self.kid, "alg": "RS256", "use": "sig"}]}

    def token(self, sub: str, *, ttl: int = 600, iss: str = ISSUER, aud: str = AUDIENCE, key=None, iat_offset: int = 0) -> str:
        import jwt

        now = int(time.time()) + iat_offset
        return jwt.encode({"sub": sub, "iss": iss, "aud": aud, "iat": now, "exp": now + ttl}, key or self.key, algorithm="RS256",
                          headers={"kid": self.kid})
