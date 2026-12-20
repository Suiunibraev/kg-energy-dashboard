"""Mathematics verification of 2026-12-20 (REVIEW_HANDOFF Entry M1).

1. The independent reference script must agree with the production code on every check. Its expected
   values come from FAO-56 printed examples and from ``scripts/fieldanalysis/independent/reference.py``,
   which imports no production code.
2. Regression for finding M1-03: net longwave radiation (FAO-56 eq. 39) on heavily overcast days.
   With Rs/Rso below 0.26 the cloudiness factor 1.35 Rs/Rso - 0.35 turns negative, so Rnl < 0 and the
   surface would *gain* net longwave energy from clouds alone. ASCE-EWRI (2005), the standardized form
   of the same equation, limits 0.3 <= Rs/Rso <= 1.0 (fcd >= 0.05). All inputs are synthetic.
"""
import math
import subprocess
import sys
from pathlib import Path

import pytest

from app.fieldanalysis import fao56 as f

ROOT = Path(__file__).resolve().parents[2]


def test_independent_reference_agrees_with_code():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/fieldanalysis/independent/verify.py"), "--quick"],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert ", 0 failed" in r.stdout


def _rnl_by_hand(tmax, tmin, ea, ratio):
    tk4 = ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2
    return 4.903e-9 * tk4 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * ratio - 0.35)


@pytest.mark.parametrize("rs", [0.5, 1.0, 2.0, 2.9])
def test_net_longwave_overcast_ratio_floor(rs):
    """Rso = 10 MJ/m2/day, Rs from 0.5 to 2.9: Rs/Rso 0.05-0.29 is evaluated as 0.3."""
    got = f.net_longwave(5.0, -2.0, 0.5, rs, 10.0)
    assert got > 0
    assert got == pytest.approx(_rnl_by_hand(5.0, -2.0, 0.5, 0.3), rel=1e-12)


def test_net_longwave_unchanged_inside_the_range():
    for rs in (3.0, 6.0, 9.9, 10.0, 14.0):
        assert f.net_longwave(25.1, 19.1, 2.1, rs, 10.0) == pytest.approx(_rnl_by_hand(25.1, 19.1, 2.1, min(rs / 10.0, 1.0)), rel=1e-12)


def test_overcast_day_is_flagged_and_et0_does_not_count_cloud_longwave_gain():
    kw = dict(tmax_c=4.0, tmin_c=-1.0, u_z_ms=2.0, z_wind_m=2.0, lat_deg=42.8, doy=15, elevation_m=800.0, rh_max_pct=95.0, rh_min_pct=75.0)
    ra = f.extraterrestrial_radiation(42.8, 15)
    rso = f.clear_sky_radiation(ra, 800.0)
    tr = f.et0_penman_monteith(rs_mj=0.15 * rso, **kw)
    assert "rs_rso_below_0.3_limited" in tr.flags
    assert tr.rnl > 0
    floor = f.et0_penman_monteith(rs_mj=0.3 * rso, **kw)
    assert "rs_rso_below_0.3_limited" not in floor.flags
    assert tr.rnl == pytest.approx(floor.rnl, rel=1e-12)  # same cloud factor; Rns differs, Rnl does not


@pytest.mark.parametrize("area,eff,flow", [(1.0, 0.8, 0.0), (1.0, 0.0, 10.0), (1.0, 0.8, -1.0), (1.0, 1.2, 10.0), (0.0, 0.8, 10.0),
                                           (1.0, 0.8, float("nan"))])
def test_zero_or_invalid_supply_is_an_error_not_an_unknown_limit(area, eff, flow):
    """Review finding L-8 (PR #27): a zero flow or efficiency returned None, which callers read as "no limit
    known", so a supply that can deliver nothing was treated like an unchecked one. Unknown (None) is allowed;
    a stated impossible supply is rejected."""
    from app.fieldanalysis.waterbalance import daily_net_capacity_mm

    with pytest.raises(f.InputError):
        daily_net_capacity_mm(area, eff, flow)


def test_unknown_supply_still_means_no_check():
    from app.fieldanalysis.waterbalance import daily_net_capacity_mm

    assert daily_net_capacity_mm(1.0, None, 10.0) is None and daily_net_capacity_mm(1.0, 0.8, None) is None
    assert daily_net_capacity_mm(2.0, 0.8, 10.0) == pytest.approx(34.56, rel=1e-12)
