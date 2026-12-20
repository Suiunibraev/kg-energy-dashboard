"""Bring daily grid-cell weather to the field's height (ECMWF tiles only; Open-Meteo corrects its own).

Why: an ECMWF 0.25 deg cell's surface is the model orography, often hundreds of metres above an irrigated
valley (Bishkek's cell is ~1203 m, the town ~770 m). Without a correction, valley temperatures come out
1-3 K too cold and ET0 too low (fresh-thread review of PR #29, finding F1).

Variables (dz = field height - grid height, m):
  temperature   T_f = T_g - GAMMA * dz, GAMMA = 6.5 K/km, the standard-atmosphere lapse rate, as used for
                the terrain adjustment of NLDAS forcing (Cosgrove et al. 2003, doi:10.1029/2002JD003118;
                https://ldas.gsfc.nasa.gov/nldas/v2/forcing). Open-Meteo applies ~0.7 K/100 m to a 90 m DEM.
                Applied to Tmax and Tmin.
  pressure      hypsometric: p_f = p_g * exp(-g dz / (R_d * T_v)), T_v = mean of the grid and field daily
                mean temperatures in K (virtual-temperature correction neglected: < 0.3 % here).
  humidity      relative humidity held constant: ea_f = ea_g * es_f / es_g with es = (e(Tmax)+e(Tmin))/2
                (FAO-56 eq. 12, 14); dew point from ea_f by inverting eq. 11. RHmax/RHmin are unchanged.
                (Holding RH constant is DALA's choice; the NLDAS pages read confirm that specific humidity is
                adjusted but not how.)
  wind, Rs      unchanged (no terrain model for them here).
Limits: a fixed lapse rate is wrong under valley temperature inversions (common on clear winter nights in
Kyrgyz basins), where the correction warms a valley that is in fact colder. Corrections over more than
300 m are flagged.
"""

from __future__ import annotations

import math

GAMMA_K_PER_M = 0.0065
G = 9.80665
RD = 287.05
LARGE_DZ_M = 300.0


def _es(t: float) -> float:  # FAO-56 eq. 11
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def _td_from_ea(ea: float) -> float:  # inverse of eq. 11
    x = math.log(ea / 0.6108)
    return 237.3 * x / (17.27 - x)


def adjust_day(day, dz: float) -> None:
    """Adjust a weather.WeatherDay in place from grid height to grid height + dz. Missing stays missing."""
    tmax_g, tmin_g = day.tmax, day.tmin
    dt = -GAMMA_K_PER_M * dz
    if tmax_g is not None:
        day.tmax = tmax_g + dt
    if tmin_g is not None:
        day.tmin = tmin_g + dt
    if day.pressure_kpa is not None and tmax_g is not None and tmin_g is not None:
        tv = (tmax_g + tmin_g) / 2 + dt / 2 + 273.15
        day.pressure_kpa = day.pressure_kpa * math.exp(-G * dz / (RD * tv))
    if day.tdew is not None and tmax_g is not None and tmin_g is not None:
        es_g = (_es(tmax_g) + _es(tmin_g)) / 2
        es_f = (_es(day.tmax) + _es(day.tmin)) / 2
        day.tdew = _td_from_ea(_es(day.tdew) * es_f / es_g)
