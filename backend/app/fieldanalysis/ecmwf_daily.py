"""Daily weather for Asia/Bishkek local days from ECMWF IFS open-data forecast steps.

Pure functions, no network and no GRIB decoding: the ingest script (``scripts/weather/ecmwf_ingest.py``)
decodes the fields and calls these; the backend only reads the stored daily tiles.

Source: ECMWF IFS HRES open data, 0.25 deg regular lat/lon grid, licence CC BY 4.0
(https://www.ecmwf.int/en/forecasts/datasets/open-data). One 12 UTC run is used per day.

Time windows
------------
A local day L in Asia/Bishkek (UTC+6, no daylight saving) is the UTC interval
[L-1 18:00, L 18:00). For a run issued at 12:00 UTC on day D-1 the window of local day D + k
starts at lead ``a = 6 + 24 k`` hours and ends at ``a + 24``. Open-data steps are every 3 h to
144 h and every 6 h from 150 h, and every window boundary (6, 30, ..., 198) is on that grid.

Daily values (variables as in ``weather.WeatherDay``)
------------------------------------------------------
* precipitation, snowfall, solar radiation: the fields are accumulated from the start of the run,
  so the day's amount is ``acc(a + 24) - acc(a)``. tp and sf are metres of water (x 1000 -> mm);
  ssrd is J m-2 (/ 1e6 -> MJ m-2). Snow water equivalent is capped at total precipitation (sf is
  part of tp; separate GRIB packing can put sf a fraction of a millimetre above tp), and liquid =
  total - snow. Without a total, snow is reported missing too.
* Tmax / Tmin: ``mx2t3`` / ``mn2t3`` are the extremes over the 3 h before each step up to 144 h,
  ``mx2t6`` / ``mn2t6`` over the 6 h before each later step. Taking every step in (a, a + 24]
  covers the window exactly once.
* dew point, surface pressure, 10 m wind speed: time means of instantaneous values at the steps
  in [a, a + 24], by the trapezoidal rule (weights follow the 3 h / 6 h spacing).
* RH max / min: extremes of RH = 100 e(Td) / e(T) (FAO-56 eq. 11) over the same instants. With
  3-hourly (6-hourly after 144 h) samples they understate the true daily range, so the ET0 for
  this source uses the mean dew point first (FAO-56 eq. 14).

GRIB packing limits resolution: tp is often packed in 12 bits, so its step is 2^-12 m = 0.24 mm
when a run's largest total is large (seen on the 2026-12-13 12 UTC run). A day's amount is a difference of two packed
values, so it is uncertain by up to the sum of both steps (``resolution`` in each stored day).
A negative difference no larger than that sum is packing noise and becomes 0; a larger one is
treated as missing, never as zero rain. Without packing information ``NEG_TOL`` is the tolerance.
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Callable

import numpy as np

STORE_SCHEMA = "dala.ecmwf-daily.v1"
GRID_STEP = 0.25
UTC_OFFSET_H = 6  # Asia/Bishkek, UTC+6 all year
RUN_HOUR_UTC = 12
FIRST_LEAD_H = 24 - UTC_OFFSET_H - RUN_HOUR_UTC  # = 6: lead of the first full local day
NEG_TOL = {"precip_mm": 0.05, "snow_we_mm": 0.05, "rs_mj": 0.05}

ACCUMULATED = ("tp", "sf", "ssrd")
INSTANT = ("2t", "2d", "10u", "10v", "sp")
EXTREME3 = ("mx2t3", "mn2t3")
EXTREME6 = ("mx2t6", "mn2t6")
VARS = ("tmax", "tmin", "rh_max", "rh_min", "tdew", "pressure_kpa", "wind10", "rs_mj", "rain_liquid_mm",
        "snow_we_mm", "precip_mm")

FieldGetter = Callable[[str, int], "np.ndarray | None"]
QuantumGetter = Callable[[str, int], "float | None"]  # packing step of a field, in its own units


def is_open_data_step(step: int) -> bool:
    return (0 <= step <= 144 and step % 3 == 0) or (144 < step <= 360 and step % 6 == 0)


def steps_between(a: int, b: int) -> list[int]:
    """Open-data steps s with a <= s <= b."""
    return [s for s in range(a, b + 1) if is_open_data_step(s)]


def window_lead(run_time: dt.datetime, local_date: dt.date) -> int:
    """Lead (h) at which ``local_date``'s window starts for a run issued at ``run_time`` (UTC)."""
    if run_time.tzinfo is None:
        raise ValueError("run_time must be timezone-aware (UTC)")
    start = dt.datetime.combine(local_date, dt.time(0), tzinfo=dt.timezone.utc) - dt.timedelta(hours=UTC_OFFSET_H)
    lead = (start - run_time).total_seconds() / 3600.0
    if lead != int(lead):
        raise ValueError("window start is not on a whole hour")
    return int(lead)


