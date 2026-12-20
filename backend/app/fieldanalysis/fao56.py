"""FAO-56 Penman-Monteith reference evapotranspiration (daily time step).

Source: Allen, Pereira, Raes and Smith (1998), FAO Irrigation and Drainage Paper 56,
chapters 3 and 4 (https://www.fao.org/4/x0490e/x0490e07.htm, .../x0490e08.htm).
Equation numbers below refer to that paper.

Canonical units used by every function in this module (no hidden conversions):
    temperature            degC
    vapour pressure        kPa
    pressure               kPa
    slope Delta, gamma     kPa/degC
    radiation (daily)      MJ m-2 day-1
    wind speed             m/s
    heights, elevation     m
    latitude               decimal degrees (north positive)
    relative humidity      percent (0-100)
    ET0                    mm/day

Unit conversions from provider formats are explicit functions (``kmh_to_ms`` etc.).
Full precision is kept everywhere; rounding is a display concern.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

SOLAR_CONSTANT = 0.0820  # Gsc, MJ m-2 min-1 (eq. 21)
STEFAN_BOLTZMANN = 4.903e-9  # sigma, MJ K-4 m-2 day-1 (eq. 39)
ALBEDO_REFERENCE = 0.23  # hypothetical grass reference crop (eq. 38)
KELVIN_RNL = 273.16  # FAO-56 uses 273.16 in eq. 39 (Example 18)
KELVIN_PM = 273.0  # FAO-56 uses T + 273 in eq. 6


class InputError(ValueError):
    """Raised for missing, out-of-range or inconsistent inputs. ``code`` is machine-readable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# ----------------------------------------------------------------- unit conversions (explicit)

def kmh_to_ms(v_kmh: float) -> float:
    return v_kmh / 3.6


def hpa_to_kpa(p_hpa: float) -> float:
    return p_hpa / 10.0


def wh_m2_to_mj_m2(e_wh_m2: float) -> float:
    """Energy: 1 Wh = 3600 J, so 1 Wh/m2 = 0.0036 MJ/m2."""
    return e_wh_m2 * 0.0036


def mean_w_m2_to_mj_m2_day(p_w_m2: float) -> float:
    """Power averaged over 24 h to daily energy: W/m2 * 86400 s = J/m2 -> 0.0864 MJ/m2."""
    return p_w_m2 * 0.0864


def rh_fraction_to_percent(rh: float) -> float:
    return rh * 100.0


def snow_cm_to_swe_mm(snow_cm: float, density_ratio: float = 0.1) -> float:
    """Fresh-snow depth to water equivalent. Open-Meteo documents 7 cm snow per 1 cm (10 mm)
    of water, ratio ~0.143; callers must pass the provider's own ratio. Default 0.1 is generic."""
    return snow_cm * 10.0 * density_ratio


# ----------------------------------------------------------------- chapter 3: meteorology

def atmospheric_pressure(z_m: float) -> float:
    """Eq. 7. P [kPa] from elevation z [m]."""
    return 101.3 * ((293.0 - 0.0065 * z_m) / 293.0) ** 5.26


def psychrometric_constant(p_kpa: float) -> float:
    """Eq. 8. gamma [kPa/degC] = 0.665e-3 P."""
    return 0.665e-3 * p_kpa


def sat_vapour_pressure(t_c: float) -> float:
    """Eq. 11. e0(T) [kPa]."""
    return 0.6108 * math.exp(17.27 * t_c / (t_c + 237.3))


def slope_svp(t_c: float) -> float:
    """Eq. 13. Delta [kPa/degC] at air temperature T."""
    return 4098.0 * sat_vapour_pressure(t_c) / (t_c + 237.3) ** 2


def mean_sat_vapour_pressure(tmax_c: float, tmin_c: float) -> float:
    """Eq. 12. es = (e0(Tmax) + e0(Tmin)) / 2 (not e0(Tmean): the function is non-linear)."""
    return (sat_vapour_pressure(tmax_c) + sat_vapour_pressure(tmin_c)) / 2.0


