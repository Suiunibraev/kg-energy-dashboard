"""Sentinel-2 L2A reflectance, spectral indices and scene-classification masks (pure numpy).

Conventions (Copernicus Sentinel-2 L2A, processing baseline >= 04.00, and the Earth Search
``sentinel-2-c1-l2a`` STAC metadata, read 2026-12-18):
  reflectance = DN * scale + offset, with DN == nodata (0) marking missing pixels.
  For baseline >= 04.00 the archive carries BOA_ADD_OFFSET = -1000 DN, published in STAC as
  raster:bands offset = -0.1 with scale = 0.0001. The conversion is applied exactly once, here.

Indices (fixed convention across all dates):
  NDVI = (B08 - B04) / (B08 + B04)   at 10 m (B08 NIR 842 nm, B04 red 665 nm)
  NDMI = (B8A - B11) / (B8A + B11)   at 20 m (B8A narrow NIR 865 nm, B11 SWIR 1610 nm)
NDVI describes greenness; NDMI is sensitive to canopy water content. Neither measures root-zone
water in millimetres and neither is used to infer irrigation volume, disease or yield.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

INDEX_VERSION = "s2-indices-1"

# Denominator tolerance: (a + b) is a sum of two surface reflectances. Below 0.02 (two dark
# targets at ~1 % each, i.e. comparable to L2A reflectance uncertainty of roughly 0.005-0.01 per
# band) the ratio is dominated by noise, so the pixel is treated as unavailable, not as a value.
DENOMINATOR_MIN = 0.02

# Physically suspect surface reflectance. Small negatives occur legitimately over dark targets
# after the -0.1 offset; values below -0.05 or above 1.5 indicate saturation, processing or
# mask failures. They are excluded and counted, never clipped.
REFLECTANCE_SUSPECT_LOW = -0.05
REFLECTANCE_SUSPECT_HIGH = 1.5

FORMULAS = {
    "NDVI": "(B08 - B04) / (B08 + B04)",
    "NDMI": "(B8A - B11) / (B8A + B11)",
}
INDEX_BANDS = {"NDVI": ("nir", "red"), "NDMI": ("nir08", "swir16")}
INDEX_RESOLUTION_M = {"NDVI": 10, "NDMI": 20}

# Scene classification (SCL) handling, every class documented:
SCL_LABELS = {
    0: "no data",
    1: "saturated or defective",
    2: "dark area / topographic shadow",
    3: "cloud shadow",
    4: "vegetation",
    5: "not vegetated (bare soil)",
    6: "water",
    7: "unclassified",
    8: "cloud, medium probability",
    9: "cloud, high probability",
    10: "thin cirrus",
    11: "snow or ice",
}
SCL_VALID = frozenset({4, 5})  # vegetation and bare ground both kept for agricultural land
SCL_CLOUD = frozenset({3, 8, 9, 10})  # counted in cloud fraction (shadow included)
SCL_EXCLUDED_OTHER = frozenset({0, 1, 2, 6, 7, 11})
SCL_FLAG_WATER = 6  # possible flooding, reported separately
SCL_FLAG_SNOW = 11  # snow, reported separately


class MetadataError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class BandMeta:
    scale: float
    offset: float
    nodata: int


def check_band_meta(raw: dict | None, processing_baseline: str | None) -> BandMeta:
    """Validate STAC raster:bands metadata. Ambiguous metadata is rejected, never guessed."""
    if not raw:
        raise MetadataError("ambiguous_metadata", "missing raster:bands metadata")
    scale, offset, nodata = raw.get("scale"), raw.get("offset"), raw.get("nodata")
    if scale is None or nodata is None:
        raise MetadataError("ambiguous_metadata", "scale or nodata missing")
    if offset is None:
        try:
            major = int(str(processing_baseline).split(".")[0])
        except (TypeError, ValueError):
            major = None
        if major is None or major >= 4:
            raise MetadataError("ambiguous_metadata", "offset missing for a product that may carry BOA_ADD_OFFSET")
        offset = 0.0
    if not (0 < float(scale) <= 0.001):
        raise MetadataError("ambiguous_metadata", f"unexpected reflectance scale {scale}")
    return BandMeta(float(scale), float(offset), int(nodata))


def dn_to_reflectance(dn: np.ndarray, meta: BandMeta) -> np.ndarray:
    """Check NoData on the raw DN first, then scale and offset once. Returns float64 with NaN."""
    dn = np.asarray(dn)
    out = dn.astype(np.float64) * meta.scale + meta.offset
    out[dn == meta.nodata] = np.nan
    return out


def suspect_mask(refl: np.ndarray) -> np.ndarray:
    return (refl < REFLECTANCE_SUSPECT_LOW) | (refl > REFLECTANCE_SUSPECT_HIGH)


def normalized_difference(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Per-pixel (a - b) / (a + b). NaN where either input is NaN, suspect, or a + b < DENOMINATOR_MIN."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    denom = a + b
    bad = ~np.isfinite(a) | ~np.isfinite(b) | (denom < DENOMINATOR_MIN) | suspect_mask(a) | suspect_mask(b)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (a - b) / denom
    out[bad] = np.nan
    return out


def dilate(mask: np.ndarray, pixels: int) -> np.ndarray:
    """Square (Chebyshev) dilation by ``pixels``; used to buffer cloud and shadow edges."""
    if pixels <= 0:
        return mask.copy()
    out = mask.copy()
    h, w = mask.shape
    for dy in range(-pixels, pixels + 1):
        for dx in range(-pixels, pixels + 1):
            if dy == 0 and dx == 0:
                continue
            ys = slice(max(dy, 0), h + min(dy, 0))
            yd = slice(max(-dy, 0), h + min(-dy, 0))
            xs = slice(max(dx, 0), w + min(dx, 0))
            xd = slice(max(-dx, 0), w + min(-dx, 0))
            out[yd, xd] |= mask[ys, xs]
    return out


def scl_valid_mask(scl: np.ndarray, cloud_buffer_px: int = 1) -> np.ndarray:
    """True where SCL is a valid agricultural class and not within ``cloud_buffer_px`` 20 m pixels
    of cloud, cirrus or cloud shadow."""
    scl = np.asarray(scl)
    valid = np.isin(scl, list(SCL_VALID))
    cloudy = np.isin(scl, list(SCL_CLOUD))
    return valid & ~dilate(cloudy, cloud_buffer_px)


def upsample_nearest(arr20: np.ndarray, factor: int = 2) -> np.ndarray:
    """Nearest-neighbour replication of a 20 m grid onto the co-registered 10 m grid. Valid only
    because Sentinel-2 10 m and 20 m grids of one MGRS tile share their origin. Labels are never
    interpolated. The replicated pixels add no independent information."""
    return np.repeat(np.repeat(arr20, factor, axis=0), factor, axis=1)
