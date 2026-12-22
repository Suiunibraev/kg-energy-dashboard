"""Per-scene field analysis: windowed reads -> masks -> per-pixel indices -> area-weighted stats.

Algorithm version ``s2-field-1``. Reads are injected (``reader``) so the same code runs on live
COGs and on synthetic or recorded arrays in tests.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

import numpy as np

from . import ENGINE_VERSION
from .geometry import Boundary, from_crs_points, to_crs
from .indices import (
    FORMULAS, INDEX_RESOLUTION_M, INDEX_VERSION, SCL_CLOUD, SCL_FLAG_SNOW, SCL_FLAG_WATER, SCL_LABELS,
    dn_to_reflectance, normalized_difference, scl_valid_mask, upsample_nearest,
)
from .png import colorize, data_url, encode_rgba, SCALES
from .providers.raster import ReadError, Window, read_window, snap_bounds, window_for_bounds
from .providers.sentinel import SceneRef
from .zonal import overlap_weights, quality_gate, shift_spread, zonal_stats

ALGORITHM_VERSION = "s2-field-1"
CLOUD_BUFFER_PX_20M = 1  # one 20 m pixel around cloud, cirrus and shadow
SCHEMA = "dala.observation.v2"

Reader = Callable[[str, Window, tuple], tuple[np.ndarray, dict]]


@dataclass
class SceneArrays:
    scl: np.ndarray  # 20 m
    b04: np.ndarray  # 10 m DN
    b08: np.ndarray
    b8a: np.ndarray  # 20 m DN
    b11: np.ndarray
    t10: tuple
    t20: tuple
    stats: list[dict]


def _windows(scene: SceneRef, boundary: Boundary) -> tuple[object, Window, Window, tuple, tuple]:
    """The field in the scene's projection, and its 20 m and 10 m read windows with their transforms."""
    poly = to_crs(boundary.polygon, scene.epsg)
    a20 = scene.assets["scl"]
    a10 = scene.assets["red"]
    pad = CLOUD_BUFFER_PX_20M + 1
    snapped = snap_bounds(poly.bounds, a20.transform[2], a20.transform[5], 20.0)
    w20 = window_for_bounds(snapped, a20.transform, a20.shape, pad)
    w10 = Window(w20.col_off * 2, w20.row_off * 2, w20.width * 2, w20.height * 2)
    # co-registration check: both windows start at the same map coordinate
    t20 = w20.transform(a20.transform)
    t10 = w10.transform(a10.transform)
    if abs(t20[2] - t10[2]) > 1e-6 or abs(t20[5] - t10[5]) > 1e-6:
        raise ReadError("grid_mismatch", "10 m and 20 m windows are not co-registered")
    return poly, w20, w10, t20, t10


def read_mask_fractions(scene: SceneRef, boundary: Boundary, reader: Reader = read_window) -> tuple[float, float]:
    """(imaged share, valid share) of the field area from the 20 m scene classification alone: one small read
    instead of five. The valid share uses the same mask and cloud buffer as ``analyze_arrays``, so a scene whose
    share is below the quality gate cannot pass the full analysis."""
    poly, w20, _, t20, _ = _windows(scene, boundary)
    scl, _ = reader(scene.assets["scl"].href, w20, scene.assets["scl"].transform)
    if scl.shape != (w20.height, w20.width):
        raise ReadError("short_read", "scl window truncated at tile edge")
    w = overlap_weights(poly, t20, scl.shape)
    valid = scl_valid_mask(scl, CLOUD_BUFFER_PX_20M)
    return float(w[scl != 0].sum() / poly.area), float(w[valid].sum() / poly.area)


def read_scene(scene: SceneRef, boundary: Boundary, reader: Reader = read_window) -> tuple[SceneArrays, object]:
    poly, w20, w10, t20, t10 = _windows(scene, boundary)
    stats = []
    arrs = {}
    for key, win in (("scl", w20), ("red", w10), ("nir", w10), ("nir08", w20), ("swir16", w20)):
        arr, st = reader(scene.assets[key].href, win, scene.assets[key].transform)
        if arr.shape != (win.height, win.width):
            raise ReadError("short_read", f"{key} window truncated at tile edge")
        st["asset"] = key
        stats.append(st)
        arrs[key] = arr
    return SceneArrays(arrs["scl"], arrs["red"], arrs["nir"], arrs["nir08"], arrs["swir16"], t10, t20, stats), poly


