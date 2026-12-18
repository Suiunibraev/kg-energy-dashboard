"""Constrained scheduler: exact on its grid (checked against brute force), honest statuses."""
import random

import pytest

from app.fieldanalysis.scheduler import SchedulerConfig, day_cap, enumerate_all, optimise
from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, simulate

LAYERS = [SoilLayer(0.0, 2.0, 0.30, 0.15)]


def days(n, et0=6.0, rain=None, zr=0.6, kc=1.1, p=0.5, start=21):
    rain = rain or [0.0] * n
    return [DayInput(date=f"2025-07-{start + i:02d}", et0=et0, rain=rain[i], kc=kc, zr_m=zr, p=p, kind="forecast") for i in range(n)]


@pytest.mark.parametrize("seed", range(30))
def test_matches_brute_force(seed):
    rng = random.Random(seed)
    n = rng.choice([3, 4])
    zr = rng.uniform(0.3, 0.8)
    ds = days(n, et0=rng.uniform(3, 8), rain=[rng.choice([0, 0, 0, 5, 20, 40]) for _ in range(n)], zr=zr, p=rng.uniform(0.4, 0.6))
    params = BalanceParams(LAYERS, runoff_fraction=rng.choice([0.0, 0.1]))
    taw = 150 * zr
    d0 = rng.uniform(0, 0.5 * taw)
    cfg = SchedulerConfig(step_mm=10.0, max_net_per_event_mm=rng.choice([30.0, 40.0, 50.0]),
                          allowed_dates={d.date for d in ds if rng.random() < 0.7})
    res = optimise(ds, params, d0, zr, cfg)
    brute = enumerate_all(ds, params, d0, zr, cfg)
    if brute is None:
        assert res["status"] == "infeasible"
    else:
        assert res["status"] == "optimal_on_grid"
        assert res["netMm"] == pytest.approx(brute, abs=1e-9)
        # replay: the chosen events in the forward model meet every constraint
        rows = simulate([DayInput(**{**d.__dict__, "irrigation_net": res["events"].get(d.date, 0.0)}) for d in ds], params, d0, zr)
        assert all(r.ks == 1.0 for r in rows)
        assert rows[-1].d_end <= res["terminalMaxMm"] + 1e-9
        assert all(d in cfg.allowed_dates for d in res["events"])
        assert all(v <= cfg.max_net_per_event_mm + 1e-9 for v in res["events"].values())


def test_no_water_needed_gives_zero():
    ds = days(7, et0=0.5)
    res = optimise(ds, BalanceParams(LAYERS), 0.0, 0.6, SchedulerConfig())
    # terminal = min(max(0, ETc_last), RAW) = 0.55 mm: the field must end no drier than one day's ET
    assert res["status"] == "optimal_on_grid"
    assert res["terminalMaxMm"] == pytest.approx(0.55)
    assert res["endDepletionMm"] <= 0.55 + 1e-9
    res2 = optimise(ds, BalanceParams(LAYERS), 0.0, 0.6, SchedulerConfig(terminal_max_mm=45.0))
    assert res2["netMm"] == 0.0 and res2["events"] == {}


def test_infeasible_when_no_access():
    ds = days(7, et0=8.0)
    res = optimise(ds, BalanceParams(LAYERS), 40.0, 0.6, SchedulerConfig(allowed_dates=set()))
    assert res["status"] == "infeasible" and "failedDate" in res


def test_pump_hours_limit_the_grid():
    ds = days(1)
    # 2 ha, efficiency 0.8, 0.1 L/s: 24 h deliver 0.1*3.6*24*0.8/(2*10) = 0.3456 mm net
    cap = day_cap(ds[0], SchedulerConfig(efficiency=0.8, flow_l_s=0.1, area_ha=2.0))
    assert cap == pytest.approx(0.3456)


def test_terminal_requirement_prevents_postponing():
    ds = days(7, et0=6.0)
    loose = optimise(ds, BalanceParams(LAYERS), 30.0, 0.6, SchedulerConfig(terminal_max_mm=1e9))
    strict = optimise(ds, BalanceParams(LAYERS), 30.0, 0.6, SchedulerConfig())
    assert loose["endDepletionMm"] > strict["endDepletionMm"]
    assert strict["endDepletionMm"] <= 30.0 + 1e-9
    assert strict["netMm"] >= loose["netMm"]