def ea_from_dewpoint(tdew_c: float) -> float:
    """Eq. 14."""
    return sat_vapour_pressure(tdew_c)


def ea_from_rh_extremes(tmax_c: float, tmin_c: float, rh_max_pct: float, rh_min_pct: float) -> float:
    """Eq. 17 (RH in percent)."""
    return (sat_vapour_pressure(tmin_c) * rh_max_pct / 100.0 + sat_vapour_pressure(tmax_c) * rh_min_pct / 100.0) / 2.0


def ea_from_rh_max(tmin_c: float, rh_max_pct: float) -> float:
    """Eq. 18."""
    return sat_vapour_pressure(tmin_c) * rh_max_pct / 100.0


def wind_2m(u_z: float, z_m: float) -> float:
    """Eq. 47. Logarithmic profile from height z [m] to 2 m. Apply once; z = 2 returns ~u_z."""
    if z_m <= 0.08:  # ln(67.8 z - 5.42) must be positive and finite
        raise InputError("wind_height", f"wind measurement height {z_m} m is not supported")
    return u_z * 4.87 / math.log(67.8 * z_m - 5.42)


# ----------------------------------------------------------------- chapter 3: radiation

def inverse_rel_distance(doy: int) -> float:
    """Eq. 23."""
    return 1.0 + 0.033 * math.cos(2.0 * math.pi * doy / 365.0)


def solar_declination(doy: int) -> float:
    """Eq. 24 [rad]."""
    return 0.409 * math.sin(2.0 * math.pi * doy / 365.0 - 1.39)


def sunset_hour_angle(lat_rad: float, decl_rad: float) -> float:
    """Eq. 25 [rad], clamped for polar day/night."""
    x = -math.tan(lat_rad) * math.tan(decl_rad)
    return math.acos(max(-1.0, min(1.0, x)))


def extraterrestrial_radiation(lat_deg: float, doy: int) -> float:
    """Eq. 21. Ra [MJ m-2 day-1]."""
    phi = math.radians(lat_deg)
    dr = inverse_rel_distance(doy)
    d = solar_declination(doy)
    ws = sunset_hour_angle(phi, d)
    return (24.0 * 60.0 / math.pi) * SOLAR_CONSTANT * dr * (
        ws * math.sin(phi) * math.sin(d) + math.cos(phi) * math.cos(d) * math.sin(ws)
    )


def daylight_hours(lat_deg: float, doy: int) -> float:
    """Eq. 34. N [h]."""
    return 24.0 / math.pi * sunset_hour_angle(math.radians(lat_deg), solar_declination(doy))


def rs_from_sunshine(n_hours: float, lat_deg: float, doy: int, a_s: float = 0.25, b_s: float = 0.50) -> float:
    """Eq. 35 (Angstrom) with FAO default a_s, b_s when uncalibrated."""
    big_n = daylight_hours(lat_deg, doy)
    return (a_s + b_s * n_hours / big_n) * extraterrestrial_radiation(lat_deg, doy)


def clear_sky_radiation(ra: float, z_m: float) -> float:
    """Eq. 37. Rso [MJ m-2 day-1]."""
    return (0.75 + 2e-5 * z_m) * ra


def net_shortwave(rs: float, albedo: float = ALBEDO_REFERENCE) -> float:
    """Eq. 38."""
    return (1.0 - albedo) * rs


RS_RSO_MIN = 0.3  # ASCE-EWRI (2005) eq. 18: 0.3 <= Rs/Rso <= 1.0, so the cloud factor fcd >= 0.05
RS_RSO_MAX = 1.0  # FAO-56 eq. 39 text