def analyze_arrays(scene: SceneRef, boundary: Boundary, sa: SceneArrays, poly, *, with_layers: bool = True) -> dict:
    field_area = poly.area  # m2 in UTM; differs from the geodesic area by the UTM scale factor
    w20 = overlap_weights(poly, sa.t20, sa.scl.shape)
    w10 = overlap_weights(poly, sa.t10, sa.b04.shape)
    covered = w20 > 0
    total_w = float(w20.sum())
    class_frac = {}
    for k in SCL_LABELS:
        share = float(w20[(sa.scl == k) & covered].sum() / field_area) if field_area else 0.0
        if share > 0:
            class_frac[str(k)] = share
    nodata_frac = class_frac.get("0", 0.0) + max(0.0, 1 - total_w / field_area)
    cloud_frac = sum(class_frac.get(str(k), 0.0) for k in SCL_CLOUD)
    valid20 = scl_valid_mask(sa.scl, CLOUD_BUFFER_PX_20M)
    valid10 = upsample_nearest(valid20, 2)
    quality = {
        "cloudFraction": cloud_frac,
        "snowFraction": class_frac.get(str(SCL_FLAG_SNOW), 0.0),
        "waterFraction": class_frac.get(str(SCL_FLAG_WATER), 0.0),
        "nodataFraction": nodata_frac,
        "sclAreaFractions": class_frac,
        "cloudBufferPx20m": CLOUD_BUFFER_PX_20M,
        "sclResolutionM": 20,
        "maskNote": "SCL is a 20 m product; on the 10 m NDVI grid each mask cell covers 4 pixels.",
    }
    flags = []
    if quality["snowFraction"] > 0.05:
        flags.append("snow_present")
    if quality["waterFraction"] > 0.05:
        flags.append("water_present_possible_flooding")
    results = []
    for name in ("NDVI", "NDMI"):
        if name == "NDVI":
            red = dn_to_reflectance(sa.b04, scene.assets["red"].meta)
            nir = dn_to_reflectance(sa.b08, scene.assets["nir"].meta)
            nd = normalized_difference(nir, red)
            valid, weights, res = valid10, w10, 10
            metas = (scene.assets["nir"].meta, scene.assets["red"].meta)
            t = sa.t10
        else:
            nir8 = dn_to_reflectance(sa.b8a, scene.assets["nir08"].meta)
            sw = dn_to_reflectance(sa.b11, scene.assets["swir16"].meta)
            nd = normalized_difference(nir8, sw)
            valid, weights, res = valid20, w20, 20
            metas = (scene.assets["nir08"].meta, scene.assets["swir16"].meta)
            t = sa.t20
        suspect = int(np.sum((weights > 0) & valid & ~np.isfinite(nd)))
        vals = np.where(valid, nd, np.nan)
        st = zonal_stats(vals, weights, field_area, float(res * res))
        if st.mean is not None:
            st.shift_spread = shift_spread(poly, vals, t, field_area, float(res * res))
        ok, reasons = quality_gate(st, res)
        entry = {
            "name": name, "formula": FORMULAS[name], "resolutionM": res,
            "scale": metas[0].scale, "offset": metas[0].offset,
            "status": "ok" if ok else "unavailable", "reasons": reasons,
            "excludedSuspectOrZeroDenominatorPixels": suspect,
            "stats": st.to_dict() if ok else None,
            "support": {"pixelCount": st.pixel_count, "validAreaFraction": st.valid_area_fraction,
                        "interiorPixelCount": st.interior_pixel_count, "interiorAreaFraction": st.interior_area_fraction,
                        "shiftSpread": st.shift_spread,
                        "interiorMinusAll": None if st.interior_mean is None or st.mean is None else st.interior_mean - st.mean},
        }
        if ok and with_layers:
            show = valid & (weights > 0) & np.isfinite(nd)
            png = encode_rgba(colorize(nd, show, name))
            h, w = nd.shape
            a, _, c, _, e, f = t
            corners = [(c, f), (c + a * w, f), (c + a * w, f + e * h), (c, f + e * h)]
            entry["layer"] = {
                "png": data_url(png), "coordinates": [list(p) for p in from_crs_points(corners, scene.epsg)],
                "scale": list(SCALES[name]), "pixelSizeM": res,
                "note": "Native pixels; corners reprojected from UTM, so edges are approximate at map scale.",
            }
        results.append(entry)
    return {
        "schema": SCHEMA,
        "sceneId": scene.id, "collection": scene.collection, "provider": scene.provider,
        "acquiredAt": scene.datetime, "platform": scene.platform, "mgrsTile": scene.mgrs_tile,
        "processingBaseline": scene.processing_baseline, "epsg": scene.epsg,
        "quality": quality, "flags": flags, "indices": results,
        "algorithmVersion": ALGORITHM_VERSION, "indexVersion": INDEX_VERSION, "engineVersion": ENGINE_VERSION,
        "fieldAreaM2Projected": field_area,
    }


def analyze_scene(scene: SceneRef, boundary: Boundary, reader: Reader = read_window, with_layers: bool = True) -> dict:
    t0 = time.perf_counter()
    sa, poly = read_scene(scene, boundary, reader)
    out = analyze_arrays(scene, boundary, sa, poly, with_layers=with_layers)
    out["timing"] = {"seconds": time.perf_counter() - t0, "reads": sa.stats}
    return out
