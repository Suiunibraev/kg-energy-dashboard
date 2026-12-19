"""Compare irrigation strategies from the same start state and the same projected weather.

Strategies: no irrigation, greedy refill at RAW, rain-aware refill, rotation-only refill (canal turn
on days 2 and 6), a grower plan (40 mm net on day 3) and the experimental constrained scheduler.
Synthetic weather (stated below); this compares rules, it does not validate any of them.
Writes docs/reports/fieldanalysis/audit2/strategies.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).parent))
from monte_carlo import CASES  # noqa: E402

from app.fieldanalysis import scheduler  # noqa: E402
from app.fieldanalysis.crops import adjusted_p, get_crop, kc_curve, root_depth  # noqa: E402
from app.fieldanalysis.planner import _refill_rule, _with_events  # noqa: E402
from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, raw_mm, simulate, taw_mm  # noqa: E402

EFF, AREA, FLOW, CAP = 0.7, 2.0, 15.0, 60.0


def days_for(c):
    crop = get_crop(c["crop"])
    zr = root_depth(crop, c["dap"])
    out = []
    for i, (e, r) in enumerate(zip(c["et0"], c["rain"])):
        _, kc = kc_curve(crop, c["dap"] + i)
        out.append(DayInput(f"2025-07-{20 + i:02d}", et0=e, rain=float(r), kc=kc, zr_m=zr, p=adjusted_p(crop.p_table, kc * e), kind="forecast"))
    return out, zr


def rain_fails(days, events, params, d0, zr):
    dry = [DayInput(**{**d.__dict__, "rain": 0.0}) for d in days]
    rows = simulate(_with_events(dry, events), params, d0, zr)
    return {"stressDays": sum(r.ks < 1 for r in rows), "endDepletionMm": rows[-1].d_end}


CTX = {}


def summary(rows, events, d0, terminal):
    net = sum(events.values())
    fail = rain_fails(CTX["days"], events, CTX["params"], d0, CTX["zr"])
    return {"netMm": net, "grossMm": net / EFF, "events": events, "stressDays": sum(r.ks < 1 for r in rows),
            "unmetMm": round(sum(r.unmet for r in rows), 6), "drainageMm": round(sum(r.deep_percolation for r in rows), 6),
            "endDepletionMm": rows[-1].d_end, "storageDrawdownMm": rows[-1].d_end - d0,
            "meetsTerminal": rows[-1].d_end <= terminal + 1e-9,
            "maxEventMm": max(events.values(), default=0.0), "ifForecastRainFails": fail}


def main():
    params = BalanceParams([SoilLayer(0, 2.0, 0.30, 0.15)])
    report = {"settings": dict(efficiency=EFF, areaHa=AREA, flowLps=FLOW, maxNetPerEventMm=CAP, stepMm=5.0), "cases": {}}
    for name, c in CASES.items():
        days, zr = days_for(c)
        CTX.update(days=days, zr=zr, params=params)
        raw0 = raw_mm(days[0].p, taw_mm(params.layers, zr))
        for start_label, d0 in (("start_half_raw", 0.5 * raw0), ("start_at_raw", raw0)):
            terminal = scheduler.default_terminal(days, params, d0)
            res = {}
            res["no_irrigation"] = summary(simulate(days, params, d0, zr), {}, d0, terminal)
            for key, allowed, aware in (("greedy_refill", None, False), ("rain_aware_refill", None, True), ("rotation_only", {days[1].date, days[5].date}, False)):
                rows, ev = _refill_rule(days, params, d0, zr, 0.0, CAP, allowed, aware)
                res[key] = summary(rows, ev, d0, terminal)
            ev = {days[2].date: 40.0}
            res["grower_plan_40mm_day3"] = summary(simulate(_with_events(days, ev), params, d0, zr), ev, d0, terminal)
            opt = scheduler.optimise(days, params, d0, zr, scheduler.SchedulerConfig(step_mm=5.0, max_net_per_event_mm=CAP, efficiency=EFF, flow_l_s=FLOW, area_ha=AREA))
            if opt["status"] == "optimal_on_grid":
                res["constrained_scheduler"] = {**summary(opt["rows"], opt["events"], d0, terminal), "solver": {k: opt[k] for k in ("status", "stepMm", "gridGapBoundMm", "explored", "seconds")}}
            else:
                res["constrained_scheduler"] = {"solver": {k: v for k, v in opt.items() if k != "rows"}}
            report["cases"][f"{name}/{start_label}"] = {"startDepletionMm": d0, "terminalMaxMm": terminal, "strategies": res}
            line = ", ".join(f"{k}: {v['netMm']:.0f}mm/{v['stressDays']}sd/end {v['endDepletionMm']:.0f}/dry {v['ifForecastRainFails']['stressDays']}sd" if "netMm" in v else f"{k}: {v['solver']['status']}" for k, v in res.items())
            print(f"{name}/{start_label} (terminal <= {terminal:.1f}): {line}")
    (ROOT / "docs/reports/fieldanalysis/audit2/strategies.json").write_text(json.dumps(report, indent=1, default=float))


if __name__ == "__main__":
    main()
