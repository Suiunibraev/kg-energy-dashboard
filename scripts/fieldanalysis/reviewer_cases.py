"""Reproduce the independent reviewer's planner cases (Dec 2026 audit) and print one line per case.

Run before and after a change to record outcomes:  python scripts/fieldanalysis/reviewer_cases.py [--json out.json]
Everything here is synthetic (fictional field, made-up weather). It isolates planner behaviour only.
Each case catches exceptions so a rejected request is reported as an outcome, not a crash.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.fieldanalysis import planner, waterbalance  # noqa: E402
from app.fieldanalysis.fao56 import InputError  # noqa: E402
from app.fieldanalysis.planner import PlanRequest, WeatherInput  # noqa: E402
from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, simulate  # noqa: E402

DATES = [f"2025-07-{d:02d}" for d in range(18, 28)]
LAYER = [SoilLayer(0.0, 2.0, 0.30, 0.15)]


def control(**kw) -> PlanRequest:
    wx = [WeatherInput(d, "model_past" if d < "2025-07-21" else "forecast", 5.0, 0.0) for d in DATES]
    base = dict(crop="maize", planting_date="2025-05-01", today="2025-07-20", weather=wx, layers=list(LAYER), area_ha=2.0,
                initial_kind="depletion", initial_date="2025-07-18", initial_depletion_mm=30.0, kc_climate_adjust=False)
    base.update(kw)
    return PlanRequest(**base)


def summarize(out: dict) -> dict:
    if out.get("status") not in ("ok",):
        keep = {k: out.get(k) for k in ("status", "reason", "flags", "quality") if k in out}
        st = out.get("initialStates") or {}
        if st:
            s = next(iter(st.values()))
            keep["replayRows"] = len(s.get("replay") or [])
            keep["current"] = s.get("currentDepletionMm")
        return keep
    st = next(iter(out["initialStates"].values()))
    nb = st["branches"].get("no_additional_irrigation", {})
    res = {"status": out["status"], "replayRows": len(st["replay"]), "current": round(st["currentDepletionMm"], 4)
           if st.get("currentDepletionMm") is not None else None,
           "futureRows": len(nb.get("rows", [])), "single": out.get("singlePrescriptionAllowed"),
           "feasibleNoIrr": nb.get("feasibleWithoutStress"), "flags": out.get("flags"), "quality": out.get("quality")}
    return res


def run(fn):
    try:
        return fn()
    except InputError as e:
        return {"rejected": e.code, "message": str(e)}
    except Exception as e:  # noqa: BLE001 - report, do not crash
        return {"crash": type(e).__name__, "message": str(e), "where": traceback.format_exc().splitlines()[-3:]}


def case_control():
    return summarize(planner.plan(control()))


def case_null_rain_jul19():
    r = control()
    r.weather[1].rain = None
    return summarize(planner.plan(r))


def case_missing_jul19():
    r = control()
    r.weather = [w for w in r.weather if w.date != "2025-07-19"]
    return summarize(planner.plan(r))


def case_null_et0_jul23():
    r = control()
    r.weather[5].et0 = None
    return summarize(planner.plan(r))


def case_future_wind_rewrites_past():
    def mk(fut_u2):
        r = control(kc_climate_adjust=True)
        for w in r.weather:
            w.rh_min, w.u2 = 35.0, (fut_u2 if w.date > r.today else 1.2)
        return planner.plan(r)
    a, b = mk(1.2), mk(5.0)
    ca = next(iter(a["initialStates"].values()))["currentDepletionMm"]
    cb = next(iter(b["initialStates"].values()))["currentDepletionMm"]
    return {"currentWithCalmFuture": ca, "currentWithWindyFuture": cb, "changed": abs(ca - cb) > 1e-9}


def case_future_humidity_rewrites_past():
    def mk(fut_rh):
        r = control(kc_climate_adjust=True)
        for w in r.weather:
            w.u2, w.rh_min = 2.0, (fut_rh if w.date > r.today else 35.0)
        return planner.plan(r)
    a, b = mk(35.0), mk(80.0)
    ca = next(iter(a["initialStates"].values()))["currentDepletionMm"]
    cb = next(iter(b["initialStates"].values()))["currentDepletionMm"]
    return {"current_rh35": ca, "current_rh80": cb, "changed": abs(ca - cb) > 1e-9}


def case_future_init_date():
    return summarize(planner.plan(control(initial_date="2025-07-22")))


def case_rotation_events():
    out = planner.plan(control(initial_depletion_mm=140.0, rotation_dates=["2025-07-21"]))
    st = next(iter(out["initialStates"].values()))
    br = st["branches"].get("refill_on_rotation_days")
    if not br:
        return {"status": out.get("status"), "branches": list(st["branches"])}
    return {"applied": br["totals"]["netIrrigationMm"], "events": br["events"],
            "eventsSum": sum(br["events"].values()) if br["events"] else 0.0}


def case_reserved_schedule_name():
    out = planner.plan(control(schedules={"no_additional_irrigation": {"2025-07-21": 20.0}}))
    st = next(iter(out["initialStates"].values()))
    return {"baselineNet": st["branches"]["no_additional_irrigation"]["totals"]["netIrrigationMm"]}


def case_rain_fed_with_schedule():
    out = planner.plan(control(rain_fed=True, schedules={"mine": {"2025-07-21": 20.0}}))
    st = next(iter(out["initialStates"].values()))
    return {"branches": list(st["branches"]), "mineNet": st["branches"].get("mine", {}).get("totals", {}).get("netIrrigationMm")}


# ---- second pass (merged main) ----

def long_unknown(end="2025-07-26"):
    dates = []
    import datetime as dt
    d = dt.date(2025, 5, 21)
    while d <= dt.date.fromisoformat(end):
        dates.append(d.isoformat())
        d += dt.timedelta(days=1)
    wx = [WeatherInput(x, "model_past" if x < "2025-07-20" else ("today_partial" if x == "2025-07-20" else "forecast"), 5.0, 0.0) for x in dates]
    return control(weather=wx, initial_kind="unknown", initial_date=None, initial_depletion_mm=None)


def case_sensitivity_breaks_base():
    r = long_unknown()
    out = planner.plan(r)
    base = out["initialStates"]["intermediate"]["initialDepletionMm"]
    try:
        s = planner.sensitivity(r, base)
        return {"base": base, "sensitivity": "ok", "n": len(s) if isinstance(s, list) else s.get("status")}
    except InputError as e:
        return {"base": base, "sensitivityError": e.code, "message": str(e)}


def case_sensitivity_full_horizon():
    r = long_unknown("2025-07-27")
    out = planner.plan(r)
    base = out["initialStates"]["intermediate"]["initialDepletionMm"]
    s = planner.sensitivity(r, base, out["window"]["start"])
    return {"plan": out["status"], "base": base, "sensitivity": s["status"], "skipped": s["skipped"], "top": s["ranked"][0]["input"] if s["ranked"] else None}


def case_sensitivity_165():
    r = control(initial_depletion_mm=165.0)
    out = planner.plan(r)
    try:
        s = planner.sensitivity(r, 165.0)
        return {"plan": out["status"], "sensitivity": "ok", "detail": s if isinstance(s, dict) else [(t["input"], round(t["spread"], 4) if t["spread"] == t["spread"] else None) for t in s]}
    except InputError as e:
        return {"plan": out["status"], "sensitivityError": e.code, "message": str(e)}


def case_layer_overlap():
    a = waterbalance.taw_mm([SoilLayer(0, 0.5, 0.3, 0.15), SoilLayer(0.3, 2.0, 0.3, 0.15)], 1.5)
    b = waterbalance.taw_mm([SoilLayer(0, 2.0, 0.3, 0.15)], 1.5)
    out = {"overlapTaw": a, "continuousTaw": b}
    out["duplicateWithGap"] = run(lambda: waterbalance.taw_mm([SoilLayer(0, 0.5, 0.3, 0.15), SoilLayer(0, 0.5, 0.3, 0.15), SoilLayer(1.0, 2.0, 0.3, 0.15)], 1.5))
    return out


A = SoilLayer(0.0, 0.5, 0.30, 0.15)
B = SoilLayer(0.5, 2.0, 0.35, 0.10)


def case_layer_order_theta():
    wx = [WeatherInput(d, "model_past" if d < "2025-07-21" else "forecast", 5.0, 0.0) for d in DATES]

    def d0(layers, theta):
        r = control(weather=wx, layers=layers, initial_kind="theta", initial_theta=theta, initial_depletion_mm=None)
        out = planner.plan(r)
        return out["initialStates"]["recorded"]["initialDepletionMm"]
    return {"ordered": run(lambda: d0([A, B], [0.25, 0.20])), "reversed": run(lambda: d0([B, A], [0.20, 0.25]))}


def case_root_growth_boundary():
    rows = simulate([DayInput("d", 0.0, 0.0, kc=1.0, zr_m=0.6, p=0.5)], BalanceParams([A, B], subsoil_depletion_fraction=1.0), 0.0, 0.4)
    return {"growthMm": rows[0].root_growth_term, "expectedMm": 1000 * (0.15 * 0.1 + 0.25 * 0.1)}


def case_theta_below_wp():
    out = run(lambda: planner.plan(control(initial_kind="theta", initial_theta=[0.05], initial_depletion_mm=None)))
    if "status" not in out:
        return out
    st = out["initialStates"]["recorded"]
    return {"status": out["status"], "single": out["singlePrescriptionAllowed"], "init": st["initialDepletionMm"],
            "firstResidual": st["replay"][0]["residual"] if st["replay"] else None}


def case_old_init():
    return summarize(planner.plan(control(initial_date="2025-05-01")))


def case_event_outside_and_caps():
    a = planner.plan(control(schedules={"late": {"2025-07-31": 20.0}}))
    st = next(iter(a["initialStates"].values()))
    late = st["branches"]["late"]
    b = planner.plan(control(schedules={"big": {"2025-07-21": 100.0}}, max_net_per_event_mm=10.0, rotation_dates=["2025-07-22"]))
    st2 = next(iter(b["initialStates"].values()))
    big = st2["branches"]["big"]
    return {"lateEvents": late["events"], "lateTotalNet": late["totals"]["netIrrigationMm"],
            "bigNet": big["totals"]["netIrrigationMm"], "bigDeliveryFeasible": big.get("deliveryFeasible")}


def case_old_init_small():
    return summarize(planner.plan(control(initial_date="2025-05-01", initial_depletion_mm=10.0)))


def case_refill_with_rain():
    r = control(initial_depletion_mm=140.0)
    r.weather[2].rain = 40.0  # July 20 = today, the first projected day under the v2 time convention
    out = planner.plan(r)
    st = out["initialStates"]["recorded"]
    br = st["branches"]["refill_at_raw"]
    row = next(x for x in br["rows"] if x["date"] == "2025-07-20")
    return {"applied": row["irrigation_net"], "drained": row["deep_percolation"], "branches": list(st["branches"])}


CASES = [(n[5:], f) for n, f in sorted(globals().items()) if n.startswith("case_")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()
    results = {}
    for name, fn in CASES:
        results[name] = run(fn)
        print(f"{name}: {json.dumps(results[name], default=str)[:400]}")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1, default=str))


if __name__ == "__main__":
    main()
