"""Known-answer tests for the FAO-56 engine (brief section 6.1 and 6.3)."""

import math

import pytest

from app.fieldanalysis import crops, fao56 as f
from app.fieldanalysis.waterbalance import (
    BalanceParams, DayInput, SoilLayer, depletion_from_theta, irrigation_amount, ks, net_refill, raw_mm, simulate, taw_mm,
)


def example18():
    return f.et0_penman_monteith(
        tmax_c=21.5, tmin_c=12.3, u_z_ms=f.kmh_to_ms(10.0), z_wind_m=10.0,
        rs_mj=f.rs_from_sunshine(9.25, 50.8, 187), lat_deg=50.8, doy=187, elevation_m=100.0,
        rh_max_pct=84.0, rh_min_pct=63.0,
    )


def test_example18_uccle_from_raw_inputs():
    """FAO-56 Example 18 (Uccle, 6 July): ET0 = 3.88 mm/day, tolerance +-0.05, no tuning."""
    t = example18()
    assert t.et0_mm == pytest.approx(3.88, abs=0.05)
    # intermediates printed in the example (rounded there, so loose tolerances)
    assert t.u2_ms == pytest.approx(2.078, abs=0.002)
    assert t.pressure_kpa == pytest.approx(100.1, abs=0.05)
    assert t.delta_kpa_c == pytest.approx(0.122, abs=0.0005)
    assert t.gamma_kpa_c == pytest.approx(0.0666, abs=0.0001)
    assert t.es_kpa == pytest.approx(1.997, abs=0.001)
    assert t.ea_kpa == pytest.approx(1.409, abs=0.001)
    assert t.ra == pytest.approx(41.09, abs=0.01)
    assert t.rs == pytest.approx(22.07, abs=0.01)
    assert t.rso == pytest.approx(30.90, abs=0.01)
    assert t.rns == pytest.approx(17.00, abs=0.01)
    assert t.rnl == pytest.approx(3.71, abs=0.01)
    assert t.rn == pytest.approx(13.28, abs=0.01)
    assert t.radiation_term_mm == pytest.approx(2.81, abs=0.01)
    assert t.aerodynamic_term_mm == pytest.approx(1.07, abs=0.01)
    assert f.daylight_hours(50.8, 187) == pytest.approx(16.1, abs=0.05)


def test_wind_conversion_once_and_units():
    assert f.wind_2m(2.78, 10) == pytest.approx(0.748 * 2.78, rel=1e-3)
    assert f.wind_2m(3.0, 2.0) == pytest.approx(3.0, rel=2e-3)
    assert f.kmh_to_ms(36) == pytest.approx(10.0)
    # passing km/h by mistake is caught by the range check, not silently used
    with pytest.raises(f.InputError) as e:
        f.et0_penman_monteith(tmax_c=30, tmin_c=15, u_z_ms=72, z_wind_m=10, rs_mj=25, lat_deg=42, doy=190,
                              elevation_m=800, rh_max_pct=70, rh_min_pct=30)
    assert e.value.code == "wind_range"


def test_unit_conversions_energy_power_pressure_rh():
    assert f.wh_m2_to_mj_m2(1000) == pytest.approx(3.6)
    assert f.mean_w_m2_to_mj_m2_day(250) == pytest.approx(21.6)
    assert f.hpa_to_kpa(1013.25) == pytest.approx(101.325)
    assert f.rh_fraction_to_percent(0.63) == pytest.approx(63)
    base = dict(tmax_c=30, tmin_c=15, u_z_ms=2, z_wind_m=2, lat_deg=42, doy=190, elevation_m=800)
    with pytest.raises(f.InputError) as e:
        f.et0_penman_monteith(**base, rs_mj=250, rh_max_pct=70, rh_min_pct=30)  # W/m2 passed as MJ
    assert e.value.code == "radiation_units"
    with pytest.raises(f.InputError) as e:
        f.et0_penman_monteith(**base, rs_mj=25, rh_max_pct=70, rh_min_pct=30, pressure_kpa=920)  # hPa passed as kPa
    assert e.value.code == "pressure_units"
    with pytest.raises(f.InputError) as e:
        f.et0_penman_monteith(**base, rs_mj=25, rh_max_pct=0.7, rh_min_pct=0.3)
    assert e.value.code == "rh_fraction"
    with pytest.raises(f.InputError):
        f.et0_penman_monteith(**base, rs_mj=25)  # no humidity at all


