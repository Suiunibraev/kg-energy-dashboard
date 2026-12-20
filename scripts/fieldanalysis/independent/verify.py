"""Compare DALA's scientific code with independent reference values (mathematics verification, 2026-12-20).

    python scripts/fieldanalysis/independent/verify.py [--out DIR] [--quick]

Reference values come from ``reference.py`` (standard library only, no production import) and from
the printed examples of FAO-56. This file is the only place where the production modules are
imported, and only as the thing being measured. Exit code 1 if any check fails.

The result is numerical agreement with published arithmetic. It says nothing about how well the
model matches a real field.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
# Order matters: the repository root holds the Streamlit ``app.py``, which would shadow the backend
# package ``app``, so the root goes last (it is only needed for ``energy_dashboard``).
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(HERE))

import reference as ref  # noqa: E402

CHECKS: list[dict] = []


def check(section: str, quantity: str, source: str, inputs: str, expected, computed, tol: float, why: str, *, rel: bool = False) -> None:
    if expected is None or computed is None:
        diff, ok = None, expected is None and computed is None
    else:
        diff = float(computed) - float(expected)
        bound = tol * abs(float(expected)) if rel else tol
        ok = abs(diff) <= bound
    CHECKS.append(dict(section=section, quantity=quantity, source=source, inputs=inputs,
                       reference=None if expected is None else float(expected),
                       computed=None if computed is None else float(computed),
                       difference=diff, tolerance=tol, relative=rel, tolerance_reason=why, ok=bool(ok)))


def truth(section: str, quantity: str, source: str, inputs: str, condition: bool, why: str) -> None:
    CHECKS.append(dict(section=section, quantity=quantity, source=source, inputs=inputs, reference=1.0,
                       computed=1.0 if condition else 0.0, difference=0.0 if condition else -1.0, tolerance=0.0,
                       relative=False, tolerance_reason=why, ok=bool(condition)))


# =========================================================================== ET0
def et0_checks(quick: bool) -> None:
    from app.fieldanalysis import fao56 as f

    S = "15.5 ET0"
    steps = 8640 if quick else 86400
    for t, pub in ((21.5, 2.564), (12.3, 1.431), (34.8, 5.56), (25.6, 3.28)):
        check(S, f"e0({t} degC) kPa", "FAO-56 Examples 17, 18 (eq. 11)", f"T={t}", pub, f.sat_vapour_pressure(t), 0.005 if pub > 3 else 0.0005, "printed to 2 or 3 decimals")
    for t, iap in ref.IAPWS_ES_KPA.items():
        check(S, f"e0({t} degC) vs steam tables", "IAPWS-95 saturation pressure (plausibility bound)", f"T={t}", iap, f.sat_vapour_pressure(t), 0.003, "Tetens form is an approximation; 0.3 % allowed", rel=True)
    for t in (-5.0, 5.0, 16.9, 30.2, 40.0):
        check(S, f"Delta({t} degC)", "finite difference of eq. 11", f"T={t}", ref.slope_fd(t), f.slope_svp(t), 5e-5, "FAO eq. 13 prints 4098 for 17.27 x 237.3 = 4098.171 (4.2e-5 relative)", rel=True)
    check(S, "Delta(16.9)", "FAO-56 Example 18", "T=16.9", 0.122, f.slope_svp(16.9), 0.0005, "printed to 3 decimals")
    check(S, "Delta(30.2)", "FAO-56 Example 17", "T=30.2", 0.246, f.slope_svp(30.2), 0.0005, "printed to 3 decimals")
    check(S, "P(1800 m) kPa", "FAO-56 Example 2 (eq. 7)", "z=1800", 81.8, f.atmospheric_pressure(1800), 0.05, "printed to 1 decimal")
    for z in (0, 760, 1800, 3000):
        check(S, f"P({z} m) vs hydrostatic", "barometric formula with unrounded exponent", f"z={z}", ref.pressure_barometric(z), f.atmospheric_pressure(z), 3e-4, "FAO rounds the exponent 5.2567 to 5.26", rel=True)
    check(S, "gamma(81.8 kPa)", "FAO-56 Example 2 (eq. 8)", "P=81.8", 0.054, f.psychrometric_constant(81.8), 0.0005, "printed to 3 decimals")
    check(S, "gamma vs cp P/(eps lambda)", "physical definition", "P=100", ref.gamma_physical(100.0), f.psychrometric_constant(100.0), 1e-3, "FAO rounds 0.6647e-3 to 0.665e-3", rel=True)
    check(S, "u2 from 3.2 m/s at 10 m", "FAO-56 Example 14 (eq. 47)", "uz=3.2, z=10", 2.4, f.wind_2m(3.2, 10.0), 0.05, "printed to 1 decimal")
    for z in (3.0, 10.0):
        check(S, f"u2/uz at z={z} m", "log wind profile over 0.12 m grass", f"z={z}", ref.wind_factor_log_profile(z), f.wind_2m(1.0, z), 2e-3, "FAO rounds d and z0m into 67.8 and 5.42", rel=True)
    co = ref.pm_coefficients()
    check(S, "coefficient 0.408", "1/lambda", "lambda=2.45", co["0.408"], 0.408, 1e-3, "rounding of 0.40816", rel=True)
    check(S, "coefficient 900", "86400 eps/(1.01 R 208)", "eps=0.622, R=0.287", co["900"], 900.0, 0.012, "FAO rounds 891 up to 900 (stated in the derivation, Box 6)", rel=True)
    check(S, "coefficient 0.34", "rs/ra = 70/208", "", co["0.34"], 0.34, 0.012, "rounding of 0.3365", rel=True)
    # radiation
    for lat, doy, pub, label in ((-20.0, 246, 32.2, "Example 8"), (13.73, 105, 38.06, "Example 17"), (50.80, 187, 41.09, "Example 18")):
        got = f.extraterrestrial_radiation(lat, doy)
        check(S, f"Ra lat {lat} J {doy}", f"FAO-56 {label} (eq. 21)", "", pub, got, 0.06 if pub == 32.2 else 0.03, "printed to 1 or 2 decimals; Example 17 rounds the latitude")
        check(S, f"Ra lat {lat} J {doy} vs numerical integral", "integral of Gsc dr cos(zenith) over the day", f"{steps} steps", ref.ra_numeric(lat, doy, steps), got, 2e-4, "midpoint rule", rel=True)
    for lat, doy in ((42.8, 172), (42.8, 355), (41.0, 80)):
        check(S, f"Ra lat {lat} J {doy} vs numerical integral", "integral of Gsc dr cos(zenith)", f"{steps} steps", ref.ra_numeric(lat, doy, steps), f.extraterrestrial_radiation(lat, doy), 2e-4, "midpoint rule", rel=True)
        check(S, f"N lat {lat} J {doy} vs sun-up count", "fraction of the day with cos(zenith) > 0", "", ref.daylight_numeric(lat, doy, steps), f.daylight_hours(lat, doy), 24.0 / steps * 2, "two time steps")
    check(S, "N lat -20 J 246", "FAO-56 Example 9 (eq. 34)", "", 11.7, f.daylight_hours(-20.0, 246), 0.05, "printed to 1 decimal")
    check(S, "Rnl Rio de Janeiro, May", "FAO-56 Example 11 (eq. 39)", "Tmax 25.1, Tmin 19.1, ea 2.1, Rs 14.5, Rso 18.8", 3.5, f.net_longwave(25.1, 19.1, 2.1, 14.5, 18.8), 0.1, "example rounds each factor to 2 digits")
    # Example 18, daily
    rs18 = f.rs_from_sunshine(9.25, 50.80, 187)
    tr = f.et0_penman_monteith(tmax_c=21.5, tmin_c=12.3, u_z_ms=10 / 3.6, z_wind_m=10.0, rs_mj=rs18, lat_deg=50.80, doy=187, elevation_m=100.0, rh_max_pct=84, rh_min_pct=63)
    check(S, "ET0 Uccle 6 July", "FAO-56 Example 18", "published inputs", 3.88, tr.et0_mm, 0.01, "printed to 2 decimals; intermediates rounded in print")
    ea18 = (ref.e0(12.3) * 0.84 + ref.e0(21.5) * 0.63) / 2
    r18 = ref.et0_reference(tmax=21.5, tmin=12.3, ea=ea18, u2=(10 / 3.6) * ref.wind_factor_log_profile(10.0), rs=rs18, lat_deg=50.80, doy=187, z=100.0, steps=steps)
    check(S, "ET0 Uccle vs independent script", "reference.et0_reference (numerical Ra, finite-difference Delta, log-profile wind)", "", r18["et0"], tr.et0_mm, 0.01, "wind factor rounding 0.7480 vs 0.7486 and Ra integration")
    for k_pub, k_tr, pub, tol in (("Rso", "rso", 30.90, 0.02), ("Rs", "rs", 22.07, 0.01), ("es", "es_kpa", 1.997, 0.001), ("ea", "ea_kpa", 1.409, 0.001), ("u2", "u2_ms", 2.078, 0.002)):
        check(S, f"Example 18 {k_pub}", "FAO-56 Example 18", "", pub, getattr(tr, k_tr), tol, "printed precision; the printed Rs 22.07 follows from N = 16.1 (the n/N line prints 16.3, a typo that does not reach the result)")
    # Example 17, monthly with G
    rs17 = f.rs_from_sunshine(8.5, 13.73, 105)
    tr17 = f.et0_penman_monteith(tmax_c=34.8, tmin_c=25.6, u_z_ms=2.0, z_wind_m=2.0, rs_mj=rs17, lat_deg=13.73, doy=105, elevation_m=2.0, tdew_c=ref.tdew_from_ea(2.85), g_mj=0.14)
    check(S, "ET0 Bangkok April", "FAO-56 Example 17", "published inputs, G = 0.14", 5.72, tr17.et0_mm, 0.01, "printed to 2 decimals; intermediates rounded in print")
    for k_pub, k_tr, pub, tol in (("Rs", "rs", 22.65, 0.01), ("Rso", "rso", 28.54, 0.01), ("Rnl", "rnl", 3.11, 0.01), ("Rn", "rn", 14.33, 0.01)):
        check(S, f"Example 17 {k_pub}", "FAO-56 Example 17", "", pub, getattr(tr17, k_tr), tol, "printed to 2 decimals; the example prints the factor (0.34 - 0.14 sqrt(ea)) as 0.10 but computes with 0.1037")
    r17 = ref.et0_reference(tmax=34.8, tmin=25.6, ea=2.85, u2=2.0, rs=rs17, lat_deg=13.73, doy=105, z=2.0, g=0.14, steps=steps)
    check(S, "ET0 Bangkok vs independent script", "reference.et0_reference", "", r17["et0"], tr17.et0_mm, 0.005, "Ra integration and finite difference")
    # Overcast days (finding M1-03): production against the reference with the ASCE-EWRI limit, and the
    # cloud factor by hand. Inputs: 42.8 N, day 100, 12/5 degC, RH 95/70 %, u2 2 m/s, 800 m.
    ra100 = f.extraterrestrial_radiation(42.8, 100)
    rso100 = f.clear_sky_radiation(ra100, 800.0)
    for frac in (0.05, 0.1, 0.25, 0.29, 0.3, 0.5, 0.9):
        tro = f.et0_penman_monteith(tmax_c=12.0, tmin_c=5.0, u_z_ms=2.0, z_wind_m=2.0, rs_mj=frac * rso100, lat_deg=42.8, doy=100, elevation_m=800.0, rh_max_pct=95, rh_min_pct=70)
        ro = ref.et0_reference(tmax=12.0, tmin=5.0, ea=(ref.e0(5.0) * 0.95 + ref.e0(12.0) * 0.70) / 2, u2=2.0, rs=frac * rso100, lat_deg=42.8, doy=100, z=800.0, steps=steps)
        check(S, f"Rnl at Rs/Rso {frac}", "reference eq. 39 with 0.3 <= Rs/Rso <= 1 (ASCE-EWRI 2005 eq. 18)", "42.8 N, day 100, 12/5 degC, RH 95/70, u2 2, 800 m", ro["rnl"], tro.rnl, 1e-6, "Rso from numerical Ra (2e-8 relative)")
        check(S, f"ET0 at Rs/Rso {frac}", "reference.et0_reference", "same inputs", ro["et0"], tro.et0_mm, 1e-4, "numerical Ra and finite-difference Delta")
        truth(S, f"Rnl > 0 and flag set only below 0.3 (Rs/Rso {frac})", "cloud factor 1.35 x max(ratio, 0.3) - 0.35 >= 0.055", "", tro.rnl > 0 and (("rs_rso_below_0.3_limited" in tro.flags) == (frac < 0.3)), "exact")
    # Recorded weather: how many days reach the limit (the claim that recorded results are unchanged).
    from app.fieldanalysis import weather as wxm
    fx = ROOT / "backend/tests/fixtures/fieldanalysis"
    for name, src in (("openmeteo_archive_era5_2025jja.json", "archive"), ("openmeteo_forecast_20261218.json", "forecast")):
        resp = json.loads((fx / name).read_text())
        wdays, _ = wxm.parse_daily(resp, source=src, today="2026-12-18")
        wxm.compute_et0(wdays, resp["latitude"], resp["elevation"])
        n_lim = sum(1 for d in wdays if "rs_rso_below_0.3_limited" in d.et0_flags)
        check(S, f"recorded days at the Rs/Rso limit, {name}", "count of flagged days", f"{len(wdays)} days", 0, n_lim, 0, "count")
    # boundaries
    lo = f.et0_penman_monteith(tmax_c=20, tmin_c=10, u_z_ms=0.1, z_wind_m=2.0, rs_mj=15, lat_deg=42.8, doy=180, elevation_m=800, rh_max_pct=80, rh_min_pct=40)
    truth(S, "u2 below 0.5 m/s is raised to 0.5 and flagged", "FAO-56 chapter 3, 'Missing wind speed data'", "u2=0.1", lo.u2_ms == 0.5 and "u2_below_0.5_clamped" in lo.flags, "exact")
    hi = f.net_longwave(25, 10, 1.5, 40.0, 30.0)
    cap = f.net_longwave(25, 10, 1.5, 30.0, 30.0)
    check(S, "Rs/Rso limited to 1", "FAO-56 eq. 39 text", "Rs=40 > Rso=30", cap, hi, 1e-12, "exact")
    for bad, code in ((dict(rs_mj=250.0), "radiation_units"), (dict(u_z_ms=90.0), "wind_range"), (dict(pressure_kpa=930.0), "pressure_units")):
        kw = dict(tmax_c=20, tmin_c=10, u_z_ms=2.0, z_wind_m=2.0, rs_mj=15.0, lat_deg=42.8, doy=180, elevation_m=800, rh_max_pct=80, rh_min_pct=40)
        kw.update(bad)
        try:
            f.et0_penman_monteith(**kw)
            got = None
        except f.InputError as e:
            got = e.code
        truth(S, f"wrong-unit input rejected ({code})", "unit guard", str(bad), got == code, "exact")
    truth(S, "unit helpers", "1 Wh = 3600 J; 1 W for 86400 s", "", abs(f.wh_m2_to_mj_m2(1000) - 3.6) < 1e-12 and abs(f.mean_w_m2_to_mj_m2_day(100) - 8.64) < 1e-12 and abs(f.hpa_to_kpa(1013) - 101.3) < 1e-12 and abs(f.kmh_to_ms(36) - 10) < 1e-12, "exact")


# =========================================================================== crops
def crop_checks() -> None:
    from app.fieldanalysis import crops as c

    S = "15.7 Kc"
    check(S, "Kc mid maize, Taipei", "FAO-56 Example 27 (eq. 62)", "u2 1.3, RHmin 75, h 2", 1.07, c.adjust_kc_mid(1.20, 1.3, 75.0, 2.0)[0], 0.005, "printed to 2 decimals")
    check(S, "Kc mid maize, Mocha", "FAO-56 Example 27 (eq. 62)", "u2 4.6, RHmin 44, h 2", 1.30, c.adjust_kc_mid(1.20, 4.6, 44.0, 2.0)[0], 0.005, "printed to 2 decimals")
    bean = c.CropParams("bean", "dry bean (Example 28)", 0.15, 1.19, 0.35, 0.4, 25, 25, 30, 20, 0.45, (0.6, 0.9), 0.15, ("FAO-56 Example 28",))
    for i, pub in ((20, 0.15), (40, 0.77), (70, 1.19), (95, 0.56)):
        check(S, f"Kc dry bean day {i}", "FAO-56 Example 28 (eq. 66)", "stages 25/25/30/20", pub, c.kc_curve(bean, i - 1)[1], 0.005, "printed to 2 decimals; day i = days after planting + 1")
    for key, crop in c.CROPS.items():
        L = (crop.l_ini, crop.l_dev, crop.l_mid, crop.l_late)
        worst = max(abs(c.kc_curve(crop, i - 1)[1] - ref.kc_day(i, L, crop.kc_ini, crop.kc_mid, crop.kc_end)) for i in range(1, sum(L) + 1))
        check(S, f"Kc curve {key}, every day of the season", "reference.kc_day (eq. 66)", f"stages {L}", 0.0, worst, 1e-12, "floating point")
        truth(S, f"{key}: out of season returns no Kc", "season bounds", "", math.isnan(c.kc_curve(crop, -1)[1]) and math.isnan(c.kc_curve(crop, sum(L))[1]) and ref.kc_day(0, L, 0, 0, 0) is None, "exact")
    table = {  # FAO-56 Tables 11, 12, 22, read from fao.org on 2026-12-20
        "maize": dict(kc=(0.30, 1.20, 0.35), h=2.0, L=(30, 40, 50, 30), zr=(1.0, 1.7), p=0.55),
        "potato": dict(kc=(0.50, 1.15, 0.75), h=0.6, L=(25, 30, 45, 30), zr=(0.4, 0.6), p=0.35),
        "spring_wheat": dict(kc=(0.30, 1.15, 0.25), h=1.0, L=(20, 25, 60, 30), zr=(1.0, 1.5), p=0.55),
    }
    for key, t in table.items():
        crop = c.CROPS[key]
        same = ((crop.kc_ini, crop.kc_mid, crop.kc_end) == t["kc"] and crop.height_m == t["h"] and (crop.l_ini, crop.l_dev, crop.l_mid, crop.l_late) == t["L"]
                and crop.zr_max_range_m == t["zr"] and crop.p_table == t["p"])
        truth(S, f"{key}: table constants", "FAO-56 Tables 11, 12 and 22", str(t), same, "exact")
    for u, rh, h in ((0.2, 95.0, 2.0), (9.0, 5.0, 2.0), (3.0, 30.0, 0.6)):
        exp = ref.kc_climate(1.15, min(max(u, 1), 6), min(max(rh, 20), 80), h)
        check(S, f"eq. 62 with inputs limited to their stated range (u2 {u}, RHmin {rh})", "FAO-56 eq. 62 validity limits", "", exp, c.adjust_kc_mid(1.15, u, rh, h)[0], 1e-12, "floating point")
    truth(S, "Kc end below 0.45 is not adjusted; 0.75 is", "FAO-56 eq. 65 text", "", c.adjust_kc_end(0.35, 4, 25, 2)[0] == 0.35 and abs(c.adjust_kc_end(0.75, 4, 25, 0.6)[0] - ref.kc_climate(0.75, 4, 25, 0.6)) < 1e-12, "exact")
    # Reference-only check of the Annex 7 Kc_ini procedure used as evidence for proposal M1-P1 (the
    # product does not implement it; it uses the Table 12 Kc_ini).
    k29, k30 = ref.kc_ini_annex7(5.0, 3.5, "fig29"), ref.kc_ini_annex7(5.0, 3.5, "fig30a")
    # Example 7-1 prints 0.57 for Figure 29, but its own printed expression evaluates to
    # (10 - 7.317 exp(-2.3838)) / 17.5 = 0.5329 (by hand, REW = 6/sqrt(5) = 2.683); its Figure 30a value 0.75
    # is reproduced exactly. The hand evaluation is used here; the printed 0.57 and 0.63 are recorded as a
    # slip in the source (MATHEMATICS 19.3).
    check(S, "Annex 7 Kc_ini, light wetting (reference only)", "FAO-56 Annex 7 Example 7-1 expression, evaluated by hand", "ET0 5, tw 3.5 d", 0.5329, k29, 0.0005, "hand evaluation to 4 decimals; FAO prints 0.57")
    check(S, "Annex 7 Kc_ini, heavy wetting, coarse soil (reference only)", "FAO-56 Annex 7 Example 7-1", "ET0 5, tw 3.5 d", 0.75, k30, 0.005, "printed to 2 decimals")
    check(S, "Annex 7 Kc_ini, 20 mm interpolated (reference only)", "FAO-56 eq. 59 on the two values above", "", 0.5329 + (20 - 10) / (40 - 10) * (0.75 - 0.5329), k29 + (20 - 10) / (40 - 10) * (k30 - k29), 0.001, "hand evaluation; FAO prints 0.63 from 0.57")
    for p_tab, etc, exp in ((0.55, 5.0, 0.55), (0.55, 7.5, 0.45), (0.35, 2.0, 0.47), (0.35, 20.0, 0.1), (0.55, -5.0, 0.8)):
        check(S, f"p for ETc {etc} mm/day (table {p_tab})", "FAO-56 Table 22 footnote, hand calculation", "", exp, c.adjusted_p(p_tab, etc), 1e-12, "floating point")


# =========================================================================== water balance
def _rand_case(rng: random.Random):
    n_layers = rng.randint(1, 4)
    bounds = sorted(rng.uniform(0.1, 1.9) for _ in range(n_layers - 1))
    edges = [0.0] + bounds + [2.0]
    layers = []
    for a, b in zip(edges, edges[1:]):
        wp = rng.uniform(0.05, 0.25)
        layers.append((a, b, wp + rng.uniform(0.03, 0.2), wp))
    n = rng.randint(1, 40)
    zr = rng.uniform(0.15, 0.6)
    zr0 = zr
    days = []
    for _ in range(n):
        if rng.random() < 0.6:
            zr = min(1.9, zr + rng.uniform(0, 0.05))
        days.append(dict(et0=rng.uniform(0, 9), rain=rng.choice([0, 0, 0, rng.uniform(0, 40)]), irr=rng.choice([0, 0, 0, 0, rng.uniform(5, 90)]),
                         kc=rng.uniform(0.2, 1.3), zr=zr, p=rng.uniform(0.15, 0.75)))
    taw0 = ref.capacity_mm(layers, 0, zr0)
    return layers, days, rng.uniform(0, taw0), zr0, rng.choice([0, 0, 0.1, 0.3]), rng.choice([0, 0, 0.5]), rng.choice([0, 0, 0.4, 1.0])


def balance_checks(quick: bool) -> None:
    from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, ks, raw_mm, simulate, taw_mm

    S = "15.8 Balance"
    # Example 36: TAW and RAW
    soils = {"loamy sand": (0.15, 0.06), "silt": (0.32, 0.15), "silty clay": (0.35, 0.23)}
    crops36 = {"onion": (0.4, 0.30), "tomato": (0.8, 0.40), "maize": (1.2, 0.55)}
    pub = {("onion", "loamy sand"): (36, 11), ("onion", "silt"): (68, 20), ("onion", "silty clay"): (48, 14),
           ("tomato", "loamy sand"): (72, 29), ("tomato", "silt"): (136, 54), ("tomato", "silty clay"): (96, 38),
           ("maize", "loamy sand"): (108, 59), ("maize", "silt"): (204, 112), ("maize", "silty clay"): (144, 79)}
    for (crop, soil), (taw_p, raw_p) in pub.items():
        fc, wp = soils[soil]
        zr, p = crops36[crop]
        taw = taw_mm([SoilLayer(0, 2.0, fc, wp)], zr)
        check(S, f"TAW {crop} on {soil}", "FAO-56 Example 36 (eq. 82)", f"FC {fc}, WP {wp}, Zr {zr}", taw_p, taw, 0.01, "exact products")
        check(S, f"RAW {crop} on {soil}", "FAO-56 Example 36 (eq. 83)", f"p {p}", raw_p, raw_mm(p, taw), 0.5, "printed to whole mm")
    # Example 37: stress
    pub37 = [61.0, 67.0, 72.8, 78.3, 83.4, 88.2, 92.6, 96.9, 100.8, 104.5]
    ks37 = [1.00, 1.00, 0.97, 0.91, 0.85, 0.80, 0.75, 0.70, 0.66, 0.62]
    rows = simulate([DayInput(f"d{i}", et0=5.0, rain=0.0, kc=1.2, zr_m=0.8, p=0.40) for i in range(10)], BalanceParams([SoilLayer(0, 1.0, 0.32, 0.12)]), 55.0, 0.8)
    for i, r in enumerate(rows):
        check(S, f"Example 37 day {i + 1} depletion", "FAO-56 Example 37", "TAW 160, RAW 64, ETc 6", pub37[i], r.d_end, 0.06, "printed to 0.1 mm")
        check(S, f"Example 37 day {i + 1} Ks", "FAO-56 Example 37 (eq. 84)", "", ks37[i], r.ks, 0.006, "printed to 2 decimals")
    d3 = rows[2].d_end
    check(S, "Example 37 day 10 vs closed form", "geometric decay of TAW - D under stress", "from day 3", ref.ks_decay_closed_form(160.0, 64.0, 6.0, d3, 7), rows[9].d_end, 1e-9, "floating point")
    # Example 38: drainage before ET, as the published table
    et0 = [4.5, 5.0, 3.9, 4.2, 4.8, 2.7, 5.8, 5.1, 4.7, 5.2]
    zr = [0.30, 0.31, 0.31, 0.32, 0.32, 0.33, 0.33, 0.34, 0.34, 0.35]
    pr = [0, 0, 0, 0, 0, 6, 0, 0, 0, 0]
    irr = [40, 0, 0, 0, 0, 0, 0, 0, 0, 27]
    kc = [1.21, 1.21, 1.04, 0.70, 0.52, 1.00, 0.82, 0.55, 0.47, 1.21]
    etc_pub = [5.5, 6.1, 4.0, 2.9, 2.5, 2.7, 4.7, 2.8, 2.2, 6.3]
    end_pub = [5, 12, 16, 18, 21, 18, 22, 25, 27, 6]
    lay = [(0.0, 1.0, 0.23, 0.10)]
    mine = ref.bucket([dict(et0=et0[i], rain=pr[i], irr=irr[i], kc=kc[i], zr=zr[i], p=0.6) for i in range(10)], lay, 0.6 * 130 * 0.30, 0.30)
    prod = simulate([DayInput(f"d{i}", et0=et0[i], rain=pr[i], irrigation_net=irr[i], kc=kc[i], zr_m=zr[i], p=0.6) for i in range(10)],
                    BalanceParams([SoilLayer(*lay[0])]), 0.6 * 130 * 0.30, 0.30)
    check(S, "Example 38 day 1 drainage", "FAO-56 Example 38 column 13", "I 40 on D 23.4", 17, prod[0].deep_percolation, 0.5, "printed to whole mm")
    for i in range(10):
        check(S, f"Example 38 day {i + 1} ETc", "FAO-56 Example 38 column 12", "", etc_pub[i], prod[i].eta, 0.06, "Kc printed to 2 decimals, ETc to 1")
        check(S, f"Example 38 day {i + 1} depletion", "FAO-56 Example 38 column 14", "", end_pub[i], prod[i].d_end, 0.8, "the table prints and carries whole mm; day 10 applies 27 where the exact refill is 27.46")
        check(S, f"Example 38 day {i + 1} vs storage-form bucket", "reference.bucket", "", mine[i]["d_end"], prod[i].d_end, 1e-9, "floating point")
    # random sequences: storage form vs production depletion form
    rng = random.Random(20261220)
    n_cases = 300 if quick else 3000
    worst = dict(d=0.0, dp=0.0, ks=0.0, eta=0.0, res=0.0)
    bounds_ok, cases_run = True, 0
    for _ in range(n_cases):
        layers, days, d0, zr0, ro, cr, fs = _rand_case(rng)
        mine = ref.bucket(days, layers, d0, zr0, ro, cr, fs)
        prod = simulate([DayInput(f"d{i}", et0=d["et0"], rain=d["rain"], irrigation_net=d["irr"], kc=d["kc"], zr_m=d["zr"], p=d["p"]) for i, d in enumerate(days)],
                        BalanceParams([SoilLayer(*l) for l in layers], ro, cr, fs), d0, zr0)
        cases_run += 1
        water_in = water_out = 0.0
        for m, r, d in zip(mine, prod, days):
            worst["d"] = max(worst["d"], abs(m["d_end"] - r.d_end))
            worst["dp"] = max(worst["dp"], abs(m["dp"] - r.deep_percolation))
            worst["ks"] = max(worst["ks"], abs(m["ks"] - r.ks))
            worst["eta"] = max(worst["eta"], abs(m["eta"] - r.eta))
            bounds_ok = bounds_ok and -1e-9 <= r.d_end <= r.taw + 1e-9 and 0 <= r.ks <= 1 and r.eta <= r.etc_potential + 1e-12 and r.deep_percolation >= 0
            water_in += d["rain"] * (1 - ro) + d["irr"] + cr
            water_out += r.eta + r.deep_percolation
        # season-total conservation in stored water: W_end - W_start = in - out + water brought in by root growth
        grown = sum(ref.capacity_mm(layers, a, b) * (1 - fs) for a, b in zip([zr0] + [d["zr"] for d in days], [d["zr"] for d in days]) if b > a)
        w_start = ref.capacity_mm(layers, 0, zr0) - d0
        w_end = prod[-1].taw - prod[-1].d_end
        worst["res"] = max(worst["res"], abs((w_end - w_start) - (water_in - water_out + grown)))
    for k, label in (("d", "depletion"), ("dp", "drainage"), ("ks", "Ks"), ("eta", "ETa")):
        check(S, f"{cases_run} random sequences: worst {label} difference", "reference.bucket (storage form) vs production (depletion form)", "seed 20261220, layered soils, root growth, runoff, capillary rise, dry subsoil", 0.0, worst[k], 1e-9, "floating point over up to 40 days")
    check(S, f"{cases_run} random sequences: season water conservation", "stored-water budget: change = inputs - ETa - drainage + water in newly rooted soil", "same cases", 0.0, worst["res"], 1e-8, "floating point")
    truth(S, "0 <= D <= TAW, 0 <= Ks <= 1, ETa <= ETc, DP >= 0 on every day", "physical bounds", "same cases", bounds_ok, "1e-9 mm")
    # boundaries of Ks
    truth(S, "Ks boundary values", "eq. 84 by hand", "TAW 100, RAW 40", ks(40, 100, 40) == 1.0 and abs(ks(70, 100, 40) - 0.5) < 1e-12 and ks(100, 100, 40) == 0.0 and ks(0, 100, 40) == 1.0, "exact")


# =========================================================================== irrigation and scheduler
def irrigation_checks(quick: bool) -> None:
    from app.fieldanalysis import scheduler as sch
    from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, daily_net_capacity_mm, irrigation_amount

    S = "15.8 Irrigation"
    for net, area, eff, flow in ((10, 1, 0.8, 10 / 3.6), (20, 2, 0.8, 100 / 3.6), (37.5, 0.37, 0.55, 4.2), (60, 113.09, 0.9, 150), (0.5, 0.01, 1.0, 0.05)):
        si = ref.irrigation_si(net, area, eff, flow)
        a = irrigation_amount(net, area, eff, flow)
        tag = f"net {net} mm, {area} ha, eff {eff}, {flow:.4g} L/s"
        check(S, "gross depth mm", "net / efficiency in SI base units, exact fractions", tag, si["gross_mm"], a.gross_mm, 1e-12, "floating point", rel=True)
        check(S, "volume m3", "depth [m] x area [m2]", tag, si["volume_m3"], a.volume_m3, 1e-12, "floating point", rel=True)
        check(S, "pump hours", "volume [m3] / flow [m3/s] / 3600", tag, si["hours"], a.hours, 1e-12, "floating point", rel=True)
    a = irrigation_amount(10, 1, 0.8, 10 / 3.6)
    truth(S, "skill reference case: 100 m3 net, 125 m3 gross, 12.5 h", "hand calculation", "10 mm, 1 ha, 0.8, 10 m3/h", abs(a.volume_m3 - 125) < 1e-9 and abs(a.hours - 12.5) < 1e-9 and abs(a.volume_m3 * 0.8 - 100) < 1e-9, "exact")
    check(S, "daily net capacity mm", "pumped volume x efficiency / area, exact fractions", "10 L/s, 2 ha, eff 0.8, 24 h", ref.daily_capacity_si(2, 0.8, 10), daily_net_capacity_mm(2.0, 0.8, 10.0), 1e-12, "floating point")
    check(S, "daily net capacity mm (published worked value)", "reviewer case in MATHEMATICS 15.8a", "", 34.56, daily_net_capacity_mm(2.0, 0.8, 10.0), 1e-9, "exact")
    h_ok = ref.irrigation_si(25 + 9.56, 2, 0.8, 10)["hours"]
    h_bad = ref.irrigation_si(25 + 9.57, 2, 0.8, 10)["hours"]
    truth(S, "25 mm recorded + 9.56 mm fits in 24 h, + 9.57 mm does not (24.007 h)", "SI arithmetic", "", h_ok <= 24 and h_bad > 24 and abs(float(h_bad) - 24.007) < 0.0005, "exact fractions")
    day = DayInput("2025-07-01", et0=5.0, rain=0.0, irrigation_net=25.0, kc=1.0, zr_m=1.0, p=0.5)
    cfg = sch.SchedulerConfig(step_mm=0.01, efficiency=0.8, flow_l_s=10.0, area_ha=2.0)
    check(S, "scheduler cap after 25 mm recorded", "capacity - recorded, exact fractions", "", ref.daily_capacity_si(2, 0.8, 10) - 25, sch.day_cap(day, cfg), 1e-9, "floating point")
    truth(S, "scheduler grid stops at 9.56 mm", "largest 0.01 mm multiple within the remaining capacity", "", abs(sch.action_grid(day, cfg)[-1] - 9.56) < 1e-9, "grid step")
    # exhaustive search vs dynamic programme
    rng = random.Random(7)
    n_cases = 12 if quick else 60
    worst, agree_infeasible, compared = 0.0, True, 0
    for case in range(n_cases):
        n = rng.randint(3, 5)
        fc_wp = (rng.uniform(0.2, 0.35), rng.uniform(0.08, 0.15))
        layers = [(0.0, 1.5, fc_wp[0], fc_wp[1])]
        zr = rng.uniform(0.4, 1.0)
        days = [dict(et0=rng.uniform(3, 8), rain=rng.choice([0, 0, rng.uniform(0, 15)]), irr=0.0, kc=rng.uniform(0.7, 1.2), zr=zr, p=rng.uniform(0.35, 0.6)) for _ in range(n)]
        taw = ref.capacity_mm(layers, 0, zr)
        d0 = rng.uniform(0.1, 0.5) * taw
        recorded = [rng.choice([0.0, 0.0, 10.0])] + [0.0] * (n - 1)
        days[0]["irr"] = recorded[0]
        step = rng.choice([5.0, 10.0])
        cap_event = rng.choice([None, 30.0, 40.0])
        allowed = None if rng.random() < 0.5 else set(rng.sample(range(n), k=max(1, n - 2)))
        flow, eff, area = rng.choice([(None, None, 1.0), (6.0, 0.7, 2.0), (2.0, 0.8, 1.5)])
        exp = ref.exhaustive_schedule(days, layers, d0, zr, step=step, cap_event=cap_event, allowed=allowed, area_ha=area, efficiency=eff, flow_l_s=flow,
                                      hard_cap=60.0, recorded=recorded)
        cfg = sch.SchedulerConfig(step_mm=step, max_net_per_event_mm=cap_event, allowed_dates=None if allowed is None else {f"d{i}" for i in allowed},
                                  efficiency=eff, flow_l_s=flow, area_ha=area, hard_cap_mm=60.0, time_limit_s=60.0)
        res = sch.optimise([DayInput(f"d{i}", et0=d["et0"], rain=d["rain"], irrigation_net=d["irr"], kc=d["kc"], zr_m=d["zr"], p=d["p"]) for i, d in enumerate(days)],
                           BalanceParams([SoilLayer(*layers[0])]), d0, zr, cfg)
        if exp is None or res["status"] != "optimal_on_grid":
            agree_infeasible = agree_infeasible and exp is None and res["status"] == "infeasible"
        else:
            compared += 1
            worst = max(worst, abs(res["netMm"] - exp))
    check(S, f"scheduler minimum net water on {compared} feasible small problems", "exhaustive search with reference.bucket and SI pump seconds", f"{n_cases} seeded cases, 3-5 days, step 5 or 10 mm", 0.0, worst, 1e-9, "both on the same grid")
    truth(S, "scheduler and exhaustive search agree on which problems are infeasible", "same cases", "", agree_infeasible, "exact")


# =========================================================================== satellite
def satellite_checks() -> None:
    import numpy as np
    from shapely.geometry import Polygon

    from app.fieldanalysis import indices as ix
    from app.fieldanalysis import zonal as zn

    S = "15.1-15.2 Satellite"
    meta = ix.BandMeta(0.0001, -0.1, 0)
    refl = ix.dn_to_reflectance(np.array([[3000, 1500, 0, 1000]], dtype=np.uint16), meta)
    truth(S, "DN to reflectance: 3000 -> 0.20, 1500 -> 0.05, 0 -> missing, 1000 -> 0.00", "rho = DN x 0.0001 - 0.1; DN 0 is nodata", "", abs(refl[0, 0] - 0.2) < 1e-12 and abs(refl[0, 1] - 0.05) < 1e-12 and math.isnan(refl[0, 2]) and abs(refl[0, 3]) < 1e-12, "floating point")
    nd = ix.normalized_difference(np.array([0.2, 0.45, 0.015, 0.01, -0.04, 1.6, 0.3]), np.array([0.05, 0.05, 0.004, 0.01, -0.04, 0.3, np.nan]))
    check(S, "NDVI for NIR 0.20, red 0.05", "(0.20 - 0.05)/(0.20 + 0.05) by hand", "", 0.6, nd[0], 1e-12, "floating point")
    check(S, "NDVI for NIR 0.45, red 0.05", "0.40/0.50 by hand", "", 0.8, nd[1], 1e-12, "floating point")
    truth(S, "sum below 0.02 (also when negative), reflectance above 1.5 and missing input give no value", "denominator and suspect rules", "sums 0.019, 0.02, -0.08", math.isnan(nd[2]) and not math.isnan(nd[3]) and math.isnan(nd[4]) and math.isnan(nd[5]) and math.isnan(nd[6]), "exact")
    scl = np.full((5, 5), 4)
    scl[2, 2] = 9
    scl[0, 4] = 6
    valid = ix.scl_valid_mask(scl, 1)
    truth(S, "one cloud pixel removes its 3 x 3 neighbourhood; water removes only itself", "one-pixel Chebyshev buffer", "5 x 5 scene", int(valid.sum()) == 25 - 9 - 1 and not valid[1, 1] and valid[0, 0] and not valid[0, 4], "exact")
    # overlap weights: triangle and rotated quadrilateral on a 10 m grid, clipped by hand-written code
    transform = (10.0, 0.0, 500000.0, 0.0, -10.0, 4740000.0)
    rng = random.Random(3)
    for name, pts in (("triangle", [(500013.0, 4739987.0), (500071.5, 4739951.0), (500022.0, 4739921.5)]),
                      ("rotated quadrilateral", [(500005.5, 4739960.0), (500048.0, 4739994.5), (500093.0, 4739942.0), (500040.0, 4739907.5)])):
        w = zn.overlap_weights(Polygon(pts), transform, (10, 10))
        worst = 0.0
        for r in range(10):
            for cidx in range(10):
                x0, y1 = 500000.0 + 10 * cidx, 4740000.0 - 10 * r
                worst = max(worst, abs(w[r, cidx] - ref.clip_area(pts, x0, y1 - 10, x0 + 10, y1)))
        check(S, f"pixel overlap areas, {name}: worst pixel", "Sutherland-Hodgman clipping + shoelace", "10 m grid, 100 pixels", 0.0, worst, 1e-6, "m2; floating point on UTM-sized coordinates")
        check(S, f"pixel overlap areas, {name}: sum equals polygon area", "shoelace area of the polygon", "", Polygon(pts).area, float(w.sum()), 1e-6, "m2")
        vals = np.array([[rng.uniform(0.1, 0.9) for _ in range(10)] for _ in range(10)])
        vals[3, 4] = np.nan
        st = zn.zonal_stats(vals, w, Polygon(pts).area, 100.0)
        xs = [float(vals[r, cidx]) for r in range(10) for cidx in range(10) if w[r, cidx] > 0 and not math.isnan(vals[r, cidx])]
        ws = [float(w[r, cidx]) for r in range(10) for cidx in range(10) if w[r, cidx] > 0 and not math.isnan(vals[r, cidx])]
        e = ref.weighted_stats(xs, ws)
        for k, got in (("mean", st.mean), ("var", st.variance), ("n_eff", st.effective_count), ("p10", st.p10), ("median", st.median), ("p90", st.p90)):
            check(S, f"zonal {k}, {name}", "reference.weighted_stats (definitions)", "seeded values, one missing pixel", e[k], got, 1e-12, "floating point")
        check(S, f"valid area fraction, {name}", "valid overlap / polygon area", "", e["W"] / Polygon(pts).area, st.valid_area_fraction, 1e-12, "floating point")
        full = sum(1 for r in range(10) for cidx in range(10) if abs(ref.clip_area(pts, 500000.0 + 10 * cidx, 4740000.0 - 10 * r - 10, 500010.0 + 10 * cidx, 4740000.0 - 10 * r) - 100.0) < 1e-4 and not math.isnan(vals[r, cidx]))
        truth(S, f"interior pixel count, {name}", "pixels whose clipped area is the whole 100 m2", "", st.interior_pixel_count == full, "exact")
    truth(S, "weighted quantile hand case", "weights 1, 1, 8 on values 1, 2, 3: median 3, P10 1, P20 2", "", zn.weighted_quantile(np.array([3.0, 1.0, 2.0]), np.array([8.0, 1.0, 1.0]), 0.5) == 3.0
          and zn.weighted_quantile(np.array([3.0, 1.0, 2.0]), np.array([8.0, 1.0, 1.0]), 0.1) == 1.0 and zn.weighted_quantile(np.array([3.0, 1.0, 2.0]), np.array([8.0, 1.0, 1.0]), 0.2) == 2.0, "exact")


# =========================================================================== statistics, drought, evaluation, units
def stats_checks() -> None:
    from app.evaluation import metrics, models
    from app.evaluation.dataset import PERSISTENCE_MAX_AGE, TZ, build_pairs, compare_date_for, fractional_depletion
    from app.fieldanalysis import drought, stats
    from app.pilot import units

    S = "15.4, 15.6 Statistics"
    rng = random.Random(11)
    x = [2019, 2020, 2021, 2022, 2023, 2024]
    y = [0.52, 0.61, 0.40, 0.66, 0.70, 0.95]
    check(S, "Theil-Sen slope", "median of the 15 pairwise slopes, independent code", str(y), ref.theil_sen_slope(x, y), stats.theil_sen(x, y)[0], 1e-12, "floating point")
    truth(S, "Theil-Sen resists one outlier", "y = 2x with one point moved by +100", "", abs(stats.theil_sen([0, 1, 2, 3, 4, 5, 6], [0, 2, 4, 106, 8, 10, 12])[0] - 2.0) < 1e-12, "exact")
    check(S, "MAD", "hand: values 1, 2, 4, 7, 11 -> median 4, deviations 3, 2, 0, 3, 7 -> 3", "", 3.0, stats.mad([1, 2, 4, 7, 11]), 1e-12, "exact")
    base = [12.0, 30.5, 8.0, 44.0, 21.0, 15.5, 8.0, 60.0, 27.0, 33.0]
    check(S, "empirical percentile", "hand: 3 of 10 baseline values are <= 12", "current 12.0", 30.0, drought.empirical_percentile(12.0, base), 1e-12, "exact")
    check(S, "empirical percentile below every baseline year", "hand", "current 1.0", 0.0, drought.empirical_percentile(1.0, base), 1e-12, "exact")
    truth(S, "a window with a missing day has no sum", "missing is not zero", "", drought.window_sum([1.0, None, 2.0]).value is None and drought.window_sum([1.0, 0.0, 2.0]).value == 3.0, "exact")
    truth(S, "dry notice needs percentile <= 20 and at least 20 baseline years", "rule in 15.6", "", drought.dry_notice(20.0, 20, "p30") is not None and drought.dry_notice(20.1, 30, "p30") is None and drought.dry_notice(5.0, 19, "p30") is None, "exact")

    S = "18 Evaluation"
    errs = [rng.gauss(2.0, 6.0) for _ in range(57)]
    sc = metrics.scores(errs)
    n = len(errs)
    check(S, "bias", "sum(e)/n with math.fsum", "57 seeded errors", math.fsum(errs) / n, sc["bias_mm"], 1e-12, "floating point")
    check(S, "MAE", "sum(|e|)/n", "", math.fsum(abs(e) for e in errs) / n, sc["mae_mm"], 1e-12, "floating point")
    check(S, "RMSE", "sqrt(sum(e^2)/n)", "", math.sqrt(math.fsum(e * e for e in errs) / n), sc["rmse_mm"], 1e-12, "floating point")
    check(S, "RMSE^2 = bias^2 + population variance", "identity", "", sc["bias_mm"] ** 2 + math.fsum((e - sc["bias_mm"]) ** 2 for e in errs) / n, sc["rmse_mm"] ** 2, 1e-10, "floating point")
    truth(S, "fewer than 10 errors give no metric", "minimum sample rule", "", metrics.scores(errs[:9])["mae_mm"] is None and metrics.scores(errs[:10])["mae_mm"] is not None, "exact")
    for q in (0.1, 0.5, 0.9, 0.0, 1.0):
        check(S, f"quantile type 7, q = {q}", "Hyndman and Fan (1996) definition 7, independent code", "57 seeded values", ref.quantile_type7(errs, q), models.quantile(errs, q), 1e-12, "floating point")
    check(S, "quantile type 7 hand case", "values 1, 2, 3, 4, 10 at q = 0.9: h = 3.6 -> 4 + 0.6 x 6", "", 7.6, models.quantile([10, 1, 3, 2, 4], 0.9), 1e-12, "exact")
    check(S, "fractional depletion", "(0.30 - 0.20)/(0.30 - 0.10) by hand", "", 0.5, fractional_depletion(0.20, dict(thetaFc=0.30, thetaWp=0.10)), 1e-12, "exact")
    truth(S, "persistence age limit is exactly 240 h", "10 days x 24 h", "", PERSISTENCE_MAX_AGE == timedelta(hours=240), "exact")
    from datetime import datetime
    start = datetime(2025, 6, 1, 15, tzinfo=TZ)
    truth(S, "reading before 12:00 is compared with the previous day", "comparison-date rule", "", compare_date_for(datetime(2025, 6, 2, 11, 59, tzinfo=TZ)).isoformat() == "2025-06-01" and compare_date_for(datetime(2025, 6, 2, 12, 0, tzinfo=TZ)).isoformat() == "2025-06-02", "exact")

    def pers(age: timedelta):
        o = start + timedelta(days=1)
        snaps = [dict(field_id="A", snapshot_id="s", issued_at=start, synthetic=True, inputs=dict(layers=[dict(topM=0.0, bottomM=1.0, thetaFc=0.30, thetaWp=0.10)]),
                      predicted_depletion_mm={o.date().isoformat(): 55.0}, predicted_taw_mm={o.date().isoformat(): 100.0})]
        mk = lambda oid, t, v: dict(field_id="A", obs_kind="soil_moisture", observation_id=oid, observed_at=t, entered_at=t, value=v, depth_cm=10.0, unit="m3/m3", calibration=dict(method="factory"), synthetic=True)
        pairs, _ = build_pairs(snaps, [mk("out", o, 0.20), mk("base", start - age, 0.25)])
        return pairs[0].persistence_mm if pairs else "no pair"

    check(S, "persistence value from a reading exactly 240 h old", "f = (0.30 - 0.25)/0.20 = 0.25; x TAW 100 mm", "synthetic", 25.0, pers(timedelta(hours=240)), 1e-9, "exact")
    truth(S, "a reading 240 h and 1 s old is not used", "inclusive limit", "synthetic", pers(timedelta(hours=240, seconds=1)) is None, "exact")

    S = "17 Units"
    check(S, "25 L/s for 90 min on 1.512 ha", "25e-3 m3/s x 5400 s / 15120 m2, exact", "", float(ref.Fraction(25, 1000) * 5400 / 15120 * 1000), units.flow_time_to_mm(25, 90, 1.512), 1e-12, "floating point")
    check(S, "1 acre in ha", "66 ft x 660 ft, 1 ft = 0.3048 m", "", 66 * 660 * 0.3048 ** 2 / 1e4, units.area_to_ha(1, "acre"), 1e-12, "floating point")
    check(S, "1 inch in mm", "definition", "", 25.4, units.depth_to_mm(1, "in"), 1e-12, "exact")
    check(S, "135 m3 on 1.512 ha", "volume / area", "", 135 / 15120 * 1000, units.volume_to_mm(135, 1.512), 1e-12, "floating point")


# =========================================================================== numbers printed in the document
def document_checks() -> None:
    S = "Doc constants"
    check(S, "authalic radius of WGS 84 (m)", "a sqrt(qp/2), Snyder (1987) eq. 3-12", "a, f of WGS 84", ref.authalic_radius(), 6371007.1809, 1e-3, "document prints 4 decimals")
    ew0, _ = ref.metres_per_degree(0.0)
    ew428, ns428 = ref.metres_per_degree(42.8)
    check(S, "one degree of longitude at the equator (km)", "a pi/180", "", ew0 / 1000, 111.3, 0.05, "document prints 1 decimal")
    check(S, "one degree of longitude at 42.8 N (km), as now printed", "N(phi) cos(phi) pi/180 on the ellipsoid", "", ew428 / 1000, 81.8, 0.05, "document prints 1 decimal (it said 81.7, the equatorial length times cos(phi), before this verification)")
    check(S, "0.01 degree of latitude near 42 N (km)", "M(phi) pi/180 on the ellipsoid", "", ref.metres_per_degree(42.0)[1] / 100000, 1.11, 0.005, "document prints 2 decimals")
    check(S, "0.01 degree of longitude at 42 N (km), as now printed", "N(phi) cos(phi) pi/180", "", ref.metres_per_degree(42.0)[0] / 100000, 0.83, 0.005, "document prints 2 decimals")
    check(S, "1 ha in acres", "1e4 / 4046.8564224", "", 1e4 / (66 * 660 * 0.3048 ** 2), 2.4710538146716535, 1e-12, "floating point")
    check(S, "slope surface-area factor at 10 degrees", "1/cos(10 deg) - 1", "", 1 / math.cos(math.radians(10)) - 1, 0.015, 0.0005, "document prints 1.5 %")
    w = [1.22, 1.15, 1.04, 0.92, 0.82, 0.75, 0.72, 0.74, 0.86, 0.98, 1.12, 1.28]
    printed = [.1052, .0991, .0897, .0793, .0707, .0647, .0621, .0638, .0741, .0845, .0966, .1103]
    try:
        from energy_dashboard import forecasting as fc
        import inspect
        src = inspect.getsource(fc)
        truth(S, "monthly demand weights in the code are the ones printed in section 3", "source text of forecasting.py", "", all(f"{v:.2f}" in src for v in w), "exact")
    except Exception as e:  # pragma: no cover - reported, not hidden
        truth(S, "monthly demand weights readable", "forecasting.py", repr(e), False, "exact")
    check(S, "normalised demand weights (worst of 12)", "w / sum(w), sum 11.6", "", 0.0, max(abs(a / sum(w) - b) for a, b in zip(w, printed)), 5e-5, "document prints 4 decimals")
    check(S, "sum of the demand weights", "addition", "", 11.6, sum(w), 1e-9, "exact")
    truth(S, "security index break-points", "solve each clip for 0 and 1", "", abs((0.065 - 0.01) / 0.055 - 1) < 1e-12 and abs((0.15 + 0.20) / 0.35 - 1) < 1e-12 and abs(1 - (95 - 55) / 40) < 1e-12, "exact")
    check(S, "reviewer daily capacity example", "24 x 36 x 0.8 / 20", "", 34.56, float(ref.daily_capacity_si(2, 0.8, 10)), 1e-12, "exact")
    check(S, "sensor error example", "0.03 x 0.6 x 1000", "", 18.0, 0.03 * 0.6 * 1000, 1e-12, "exact")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="directory for results.json and results.md")
    ap.add_argument("--quick", action="store_true", help="fewer random cases and coarser integration (used by the test suite)")
    args = ap.parse_args()
    et0_checks(args.quick)
    crop_checks()
    balance_checks(args.quick)
    irrigation_checks(args.quick)
    satellite_checks()
    stats_checks()
    document_checks()
    failed = [c for c in CHECKS if not c["ok"]]
    print(f"{len(CHECKS)} checks, {len(failed)} failed")
    for c in failed:
        print("FAIL", c["section"], "|", c["quantity"], "| reference", c["reference"], "| computed", c["computed"], "| tolerance", c["tolerance"])
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps(dict(checks=len(CHECKS), failed=len(failed), quick=args.quick, rows=CHECKS), indent=1) + "\n")
        lines = ["| Section | Quantity | Formula and source | Inputs | Reference | Computed | Difference | Tolerance | Verdict |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for c in CHECKS:
            fmt = lambda v: "" if v is None else f"{v:.6g}"
            tol = f"{c['tolerance']:g}{' rel.' if c['relative'] else ''} ({c['tolerance_reason']})"
            lines.append(f"| {c['section']} | {c['quantity']} | {c['source']} | {c['inputs']} | {fmt(c['reference'])} | {fmt(c['computed'])} | {fmt(c['difference'])} | {tol} | {'agrees' if c['ok'] else 'DIFFERS'} |")
        (out / "results.md").write_text("\n".join(lines) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
