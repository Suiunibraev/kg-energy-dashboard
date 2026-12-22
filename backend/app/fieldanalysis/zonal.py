"""Area-weighted zonal statistics of a per-pixel index over a field polygon.

Let w_i be the area (m2) of the intersection of pixel i's footprint with the field polygon, in the
tile's metric UTM projection, counted only where the pixel is valid; W = sum w_i; x_i the index.
  mean       mu = sum(w_i x_i) / W
  variance   sum(w_i (x_i - mu)^2) / W            (population, weighted)
  quantile q smallest x_(k) (sorted) whose cumulative weight >= q W   ("lower" weighted quantile)
  n_eff      W^2 / sum(w_i^2)   concentration of weights, NOT a count of independent samples
  valid area fraction = W / field area  (missing footprint keeps its place in the denominator)
Weighting cannot unmix neighbouring crops inside an edge pixel.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon, box

PIXEL_FULL_TOL = 1e-6
SLIVER_FRACTION = 1e-6  # relative: overlap >= (1 - tol) * pixel area counts as an interior pixel
ROUNDING = 1e-9  # share of a pixel: noise of the area sums; a pixel this close to full is full
EDGES_AT_ONCE = 256  # bounds the memory for the pieces of long edges


def _covered_fractions(poly: Polygon | MultiPolygon, a: float, c: float, e: float, f: float, h: int, w: int) -> np.ndarray:
    """Share of every pixel of an h x w grid that the polygon covers, with the rounding noise of the sums.

    Each edge is cut where it crosses a grid line, so every piece lies in one pixel. In pixel units (column x, row y),
    a piece that descends dy at mean column x covers dy * (col + 1 - x) of its own pixel and dy of every pixel to its
    right in the row (Green's theorem, docs/MATHEMATICS.md section 15.2). For a piece on a grid line both neighbouring
    pixels give the same sums."""
    own, right = np.zeros((h, w + 1)), np.zeros((h, w + 1))  # column 0 collects everything left of the grid
    for part in shapely.get_parts(poly):
        for hole, ring in enumerate(shapely.get_rings(part)):  # 0 is the outer ring
            sign = 1 if shapely.is_ccw(ring) == (hole == 0) else -1
            xy = (np.asarray(ring.coords)[:, :2] - (c, f)) / (a, e)
            for start in range(0, len(xy) - 1, EDGES_AT_ONCE):
                _add_edges(own, right, xy[start:start + EDGES_AT_ONCE + 1], sign)
    return own[:, 1:] + np.cumsum(right, axis=1)[:, :-1]


def _add_edges(own: np.ndarray, right: np.ndarray, xy: np.ndarray, sign: int) -> None:
    h, w = own.shape[0], own.shape[1] - 1
    p, q = xy[:-1], xy[1:]
    n = len(p)
    edge, t = [np.arange(n), np.arange(n)], [np.zeros(n), np.ones(n)]
    for k in (0, 1):
        first = np.ceil(np.minimum(p[:, k], q[:, k]))
        count = np.maximum(np.floor(np.maximum(p[:, k], q[:, k])) - first + 1, 0).astype(int)
        count[p[:, k] == q[:, k]] = 0  # runs along the grid: crosses no line of this direction
        i = np.repeat(np.arange(n), count)
        line = first[i] + np.arange(len(i)) - np.repeat(np.cumsum(count) - count, count)
        edge.append(i)
        t.append(np.clip((line - p[i, k]) / (q[i, k] - p[i, k]), 0.0, 1.0))
    i, s = np.concatenate(edge), np.concatenate(t)
    order = np.lexsort((s, i))
    i, s = i[order], s[order]
    same = i[1:] == i[:-1]
    mid, length, i = ((s[1:] + s[:-1]) / 2)[same], (s[1:] - s[:-1])[same], i[1:][same]
    x, y = (p[i] + mid[:, None] * (q[i] - p[i])).T
    dy = sign * length * (q[i, 1] - p[i, 1])
    col, row = np.floor(x).astype(int), np.floor(y).astype(int)
    keep = (row >= 0) & (row < h) & (col < w)
    col, row, x, dy = col[keep], row[keep], x[keep], dy[keep]
    at = (row, np.maximum(col, -1) + 1)
    np.add.at(own, at, np.where(col < 0, 0.0, dy * (col + 1 - x)))
    np.add.at(right, at, dy)


def overlap_weights(poly: Polygon | MultiPolygon, transform: tuple[float, float, float, float, float, float], shape: tuple[int, int]) -> np.ndarray:
    """Exact polygon/pixel intersection areas (m2) for a north-up grid.

    ``transform`` = (a, b, c, d, e, f) in rasterio/affine order: x = a*col + b*row + c,
    y = d*col + e*row + f, with b = d = 0 and e < 0 (north-up).

    Time and memory grow with the grid and the length of the outline, whatever the field's shape. The polygon is only read, so threads may share it."""
    a, b, c, d, e, f = transform
    if b != 0 or d != 0 or e >= 0 or a <= 0:
        raise ValueError("only north-up, non-rotated grids are supported")
    share = _covered_fractions(poly, a, c, e, f, *shape)
    # What is left of a pixel below SLIVER_FRACTION is floating-point noise of the sums, not land.
    share[share < SLIVER_FRACTION] = 0.0
    share[np.abs(share - 1.0) < ROUNDING] = 1.0
    return share * (a * -e)


@dataclass
class ZonalStats:
    mean: float | None
    variance: float | None
    std_dev: float | None
    median: float | None
    p10: float | None
    p90: float | None
    min: float | None
    max: float | None
    pixel_count: int  # native pixels with valid data and non-zero overlap
    interior_pixel_count: int
    valid_area_m2: float
    field_area_m2: float
    valid_area_fraction: float
    effective_count: float | None
    interior_mean: float | None
    interior_area_fraction: float = 0.0  # share of the field covered by pixels lying wholly inside it
    shift_spread: float | None = None  # max - min of the mean under +-half-pixel boundary shifts

    def to_dict(self) -> dict:
        return asdict(self)


def weighted_quantile(x: np.ndarray, w: np.ndarray, q: float) -> float:
    order = np.argsort(x, kind="stable")
    xs, ws = x[order], w[order]
    cum = np.cumsum(ws)
    k = int(np.searchsorted(cum, q * cum[-1] - 1e-12 * cum[-1], side="left"))
    return float(xs[min(k, len(xs) - 1)])


def zonal_stats(values: np.ndarray, weights: np.ndarray, field_area_m2: float, pixel_area_m2: float) -> ZonalStats:
    """``values`` NaN where invalid. ``weights`` from :func:`overlap_weights` on the same grid."""
    sel = (weights > 0) & np.isfinite(values)
    x = values[sel].astype(np.float64)
    w = weights[sel].astype(np.float64)
    interior = sel & (weights >= pixel_area_m2 * (1 - PIXEL_FULL_TOL))
    W = float(w.sum())
    if x.size == 0 or W <= 0:
        return ZonalStats(None, None, None, None, None, None, None, None, 0, 0, 0.0, field_area_m2, 0.0, None, None)
    mu = float(np.sum(w * x) / W)
    var = float(np.sum(w * (x - mu) ** 2) / W)
    xi = values[interior]
    return ZonalStats(
        mean=mu, variance=var, std_dev=math.sqrt(var),
        median=weighted_quantile(x, w, 0.5), p10=weighted_quantile(x, w, 0.1), p90=weighted_quantile(x, w, 0.9),
        min=float(x.min()), max=float(x.max()), pixel_count=int(x.size), interior_pixel_count=int(interior.sum()),
        valid_area_m2=W, field_area_m2=field_area_m2, valid_area_fraction=W / field_area_m2 if field_area_m2 > 0 else 0.0,
        effective_count=W * W / float(np.sum(w * w)),
        interior_mean=float(np.mean(xi)) if xi.size else None,
        interior_area_fraction=float(interior.sum()) * pixel_area_m2 / field_area_m2 if field_area_m2 > 0 else 0.0,
    )


# Provisional quality gates (predeclared; see docs/MATHEMATICS.md section 15 and the sensitivity
# runs in scripts/fieldanalysis/spatial_audit.py). A failed gate returns a reason and no value.
GATE_MIN_VALID_AREA_FRACTION = 0.60
GATE_MIN_PIXELS = {10: 8, 20: 4}  # native pixels with valid data and overlap
GATE_MAX_BOUNDARY_SHIFT = 0.05  # |mean(all overlaps) - mean(interior only)| in index units
GATE_MIN_INTERIOR_AREA_FRACTION = 0.30  # below this the value is mostly from mixed edge pixels
GATE_MAX_SHIFT_SPREAD = 0.05  # spread of means when the boundary moves by half a pixel


def shift_spread(poly, values: np.ndarray, transform, field_area_m2: float, pixel_area_m2: float) -> float | None:
    """Recompute the weighted mean with the polygon moved +-half a pixel in x and y (weights only,
    no new reads) and return max - min over the five means (original included)."""
    from shapely import affinity

    a = transform[0]
    means = []
    for dx, dy in ((0, 0), (a / 2, 0), (-a / 2, 0), (0, a / 2), (0, -a / 2)):
        w = overlap_weights(affinity.translate(poly, dx, dy), transform, values.shape)
        st = zonal_stats(values, w, field_area_m2, pixel_area_m2)
        if st.mean is None:
            return None
        means.append(st.mean)
    return max(means) - min(means)


def quality_gate(stats: ZonalStats, resolution_m: int) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if stats.pixel_count == 0:
        return False, ["no_valid_pixels"]
    if stats.valid_area_fraction < GATE_MIN_VALID_AREA_FRACTION:
        reasons.append("low_valid_area_fraction")
    if stats.pixel_count < GATE_MIN_PIXELS[resolution_m]:
        reasons.append("too_few_pixels")
    if stats.interior_mean is None:
        reasons.append("no_interior_pixels")
    elif stats.interior_area_fraction < GATE_MIN_INTERIOR_AREA_FRACTION:
        reasons.append("mixed_edge_pixels")
    if stats.interior_mean is not None and stats.mean is not None and abs(stats.mean - stats.interior_mean) > GATE_MAX_BOUNDARY_SHIFT:
        reasons.append("boundary_sensitive")
    if stats.shift_spread is not None and stats.shift_spread > GATE_MAX_SHIFT_SPREAD:
        reasons.append("shift_sensitive")
    usable = not reasons  # every listed reason is blocking; "no_interior_pixels" means mixed edge pixels only
    return usable, reasons


__all__ = ["overlap_weights", "zonal_stats", "weighted_quantile", "quality_gate", "ZonalStats", "box"]
