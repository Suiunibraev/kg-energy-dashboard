"""Synthetic Sentinel-2 scenes for offline tests (fictional; no real imagery)."""

from __future__ import annotations

import numpy as np

from app.fieldanalysis.indices import BandMeta
from app.fieldanalysis.providers.sentinel import AssetRef, SceneRef

# A fictional tile in UTM 43N whose origin matches the real 43TDH grid layout.
ORIGIN_X, ORIGIN_Y = 399960.0, 4800000.0
T10 = (10.0, 0.0, ORIGIN_X, 0.0, -10.0, ORIGIN_Y)
T20 = (20.0, 0.0, ORIGIN_X, 0.0, -20.0, ORIGIN_Y)
SHAPE10, SHAPE20 = (10980, 10980), (5490, 5490)
META = BandMeta(0.0001, -0.1, 0)


def make_scene(scene_id: str = "SYN_T43TDH_20250705", when: str = "2025-07-05T05:57:31Z", tile: str = "43TDH",
               cloud: float = 0.0, platform: str = "sentinel-2a", baseline: str = "05.11", updated: str = "2025-07-05T10:00:00Z") -> SceneRef:
    def a(key, res):
        t, sh = (T10, SHAPE10) if res == 10 else (T20, SHAPE20)
        return AssetRef(f"https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/syn/{scene_id}/{key}.tif",
                        None if key == "scl" else META, res, t, sh, None)
    return SceneRef(id=scene_id, collection="sentinel-2-c1-l2a", datetime=when, platform=platform, mgrs_tile=tile, epsg=32643,
                    processing_baseline=baseline, cloud_cover=cloud, updated=updated, datatake_id=f"DT_{when[:16]}",
                    assets={"red": a("red", 10), "nir": a("nir", 10), "nir08": a("nir08", 20), "swir16": a("swir16", 20), "scl": a("scl", 20)})


class SyntheticReader:
    """Returns arrays computed from map coordinates so values are reproducible and checkable.

    reflectance(red) = 0.10, nir = 0.10 + 0.4 * f(x), with f ramping 0..1 west->east over 1 km;
    nir08 = nir, swir16 = 0.15. SCL = 4 everywhere unless a cloud rectangle is configured."""

    def __init__(self, cloud_box=None, nodata_box=None, scl_value_box=None, x0=470000.0):
        self.cloud_box = cloud_box
        self.nodata_box = nodata_box
        self.scl_value_box = scl_value_box  # (bounds, value)
        self.x0 = x0
        self.calls = []

    def grid(self, win, t):
        a, _, c, _, e, f = t
        cols = c + a * (win.col_off + np.arange(win.width) + 0.5)
        rows = f + e * (win.row_off + np.arange(win.height) + 0.5)
        return np.meshgrid(cols, rows)

    @staticmethod
    def inside(x, y, b):
        return (x >= b[0]) & (x <= b[2]) & (y >= b[1]) & (y <= b[3])

    def ramp(self, x):
        return np.clip((x - self.x0) / 1000.0, 0, 1)

    def __call__(self, href, win, t):
        self.calls.append(href.rsplit("/", 1)[-1])
        x, y = self.grid(win, t)
        key = href.rsplit("/", 1)[-1].split(".")[0]
        if key == "scl":
            out = np.full(x.shape, 4, dtype=np.uint8)
            if self.scl_value_box:
                out[self.inside(x, y, self.scl_value_box[0])] = self.scl_value_box[1]
            if self.cloud_box:
                out[self.inside(x, y, self.cloud_box)] = 9
            if self.nodata_box:
                out[self.inside(x, y, self.nodata_box)] = 0
            return out, {"seconds": 0.0, "pixels": int(out.size), "bytes_decoded": int(out.nbytes)}
        refl = {"red": 0.10 + 0 * x, "nir": 0.10 + 0.4 * self.ramp(x), "nir08": 0.10 + 0.4 * self.ramp(x), "swir16": 0.15 + 0 * x}[key]
        dn = np.round((refl + 0.1) / 0.0001).astype(np.uint16)
        if self.nodata_box:
            dn[self.inside(x, y, self.nodata_box)] = 0
        return dn, {"seconds": 0.0, "pixels": int(dn.size), "bytes_decoded": int(dn.nbytes)}


def utm_square_lonlat(x0: float, y0: float, w: float, h: float):
    from pyproj import Transformer
    t = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)
    pts = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h), (x0, y0)]
    return {"type": "Polygon", "coordinates": [[list(t.transform(px, py)) for px, py in pts]]}
