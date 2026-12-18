"""Independent spatial audit of the production Sentinel-2 field statistics.

Usage (from repo root):  python scripts/fieldanalysis/spatial_audit.py [--fetch]

--fetch  reads the pinned live scene windows (public AWS bucket) and saves them, with the item's
         file checksums, to backend/tests/fixtures/fieldanalysis/audit/ (small npz windows).
Without --fetch the saved windows are used, so the audit is reproducible offline.

The independent implementation below shares NO code with app.fieldanalysis: DN decoding, SCL
mask decoding, cloud buffering (scipy.ndimage), polygon weights (20 x 20 point supersampling
with shapely.contains_xy instead of exact intersections) and reductions are written separately.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from scipy import ndimage
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_polygons import POLYGONS, lonlat  # noqa: E402

FIX = ROOT / "backend/tests/fixtures/fieldanalysis/audit"
OUT = ROOT / "docs/reports/fieldanalysis"
ITEM = ROOT / "backend/tests/fixtures/fieldanalysis/earthsearch_item_S2A_T43TDH_20250705.json"
SUPERSAMPLE = 20


# ----------------------------------------------------------------- independent implementation

def indep_weights(poly: Polygon, t, shape) -> np.ndarray:
    a, _, c, _, e, f = t
    h, w = shape
    k = SUPERSAMPLE
    offs = (np.arange(k) + 0.5) / k
    out = np.zeros((h, w))
    minx, miny, maxx, maxy = poly.bounds
    for r in range(h):
        y_top = f + e * r
        if y_top + e > maxy or y_top < miny:
            continue
        for col in range(w):
            x_left = c + a * col
            if x_left > maxx or x_left + a < minx:
                continue
            xs = x_left + offs * a
            ys = y_top + offs * e
            gx, gy = np.meshgrid(xs, ys)
            frac = shapely.contains_xy(poly, gx.ravel(), gy.ravel()).mean()
            out[r, col] = frac * a * (-e)
    return out


def indep_valid(scl: np.ndarray, buffer_px: int) -> np.ndarray:
    good = np.zeros(scl.shape, bool)
    for cls in (4, 5):
        good |= scl == cls
    cloudy = np.zeros(scl.shape, bool)
    for cls in (3, 8, 9, 10):
        cloudy |= scl == cls
    if buffer_px:
        cloudy = ndimage.binary_dilation(cloudy, structure=np.ones((2 * buffer_px + 1,) * 2, bool))
    return good & ~cloudy


def indep_refl(dn: np.ndarray) -> np.ndarray:
    r = np.where(dn == 0, np.nan, dn / 10000.0 - 0.1)
    return r


def indep_nd(a, b):
    out = np.full(a.shape, np.nan)
    ok = np.isfinite(a) & np.isfinite(b) & (a + b >= 0.02) & (a >= -0.05) & (b >= -0.05) & (a <= 1.5) & (b <= 1.5)
    out[ok] = (a[ok] - b[ok]) / (a[ok] + b[ok])
    return out


def indep_stats(v, w, area):
    m = np.isfinite(v) & (w > 0)
    x, ww = v[m], w[m]
    if x.size == 0:
        return None
    mean = np.average(x, weights=ww)
    o = np.argsort(x)
    cw = np.cumsum(ww[o]) / ww.sum()

    def q(p):
        return float(x[o][np.argmax(cw >= p - 1e-12)])
    return {"mean": float(mean), "median": q(0.5), "p10": q(0.1), "p90": q(0.9), "min": float(x.min()), "max": float(x.max()),
            "pixel_count": int(x.size), "valid_area_fraction": float(ww.sum() / area)}


# ----------------------------------------------------------------- driver

def fetch_windows():
    from app.fieldanalysis.geometry import parse_boundary
    from app.fieldanalysis.providers.sentinel import parse_item
    from app.fieldanalysis.satellite import read_scene

    item = json.loads(ITEM.read_text())
    scene = parse_item(item)
    FIX.mkdir(parents=True, exist_ok=True)
    manifest = {"scene": scene.id, "processingBaseline": scene.processing_baseline, "acquiredAt": scene.datetime,
                "assetChecksums": {k: v.checksum for k, v in scene.assets.items()}, "windows": {}}
    for name, pts in POLYGONS.items():
        b = parse_boundary(lonlat(pts))
        sa, _ = read_scene(scene, b)
        arrs = dict(scl=sa.scl, b04=sa.b04, b08=sa.b08, b8a=sa.b8a, b11=sa.b11, t10=np.array(sa.t10), t20=np.array(sa.t20))
        np.savez_compressed(FIX / f"{name}.npz", **arrs)
        manifest["windows"][name] = {k: hashlib.sha256(v.tobytes()).hexdigest()[:16] for k, v in arrs.items()}
    (FIX / "manifest.json").write_text(json.dumps(manifest, indent=1))


def run_audit() -> dict:
    from app.fieldanalysis.geometry import parse_boundary, to_crs
    from app.fieldanalysis.providers.sentinel import parse_item
    from app.fieldanalysis.satellite import SceneArrays, analyze_arrays

    scene = parse_item(json.loads(ITEM.read_text()))
    manifest = json.loads((FIX / "manifest.json").read_text())
    report = {"scene": manifest["scene"], "assetChecksums": manifest["assetChecksums"], "supersample": SUPERSAMPLE, "fields": {}}
    for name, pts in POLYGONS.items():
        z = np.load(FIX / f"{name}.npz")
        for k, v in manifest["windows"][name].items():
            assert hashlib.sha256(z[k].tobytes()).hexdigest()[:16] == v, f"checksum mismatch {name}/{k}"
        geo = lonlat(pts)
        b = parse_boundary(geo)
        sa = SceneArrays(z["scl"], z["b04"], z["b08"], z["b8a"], z["b11"], tuple(z["t10"]), tuple(z["t20"]), [])
        poly_prod = to_crs(b.polygon, scene.epsg)
        prod = analyze_arrays(scene, b, sa, poly_prod, with_layers=False)
        poly = Polygon(pts)  # independent polygon: original UTM vertices, no lon/lat round trip
        v20 = indep_valid(z["scl"], 1)
        v10 = np.repeat(np.repeat(v20, 2, 0), 2, 1)
        ndvi = np.where(v10, indep_nd(indep_refl(z["b08"]), indep_refl(z["b04"])), np.nan)
        ndmi = np.where(v20, indep_nd(indep_refl(z["b8a"]), indep_refl(z["b11"])), np.nan)
        w10 = indep_weights(poly, tuple(z["t10"]), ndvi.shape)
        w20 = indep_weights(poly, tuple(z["t20"]), ndmi.shape)
        entry = {"areaM2": poly.area, "indices": {}}
        for idx, vals, w, res in (("NDVI", ndvi, w10, 10), ("NDMI", ndmi, w20, 20)):
            p = next(i for i in prod["indices"] if i["name"] == idx)
            ind = indep_stats(vals, w, poly.area)
            # sensitivity: interior-only and half-pixel shifts (production code path)
            shifts = {}
            for dx, dy in ((res / 2, 0), (-res / 2, 0), (0, res / 2), (0, -res / 2)):
                g = lonlat([(x + dx, y + dy) for x, y in pts])
                bb = parse_boundary(g)
                o = analyze_arrays(scene, bb, sa, to_crs(bb.polygon, scene.epsg), with_layers=False)
                q = next(i for i in o["indices"] if i["name"] == idx)
                shifts[f"{dx:+.0f},{dy:+.0f}"] = None if q["stats"] is None else q["stats"]["mean"]
            # production stats are suppressed when the gate fails; recompute ungated for comparison
            from app.fieldanalysis.zonal import overlap_weights, zonal_stats
            from app.fieldanalysis.indices import scl_valid_mask, upsample_nearest, dn_to_reflectance, normalized_difference
            wprod = overlap_weights(poly_prod, sa.t10 if res == 10 else sa.t20, vals.shape)
            st = zonal_stats(vals, wprod, poly_prod.area, float(res * res)).to_dict()
            diff = {}
            if ind and st["mean"] is not None:
                for k in ("mean", "median", "p10", "p90", "min", "max", "valid_area_fraction"):
                    diff[k] = st[k] - ind[k]
                diff["pixel_count"] = st["pixel_count"] - ind["pixel_count"]
            entry["indices"][idx] = {
                "production": {"status": p["status"], "reasons": p["reasons"], "ungated": st},
                "independent": ind, "difference": diff,
                "interiorMinusAll": None if st["interior_mean"] is None or st["mean"] is None else st["interior_mean"] - st["mean"],
                "halfPixelShiftMeans": shifts,
                "weightMapMaxAbsDiffM2": float(np.max(np.abs(wprod - w))),
            }
        report["fields"][name] = entry
    report["tolerances"] = {
        "mean_median_quantiles": "<= 0.003 index units (supersampling weights vs exact intersection; quantiles can jump by one pixel value at ties)",
        "valid_area_fraction": "<= 0.005",
        "pixel_count": "differs only by edge slivers smaller than 1/400 of a pixel (supersampling misses them)",
        "min_max": "exact (same valid pixels) unless a sliver pixel is excluded",
    }
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args()
    if args.fetch:
        fetch_windows()
    rep = run_audit()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "spatial_audit.json").write_text(json.dumps(rep, indent=1, default=float))
    for name, f in rep["fields"].items():
        for idx, e in f["indices"].items():
            d = e["difference"]
            print(f"{name:24s} {idx}  prod={e['production']['status']:11s} mean diff={d.get('mean', float('nan')):+.5f} "
                  f"median diff={d.get('median', float('nan')):+.4f} vaf diff={d.get('valid_area_fraction', float('nan')):+.4f} "
                  f"n diff={d.get('pixel_count')} interior-all={e['interiorMinusAll']} shifts={ {k: (None if v is None else round(v, 3)) for k, v in e['halfPixelShiftMeans'].items()} }")


if __name__ == "__main__":
    main()