def test_es_from_extremes_not_from_mean():
    es = f.mean_sat_vapour_pressure(35, 15)
    assert es > f.sat_vapour_pressure(25)  # convexity: averaging first would underestimate


def test_ea_preference_and_trace():
    t = f.et0_penman_monteith(tmax_c=30, tmin_c=15, u_z_ms=2, z_wind_m=2, rs_mj=25, lat_deg=42, doy=190,
                              elevation_m=800, tdew_c=10, ea_preference=("dewpoint",))
    assert t.ea_method == "eq14_dewpoint"
    assert t.ea_kpa == pytest.approx(f.sat_vapour_pressure(10))


# ----------------------------------------------------------------- water checks (synthetic, brief 6.3)

def test_synthetic_water_checks():
    layers = [SoilLayer(0.0, 1.0, 0.30, 0.15)]
    taw = taw_mm(layers, 0.60)
    assert taw == pytest.approx(90.0)
    raw = raw_mm(0.5, taw)
    assert raw == pytest.approx(45.0)
    assert ks(60.0, taw, raw) == pytest.approx(2 / 3)
    # D_start 35, liquid rain 8, runoff 2, ETa 5 -> D_end 34 (Ks = 1 at D = 29 < RAW)
    rows = simulate([DayInput("2025-07-01", et0=5.0, rain=8.0, kc=1.0, zr_m=0.6, p=0.5)],
                    BalanceParams(layers, runoff_fraction=0.25), 35.0)
    r = rows[0]
    assert r.runoff == pytest.approx(2.0) and r.eta == pytest.approx(5.0) and r.d_end == pytest.approx(34.0)
    # 20 mm net on 2 ha at 80 % -> 25 mm gross, 500 m3, 5 h at 100 m3/h
    a = irrigation_amount(20.0, 2.0, 0.8, 100.0 / 3.6)
    assert a.gross_mm == pytest.approx(25.0) and a.volume_m3 == pytest.approx(500.0) and a.hours == pytest.approx(5.0)
    # unknown efficiency -> net only
    assert irrigation_amount(20.0, 2.0, None, None).gross_mm is None
    assert net_refill(60, 10) == 50 and net_refill(5, 10) == 0 and net_refill(60, 10, max_net_mm=30) == 30


def test_taw_partial_layers_and_validation():
    layers = [SoilLayer(0, 0.3, 0.32, 0.12), SoilLayer(0.3, 1.0, 0.28, 0.14)]
    assert taw_mm(layers, 0.5) == pytest.approx(1000 * (0.20 * 0.3 + 0.14 * 0.2))
    with pytest.raises(f.InputError):
        taw_mm([SoilLayer(0, 1, 0.15, 0.30)], 0.5)  # WP > FC
    with pytest.raises(f.InputError):
        taw_mm([SoilLayer(0, 0.3, 0.3, 0.1)], 0.6)  # roots deeper than described soil
    with pytest.raises(f.InputError):
        taw_mm([SoilLayer(0, 1, 30, 15)], 0.5)  # percent instead of m3/m3
    d, _ = depletion_from_theta(layers, 0.5, [0.25, 0.20])
    assert d == pytest.approx(1000 * (0.07 * 0.3 + 0.08 * 0.2))


