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


def test_status_reports_the_schema_for_rollout_checks():
    from fastapi.testclient import TestClient

    from app.main import app

    r = TestClient(app).get("/api/v1/fields/analysis/status")
    assert r.status_code == 200
    assert r.json()["waterBalanceSchema"] == planner.PLAN_SCHEMA
    assert r.json()["engineVersion"] == "dala-fa-0.2.1"


def test_form_limits_are_accepted_by_the_api():
    """The page refuses a value outside INPUT_LIMITS before anything is sent. Every value it lets through must be
    accepted here, or the grower sees "the request was not accepted" without the name of the box (2026-12-22)."""
    from app.api.fields import WaterBalanceRequest

    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "payload.ts").read_text()
    block = re.search(r"export const INPUT_LIMITS = \{(.*?)\n\} as const", src, re.S)
    assert block, "INPUT_LIMITS not found in payload.ts"
    limits = {k: (float(a), float(b)) for k, a, b in re.findall(r"(\w+): \{ min: ([\d.]+), max: ([\d.]+) \}", block.group(1))}
    assert set(limits) == {"thetaFc", "thetaWp", "soilDepthM", "rootDepthMaxM", "depletionMm", "efficiency", "flowLps", "waterMm"}

    def body(**kw):
        layer = {"topM": 0, "bottomM": kw.pop("soilDepthM", 1.0), "thetaFc": kw.pop("thetaFc", 0.3), "thetaWp": kw.pop("thetaWp", 0.1)}
        if "depletionMm" in kw:
            kw |= {"initialKind": "depletion", "initialDate": "2025-07-01", "initialDepletionMm": kw.pop("depletionMm")}
        if "waterMm" in kw:
            mm = kw.pop("waterMm")
            kw |= {"irrigationLog": {"2025-07-02": mm}, "schedules": {"your_plan": {"2025-07-05": mm}}}
        return {"crop": "maize", "plantingDate": "2025-05-01", "today": "2025-07-04", "weather": [], "layers": [layer], "areaHa": 1, **kw}

    for key, ends in limits.items():
        for value in ends:
            WaterBalanceRequest(**body(**{key: value}))
