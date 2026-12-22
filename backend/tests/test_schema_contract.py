"""Backend and frontend must agree on the water-balance response version (deployment check, 2026-12-19).

The frontend refuses any other version with ``service_version`` (frontend/lib/land/analysis/run.ts), so a
bump on one side without the other would hide every water balance. This test catches that in CI.
"""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.fieldanalysis import ENGINE_VERSION, planner
from app.main import app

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


def test_form_limits_match_the_api():
    """The page refuses a value outside INPUT_LIMITS before anything is sent. The endpoint must accept every limit
    itself, or the grower sees "the request was not accepted" without the name of the box (2026-12-22)."""
    from app.fieldanalysis.crops import CROPS

    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "payload.ts").read_text()
    block = re.search(r"export const INPUT_LIMITS = \{(.*?)\n\} as const", src, re.S)
    assert block, "INPUT_LIMITS not found in payload.ts"
    limits = {k: (float(a), float(b)) for k, a, b in re.findall(r"(\w+): \{ min: ([\d.]+), max: ([\d.]+) \}", block.group(1))}
    assert set(limits) == {"thetaFc", "thetaWp", "soilDepthM", "rootDepthMaxM", "depletionMm", "efficiency", "flowLps", "waterMm", "plannedMm"}
    client = TestClient(app)
    days = [f"2025-06-{d:02d}" for d in range(20, 31)] + [f"2025-07-{d:02d}" for d in range(1, 12)]
    weather = [{"date": d, "et0": 5.0, "rain": 0.0} for d in days]

    def post(key, value, crop="maize"):
        layer = {"topM": 0, "bottomM": 1.0, "thetaFc": 0.96 if key == "thetaWp" else 0.3, "thetaWp": 0.02 if key == "thetaFc" else 0.1}
        kw = {}
        if key in ("thetaFc", "thetaWp"):
            layer[key] = value
        elif key == "soilDepthM":
            layer["bottomM"] = value
        elif key == "depletionMm":
            kw = {"initialKind": "depletion", "initialDate": "2025-07-01", "initialDepletionMm": value}
        elif key == "waterMm":
            kw = {"irrigationLog": {"2025-07-02": value}}
        elif key == "plannedMm":
            kw = {"schedules": {"your_plan": {"2025-07-05": value}}}
        else:
            kw = {key: value}
        r = client.post("/api/v1/fields/analysis/water-balance", json={
            "crop": crop, "plantingDate": "2025-05-01", "today": "2025-07-04", "weather": weather, "layers": [layer], "areaHa": 1, **kw})
        return r.status_code, r.json().get("detail")

    assert post("efficiency", 0.7)[0] == 200
    for crop in CROPS:
        assert post("rootDepthMaxM", limits["rootDepthMaxM"][0], crop)[0] == 200, crop
    for key, (low, high) in limits.items():
        assert post(key, low)[0] == 200, (key, low, post(key, low))
        if key == "depletionMm":  # the largest value depends on the soil; the service names it
            assert post(key, high)[1]["code"] == "initial_depletion"
            continue
        assert post(key, high)[0] == 200, (key, high, post(key, high))
        if key != "thetaWp":  # stricter than the service, which only needs it below field capacity
            assert post(key, high * 1.01)[0] == 422, (key, "above")
    # The lower ends of the others are stricter than the service's "above 0".
    for key, below in {"rootDepthMaxM": 0.14, "waterMm": -1, "plannedMm": 0, "thetaWp": -0.01}.items():
        assert post(key, below)[0] == 422, (key, below)