def net_longwave(tmax_c: float, tmin_c: float, ea_kpa: float, rs: float, rso: float) -> float:
    """Eq. 39 with Rs/Rso limited to 0.3..1.0.

    FAO-56 states the upper limit only. Below Rs/Rso = 0.26 the factor (1.35 Rs/Rso - 0.35) is negative,
    which would make Rnl negative (a net longwave gain from clouds) on heavily overcast days. The
    standardized form of the same equation, ASCE-EWRI (2005) "The ASCE Standardized Reference
    Evapotranspiration Equation", eq. 18, limits the ratio to 0.3..1.0 (fcd >= 1.35 x 0.3 - 0.35 = 0.055); that bound is
    applied here. Inside the range the result is exactly FAO-56 eq. 39."""
    if rso <= 0:
        raise InputError("radiation", "clear-sky radiation is zero; cannot compute Rnl")
    ratio = min(max(rs / rso, RS_RSO_MIN), RS_RSO_MAX)
    tk4 = ((tmax_c + KELVIN_RNL) ** 4 + (tmin_c + KELVIN_RNL) ** 4) / 2.0
    return STEFAN_BOLTZMANN * tk4 * (0.34 - 0.14 * math.sqrt(ea_kpa)) * (1.35 * ratio - 0.35)


# ----------------------------------------------------------------- chapter 4: ET0

@dataclass
class ET0Trace:
    """Every intermediate of one daily ET0 computation, full precision."""

    et0_mm: float
    tmean_c: float
    delta_kpa_c: float
    pressure_kpa: float
    pressure_source: str
    gamma_kpa_c: float
    u2_ms: float
    es_kpa: float
    ea_kpa: float
    ea_method: str
    vpd_kpa: float
    doy: int
    ra: float
    rso: float
    rs: float
    rns: float
    rnl: float
    rn: float
    g: float
    radiation_term_mm: float
    aerodynamic_term_mm: float
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def et0_penman_monteith(
    *,
    tmax_c: float,
    tmin_c: float,
    u_z_ms: float,
    z_wind_m: float,
    rs_mj: float,
    lat_deg: float,
    doy: int,
    elevation_m: float,
    tdew_c: float | None = None,
    rh_max_pct: float | None = None,
    rh_min_pct: float | None = None,
    pressure_kpa: float | None = None,
    g_mj: float = 0.0,
    ea_preference: tuple[str, ...] = ("rh_extremes", "dewpoint", "rh_max"),
) -> ET0Trace:
    """Eq. 6, daily. G = 0 for daily steps (eq. 42).

    ``ea_preference`` orders the humidity methods. FAO-56 ranks dewpoint first *when it is
    measured*; Open-Meteo's daily dew point is a mean of model hours, so the paired RH extremes
    (eq. 17) are preferred by default. Both are recorded in the trace.
    """
    flags: list[str] = []
    _check_inputs(tmax_c, tmin_c, u_z_ms, rs_mj, lat_deg, doy, rh_max_pct, rh_min_pct)
    tmean = (tmax_c + tmin_c) / 2.0
    delta = slope_svp(tmean)  # Example 18 evaluates Delta at Tmean
    if pressure_kpa is not None:
        if not 40.0 <= pressure_kpa <= 110.0:
            raise InputError("pressure_units", f"pressure {pressure_kpa} not in kPa range 40-110 (hPa given?)")
        p, p_src = pressure_kpa, "provided"
    else:
        p, p_src = atmospheric_pressure(elevation_m), "eq7_elevation"
    gamma = psychrometric_constant(p)
    u2 = wind_2m(u_z_ms, z_wind_m) if abs(z_wind_m - 2.0) > 1e-9 else u_z_ms
    if u2 < 0.5:
        flags.append("u2_below_0.5_clamped")  # FAO-56 ch.4 note: u2 >= 0.5 m/s for ET0 equation
        u2 = 0.5
    es = mean_sat_vapour_pressure(tmax_c, tmin_c)
    ea, method = None, None
    for m in ea_preference:
        if m == "dewpoint" and tdew_c is not None:
            ea, method = ea_from_dewpoint(tdew_c), "eq14_dewpoint"
        elif m == "rh_extremes" and rh_max_pct is not None and rh_min_pct is not None:
            ea, method = ea_from_rh_extremes(tmax_c, tmin_c, rh_max_pct, rh_min_pct), "eq17_rh_extremes"
        elif m == "rh_max" and rh_max_pct is not None:
            ea, method = ea_from_rh_max(tmin_c, rh_max_pct), "eq18_rh_max"
        if ea is not None:
            break
    if ea is None:
        raise InputError("humidity_missing", "no usable humidity input (dew point or RH)")
    if ea > es * 1.05:
        flags.append("ea_exceeds_es")
    ea = min(ea, es)
    ra = extraterrestrial_radiation(lat_deg, doy)
    rso = clear_sky_radiation(ra, elevation_m)
    if rs_mj > rso * 1.1:
        flags.append("rs_exceeds_clear_sky")
    if rs_mj < RS_RSO_MIN * rso:
        flags.append("rs_rso_below_0.3_limited")  # heavy overcast; cloud factor held at 0.055 (ASCE-EWRI 2005)
    rns = net_shortwave(rs_mj)
    rnl = net_longwave(tmax_c, tmin_c, ea, rs_mj, rso)
    rn = rns - rnl
    denom = delta + gamma * (1.0 + 0.34 * u2)
    rad = 0.408 * delta * (rn - g_mj) / denom
    aero = gamma * (900.0 / (tmean + KELVIN_PM)) * u2 * (es - ea) / denom
    et0 = rad + aero
    if et0 < 0:
        flags.append("negative_et0_set_to_zero")
        et0 = 0.0
    return ET0Trace(
        et0_mm=et0, tmean_c=tmean, delta_kpa_c=delta, pressure_kpa=p, pressure_source=p_src, gamma_kpa_c=gamma,
        u2_ms=u2, es_kpa=es, ea_kpa=ea, ea_method=method, vpd_kpa=es - ea, doy=doy, ra=ra, rso=rso, rs=rs_mj,
        rns=rns, rnl=rnl, rn=rn, g=g_mj, radiation_term_mm=rad, aerodynamic_term_mm=aero, flags=flags,
    )


