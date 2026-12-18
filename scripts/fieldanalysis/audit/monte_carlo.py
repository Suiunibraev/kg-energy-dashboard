"""Offline seeded Monte Carlo of the 7-day root-zone projection (never in the web request path).

Illustrative parameter uncertainty, NOT calibrated probabilities: the ranges below are stated
engineering ranges, not fitted to Kyrgyz field data. Use the output to see which inputs matter and
how wide the spread is, not as a forecast probability.

Run:  python scripts/fieldanalysis/audit/monte_carlo.py   (about a minute on 2 cores)
Writes docs/reports/fieldanalysis/audit2/monte_carlo.json
"""
from __future__ import annotations

import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))
from app.fieldanalysis.crops import adjusted_p, get_crop, kc_curve, root_depth  # noqa: E402
from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, raw_mm, simulate, taw_mm  # noqa: E402

# Parameter model (stated before running). Joint dependence: WP is drawn as a fraction of FC, so a
# sandy draw lowers both; the whole weather trajectory is scaled, preserving its day-to-day shape.
RANGES = {
    "fc": ("uniform", 0.22, 0.36, "field capacity m3/m3, loam-to-clay-loam band around the 0.30 control"),
    "wp_ratio": ("uniform", 0.40, 0.60, "wilting point as a fraction of FC (joint with FC)"),
    "zr_scale": ("uniform", 0.8, 1.2, "root depth +-20%"),
    "et_scale": ("triangular", 0.85, 1.15, "ET0 x Kc error, mode 1"),
    "rain_scale": ("uniform", 0.5, 1.5, "projected rain amount, same days"),
    "d0_frac_raw": ("uniform", 0.0, 1.2, "start-of-today depletion as a fraction of the control RAW"),
}

CASES = {
    "maize_mid_dry": dict(crop="maize", dap=80, et0=[6.0, 6.5, 6.8, 5.5, 6.0, 6.2, 6.4, 6.6], rain=[0, 0, 0, 4, 0, 0, 0, 0]),
    "potato_shallow": dict(crop="potato", dap=60, et0=[5.0, 5.2, 4.8, 5.5, 5.9, 6.0, 5.1, 4.9], rain=[0, 2, 0, 0, 0, 0, 0, 0]),
    "wheat_forecast_rain": dict(crop="spring_wheat", dap=55, et0=[4.5, 3.0, 2.5, 4.0, 5.0, 5.5, 5.0, 4.8], rain=[0, 12, 18, 0, 0, 0, 0, 0]),
}
CHECKPOINTS = (1000, 4000, 10000)
SEEDS = (1, 2, 3)


def draw(rng):
    out = {}
    for k, (kind, lo, hi, _) in RANGES.items():
        out[k] = rng.uniform(lo, hi) if kind == "uniform" else rng.triangular(lo, hi, (lo + hi) / 2)
    return out


def run_case(c, x):
    crop = get_crop(c["crop"])
    fc = x["fc"]
    wp = fc * x["wp_ratio"]
    layers = [SoilLayer(0, 2.0, fc, wp)]
    zr = min(root_depth(crop, c["dap"]) * x["zr_scale"], 2.0)  # held at its start-of-window value for 8 days
    days = []
    for i, (e, r) in enumerate(zip(c["et0"], c["rain"])):
        _, kc = kc_curve(crop, c["dap"] + i)
        et0 = e * x["et_scale"]
        days.append(DayInput(f"d{i}", et0=et0, rain=r * x["rain_scale"], kc=kc, zr_m=zr, p=adjusted_p(crop.p_table, kc * et0)))
    taw = taw_mm(layers, zr)
    raw0 = raw_mm(days[0].p, taw)
    d0 = min(x["d0_frac_raw"] * control_raw(c), taw)
    rows = simulate(days, BalanceParams(layers), d0, zr)
    cross = next((i for i, r in enumerate(rows) if r.d_end > r.raw + 1e-9), None)
    return dict(end_over_raw=rows[-1].d_end / rows[-1].raw, crossed=cross is not None, cross_day=cross,
                stress_days=sum(r.ks < 1 for r in rows), refill_now=max(0.0, rows[0].d_start), raw0=raw0, taw=taw)


_ctrl_cache: dict = {}


def control_raw(c):
    key = c["crop"] + str(c["dap"])
    if key not in _ctrl_cache:
        crop = get_crop(c["crop"])
        _, kc = kc_curve(crop, c["dap"])
        _ctrl_cache[key] = raw_mm(adjusted_p(crop.p_table, kc * c["et0"][0]), taw_mm([SoilLayer(0, 2.0, 0.30, 0.15)], root_depth(crop, c["dap"])))
    return _ctrl_cache[key]


