"""Windowed COG reads with rasterio/GDAL. Only blocks under the requested window are fetched."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np

GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",  # no directory listing per open
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
    "GDAL_HTTP_TIMEOUT": "20",
    "GDAL_HTTP_CONNECTTIMEOUT": "5",
    "GDAL_HTTP_MAX_RETRY": "2",
    "GDAL_HTTP_RETRY_DELAY": "1",
    "VSI_CACHE": "FALSE",  # no persistent or shared raster cache
    "GDAL_HTTP_MULTIRANGE": "YES",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
}
MAX_WINDOW_PIXELS = 400 * 400  # per band read (a 500 ha field at 10 m is ~250 x 250)


class ReadError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Window:
    col_off: int
    row_off: int
    width: int
    height: int

    def transform(self, t: tuple[float, ...]) -> tuple[float, float, float, float, float, float]:
        a, b, c, d, e, f = t[:6]
        return (a, b, c + a * self.col_off, d, e, f + e * self.row_off)


def window_for_bounds(bounds: tuple[float, float, float, float], t: tuple[float, ...], shape: tuple[int, int], pad: int) -> Window:
    """Pixel window covering projected ``bounds`` plus ``pad`` pixels, clipped to the tile.
    Integer-aligned to the tile grid, so 10 m and 20 m windows stay co-registered when bounds
    are snapped to 20 m (see :func:`snap_bounds`)."""
    a, _, c, _, e, f = t[:6]
    minx, miny, maxx, maxy = bounds
    c0 = int(math.floor((minx - c) / a)) - pad
    c1 = int(math.ceil((maxx - c) / a)) + pad
    r0 = int(math.floor((maxy - f) / e)) - pad
    r1 = int(math.ceil((miny - f) / e)) + pad
    h, w = shape
    c0, r0 = max(c0, 0), max(r0, 0)
    c1, r1 = min(c1, w), min(r1, h)
    if c1 <= c0 or r1 <= r0:
        raise ReadError("outside_tile", "field is outside this tile")
    return Window(c0, r0, c1 - c0, r1 - r0)


def snap_bounds(bounds: tuple[float, float, float, float], origin_x: float, origin_y: float, step: float = 20.0) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = bounds
    return (
        origin_x + math.floor((minx - origin_x) / step) * step,
        origin_y - math.ceil((origin_y - miny) / step) * step,
        origin_x + math.ceil((maxx - origin_x) / step) * step,
        origin_y - math.floor((origin_y - maxy) / step) * step,
    )


def read_window(href: str, win: Window, expected_transform: tuple[float, ...]) -> tuple[np.ndarray, dict]:
    """Read one band window. Verifies the file's own geotransform matches the STAC metadata
    (band alignment / pixel origin check). Returns (array, stats)."""
    import rasterio
    from rasterio.windows import Window as RWindow

    if win.width * win.height > MAX_WINDOW_PIXELS:
        raise ReadError("window_too_large", "requested window exceeds the per-request pixel limit")
    t0 = time.perf_counter()
    try:
        with rasterio.Env(**GDAL_ENV):
            with rasterio.open(href) as ds:
                gt = tuple(ds.transform)[:6]
                if any(abs(x - y) > 1e-6 for x, y in zip(gt, expected_transform[:6])):
                    raise ReadError("grid_mismatch", "file geotransform differs from STAC metadata")
                arr = ds.read(1, window=RWindow(win.col_off, win.row_off, win.width, win.height))
    except ReadError:
        raise
    except Exception as e:  # noqa: BLE001 - rasterio raises many types; message may contain the URL
        raise ReadError("read_failed", type(e).__name__) from None
    return arr, {"seconds": time.perf_counter() - t0, "pixels": int(arr.size), "bytes_decoded": int(arr.nbytes)}
