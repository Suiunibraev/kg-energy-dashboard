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
GRID_LINE_TOL = 1e-6  # pixels: an outline this close to a grid line counts for the pixels on both sides


def _outline_pixels(poly: Polygon | MultiPolygon, a: float, c: float, e: float, f: float, r0: int, r1: int, c0: int, c1: int) -> np.ndarray:
    """Mask over rows r0..r1-1 and columns c0..c1-1: True for every pixel the polygon's outline passes through.

    Each edge is cut where it crosses a grid line, so every piece lies in one pixel, which the piece's midpoint
    names. A midpoint within ``GRID_LINE_TOL`` of a grid line marks the pixels on both sides."""
    height, width = r1 - r0, c1 - c0
    mask = np.zeros((height + 2, width + 2), dtype=bool)  # one spare pixel all round, dropped at the end
    for ring in shapely.get_rings(shapely.get_parts(poly)):  # outer rings and holes of every part
        xy = (np.asarray(ring.coords)[:, :2] - (c, f)) / (a, e)  # pixel units: column, row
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
        mid = ((s[1:] + s[:-1]) / 2)[same]
        i = i[1:][same]
        pts = p[i] + mid[:, None] * (q[i] - p[i])
        for dx in (-GRID_LINE_TOL, GRID_LINE_TOL):
            for dy in (-GRID_LINE_TOL, GRID_LINE_TOL):
                col = np.floor(pts[:, 0] + dx).astype(int) - c0 + 1
                row = np.floor(pts[:, 1] + dy).astype(int) - r0 + 1
                ok = (row >= 0) & (row < height + 2) & (col >= 0) & (col < width + 2)
                mask[row[ok], col[ok]] = True
    return mask[1:-1, 1:-1]


def overlap_weights(poly: Polygon | MultiPolygon, transform: tuple[float, float, float, float, float, float], shape: tuple[int, int]) -> np.ndarray:
    """Exact polygon/pixel intersection areas (m2) for a north-up grid.

    ``transform`` = (a, b, c, d, e, f) in rasterio/affine order: x = a*col + b*row + c,
    y = d*col + e*row + f, with b = d = 0 and e < 0 (north-up).

    A pixel the outline does not pass through is wholly inside or wholly outside, which its centre decides.
    Only the outline's pixels are intersected as shapes, so time and memory grow with the field's perimeter
    instead of its area."""
    a, b, c, d, e, f = transform
    if b != 0 or d != 0 or e >= 0 or a <= 0:
        raise ValueError("only north-up, non-rotated grids are supported")
    h, w = shape
    weights = np.zeros((h, w), dtype=np.float64)
    minx, miny, maxx, maxy = poly.bounds
    c0 = max(0, int(math.floor((minx - c) / a)))
    c1 = min(w, int(math.ceil((maxx - c) / a)))
    r0 = max(0, int(math.floor((maxy - f) / e)))
    r1 = min(h, int(math.ceil((miny - f) / e)))
    if c1 <= c0 or r1 <= r0:
        return weights
    pixel_area = a * -e
    x_mid, y_mid = np.meshgrid(c + a * (np.arange(c0, c1) + 0.5), f + e * (np.arange(r0, r1) + 0.5))
    # Queried on a private copy: contains_xy prepares its polygon, and the first queries on one prepared polygon
    # from several threads at once can abort the process.
    inside = shapely.contains_xy(shapely.transform(poly, np.copy), x_mid, y_mid)
    areas = np.where(inside, pixel_area, 0.0)
    rows, cols = np.nonzero(_outline_pixels(poly, a, c, e, f, r0, r1, c0, c1))
    x0, y0 = c + a * (c0 + cols), f + e * (r0 + rows)
    edge = shapely.area(shapely.intersection(shapely.box(x0, y0 + e, x0 + a, y0), poly))
    # Slivers below 1e-6 of a pixel come from floating-point round-trips of shared edges, not land.
    edge[edge < SLIVER_FRACTION * pixel_area] = 0.0
    areas[rows, cols] = edge
    weights[r0:r1, c0:c1] = areas
    return weights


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
