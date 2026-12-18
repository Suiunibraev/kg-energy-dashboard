"""Same-land multi-season comparison of NDVI/NDMI for a calendar window.

For each season (year) the same calendar window is searched; up to ``max_scenes`` least-cloudy
scenes are analysed. Season value = median of usable scene means; spread = MAD; n reported.
Pairwise change against the current season uses one representative scene per season (largest
valid area) on a COMMON valid-pixel mask, so cloud gaps in one year cannot masquerade as change.
Trend: Theil-Sen slope over season medians, only with >= 5 seasons and non-zero spread.
With unknown prior crops this is a same-land comparison, not a same-crop comparison.
"""

from __future__ import annotations

import datetime as dt

import numpy as np

from .geometry import Boundary
from .indices import dn_to_reflectance, normalized_difference, scl_valid_mask, upsample_nearest
from .satellite import CLOUD_BUFFER_PX_20M, analyze_arrays, read_scene
from .stats import mad, median, theil_sen
from .zonal import overlap_weights, zonal_stats

MIN_SEASONS_FOR_TREND = 5


def shift_window(start: str, end: str, years_back: int) -> tuple[str, str]:
    def sh(d: str) -> str:
        x = dt.date.fromisoformat(d)
        try:
            return x.replace(year=x.year - years_back).isoformat()
        except ValueError:  # 29 Feb -> 28 Feb
            return x.replace(year=x.year - years_back, day=28).isoformat()
    return sh(start), sh(end)


def index_arrays(scene, sa) -> dict[str, tuple[np.ndarray, int]]:
    valid20 = scl_valid_mask(sa.scl, CLOUD_BUFFER_PX_20M)
    ndvi = normalized_difference(dn_to_reflectance(sa.b08, scene.assets["nir"].meta), dn_to_reflectance(sa.b04, scene.assets["red"].meta))
    ndmi = normalized_difference(dn_to_reflectance(sa.b8a, scene.assets["nir08"].meta), dn_to_reflectance(sa.b11, scene.assets["swir16"].meta))
    return {"NDVI": (np.where(upsample_nearest(valid20), ndvi, np.nan), 10), "NDMI": (np.where(valid20, ndmi, np.nan), 20)}


def season_summary(observations: list[dict]) -> dict:
    out = {}
    for name in ("NDVI", "NDMI"):
        means = [i["stats"]["mean"] for o in observations for i in o["indices"] if i["name"] == name and i["status"] == "ok"]
        out[name] = {
            "n": len(means),
            "median": median(means) if means else None,
            "mad": mad(means) if len(means) >= 2 else None,
            "sceneMeans": means,
        }
    return out


def common_mask_change(boundary: Boundary, cur: tuple, prev: tuple) -> dict:
    """``cur``/``prev`` = (scene, SceneArrays, projected polygon). Same tile and CRS required."""
    s1, a1, p1 = cur
    s0, a0, p0 = prev
    if s1.epsg != s0.epsg or s1.mgrs_tile != s0.mgrs_tile or a1.t10 != a0.t10:
        return {"status": "unavailable", "reason": "different_tile_or_grid"}
    i1, i0 = index_arrays(s1, a1), index_arrays(s0, a0)
    out = {"status": "ok", "currentScene": s1.id, "previousScene": s0.id}
    for name in ("NDVI", "NDMI"):
        v1, res = i1[name]
        v0, _ = i0[name]
        t = a1.t10 if res == 10 else a1.t20
        w = overlap_weights(p1, t, v1.shape)
        common = np.isfinite(v1) & np.isfinite(v0)
        st1 = zonal_stats(np.where(common, v1, np.nan), w, p1.area, float(res * res))
        st0 = zonal_stats(np.where(common, v0, np.nan), w, p1.area, float(res * res))
        if st1.mean is None or st1.valid_area_fraction < 0.6:
            out[name] = {"change": None, "reason": "common_valid_area_too_small", "commonAreaFraction": st1.valid_area_fraction}
        else:
            out[name] = {"change": st1.mean - st0.mean, "current": st1.mean, "previous": st0.mean,
                         "commonAreaFraction": st1.valid_area_fraction}
    return out


def trend(seasons: list[dict], name: str) -> dict:
    pts = [(s["year"], s["summary"][name]["median"]) for s in seasons if s["summary"][name]["median"] is not None]
    if len(pts) < MIN_SEASONS_FOR_TREND:
        return {"slopePerYear": None, "reason": f"needs >= {MIN_SEASONS_FOR_TREND} seasons with data, have {len(pts)}"}
    ys = [p[1] for p in pts]
    if max(ys) - min(ys) == 0:
        return {"slopePerYear": None, "reason": "zero spread"}
    res = theil_sen([p[0] for p in pts], ys)
    return {"slopePerYear": res[0], "n": len(pts), "method": "Theil-Sen over season medians"}


__all__ = ["shift_window", "season_summary", "common_mask_change", "trend", "analyze_arrays", "read_scene"]