def _check_inputs(tmax, tmin, u, rs, lat, doy, rhmax, rhmin) -> None:
    vals = [tmax, tmin, u, rs, lat]
    if any(v is None or not math.isfinite(v) for v in vals):
        raise InputError("missing", "missing or non-finite meteorological input")
    if tmax < tmin:
        raise InputError("tmax_lt_tmin", "Tmax is lower than Tmin")
    if not (-60 <= tmin <= 60 and -60 <= tmax <= 60):
        raise InputError("temperature_range", "temperature outside -60..60 degC (Kelvin or Fahrenheit given?)")
    if u < 0 or u > 60:
        raise InputError("wind_range", "wind speed outside 0..60 m/s (km/h given?)")
    if rs < 0 or rs > 45:
        raise InputError("radiation_units", "daily shortwave outside 0..45 MJ/m2 (W/m2 or Wh/m2 given?)")
    if not -90 <= lat <= 90:
        raise InputError("latitude", "latitude out of range")
    if not 1 <= doy <= 366:
        raise InputError("doy", "day of year out of range")
    for rh in (rhmax, rhmin):
        if rh is not None and not 0 <= rh <= 100:
            raise InputError("rh_range", "relative humidity outside 0..100 %")
    if rhmax is not None and rhmin is not None:
        if rhmax < rhmin:
            raise InputError("rh_order", "RHmax lower than RHmin")
        if rhmax <= 1.0 and rhmin <= 1.0 and rhmax > 0:
            raise InputError("rh_fraction", "RH looks like a fraction; convert to percent explicitly")