def local_dates(run_time: dt.datetime, n_days: int) -> list[tuple[dt.date, int]]:
    """The first ``n_days`` local days that a run covers completely, with each window's start lead."""
    first = (run_time + dt.timedelta(hours=UTC_OFFSET_H)).date() + dt.timedelta(days=1)
    out = []
    for k in range(n_days):
        d = first + dt.timedelta(days=k)
        a = window_lead(run_time, d)
        if a < 0 or not is_open_data_step(a) or not is_open_data_step(a + 24):
            raise ValueError(f"window for {d} (lead {a}) is not on the open-data step grid")
        out.append((d, a))
    return out


def required_fields(a: int) -> list[tuple[str, int]]:
    """(param, step) pairs needed for the window starting at lead ``a``."""
    need: list[tuple[str, int]] = []
    for s in (a, a + 24):
        need += [(p, s) for p in ACCUMULATED if s > 0]
    for s in steps_between(a, a + 24):
        need += [(p, s) for p in INSTANT]
    for s in steps_between(a + 1, a + 24):
        need += [(p, s) for p in (EXTREME3 if s <= 144 else EXTREME6)]
    return list(dict.fromkeys(need))


def sat_vp(t_c: np.ndarray) -> np.ndarray:
    """FAO-56 eq. 11, kPa."""
    return 0.6108 * np.exp(17.27 * t_c / (t_c + 237.3))


def trapezoid_weights(steps: list[int]) -> np.ndarray:
    """Weights that give the trapezoidal time mean of samples at ``steps`` (hours)."""
    s = np.asarray(steps, dtype=float)
    w = np.zeros_like(s)
    dts = np.diff(s)
    w[:-1] += dts / 2.0
    w[1:] += dts / 2.0
    return w / (s[-1] - s[0])


def resolution(quantum: QuantumGetter | None, p: str, a: int, scale: float) -> float | None:
    """Uncertainty from packing of a day's accumulated amount: sum of both fields' packing steps."""
    if quantum is None:
        return None
    qs = [quantum(p, s) for s in (a, a + 24) if s > 0]
    return None if any(q is None for q in qs) else sum(qs) * scale


def _diff(get: FieldGetter, p: str, a: int, scale: float, tol: float) -> np.ndarray | None:
    end = get(p, a + 24)
    start = 0.0 if a == 0 else get(p, a)
    if end is None or start is None:
        return None
    v = (np.asarray(end, dtype=float) - np.asarray(start, dtype=float)) * scale
    v = np.where((v < 0) & (v >= -tol), 0.0, v)
    return np.where(v < -tol, np.nan, v)


