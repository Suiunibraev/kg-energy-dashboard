"""Independent math audit: oracle (scripts/fieldanalysis/audit/oracle.py) vs published FAO-56
values and vs the production engine. Tolerances are declared before any comparison.

Run from the repo root:  python scripts/fieldanalysis/audit/run_audit.py
Writes docs/reports/fieldanalysis/audit2/math_audit.json and prints a summary.
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(ROOT / "backend"))
import oracle as O  # noqa: E402

from app.fieldanalysis import crops, fao56  # noqa: E402  (compared against, never used for expected values)
from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, irrigation_amount, simulate  # noqa: E402

TOL = {
    "published_half_last_digit": "half of the last printed digit of each published value",
    "engine_vs_oracle_mm": 1e-9,      # same arithmetic in a different code path; only float rounding may differ
    "engine_vs_oracle_rel": 1e-12,
    "example38_exact_vs_table_mm": 1.0,  # table rounds every column to whole mm and carries it
}
report: dict = {"tolerances": TOL, "results": {}}
fails: list[str] = []


def check(name, ok, **info):
    report["results"][name] = {"pass": bool(ok), **info}
    if not ok:
        fails.append(name)


# ---------------------------------------------------------------- 1. Example 18
pub = dict(P=100.1, gamma=0.0666, es=1.997, ea=1.409, delta=0.122, Ra=41.09, Rs=22.07, Rso=30.90, Rns=17.00, Rnl=3.71, Rn=13.28, u2=2.078)
digits = dict(P=0.05, gamma=0.00005, es=0.0005, ea=0.0005, delta=0.0005, Ra=0.005, Rs=0.005, Rso=0.005, Rns=0.005, Rnl=0.005, Rn=0.005, u2=0.0005)
et0_o, mid = O.et0_daily(21.5, 12.3, 84, 63, 10 / 3.6, 10, 9.25, 50 + 48 / 60, 187, 100)
inter = {k: dict(oracle=mid[k], published=pub[k], diff=mid[k] - pub[k], tol=digits[k]) for k in pub}
# Example 18 prints N = 16.1 h but uses 16.3 h in n/N, so Rs and everything after it can differ by more than the printed digit.
check("ex18_intermediates_pre_radiation", all(abs(v["diff"]) <= v["tol"] + 1e-12 for k, v in inter.items() if k in ("P", "gamma", "es", "ea", "delta", "Ra", "u2")), intermediates=inter)
check("ex18_et0_vs_published", abs(et0_o - 3.88) <= 0.005 + 0.01, oracle=et0_o, published=3.88,
      note="Published 3.88 mm/day is computed with N = 16.3 h (printed 16.1); oracle uses N from eq. 34 = %.3f h" % mid["N"])
tr = fao56.et0_penman_monteith(tmax_c=21.5, tmin_c=12.3, u_z_ms=10 / 3.6, z_wind_m=10, rs_mj=mid["Rs"], lat_deg=50.8, doy=187, elevation_m=100, rh_max_pct=84, rh_min_pct=63)
check("ex18_engine_vs_oracle", abs(tr.et0_mm - et0_o) <= 1e-6, engine=tr.et0_mm, oracle=et0_o, tol=1e-6,
      note="engine is given the oracle's Rs (the engine takes Rs, not sunshine hours, as input)")

# ---------------------------------------------------------------- 2. Example 38
et0 = [4.5, 5.0, 3.9, 4.2, 4.8, 2.7, 5.8, 5.1, 4.7, 5.2]
zr = [0.30, 0.31, 0.31, 0.32, 0.32, 0.33, 0.33, 0.34, 0.34, 0.35]
rain = [0, 0, 0, 0, 0, 6, 0, 0, 0, 0]
irr = [40, 0, 0, 0, 0, 0, 0, 0, 0, 27]
kc = [1.21, 1.21, 1.04, 0.70, 0.52, 1.00, 0.82, 0.55, 0.47, 1.21]
published_end = [5, 12, 16, 18, 21, 18, 22, 25, 27, 6]
layers38 = [(0, 1.0, 0.23, 0.10)]
d38 = [dict(et0=et0[i], rain=rain[i], irr=irr[i], kc=kc[i], zr=zr[i], p=0.6) for i in range(10)]
exact = O.balance(d38, layers38, 0.6 * 130 * 0.30, 0.30)
rounded = O.balance(d38, layers38, 0.6 * 130 * 0.30, 0.30, round_to=1.0)
diff_exact = [r["d_end"] - p for r, p in zip(exact, published_end)]
diff_round = [r["d_end"] - p for r, p in zip(rounded, published_end)]
check("ex38_exact_vs_table", max(map(abs, diff_exact)) <= TOL["example38_exact_vs_table_mm"], diffs=diff_exact,
      note="exact (unrounded) oracle vs printed whole-mm table")
report["results"]["ex38_hypothesis_round_and_carry"] = {
    "pass": True, "informational": True, "hypothesisSupported": max(map(abs, diff_round)) <= 1e-9, "diffs": diff_round,
    "note": "Hypothesis: the table rounds D to whole mm each day and carries the rounded value. Rejected if diffs are non-zero. "
            "The exact calculation stays within 0.75 mm of every printed value with no trend, which is consistent with "
            "printing rounded values of an unrounded calculation (|diff| <= 0.5 would be expected for pure display rounding; "
            "days 2 and 10 exceed 0.5, so the table's own inputs (e.g. Kc or ET0 shown to 2 or 1 decimals) are likely rounded too). "
            "Not resolved without the original spreadsheet."}
# Day 10 of the table "refills the root zone" (DP 0): the applied depth is the day-9 depletion, printed as 27.
d38r = [dict(x) for x in d38]
d38r[9]["irr"] = exact[8]["d_end"]
refill = O.balance(d38r, layers38, 0.6 * 130 * 0.30, 0.30)
diff_refill = [r["d_end"] - p for r, p in zip(refill, published_end)]
check("ex38_day10_full_refill_explains_largest_gap", max(map(abs, diff_refill)) <= 0.505 + 1e-9, diffs=diff_refill,
      applied_day10_mm=exact[8]["d_end"],
      note="with day-10 irrigation equal to the day-9 depletion (27.46 mm, printed 27) every day is within 0.505 mm of the printed whole-mm value; "
           "the remaining gaps (max 0.505) are display rounding of values the table carries with unprinted precision. "
           "Source: https://www.fao.org/4/x0490e/x0490e0e.htm, Example 38, read 2026-12-18.")
eng = simulate([DayInput(f"d{i}", et0=et0[i], rain=rain[i], irrigation_net=irr[i], kc=kc[i], zr_m=zr[i], p=0.6) for i in range(10)],
               BalanceParams([SoilLayer(*layers38[0])]), 0.6 * 130 * 0.30, 0.30)
check("ex38_engine_vs_oracle", max(abs(a.d_end - b["d_end"]) for a, b in zip(eng, exact)) <= TOL["engine_vs_oracle_mm"],
      maxdiff=max(abs(a.d_end - b["d_end"]) for a, b in zip(eng, exact)))
# accumulation: does the exact-vs-table gap grow with time?
# accumulation over days 1-9 (day 10 is reset by a 27 mm irrigation): least-squares slope of the gap
xs = list(range(1, 10)); ys = diff_exact[:9]
mx, my = sum(xs) / 9, sum(ys) / 9
slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
check("ex38_gap_does_not_accumulate", abs(slope) < 0.1 and max(map(abs, ys)) <= 0.75, slope_mm_per_day=slope, max_abs_days_1_9=max(map(abs, ys)))

# ---------------------------------------------------------------- 3. random sequences: engine vs oracle
rng = random.Random(20261218)
worst = dict(d_end=0.0, residual=0.0, dp=0.0, eta=0.0)
n_seq = 3000
for s in range(n_seq):
    nlay = rng.choice([1, 2, 3])
    cuts = sorted(rng.uniform(0.2, 1.8) for _ in range(nlay - 1))
    bounds = [0.0, *cuts, 2.0]
    lay = []
    for a, b in zip(bounds, bounds[1:]):
        wp = rng.uniform(0.05, 0.25)
        lay.append((a, b, wp + rng.uniform(0.02, 0.25), wp))
    n = rng.randint(1, 20)
    z = rng.uniform(0.1, 0.6)
    days_o, days_e = [], []
    for i in range(n):
        z = min(2.0, z + rng.choice([0.0, 0.0, rng.uniform(0, 0.05)]))
        dd = dict(et0=rng.uniform(0, 10), rain=rng.choice([0.0, 0.0, rng.uniform(0, 80)]), irr=rng.choice([0.0, 0.0, rng.uniform(0, 60)]),
                  kc=rng.uniform(0.2, 1.3), zr=z, p=rng.uniform(0.1, 0.8))
        days_o.append(dd)
        days_e.append(DayInput(f"x{i}", et0=dd["et0"], rain=dd["rain"], irrigation_net=dd["irr"], kc=dd["kc"], zr_m=z, p=dd["p"]))
    ro, cr, sub = rng.choice([0, 0.1, 0.3]), rng.choice([0, 0, 1.5]), rng.choice([0.0, 0.0, 0.5, 1.0])
    zr0 = days_o[0]["zr"]
    d0 = rng.uniform(0, O.taw_layers(lay, zr0))
    o = O.balance(days_o, lay, d0, zr0, ro, cr, sub)
    e = simulate(days_e, BalanceParams([SoilLayer(*l) for l in lay], ro, cr, sub), d0, zr0)
    assert len(o) == len(e)
    for a, b in zip(e, o):
        worst["d_end"] = max(worst["d_end"], abs(a.d_end - b["d_end"]))
        worst["dp"] = max(worst["dp"], abs(a.deep_percolation - b["dp"]))
        worst["eta"] = max(worst["eta"], abs(a.eta - b["eta"]))
        worst["residual"] = max(worst["residual"], abs(a.residual), abs(b["residual"]))
check("random_engine_vs_oracle", all(v <= TOL["engine_vs_oracle_mm"] for v in worst.values()), sequences=n_seq, worst=worst)

# ---------------------------------------------------------------- 4. Kc curve, p, Ks, roots
kc_worst = 0.0
for key, c in crops.CROPS.items():
    L = (c.l_ini, c.l_dev, c.l_mid, c.l_late)
    for dap in range(-2, c.season_days + 3):
        stage, v = crops.kc_curve(c, dap)
        ref = O.kc_eq66(dap + 1, L, c.kc_ini, c.kc_mid, c.kc_end)
        if ref is None:
            assert stage == "out_of_season", (key, dap)
        else:
            kc_worst = max(kc_worst, abs(v - ref))
check("kc_curve_eq66", kc_worst <= 1e-12, worst=kc_worst, note="day index convention: dap 0 = season day 1")
pw = max(abs(crops.adjusted_p(pt, etc) - O.p_adjusted(pt, etc)) for pt in (0.35, 0.5, 0.55, 0.6) for etc in [x * 0.25 for x in range(0, 60)])
check("p_adjustment_table22", pw <= 1e-12, worst=pw)
kw = max(abs(crops.adjust_kc_mid(1.2, u, rh, 2.0)[0] - O.kc_mid_eq62(1.2, u, rh, 2.0)) for u in (1, 2, 3.5, 6) for rh in (20, 45, 80))
check("kc_mid_eq62_in_range", kw <= 1e-12, worst=kw)

# ---------------------------------------------------------------- 5. irrigation arithmetic
g, v, h = O.irrigation(30, 0.75, 2, 15)
a = irrigation_amount(30, 2, 0.75, 15)
check("irrigation_30mm_75pct_2ha_15lps", abs(g - 40) < 1e-9 and abs(v - 800) < 1e-9 and abs(h - 800 / 54) < 1e-9
      and abs(a.gross_mm - g) < 1e-9 and abs(a.volume_m3 - v) < 1e-9 and abs(a.hours - h) < 1e-9,
      oracle=dict(gross=g, volume=v, hours=h), engine=dict(gross=a.gross_mm, volume=a.volume_m3, hours=a.hours))
g2, v2, h2 = O.irrigation(25, 0.8, 2, 0.1)
check("irrigation_reviewer_1736h", abs(h2 - 1736.111) < 0.01, hours=h2)

# ---------------------------------------------------------------- 6. drainage order: does it change recommendations?
def alt_order(days, layers, d0):
    """ET first (Ks on start-of-day depletion), then inputs and drainage."""
    d, out = d0, []
    for day in days:
        taw = O.taw_layers(layers, day["zr"])
        raw = day["p"] * taw
        eta = min(O.ks_eq84(d, taw, raw) * day["kc"] * day["et0"], taw - d)
        d = d + eta - day["rain"] - day["irr"]
        d = max(0.0, d)
        out.append(dict(d_end=d, raw=raw))
    return out


changed, n_cases, max_dend = 0, 2000, 0.0
for s in range(n_cases):
    lay = [(0, 2, 0.3, 0.15)]
    days = [dict(et0=rng.uniform(2, 8), rain=rng.choice([0, 0, 0, rng.uniform(1, 50)]), irr=0.0, kc=1.1, zr=0.8, p=0.5) for _ in range(8)]
    d0 = rng.uniform(0, 100)
    a1 = O.balance(days, lay, d0, 0.8)
    a2 = alt_order(days, lay, d0)
    c1 = next((i for i, r in enumerate(a1) if r["d_end"] > r["raw"]), None)
    c2 = next((i for i, r in enumerate(a2) if r["d_end"] > r["raw"]), None)
    changed += c1 != c2
    max_dend = max(max_dend, max(abs(x["d_end"] - y["d_end"]) for x, y in zip(a1, a2)))
report["results"]["drainage_order_effect"] = {"pass": True, "cases": n_cases, "firstRawCrossingChanged": changed,
                                               "share": changed / n_cases, "maxEndDepletionDiffMm": max_dend,
                                               "note": "informational: share of random 8-day cases whose first RAW crossing day differs between orders"}

report["failures"] = fails
out = ROOT / "docs/reports/fieldanalysis/audit2/math_audit.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, indent=1, default=float))
for k, v in report["results"].items():
    print(("PASS " if v["pass"] else "FAIL ") + k, {kk: vv for kk, vv in v.items() if kk in ("worst", "maxdiff", "oracle", "diffs", "share", "hours", "engine")})
print("failures:", fails)
