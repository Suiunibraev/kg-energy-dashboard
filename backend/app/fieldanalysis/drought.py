"""Rolling rainfall and climatic water balance indicators with an empirical baseline percentile.

Definitions (Asia/Bishkek local days, liquid + solid precipitation as reported, mm):
  P7, P30      sums of daily precipitation over the 7 / 30 days ending on the reference day
  CWB30        sum over the same 30 days of (P - ET0), ET0 = provider FAO ET0 for baseline
               consistency (the same ET0 definition must be used for the current value and the
               baseline; mixing the provider's and DALA's own ET0 would bias the percentile)
  percentile   100 * (number of baseline years with value <= current) / n_baseline, one
               comparable sample per year (same calendar window), n reported
Comparability: the current and the baseline precipitation must come from the same source, or from a pair listed
in COMPARABLE_PRECIP. Otherwise no percentile and no notice are given (docs/MATHEMATICS.md 15.6): the sources'
wetness differs by a factor that changes from place to place, and the rank would show that difference.
A window with any missing day is unknown (no partial sums). This is a climate anomaly of the
weather grid cell, not a measure of water stress in a particular field, and it is not an
official drought category.
"""

from __future__ import annotations

from dataclasses import dataclass

DRY_PERCENTILE = 20.0  # notice threshold (provisional); "drier than 4 of 5 comparable years"
MIN_BASELINE_YEARS = 20

# Precipitation sources, as named in the weather response's baseline section.
ECMWF_IFS, OPEN_METEO_FORECAST = "ecmwf-ifs", "open-meteo-forecast"
# Two ERA5 baselines, listed separately: DALA's tiles take the nearest cell, Open-Meteo's archive picks a cell by
# height, so their rain can differ and a check of one says nothing about the other.
ERA5_TILES, ERA5_ARCHIVE = "era5-tiles", "era5-open-meteo-archive"
# (current, baseline) pairs from different sources that were shown to be comparable, e.g. after a tested bias
# adjustment. Empty: none has been (KNOWN_ISSUES WX-12).
COMPARABLE_PRECIP: frozenset[tuple[str, str]] = frozenset()


def precip_comparable(current: str, baseline: str) -> bool:
    return current == baseline or (current, baseline) in COMPARABLE_PRECIP


@dataclass
class WindowValue:
    value: float | None
    days: int
    missing: int


def window_sum(values: list[float | None]) -> WindowValue:
    missing = sum(1 for v in values if v is None)
    if missing:
        return WindowValue(None, len(values), missing)
    return WindowValue(float(sum(values)), len(values), 0)


def empirical_percentile(current: float, baseline: list[float]) -> float:
    n = len(baseline)
    return 100.0 * sum(1 for b in baseline if b <= current) / n


def dry_notice(percentile: float | None, n: int, metric: str) -> dict | None:
    if percentile is None or n < MIN_BASELINE_YEARS:
        return None
    if percentile <= DRY_PERCENTILE:
        return {
            "level": "dry_period", "metric": metric, "percentile": percentile, "n": n,
            "text": f"The last 30 days were drier than {100 - percentile:.0f}% of the same calendar windows in the "
                    f"{n}-year baseline for this weather grid cell. This describes the weather, not your field's soil.",
        }
    return None


def leave_one_out_rate(values: list[float]) -> dict:
    """Backtest of the notice rule on held-out years: each year is scored against the other years.
    With an empirical percentile the expected flag rate is about DRY_PERCENTILE %; this checks the
    implementation and baseline stability, not field outcomes (no ground truth)."""
    flags = 0
    for i, v in enumerate(values):
        others = values[:i] + values[i + 1:]
        if empirical_percentile(v, others) <= DRY_PERCENTILE:
            flags += 1
    return {"years": len(values), "flagged": flags, "rate": flags / len(values) if values else None}