def aggregate_window(get: FieldGetter, a: int, shape: tuple[int, ...], quantum: QuantumGetter | None = None) -> dict[str, np.ndarray]:
    """Daily values for the window [a, a + 24] h. Arrays of ``shape``; NaN = missing."""
    nan = np.full(shape, np.nan)
    out: dict[str, np.ndarray] = {}

    def tol(p, scale, var):
        r = resolution(quantum, p, a, scale)
        return NEG_TOL[var] if r is None else max(r, NEG_TOL[var])

    precip = _diff(get, "tp", a, 1000.0, tol("tp", 1000.0, "precip_mm"))
    snow = _diff(get, "sf", a, 1000.0, tol("sf", 1000.0, "snow_we_mm"))
    rs = _diff(get, "ssrd", a, 1e-6, tol("ssrd", 1e-6, "rs_mj"))
    out["precip_mm"] = nan.copy() if precip is None else precip
    out["rs_mj"] = nan.copy() if rs is None else rs
    if precip is None or snow is None:
        out["snow_we_mm"] = nan.copy()
        out["rain_liquid_mm"] = nan.copy()
    else:
        # tp and sf are packed separately, so sf can exceed tp by a packing step; snow is part of tp.
        out["snow_we_mm"] = np.minimum(snow, precip)
        out["rain_liquid_mm"] = precip - out["snow_we_mm"]

    ext_steps = steps_between(a + 1, a + 24)
    mx = [get("mx2t3" if s <= 144 else "mx2t6", s) for s in ext_steps]
    mn = [get("mn2t3" if s <= 144 else "mn2t6", s) for s in ext_steps]
    out["tmax"] = nan.copy() if any(x is None for x in mx) else np.max(np.stack(mx), axis=0) - 273.15
    out["tmin"] = nan.copy() if any(x is None for x in mn) else np.min(np.stack(mn), axis=0) - 273.15

    inst = steps_between(a, a + 24)
    w = trapezoid_weights(inst)

    def series(p):
        xs = [get(p, s) for s in inst]
        return None if any(x is None for x in xs) else np.stack([np.asarray(x, dtype=float) for x in xs])

    t, td, u, v, sp = (series(p) for p in INSTANT)
    wmean = lambda arr: np.tensordot(w, arr, axes=1)  # noqa: E731
    out["tdew"] = nan.copy() if td is None else wmean(td) - 273.15
    out["pressure_kpa"] = nan.copy() if sp is None else wmean(sp) / 1000.0
    out["wind10"] = nan.copy() if u is None or v is None else wmean(np.hypot(u, v))
    if t is None or td is None:
        out["rh_max"] = nan.copy()
        out["rh_min"] = nan.copy()
    else:
        rh = np.minimum(100.0 * sat_vp(td - 273.15) / sat_vp(t - 273.15), 100.0)
        out["rh_max"] = np.max(rh, axis=0)
        out["rh_min"] = np.min(rh, axis=0)
    return out


# ---------------------------------------------------------------- tiles (storage, read by the backend)

def tile_origin(lat: float, lon: float) -> tuple[int, int]:
    """South-west corner (whole degrees) of the 1 x 1 degree tile holding the nearest grid point."""
    glat, glon = nearest_grid(lat, lon)
    return math.floor(glat + 1e-9), math.floor(glon + 1e-9)


def nearest_grid(lat: float, lon: float) -> tuple[float, float]:
    return round(lat / GRID_STEP) * GRID_STEP, round(lon / GRID_STEP) * GRID_STEP


def tile_name(lat0: int, lon0: int) -> str:
    """e.g. ``n42e074``. Letters, digits only: GitHub renames release assets with other characters."""
    return f"{'n' if lat0 >= 0 else 's'}{abs(lat0):02d}{'e' if lon0 >= 0 else 'w'}{abs(lon0):03d}"


TILE_FILE_RE = r"[ns][0-9]{2}[ew][0-9]{3}-[0-9]{10}\.json"  # <tile>-<run YYYYMMDDHH>.json


def tile_file_ok(fname: str, lat0: int, lon0: int) -> bool:
    import re

    return bool(re.fullmatch(TILE_FILE_RE, fname)) and fname.startswith(tile_name(lat0, lon0) + "-")


def tile_index(lat0: int, lon0: int, glat: float, glon: float) -> int:
    """Index of grid point (glat, glon) in a tile's row-major (lat ascending, lon ascending) points."""
    n = int(round(1 / GRID_STEP))
    j = int(round((glat - lat0) / GRID_STEP))
    i = int(round((glon - lon0) / GRID_STEP))
    if not (0 <= j < n and 0 <= i < n):
        raise ValueError("point is not in this tile")
    return j * n + i


def _num(x) -> float | None:
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) else x


def point_days(tile: dict, glat: float, glon: float) -> list[dict]:
    """Daily records for one grid point from a stored tile (missing -> None, never 0)."""
    if tile.get("schema") != STORE_SCHEMA:
        raise ValueError(f"unexpected tile schema {tile.get('schema')!r}")
    k = tile_index(tile["lat0"], tile["lon0"], glat, glon)
    out = []
    for d in tile["days"]:
        rec = {"date": d["date"], "run": d["run"], "leadStartH": d["leadStartH"],
               "precipResolutionMm": _num((d.get("resolution") or {}).get("precip_mm"))}
        for var in VARS:
            arr = d["values"].get(var)
            rec[var] = None if arr is None else _num(arr[k])
        out.append(rec)
    return out