def test_never_labelled_optimal_off_grid():
    res = optimise(days(3), BalanceParams(LAYERS), 20.0, 0.6, SchedulerConfig(step_mm=5.0))
    assert res["status"] in {"optimal_on_grid", "infeasible"}
    assert res["stepMm"] == 5.0


# ---------------------------------------------------------------- planner and API integration
import datetime as dt  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.fieldanalysis import planner  # noqa: E402


def _req(**kw):
    start = dt.date(2025, 7, 10)
    wx = [planner.WeatherInput((start + dt.timedelta(days=i)).isoformat(), "model_past" if i < 10 else "forecast", 6.0, 0.0) for i in range(18)]
    base = dict(crop="maize", planting_date="2025-05-01", today="2025-07-20", weather=wx, layers=[SoilLayer(0, 2, 0.30, 0.15)], area_ha=2.0,
                initial_kind="depletion", initial_date="2025-07-10", initial_depletion_mm=20.0, efficiency=0.75, flow_l_s=15.0,
                kc_climate_adjust=False, max_net_per_event_mm=60.0)
    base.update(kw)
    return planner.PlanRequest(**base)




def test_planner_branch_off_by_default():
    out = planner.plan(_req())
    assert "optimized" not in out["initialStates"]["recorded"]["branches"]
    assert "optimizer" not in out["initialStates"]["recorded"]


def test_planner_branch_when_enabled_is_cheapest_stress_free():
    out = planner.plan(_req(experimental_optimizer=True))
    st = out["initialStates"]["recorded"]
    assert st["optimizer"]["status"] == "optimal_on_grid"
    br = st["branches"]
    opt = br["optimized"]
    assert opt["kind"] == "experimental_optimizer"
    assert opt["totals"]["stressDays"] == 0
    assert opt["deliveryFeasible"] is True
    # no stress-free benchmark that also meets the terminal requirement uses less water
    for name in ("refill_at_raw", "refill_at_raw_rain_aware"):
        b = br[name]
        if b["totals"]["stressDays"] == 0 and b["totals"]["endDepletionMm"] <= st["optimizer"]["terminalMaxMm"] + 1e-9:
            assert opt["totals"]["netIrrigationMm"] <= b["totals"]["netIrrigationMm"] + 1e-9


def test_planner_optimizer_not_run_on_partial_projection():
    r = _req(experimental_optimizer=True)
    r.weather = r.weather[:-2]
    out = planner.plan(r)
    assert out["status"] == "partial_projection"
    assert out["initialStates"]["recorded"]["optimizer"]["status"] == "not_run"


def test_api_refuses_optimizer_unless_enabled(monkeypatch):
    from app.main import app
    c = TestClient(app)
    body = {"crop": "maize", "plantingDate": "2025-05-01", "today": "2025-07-20", "areaHa": 2, "layers": [{"topM": 0, "bottomM": 2, "thetaFc": 0.3, "thetaWp": 0.15}],
            "weather": [{"date": (dt.date(2025, 7, 10) + dt.timedelta(days=i)).isoformat(), "kind": "forecast" if i >= 10 else "model_past", "et0": 6, "rain": 0} for i in range(18)],
            "initialKind": "depletion", "initialDate": "2025-07-10", "initialDepletionMm": 20, "efficiency": 0.75, "kcClimateAdjust": False,
            "experimentalOptimizer": True, "sensitivity": False}
    monkeypatch.delenv("DALA_EXPERIMENTAL_OPTIMIZER", raising=False)
    r = c.post("/api/v1/fields/analysis/water-balance", json=body)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "feature_disabled"
    monkeypatch.setenv("DALA_EXPERIMENTAL_OPTIMIZER", "1")
    r = c.post("/api/v1/fields/analysis/water-balance", json=body)
    assert r.status_code == 200
    assert r.json()["initialStates"]["recorded"]["optimizer"]["status"] == "optimal_on_grid"
