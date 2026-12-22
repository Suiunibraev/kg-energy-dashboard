"""Backend and frontend must agree on the water-balance response version (deployment check, 2026-12-19).

The frontend refuses any other version with ``service_version`` (frontend/lib/land/analysis/run.ts), so a
bump on one side without the other would hide every water balance. This test catches that in CI.
"""

import re
from pathlib import Path

from app.fieldanalysis import planner

ROOT = Path(__file__).resolve().parents[2]


def test_frontend_expects_the_backend_schema():
    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "payload.ts").read_text()
    m = re.search(r'export const BALANCE_SCHEMA = "([^"]+)"', src)
    assert m, "BALANCE_SCHEMA not found in payload.ts"
    assert m.group(1) == planner.PLAN_SCHEMA == "dala.waterbalance.v2"


def test_frontend_type_matches():
    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "types.ts").read_text()
    assert f'schema: "{planner.PLAN_SCHEMA}"' in src


def test_status_reports_the_schema_for_rollout_checks():
    from fastapi.testclient import TestClient

    from app.main import app

    r = TestClient(app).get("/api/v1/fields/analysis/status")
    assert r.status_code == 200
    assert r.json()["waterBalanceSchema"] == planner.PLAN_SCHEMA
    assert r.json()["engineVersion"] == "dala-fa-0.2.1"