def test_example38_daily_balance_reproduction():
    """FAO-56 Example 38 from the published columns. This checks the balance and the Ks/RAW logic,
    NOT the coefficient engine: Kc (= Ks Kcb + Ke) is taken from column 11 of the table."""
    et0 = [4.5, 5.0, 3.9, 4.2, 4.8, 2.7, 5.8, 5.1, 4.7, 5.2]
    zr = [0.30, 0.31, 0.31, 0.32, 0.32, 0.33, 0.33, 0.34, 0.34, 0.35]
    p_ro = [0, 0, 0, 0, 0, 6, 0, 0, 0, 0]
    irr = [40, 0, 0, 0, 0, 0, 0, 0, 0, 27]
    kc = [1.21, 1.21, 1.04, 0.70, 0.52, 1.00, 0.82, 0.55, 0.47, 1.21]
    published_end = [5, 12, 16, 18, 21, 18, 22, 25, 27, 6]
    published_dp = [17, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    published_raw = [23, 24, 24, 25, 25, 26, 26, 26, 27, 27]
    layers = [SoilLayer(0, 1.0, 0.23, 0.10)]
    days = [DayInput(f"d{i+1}", et0=et0[i], rain=p_ro[i], irrigation_net=irr[i], kc=kc[i], zr_m=zr[i], p=0.6) for i in range(10)]
    rows = simulate(days, BalanceParams(layers), d_initial=0.6 * 130 * 0.30, zr_initial=0.30)
    for i, r in enumerate(rows):
        assert r.raw == pytest.approx(published_raw[i], abs=0.6)
        assert r.ks == 1.0
        assert r.deep_percolation == pytest.approx(published_dp[i], abs=0.6)
        # table rounds every column to whole mm and carries the rounding; max observed 0.75 mm, allow 0.8 mm
        assert r.d_end == pytest.approx(published_end[i], abs=0.8), (i + 1, r.d_end)
        assert abs(r.residual) < 1e-9


def test_kc_curve_and_adjustments():
    m = crops.get_crop("maize")
    assert crops.kc_curve(m, 0) == ("initial", 0.30)
    assert crops.kc_curve(m, m.l_ini + m.l_dev - 1)[1] == pytest.approx(1.20)
    assert crops.kc_curve(m, m.l_ini + m.l_dev)[0] == "mid"
    assert crops.kc_curve(m, m.season_days - 1)[1] == pytest.approx(0.35)
    assert crops.kc_curve(m, m.season_days)[0] == "out_of_season"
    # eq. 62 at the reference climate changes nothing
    assert crops.adjust_kc_mid(1.20, 2.0, 45.0, 2.0)[0] == pytest.approx(1.20)
    # dry windy -> higher
    assert crops.adjust_kc_mid(1.20, 4.0, 25.0, 2.0)[0] > 1.20
    # Kc_end below 0.45 is not adjusted
    assert crops.adjust_kc_end(0.35, 4.0, 25.0, 2.0)[0] == 0.35
    assert crops.adjusted_p(0.55, 5.0) == pytest.approx(0.55)
    assert crops.adjusted_p(0.55, 10.0) == pytest.approx(0.35)
    assert crops.adjusted_p(0.35, 0.0) == pytest.approx(0.55)
    assert crops.adjusted_p(0.05, 9.0) == pytest.approx(0.1)
    with pytest.raises(f.InputError) as e:
        crops.get_crop("winter_wheat")
    assert e.value.code == "unsupported_crop"


def test_root_depth_growth():
    w = crops.get_crop("spring_wheat")
    assert crops.root_depth(w, 0) == pytest.approx(0.15)
    assert crops.root_depth(w, w.l_ini + w.l_dev) == pytest.approx(w.zr_max_m)
    assert crops.root_depth(w, 500) == pytest.approx(w.zr_max_m)


def test_unknown_day_stops_simulation():
    layers = [SoilLayer(0, 1.0, 0.3, 0.15)]
    days = [DayInput("a", 5, 0, kc=1, zr_m=0.5, p=0.5), DayInput("b", None, 0, kc=1, zr_m=0.5, p=0.5),
            DayInput("c", 5, 0, kc=1, zr_m=0.5, p=0.5)]
    assert [r.date for r in simulate(days, BalanceParams(layers), 10)] == ["a"]


def test_duplicate_date_rejected():
    layers = [SoilLayer(0, 1.0, 0.3, 0.15)]
    days = [DayInput("a", 5, 0, kc=1, zr_m=0.5, p=0.5), DayInput("a", 5, 0, kc=1, zr_m=0.5, p=0.5)]
    with pytest.raises(f.InputError):
        simulate(days, BalanceParams(layers), 10)


def test_snow_is_not_liquid():
    layers = [SoilLayer(0, 1.0, 0.3, 0.15)]
    rows = simulate([DayInput("a", 1.0, 0.0, snow_we=10.0, kc=1, zr_m=0.5, p=0.5)], BalanceParams(layers), 20)
    assert rows[0].d_end == pytest.approx(21.0) and "snow_not_counted_as_liquid" in rows[0].flags
