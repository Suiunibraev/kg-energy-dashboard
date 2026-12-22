"""Daily weather records from Open-Meteo responses, independent FAO-56 ET0, and comparison with
the provider's own ET0.

Each day carries a ``kind``: ``reanalysis`` (ERA5 archive), ``model_past`` (forecast API past
days: model analyses, not station observations), ``today_partial`` (the current local day mixes
analysis and forecast), ``forecast``. A missing value stays missing (None); nothing is backfilled.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import asdict, dataclass, field

from . import fao56
from .providers.openmeteo import WIND_HEIGHT_M

WEATHER_SCHEMA = "dala.weather.v1"


@dataclass
class WeatherDay:
    date: str
    kind: str
    tmax: float | None
    tmin: float | None
    rh_max: float | None
    rh_min: float | None
    tdew: float | None
    pressure_kpa: float | None
    wind10: float | None
    rs_mj: float | None
    rain_liquid_mm: float | None
    snow_we_mm: float | None
    snow_cm: float | None
    precip_mm: float | None
    et0_provider_mm: float | None
    et0_mm: float | None = None
    u2_ms: float | None = None  # wind at 2 m from wind10 (eq. 47), converted once here; unclamped
    et0_flags: list[str] = field(default_factory=list)
    et0_error: str | None = None
    run: str | None = None  # ECMWF only: model run (YYYYMMDDHH, UTC) the day came from
    lead_start_h: int | None = None  # ECMWF only: forecast lead (h) at the start of the local day
    precip_resolution_mm: float | None = None  # ECMWF only: packing uncertainty of the day's precipitation

    def to_dict(self) -> dict:
        return asdict(self)


def _get(d: dict, k: str, i: int):
    arr = d.get(k)
    if arr is None or i >= len(arr):
        return None
    v = arr[i]
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)


def parse_daily(resp: dict, *, source: str, today: str | None = None) -> tuple[list[WeatherDay], dict]:
    """``source`` = 'archive' or 'forecast'. ``today`` = current Asia/Bishkek date (YYYY-MM-DD)."""
    units = resp.get("daily_units", {})
    expect = {"temperature_2m_max": "°C", "wind_speed_10m_mean": "m/s", "shortwave_radiation_sum": "MJ/m²",
              "surface_pressure_mean": "hPa", "rain_sum": "mm", "snowfall_sum": "cm", "precipitation_sum": "mm",
              "relative_humidity_2m_max": "%"}
    for k, u in expect.items():
        if k in units and units[k] != u:
            raise fao56.InputError("units_changed", f"provider unit for {k} is {units[k]!r}, expected {u!r}")
    if resp.get("timezone") not in (None, "Asia/Bishkek"):
        raise fao56.InputError("timezone", "weather must be aligned to Asia/Bishkek local days")
    d = resp.get("daily", {})
    days = []
    for i, date in enumerate(d.get("time", [])):
        if source == "archive":
            kind = "reanalysis"
        elif today is None or date < today:
            kind = "model_past"
        elif date == today:
            kind = "today_partial"
        else:
            kind = "forecast"
        rain = _get(d, "rain_sum", i)
        showers = _get(d, "showers_sum", i)
        precip = _get(d, "precipitation_sum", i)
        liquid = None if rain is None else rain + (showers or 0.0)
        # precipitation_sum = rain + showers + snowfall water equivalent (Open-Meteo docs), so the
        # snow water equivalent is the remainder; no snow density assumption is needed.
        snow_we = None if precip is None or liquid is None else max(0.0, precip - liquid)
        p_hpa = _get(d, "surface_pressure_mean", i)
        days.append(WeatherDay(
            date=date, kind=kind, tmax=_get(d, "temperature_2m_max", i), tmin=_get(d, "temperature_2m_min", i),
            rh_max=_get(d, "relative_humidity_2m_max", i), rh_min=_get(d, "relative_humidity_2m_min", i),
            tdew=_get(d, "dew_point_2m_mean", i), pressure_kpa=None if p_hpa is None else fao56.hpa_to_kpa(p_hpa),
            wind10=_get(d, "wind_speed_10m_mean", i), rs_mj=_get(d, "shortwave_radiation_sum", i),
            rain_liquid_mm=liquid, snow_we_mm=snow_we, snow_cm=_get(d, "snowfall_sum", i), precip_mm=precip,
            et0_provider_mm=_get(d, "et0_fao_evapotranspiration", i),
        ))
    meta = {
        "gridLatitude": resp.get("latitude"), "gridLongitude": resp.get("longitude"),
        "gridElevationM": resp.get("elevation"), "timezone": resp.get("timezone"),
        "utcOffsetSeconds": resp.get("utc_offset_seconds"), "units": units,
    }
    return days, meta


def compute_et0(days: list[WeatherDay], lat: float, elevation_m: float,
                ea_preference: tuple[str, ...] = ("rh_extremes", "dewpoint", "rh_max")) -> None:
    """Fill ``et0_mm`` with the independent FAO-56 daily computation (in place)."""
    for day in days:
        day.u2_ms = fao56.wind_2m(day.wind10, WIND_HEIGHT_M) if day.wind10 is not None else None
        try:
            doy = dt.date.fromisoformat(day.date).timetuple().tm_yday
            tr = fao56.et0_penman_monteith(
                tmax_c=day.tmax, tmin_c=day.tmin, u_z_ms=day.wind10, z_wind_m=WIND_HEIGHT_M, rs_mj=day.rs_mj,
                lat_deg=lat, doy=doy, elevation_m=elevation_m, tdew_c=day.tdew, rh_max_pct=day.rh_max,
                rh_min_pct=day.rh_min, pressure_kpa=day.pressure_kpa, ea_preference=ea_preference,
            )
            day.et0_mm = tr.et0_mm
            day.et0_flags = tr.flags
        except (fao56.InputError, TypeError) as e:
            day.et0_mm = None
            day.et0_error = getattr(e, "code", "missing")


def compare_et0(days: list[WeatherDay]) -> dict:
    """Matched-day comparison of the independent ET0 with the provider's ET0. Never summed."""
    pairs = [(d.et0_mm, d.et0_provider_mm) for d in days if d.et0_mm is not None and d.et0_provider_mm is not None]
    if not pairs:
        return {"n": 0}
    diffs = [a - b for a, b in pairs]
    n = len(pairs)
    return {
        "n": n, "meanDifferenceMm": sum(diffs) / n, "meanAbsDifferenceMm": sum(abs(x) for x in diffs) / n,
        "maxAbsDifferenceMm": max(abs(x) for x in diffs),
        "note": "Provider ET0 is computed from hourly model data; this engine uses daily aggregates (FAO-56 daily "
                "method, G = 0, Rs/Rso from daily sums). Differences of a few tenths of a mm/day are expected.",
    }
