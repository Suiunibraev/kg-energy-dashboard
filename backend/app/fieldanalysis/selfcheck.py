"""Self-check of the native libraries the satellite path needs (rasterio/GDAL, pyproj/PROJ, shapely/GEOS).

Why this exists: ``rasterio`` is imported only when a scene is read (``providers/raster.py``), so an
image in which it cannot load still starts, answers ``/health`` and ``/status``, and fails only on the
first analysis. That happened on production (KNOWN_ISSUES PROD-01, 2026-12-20: the base image had no
``libexpat.so.1``). ``backend/Dockerfile`` runs this module during the build, so such an image is never
produced, and CI builds the image on every pull request.

Run:  ``python -m app.fieldanalysis.selfcheck``  (exit status 0 = ready, 1 = not ready).

The check is offline and uses a synthetic 8 x 8 raster written to a temporary file. It proves that the
libraries load and that a windowed read of a compressed GeoTIFF returns the right pixels. It does not
prove that remote scenes are reachable (HTTPS, provider availability); that needs a live request.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from functools import lru_cache


def run() -> dict:
    """Exercise each native library once. Raises on any failure; returns the library versions."""
    import numpy as np
    import pyproj
    import rasterio
    import shapely
    from rasterio.transform import Affine
    from shapely.geometry import box

    from .providers.raster import Window, read_window

    # Synthetic raster (not satellite data): 8 x 8 pixels of 10 m in UTM 43N, values 0..63.
    transform = (10.0, 0.0, 467000.0, 0.0, -10.0, 4739080.0)
    data = np.arange(64, dtype="uint16").reshape(8, 8)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "selfcheck.tif")
        with rasterio.open(path, "w", driver="GTiff", height=8, width=8, count=1, dtype="uint16",
                           crs="EPSG:32643", transform=Affine(*transform), compress="deflate") as ds:
            ds.write(data, 1)
        arr, _ = read_window(path, Window(col_off=2, row_off=3, width=4, height=2), transform)
    if arr.shape != (2, 4) or not np.array_equal(arr, data[3:5, 2:6]):
        raise RuntimeError("windowed raster read returned unexpected pixels")

    # Independent reference: the central meridian of UTM zone 43N is 75 deg E, false easting 500 000 m.
    lon, _lat = pyproj.Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True).transform(500000.0, 4739080.0)
    if abs(lon - 75.0) > 1e-9:
        raise RuntimeError("coordinate transform returned an unexpected longitude")

    # Two 10 x 10 squares offset by 5 in x overlap in a 5 x 10 rectangle.
    if abs(box(0, 0, 10, 10).intersection(box(5, 0, 15, 10)).area - 50.0) > 1e-12:
        raise RuntimeError("geometry intersection returned an unexpected area")

    return {
        "rasterio": rasterio.__version__, "gdal": rasterio.__gdal_version__,
        "pyproj": pyproj.__version__, "proj": pyproj.proj_version_str,
        "shapely": shapely.__version__, "geos": shapely.geos_version_string,
    }


@lru_cache(maxsize=1)
def raster_ready() -> bool:
    """True when the raster library can be loaded in this process (cached; no file or network access).
    Reported by ``/api/v1/fields/analysis/status`` so a deployment can be checked without an analysis.
    Only the import is checked: a GDAL driver or PROJ data fault is caught by ``run()`` at build time, not here."""
    try:
        import rasterio  # noqa: F401
    except Exception:  # noqa: BLE001 - ImportError and OSError (missing shared library) both mean "not ready"
        return False
    return True


def main() -> int:
    try:
        versions = run()
    except Exception as e:  # noqa: BLE001 - any failure means the image must not be used
        print(json.dumps({"ready": False, "error": f"{type(e).__name__}: {e}"}))
        return 1
    print(json.dumps({"ready": True, "versions": versions}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
