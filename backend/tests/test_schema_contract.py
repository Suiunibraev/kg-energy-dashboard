"""Backend and frontend must agree on the water-balance response version (deployment check, 2026-12-19).

The frontend refuses any other version with ``service_version`` (frontend/lib/land/analysis/run.ts), so a
bump on one side without the other would hide every water balance. This test catches that in CI.
"""

import re
from pathlib import Path

from app.fieldanalysis import ENGINE_VERSION, planner

ROOT = Path(__file__).resolve().parents[2]


def test_frontend_expects_the_backend_schema():
    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "payload.ts").read_text()
    m = re.search(r'export const BALANCE_SCHEMA = "([^"]+)"', src)
    assert m, "BALANCE_SCHEMA not found in payload.ts"
    assert m.group(1) == planner.PLAN_SCHEMA == "dala.waterbalance.v2"


def test_saved_results_label_is_the_backend_engine_version():
    """FA-22: the page keys results saved on the device with ANALYSIS_MODEL_VERSION. When the engine moved to
    0.2.1 the page stayed on 0.2.0, so results of the old engine were still shown. Bump both together."""
    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "payload.ts").read_text()
    m = re.search(r'export const ANALYSIS_MODEL_VERSION = "([^"]+)"', src)
    assert m, "ANALYSIS_MODEL_VERSION not found in payload.ts"
    assert m.group(1) == ENGINE_VERSION


def test_frontend_type_matches():
    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "types.ts").read_text()
    assert f'schema: "{planner.PLAN_SCHEMA}"' in src


def test_forecast_file_schema_matches_the_page():
    """P8-11: pilot.py refuses a file whose schema the page did not write."""
    from app.pilot.snapshot import DAY_KINDS, FORECAST_EXPORT_SCHEMA, FREEZABLE_STATUS

    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "forecast-file.ts").read_text()
    m = re.search(r'export const FORECAST_EXPORT_SCHEMA = "([^"]+)"', src)
    assert m and m.group(1) == FORECAST_EXPORT_SCHEMA
    m = re.search(r"export const FREEZABLE_STATUS: readonly string\[\] = \[([^\]]+)\]", src)
    assert m and tuple(re.findall(r'"([^"]+)"', m.group(1))) == FREEZABLE_STATUS
    types = (ROOT / "frontend" / "lib" / "land" / "analysis" / "types.ts").read_text()
    assert set(re.findall(r'"([^"]+)"', re.search(r"type DayKind = ([^;]+);", types).group(1))) == set(DAY_KINDS)


def test_status_reports_the_schema_for_rollout_checks():
    from fastapi.testclient import TestClient

    from app.main import app

    r = TestClient(app).get("/api/v1/fields/analysis/status")
    assert r.status_code == 200
    assert r.json()["waterBalanceSchema"] == planner.PLAN_SCHEMA
    assert r.json()["engineVersion"] == "dala-fa-0.2.1"
