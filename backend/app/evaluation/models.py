"""Baselines and the DALA model, all as functions pair → predicted depletion (mm) or None.

Every fitted quantity (climatology table, interval quantiles) is fitted on TRAINING pairs only.
"""
from __future__ import annotations

import math
from statistics import mean

from .dataset import Pair

CLIM_WINDOW_DAYS = 15
CLIM_MIN_POINTS = 3


class Persistence:
    """Latest reading known at issue time, as fractional depletion, scaled by TAW on the outcome date."""

    name = "persistence"

    def fit(self, train: list[Pair]) -> "Persistence":
        return self

    def predict(self, p: Pair) -> float | None:
        return p.persistence_mm


class Climatology:
    """Mean training fractional depletion within ±15 days of the comparison day-of-year (all training
    fields and years), falling back to the overall training mean. Scaled by TAW on the outcome date."""

    name = "climatology"

    def fit(self, train: list[Pair]) -> "Climatology":
        self.points = [(p.compare_date.timetuple().tm_yday, p.obs_mm / p.taw_mm) for p in train if p.taw_mm > 0]
        self.overall = mean(f for _, f in self.points) if self.points else None
        return self

    def predict(self, p: Pair) -> float | None:
        if self.overall is None:
            return None
        doy = p.compare_date.timetuple().tm_yday
        near = [f for d, f in self.points if min(abs(d - doy), 366 - abs(d - doy)) <= CLIM_WINDOW_DAYS]
        f = mean(near) if len(near) >= CLIM_MIN_POINTS else self.overall
        return f * p.taw_mm


class FaoSnapshot:
    """DALA's frozen FAO-56 prediction for the comparison date."""

    name = "dala_fao56"

    def fit(self, train: list[Pair]) -> "FaoSnapshot":
        return self

    def predict(self, p: Pair) -> float | None:
        return p.fao_mm


def quantile(xs: list[float], q: float) -> float:
    """Linear-interpolation quantile (numpy 'linear' / Hyndman–Fan type 7)."""
    s = sorted(xs)
    if not s:
        raise ValueError("empty")
    h = (len(s) - 1) * q
    lo = math.floor(h)
    return s[lo] + (h - lo) * (s[min(lo + 1, len(s) - 1)] - s[lo])


class ResidualInterval:
    """Empirical prediction interval: training residuals (obs − pred) per lead, central `level`.
    Falls back to all leads pooled when a lead has fewer than `min_n` training residuals."""

    def __init__(self, level: float = 0.8, min_n: int = 10):
        self.level, self.min_n = level, min_n

    def fit(self, model, train: list[Pair]) -> "ResidualInterval":
        res: dict[int, list[float]] = {}
        for p in train:
            y = model.predict(p)
            if y is not None:
                res.setdefault(p.lead_days, []).append(p.obs_mm - y)
        pooled = [r for v in res.values() for r in v]
        a = (1 - self.level) / 2
        self.pooled = (quantile(pooled, a), quantile(pooled, 1 - a)) if len(pooled) >= self.min_n else None
        self.by_lead = {L: (quantile(v, a), quantile(v, 1 - a)) for L, v in res.items() if len(v) >= self.min_n}
        return self

    def interval(self, y: float, lead: int) -> tuple[float, float] | None:
        q = self.by_lead.get(lead, self.pooled)
        return None if q is None else (y + q[0], y + q[1])
