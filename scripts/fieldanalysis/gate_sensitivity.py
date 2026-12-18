"""Sensitivity sweep used to justify the provisional quality gates (offline, pinned real window).

Squares of side 15-300 m at seeded random sub-pixel offsets are placed inside the saved window of
the 48 ha audit polygon (real Sentinel-2 L2A, S2A_T43TDH_20250705T055255_L2A). For each square:
|mean(all overlaps) - mean(interior pixels)|, half-pixel shift spread and interior area fraction.
Writes docs/reports/fieldanalysis/gate_sensitivity.{json,svg}.  Seed 20261218.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.fieldanalysis.indices import dn_to_reflectance, normalized_difference, scl_valid_mask, upsample_nearest, BandMeta  # noqa: E402
from app.fieldanalysis.zonal import overlap_weights, shift_spread, zonal_stats  # noqa: E402

SEED = 20261218
OUT = ROOT / "docs/reports/fieldanalysis"


def main():
    z = np.load(ROOT / "backend/tests/fixtures/fieldanalysis/audit/large_48ha.npz")
    meta = BandMeta(0.0001, -0.1, 0)
    t10 = tuple(z["t10"])
    valid = upsample_nearest(scl_valid_mask(z["scl"], 1))
    ndvi = np.where(valid, normalized_difference(dn_to_reflectance(z["b08"], meta), dn_to_reflectance(z["b04"], meta)), np.nan)
    rng = np.random.default_rng(SEED)
    a, _, c, _, e, f = t10
    h, w = ndvi.shape
    rows = []
    for side in (15, 20, 25, 30, 40, 50, 70, 100, 150, 200, 300):
        for _ in range(25):
            x0 = c + a * 3 + rng.uniform(0, a * (w - 6) - side)
            y0 = f + e * (h - 3) + rng.uniform(0, -e * (h - 6) - side)
            poly = box(x0, y0, x0 + side, y0 + side)
            wts = overlap_weights(poly, t10, ndvi.shape)
            st = zonal_stats(ndvi, wts, poly.area, 100.0)
            if st.mean is None:
                continue
            sp = shift_spread(poly, ndvi, t10, poly.area, 100.0)
            rows.append({"side": side, "areaHa": side * side / 1e4, "interiorMinusAll": None if st.interior_mean is None else st.interior_mean - st.mean,
                         "shiftSpread": sp, "interiorAreaFraction": st.interior_area_fraction, "pixels": st.pixel_count})
    summary = {}
    for side in sorted({r["side"] for r in rows}):
        rs = [r for r in rows if r["side"] == side]
        ia = [abs(r["interiorMinusAll"]) for r in rs if r["interiorMinusAll"] is not None]
        summary[side] = {
            "n": len(rs), "noInterior": sum(r["interiorMinusAll"] is None for r in rs),
            "p90AbsInteriorMinusAll": float(np.percentile(ia, 90)) if ia else None,
            "p90ShiftSpread": float(np.percentile([r["shiftSpread"] for r in rs], 90)),
            "medianInteriorAreaFraction": float(np.median([r["interiorAreaFraction"] for r in rs])),
        }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "gate_sensitivity.json").write_text(json.dumps({"seed": SEED, "scene": "S2A_T43TDH_20250705T055255_L2A", "summary": summary, "rows": rows}, indent=1))
    # SVG: p90 shift spread and p90 |interior-all| vs side, with the 0.05 gate line
    W, H, L, B = 640, 360, 60, 40
    xs = sorted(summary)
    def px(i): return L + i * (W - L - 20) / (len(xs) - 1)
    ymax = max(0.12, max(v["p90ShiftSpread"] for v in summary.values()))
    def py(v): return H - B - v / ymax * (H - B - 20)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="11">',
             f'<rect width="{W}" height="{H}" fill="white"/>',
             f'<line x1="{L}" y1="{py(0.05)}" x2="{W-20}" y2="{py(0.05)}" stroke="#c0392b" stroke-dasharray="4 3"/>',
             f'<text x="{W-20}" y="{py(0.05)-4}" text-anchor="end" fill="#c0392b">gate 0.05</text>']
    for key, col, lab in (("p90ShiftSpread", "#1f77b4", "P90 half-pixel shift spread"), ("p90AbsInteriorMinusAll", "#2ca02c", "P90 |interior - all|")):
        pts = [(px(i), py(summary[s][key])) for i, s in enumerate(xs) if summary[s][key] is not None]
        parts.append('<polyline fill="none" stroke="%s" stroke-width="2" points="%s"/>' % (col, " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)))
        parts.append(f'<text x="{L+10}" y="{20 + (14 if col == "#2ca02c" else 0)}" fill="{col}">{lab}</text>')
    for i, s in enumerate(xs):
        parts.append(f'<text x="{px(i):.1f}" y="{H-B+15}" text-anchor="middle">{s}</text>')
    parts.append(f'<text x="{(W+L)/2}" y="{H-8}" text-anchor="middle">square side (m), real 10 m NDVI window, 25 random offsets each</text>')
    for v in (0, 0.05, 0.1):
        parts.append(f'<text x="{L-6}" y="{py(v)+4}" text-anchor="end">{v:.2f}</text>')
    parts.append("</svg>")
    (OUT / "gate_sensitivity.svg").write_text("\n".join(parts))
    for s, v in summary.items():
        print(s, v)


if __name__ == "__main__":
    main()
