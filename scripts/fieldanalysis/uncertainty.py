"""Offline parameter-uncertainty and sensitivity run for a representative fictional case.

Case: maize, planted 2025-05-01, 'today' 2025-07-20, 7-day horizon, weather = recorded ERA5 days
from the fixture used as stand-in "forecast" (so this measures parameter spread only, NOT weather
forecast uncertainty: no archived ensemble forecasts are available to this run).

Parameters (independent uniform draws within evidence-backed bounds; impossible draws rejected):
  theta_FC   0.22-0.36 m3/m3   (SoilGrids demo-point 33 kPa mean 0.33 minus coarse fragments, +-)
  theta_WP   0.10-0.20 m3/m3   (SoilGrids 1500 kPa mean 0.17-0.19); reject if FC - WP < 0.05
  Zr_max     1.0-1.7 m         (FAO-56 Table 22, maize)
  Kc_mid     1.10-1.30         (Table 12 value 1.20 +- climate adjustment range)
  D_start    0-0.9 TAW on 2025-07-01 (unknown initial state)
  runoff     0-0.2 of rain
  rain x     0.7-1.3           (grid cell vs field gauge)
  efficiency 0.45-0.80         (surface irrigation, assumption)
Reports P10/P50/P90 of depletion at the end of day 7 (no added irrigation) and of the gross volume
of the RAW-triggered refill rule, the fraction of runs crossing RAW, convergence across sample
sizes, and the cost. Ensemble fractions are not calibrated probabilities.
Usage: python scripts/fieldanalysis/uncertainty.py [N]   (default 1000; seed 20261218)
"""

from __future__ import annotations

import copy
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.fieldanalysis import planner, weather as wx  # noqa: E402
from app.fieldanalysis.waterbalance import SoilLayer  # noqa: E402

SEED = 20261218
OUT = ROOT / "docs/reports/fieldanalysis"


def base_request():
    resp = json.loads((ROOT / "backend/tests/fixtures/fieldanalysis/openmeteo_archive_era5_2025jja.json").read_text())
    days, meta = wx.parse_daily(resp, source="archive")
    wx.compute_et0(days, resp["latitude"], meta["gridElevationM"])
    weather = [planner.WeatherInput(d.date, "model_past" if d.date <= "2025-07-20" else "forecast", d.et0_mm, d.rain_liquid_mm,
                                    d.snow_we_mm or 0.0, None, d.rh_min) for d in days if "2025-07-01" <= d.date <= "2025-07-27"]
    return planner.PlanRequest(crop="maize", planting_date="2025-05-01", today="2025-07-20", weather=weather,
                               layers=[SoilLayer(0, 2.0, 0.30, 0.15)], area_ha=1.0, initial_kind="depletion",
                               initial_date="2025-07-01", kc_climate_adjust=False)


def run(n: int, rng: np.random.Generator) -> dict:
    base = base_request()
    out = {"d7": [], "raw7": [], "cross": [], "vol": [], "rejected": 0}
    t0 = time.perf_counter()
    k = 0
    while k < n:
        fc, wp = rng.uniform(0.22, 0.36), rng.uniform(0.10, 0.20)
        if fc - wp < 0.05:
            out["rejected"] += 1
            continue
        r = copy.copy(base)
        r.layers = [SoilLayer(0, 2.0, fc, wp)]
        r.zr_max_m = rng.uniform(1.0, 1.7)
        kc_mid = rng.uniform(1.10, 1.30)
        rain_x, ro = rng.uniform(0.7, 1.3), rng.uniform(0, 0.2)
        r.weather = [planner.WeatherInput(w.date, w.kind, w.et0 * kc_mid / 1.20, w.rain * rain_x, w.snow_we, None, w.rh_min) for w in base.weather]
        r.runoff_fraction = ro
        r.efficiency = rng.uniform(0.45, 0.80)
        # initial depletion as a fraction of TAW at the start date
        from app.fieldanalysis import crops
        from app.fieldanalysis.waterbalance import taw_mm
        zr0 = crops.root_depth(crops.get_crop("maize"), 61, r.zr_max_m)
        r.initial_depletion_mm = rng.uniform(0, 0.9) * taw_mm(r.layers, zr0)
        res = planner.plan(r)
        st = res["initialStates"]["recorded"]
        nb = st["branches"]["no_additional_irrigation"]["rows"]
        rule = st["branches"]["refill_at_raw"]["totals"]
        out["d7"].append(nb[-1]["d_end"])
        out["raw7"].append(nb[-1]["raw"])
        out["cross"].append(any(x["d_end"] > x["raw"] for x in nb))
        out["vol"].append(rule["grossVolumeM3"] or 0.0)
        k += 1
    out["seconds"] = time.perf_counter() - t0
    return out


def pct(x):
    return {f"P{q}": float(np.percentile(x, q)) for q in (10, 50, 90)}


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    results = {}
    for size in (n, 4 * n):
        rng = np.random.default_rng(SEED)
        r = run(size, rng)
        results[size] = {
            "depletionDay7Mm": pct(r["d7"]), "depletionOverRawDay7": pct(np.array(r["d7"]) / np.array(r["raw7"])),
            "fractionCrossingRaw": float(np.mean(r["cross"])), "refillRuleGrossVolumeM3PerHa": pct(r["vol"]),
            "rejectedDraws": r["rejected"], "seconds": r["seconds"], "msPerRun": 1000 * r["seconds"] / size,
        }
        print(size, json.dumps(results[size]))
    # paired one-at-a-time sensitivity from the base case
    base = base_request()
    sens = planner.sensitivity(base, 40.0)
    OUT.mkdir(parents=True, exist_ok=True)
    rep = {"seed": SEED, "case": "fictional maize field, ERA5 Jul 2025 weather from fixture", "results": results,
           "sensitivityRanking": [{k: v for k, v in s.items()} for s in sens],
           "caveat": "Parameter scenario spread only; weather held at recorded values. Fractions are not calibrated probabilities."}
    (OUT / "uncertainty.json").write_text(json.dumps(rep, indent=1, default=str))
    for s in sens:
        print(f"{s['input']:40s} spread {s['spread']:.3f}  -> {s['measurement']}")


if __name__ == "__main__":
    main()
