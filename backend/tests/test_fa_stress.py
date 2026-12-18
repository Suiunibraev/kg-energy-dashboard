"""Seeded randomized stress tests of the water balance (brief 6.5). Failing seeds are reported
in the assertion message so they can be preserved in KNOWN_SEEDS below."""

import math
import random

import pytest

from app.fieldanalysis.fao56 import InputError
from app.fieldanalysis.geometry import union_area_ha
from app.fieldanalysis.waterbalance import (
    MASS_BALANCE_TOLERANCE_MM, BalanceParams, DayInput, SoilLayer, irrigation_amount, simulate,
)

from fa_synthetic import utm_square_lonlat

N_SEQUENCES = 3000
KNOWN_SEEDS: list[int] = []  # seeds that once failed; kept as regression cases (none so far)


def random_case(seed: int):
    rng = random.Random(seed)
    fc = rng.uniform(0.15, 0.45)
    wp = rng.uniform(0.03, fc - 0.02)
    layers = [SoilLayer(0.0, 0.4, fc, wp), SoilLayer(0.4, 2.0, rng.uniform(wp + 0.02, 0.45), wp)]
    params = BalanceParams(layers, runoff_fraction=rng.choice([0.0, rng.uniform(0, 0.5)]),
                           capillary_rise_mm=rng.choice([0.0, rng.uniform(0, 2)]),
                           subsoil_depletion_fraction=rng.choice([0.0, rng.uniform(0, 1)]))
    n = rng.randint(1, 120)
    zr = rng.uniform(0.1, 0.4)
    days = []
    for i in range(n):
        zr = min(1.9, zr + rng.choice([0.0, rng.uniform(0, 0.03)]))
        regime = rng.random()
        rain = 0.0 if regime < 0.6 else rng.expovariate(1 / 8) if regime < 0.95 else rng.uniform(50, 150)
        days.append(DayInput(f"d{i:03d}", et0=rng.uniform(0, 10), rain=rain, snow_we=rng.choice([0.0, 0.0, rng.uniform(0, 10)]),
                             irrigation_net=rng.choice([0.0] * 5 + [rng.uniform(5, 80)]), kc=rng.uniform(0.1, 1.3), zr_m=zr,
                             p=rng.uniform(0.1, 0.8)))
    return params, days, rng.uniform(0, 1)


@pytest.mark.parametrize("chunk", range(6))
def test_randomized_invariants(chunk):
    per = N_SEQUENCES // 6
    for seed in list(range(chunk * per, (chunk + 1) * per)) + (KNOWN_SEEDS if chunk == 0 else []):
        params, days, f0 = random_case(seed)
        from app.fieldanalysis.waterbalance import taw_mm
        d0 = f0 * taw_mm(params.layers, days[0].zr_m)
        rows = simulate(days, params, d0, days[0].zr_m)
        assert len(rows) == len(days), seed
        for r in rows:
            assert abs(r.residual) <= MASS_BALANCE_TOLERANCE_MM, (seed, r.date, r.residual)
            assert -1e-9 <= r.d_end <= r.taw + 1e-9, (seed, r.date)
            assert 0.0 <= r.ks <= 1.0 and r.deep_percolation >= 0 and r.runoff >= 0
            assert -1e-12 <= r.eta <= r.etc_potential + 1e-12
            assert r.unmet >= -1e-12


def test_rain_on_full_storage_drains():
    layers = [SoilLayer(0, 1, 0.3, 0.15)]
    r = simulate([DayInput("a", 4.0, 50.0, kc=1.0, zr_m=0.5, p=0.5)], BalanceParams(layers), 0.0)[0]
    assert r.deep_percolation == pytest.approx(50.0) and r.d_end == pytest.approx(4.0)


def test_prolonged_drought_bounded():
    layers = [SoilLayer(0, 1, 0.3, 0.15)]
    days = [DayInput(f"{i:03d}", 8.0, 0.0, kc=1.2, zr_m=0.5, p=0.5) for i in range(365)]
    rows = simulate(days, BalanceParams(layers), 0.0)
    assert rows[-1].d_end <= rows[-1].taw + 1e-9 and rows[-1].ks < 1e-3
    assert sum(r.eta for r in rows) <= 75.0 + 1e-6  # cannot extract more than TAW


def test_leap_year_and_dates():
    import datetime as dt
    from app.fieldanalysis.history import shift_window
    assert shift_window("2024-02-29", "2024-03-10", 1) == ("2023-02-28", "2023-03-10")
    d = [dt.date(2024, 2, 28) + dt.timedelta(days=i) for i in range(3)]
    assert [x.isoformat() for x in d] == ["2024-02-28", "2024-02-29", "2024-03-01"]


def test_invalid_inputs_rejected():
    layers = [SoilLayer(0, 1, 0.3, 0.15)]
    with pytest.raises(InputError):
        simulate([DayInput("a", -1.0, 0.0, kc=1, zr_m=0.5, p=0.5)], BalanceParams(layers), 0)
    with pytest.raises(InputError):
        simulate([DayInput("a", 1.0, 0.0, kc=1, zr_m=0.5, p=0.5)], BalanceParams(layers, runoff_fraction=1.0), 0)
    with pytest.raises(InputError):
        simulate([DayInput("a", 1.0, 0.0, kc=1, zr_m=0.5, p=0.5)], BalanceParams(layers), -5)
    with pytest.raises(InputError):
        irrigation_amount(10, 1, 1.2, None)
    with pytest.raises(InputError):
        irrigation_amount(10, 1, 0.8, 0.0)


def test_area_scaling_and_overlap():
    a = irrigation_amount(20, 1.0, 0.8, None).volume_m3
    assert irrigation_amount(20, 3.0, 0.8, None).volume_m3 == pytest.approx(3 * a)
    f1 = utm_square_lonlat(470000, 4740000, 200, 100)
    f2 = utm_square_lonlat(470100, 4740000, 200, 100)  # overlaps half of f1
    total, union = union_area_ha([f1, f2])
    assert total == pytest.approx(4.0, rel=2e-3) and union == pytest.approx(3.0, rel=2e-3)


def test_monotonic_responses_on_random_cases():
    """More rain or irrigation never leaves the soil drier; more ET0 never leaves it wetter."""
    from dataclasses import replace
    from app.fieldanalysis.waterbalance import taw_mm
    for seed in range(300):
        params, days, f0 = random_case(10_000 + seed)
        d0 = f0 * taw_mm(params.layers, days[0].zr_m)
        base = simulate(days, params, d0, days[0].zr_m)
        k = random.Random(seed).randrange(len(days))
        wetter = [replace(d, rain=d.rain + 10.0) if i == k else d for i, d in enumerate(days)]
        hotter = [replace(d, et0=d.et0 + 2.0) if i == k else d for i, d in enumerate(days)]
        for variant, sign in ((wetter, -1), (hotter, +1)):
            rows = simulate(variant, params, d0, days[0].zr_m)
            for a, b in zip(base, rows):
                assert sign * (b.d_end - a.d_end) >= -1e-9, (seed, a.date, sign)
