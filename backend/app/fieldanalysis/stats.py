"""Robust season statistics (pure)."""

from __future__ import annotations

import statistics


def median(xs: list[float]) -> float:
    return float(statistics.median(xs))


def mad(xs: list[float]) -> float:
    """Median absolute deviation (unscaled)."""
    m = median(xs)
    return median([abs(x - m) for x in xs])


def theil_sen(x: list[float], y: list[float]) -> tuple[float, float] | None:
    """Median of pairwise slopes; intercept = median(y - slope x). None if fewer than 2 distinct x."""
    slopes = [(y[j] - y[i]) / (x[j] - x[i]) for i in range(len(x)) for j in range(i + 1, len(x)) if x[j] != x[i]]
    if not slopes:
        return None
    s = median(slopes)
    return s, median([yi - s * xi for xi, yi in zip(x, y)])