def pct(xs, q):
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    f = int(k)
    return xs[f] + (xs[min(f + 1, len(xs) - 1)] - xs[f]) * (k - f)


def ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    return statistics.correlation(ra, rb)


def summarise(xs, ys):
    e = [y["end_over_raw"] for y in ys]
    return {"n": len(ys), "P10": pct(e, 0.1), "P50": pct(e, 0.5), "P90": pct(e, 0.9),
            "shareCrossingRaw": sum(y["crossed"] for y in ys) / len(ys),
            "shareWithStressDays": sum(y["stress_days"] > 0 for y in ys) / len(ys),
            "crossDayP50": pct([y["cross_day"] for y in ys if y["crossed"]], 0.5) if any(y["crossed"] for y in ys) else None,
            "rejected": 0}


def main():
    t0 = time.perf_counter()
    report = {"ranges": RANGES, "checkpoints": CHECKPOINTS, "seeds": SEEDS, "cases": {},
              "convergenceCriterion": "|P50(10k) - P50(4k)| < 0.01 and |share(10k) - share(4k)| < 0.01 for every seed; seed spread at 10k < 0.02",
              "labelling": "illustrative parameter sweep, not a calibrated probability"}
    for name, c in CASES.items():
        per_seed = {}
        for seed in SEEDS:
            rng = random.Random(seed)
            xs, ys = [], []
            cps = {}
            for n in range(1, CHECKPOINTS[-1] + 1):
                x = draw(rng)
                xs.append(x)
                ys.append(run_case(c, x))
                if n in CHECKPOINTS:
                    cps[n] = summarise(xs, ys)
            sens = {k: spearman([x[k] for x in xs], [y["end_over_raw"] for y in ys]) for k in RANGES}
            per_seed[seed] = {"checkpoints": cps, "spearmanWithEndOverRaw": sens,
                              "sensitivityRank": sorted(sens, key=lambda k: -abs(sens[k]))}
        p50s = [per_seed[s]["checkpoints"][10000]["P50"] for s in SEEDS]
        shares = [per_seed[s]["checkpoints"][10000]["shareCrossingRaw"] for s in SEEDS]
        conv = all(abs(per_seed[s]["checkpoints"][10000]["P50"] - per_seed[s]["checkpoints"][4000]["P50"]) < 0.01
                   and abs(per_seed[s]["checkpoints"][10000]["shareCrossingRaw"] - per_seed[s]["checkpoints"][4000]["shareCrossingRaw"]) < 0.01 for s in SEEDS)
        conv = conv and (max(p50s) - min(p50s) < 0.02) and (max(shares) - min(shares) < 0.02)
        report["cases"][name] = {"perSeed": per_seed, "converged": conv, "seedSpreadP50": max(p50s) - min(p50s), "seedSpreadShare": max(shares) - min(shares)}
        print(name, "converged" if conv else "NOT converged", "P50 end/RAW", [round(p, 3) for p in p50s], "share crossing", [round(s, 3) for s in shares],
              "rank", per_seed[1]["sensitivityRank"][:3])

    # A decision near the threshold: deterministic control vs a 5% FC change
    c = CASES["maize_mid_dry"]
    base = dict(fc=0.30, wp_ratio=0.5, zr_scale=1.0, et_scale=1.0, rain_scale=1.0, d0_frac_raw=0.0)
    lo, hi = 0.0, 1.2
    for _ in range(60):  # bisection on the starting depletion for the crossing on the last day
        mid = (lo + hi) / 2
        r = run_case(c, {**base, "d0_frac_raw": mid})
        lo, hi = (lo, mid) if r["crossed"] else (mid, hi)
    edge = hi
    a = run_case(c, {**base, "d0_frac_raw": edge * 0.999})
    b = run_case(c, {**base, "d0_frac_raw": edge * 0.999, "fc": 0.30 * 0.95})
    report["thresholdReversal"] = {"case": "maize_mid_dry", "startDepletionFractionOfRaw": edge * 0.999,
                                   "control": {"crossed": a["crossed"], "crossDay": a["cross_day"]},
                                   "fcMinus5pct": {"crossed": b["crossed"], "crossDay": b["cross_day"]},
                                   "note": "a 5% lower field capacity reverses 'no shortage within 7 days' at this start state"}
    print("threshold reversal:", report["thresholdReversal"]["control"], "->", report["thresholdReversal"]["fcMinus5pct"])
    report["seconds"] = time.perf_counter() - t0
    out = ROOT / "docs/reports/fieldanalysis/audit2/monte_carlo.json"
    out.write_text(json.dumps(report, indent=1, default=float))
    print(f"{report['seconds']:.1f} s")


if __name__ == "__main__":
    main()
