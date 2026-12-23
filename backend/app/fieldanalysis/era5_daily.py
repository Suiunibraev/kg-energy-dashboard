"""Daily precipitation and ET0 for local days (fixed UTC+6) from hourly ERA5, for the past-years baseline.

Pure functions, no network. The builder (``scripts/weather/era5_baseline.py``, run in GitHub Actions)
downloads one hourly series per grid point from the Copernicus Climate Data Store and calls these; the
backend only reads the stored tiles and forms the 30-day windows (``windows``).

Source: ERA5 hourly time-series on single levels (dataset ``reanalysis-era5-single-levels-timeseries``,
Copernicus Climate Change Service, licence CC BY 4.0), 0.25 deg grid, nearest grid point.
Hersbach et al. (2020), The ERA5 global reanalysis, QJRMS 146, 1999-2049, doi:10.1002/qj.3803.

Why this exists
---------------
The dry-period notice compares the last 30 days with the same calendar window in each past year.
Both sides must use one definition of ET0 (``drought.py``). The current window uses ECMWF IFS values
with DALA's own FAO-56 ET0, so the baseline is computed here with the same function
(``weather.compute_et0``, dew point first) and the same local-day aggregation as ``ecmwf_daily``.

Local days
----------
Local day L is the UTC interval [L-1 18:00, L 18:00): UTC+6, Asia/Bishkek's offset since 2005 and the one
the current window uses. (Asia/Bishkek itself was UTC+5 in some winters from 1991 to 2005; the baseline keeps
one fixed offset so every year's day is the same 24 UTC hours.)

* precipitation (``tp``, m) and solar radiation (``ssrd``, J m-2) are hourly accumulations; the value
  at valid time T covers the hour ending at T (ERA5 convention for hourly data on the CDS). The day is
  the sum of the 24 values valid at L-1 19:00 ... L 18:00.
* temperature (``t2m``), dew point (``d2m``), surface pressure (``sp``) and 10 m wind (``u10``,
  ``v10``) are instantaneous. The 25 values valid at L-1 18:00 ... L 18:00 give Tmax and Tmin
  (sample extremes) and trapezoidal time means of dew point, pressure and wind speed.

A day with any of those hours missing is missing (``None``), never zero. ERA5's documented spurious winds count
as missing (``without_spurious_wind``).

Known differences from the current-window values (``ecmwf_daily``), recorded in docs/MATHEMATICS.md:
ERA5 is a reanalysis and IFS HRES a forecast, at different model versions; ERA5 Tmax/Tmin are extremes
of hourly samples while IFS uses the period extremes ``mx2t3``/``mn2t3``, so ERA5 daily ranges are
slightly narrower. Both are model values for a 0.25 deg grid cell, not station observations.

Grid height
-----------
Used only for clear-sky radiation (FAO-56 eq. 37); the daily pressure comes from ``sp``. It is
estimated from the point's mean surface pressure by inverting FAO-56 eq. 7.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import math

from . import fao56, weather as wx

BASELINE_SCHEMA = "dala.era5-baseline.v1"
DATASET = "reanalysis-era5-single-levels-timeseries"
UTC_OFFSET_H = 6
FIRST_YEAR = 1991
# CDS variable names requested, and the short names their columns may carry in the CSV.
VARIABLES = {
    "2m_temperature": "t2m",
    "2m_dewpoint_temperature": "d2m",
    "10m_u_component_of_wind": "u10",
    "10m_v_component_of_wind": "v10",
    "surface_pressure": "sp",
    "total_precipitation": "tp",
    "surface_solar_radiation_downwards": "ssrd",
}
SHORT = tuple(VARIABLES.values())
TIME_COLUMNS = ("valid_time", "time", "date")
# Plausible ranges in the expected units; a value outside one means the units or the columns are not
# what this module assumes, and the whole series is refused rather than converted wrongly.
RANGES = {
    "t2m": (170.0, 340.0), "d2m": (150.0, 330.0),
    "u10": (-400.0, 400.0), "v10": (-400.0, 400.0),  # ERA5 holds spurious winds up to ~300 m/s (below)
    # Accumulations come from 16-bit packed fields, so a true zero can read as a tiny negative number (the whole
    # night side of the globe is ssrd = about -1.2 J m-2 at 2011-12-16 21 UTC). One packing step of the range is
    # allowed below zero: 76 J m-2, which is 0.002 MJ a day, and 0.0015 mm of rain.
    "sp": (30_000.0, 110_000.0), "tp": (-0.1 / 65536, 0.1), "ssrd": (-5.0e6 / 65536, 5.0e6),
}
# Spurious 10 m winds: a documented ERA5 error. The analysis becomes unstable towards the end of an assimilation
# window (09 or 21 UTC) at a few places, one of them 43.1 N 74.6 E, next to Bishkek; the next hour is normal again.
# ECMWF replaces winds whose component exceeds 50 m/s from 19 February 2020 on and lists the earlier cases:
# https://confluence.ecmwf.int/spaces/CKB/pages/140382814/ERA5+large+10m+winds
# Such a wind is treated as missing, so that day has no ET0. It is not replaced by an estimate.
WIND_COMPONENT_MAX = 50.0  # m/s, ECMWF's own limit
# Around a listed case the points nearby carry too much wind as well, below that limit. In ERA5 fields of these five
# evenings (all the listed cases that reach the tile area) the excess is large within 19-21 UTC and gone at 22 UTC. At
# 18 UTC it is at most a few m/s and counts 1/48 of a daily mean, so the hour is kept and only one local day is lost.
SPURIOUS_WIND_EVENINGS = frozenset({dt.date(1992, 11, 23), dt.date(1993, 7, 5), dt.date(2009, 12, 18),
                                    dt.date(2011, 12, 24), dt.date(2016, 11, 28)})
SPURIOUS_WIND_HOURS_UTC = range(19, 22)
MAX_WINDS_OVER_LIMIT = 24  # hours in one series; more means wrong units, and the series is refused
# Daily plausibility of the converted series (review of 92523a1, M1). The per-hour ranges above cannot tell
# J m-2 per hour from a mean flux in W m-2, nor hourly from run-accumulated precipitation, so the daily
# values are checked against physics and climate as well; a series that fails is refused, never published.
RS_MAX_FRACTION_OF_RSO = 1.1          # Rs <= 1.1 Rso (FAO-56 eq. 37 at the grid height), except on a few days:
RS_OVER_RSO_MAX_SHARE = 0.01          # in ERA5 a few late-winter days reach about 1.11 (docs/MATHEMATICS.md §15.12)
RS_MAX_FRACTION_OF_RA = 1.0           # any day: no more than arrives at the top of the atmosphere
RS_RA_MEAN_RANGE = (0.3, 0.85)        # mean Rs/Ra over the complete days (FAO-56: Rs/Ra 0.25..0.75 plus slack)
RS_RA_MIN_DAYS = 30
ANNUAL_P_RANGE_MM = (10.0, 3000.0)    # driest cell checked 38 mm (39.0 N 80.75 E, ERA5 1991-2025)
ANNUAL_P_MIN_DAYS = 365
MISSING_DAYS_MAX_SHARE = 0.01         # of a year or more: a cut-off download must not become a finished tile
SOURCE = {
    "name": "ERA5 hourly time-series on single levels (Copernicus Climate Data Store), daily values by DALA",
    "url": "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels-timeseries",
    "licence": "CC BY 4.0",
    "licenceUrl": "https://creativecommons.org/licenses/by/4.0/",
    "citation": "Hersbach, H. et al. (2020): The ERA5 global reanalysis. Q. J. R. Meteorol. Soc. 146, 1999-2049, "
                "https://doi.org/10.1002/qj.3803",
    "attribution": "Generated using Copernicus Climate Change Service information (ERA5); modified by DALA "
                   "(local-day sums and FAO-56 ET0). Neither the European Commission nor ECMWF is responsible "
                   "for any use that may be made of the Copernicus information or data it contains.",
}


class SeriesError(ValueError):
    """The downloaded series is not in the expected form; nothing is computed from it."""


def _parse_time(s: str) -> dt.datetime:
    s = s.strip().replace(" ", "T").removesuffix("Z").removesuffix("+00:00")
    t = dt.datetime.fromisoformat(s)
    if t.tzinfo is not None:
        t = t.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return t


def parse_csv(text: str) -> tuple[dict[dt.datetime, dict[str, float | None]], dict]:
    """Hourly rows keyed by UTC valid time (naive). Returns (rows, info) with the point's coordinates if the
    file gives them. Refuses a file without a time column or any of ``SHORT``, or with a value out of range."""
    reader = csv.DictReader(io.StringIO(text))
    cols = {c.strip().lower(): c for c in (reader.fieldnames or [])}
    tcol = next((cols[c] for c in TIME_COLUMNS if c in cols), None)
    if tcol is None:
        raise SeriesError(f"no time column in {sorted(cols)}")
    vcols = {}
    for long, short in VARIABLES.items():
        c = cols.get(short) or cols.get(long)
        if c is None:
            raise SeriesError(f"column {short} missing; columns: {sorted(cols)}")
        vcols[short] = c
    rows: dict[dt.datetime, dict[str, float | None]] = {}
    lats, lons = set(), set()
    first_bad, bad = "", {}  # every value out of range is counted, so one refused run shows all there is to look at
    for r in reader:
        t = _parse_time(r[tcol])
        vals: dict[str, float | None] = {}
        for short, c in vcols.items():
            raw = (r.get(c) or "").strip()
            v = None if raw in ("", "nan", "NaN") else float(raw)
            if v is not None:
                lo, hi = RANGES[short]
                if not lo <= v <= hi:
                    first_bad = first_bad or f"{short}={v} at {t.isoformat()} outside {lo:.7g}..{hi:.7g} (units?)"
                    n, least, most = bad.get(short, (0, v, v))
                    bad[short] = (n + 1, min(least, v), max(most, v))
                if short in ("tp", "ssrd"):
                    v = max(v, 0.0)  # tiny negative accumulations are numerical noise (range above)
            vals[short] = v
        rows[t] = vals
        for key, acc in (("latitude", lats), ("longitude", lons)):
            if key in cols and (r.get(cols[key]) or "").strip():
                acc.add(round(float(r[cols[key]]), 4))
    if bad:
        raise SeriesError(first_bad + "; all out of range: "
                          + ", ".join(f"{k} {n} h ({a:.4g} to {b:.4g})" for k, (n, a, b) in bad.items()))
    info = {}
    if len(lats) == 1 and len(lons) == 1:
        info = {"latitude": lats.pop(), "longitude": lons.pop()}
    elif lats or lons:
        raise SeriesError("more than one location in one series")
    return rows, info


def without_spurious_wind(rows: dict[dt.datetime, dict[str, float | None]]
                          ) -> tuple[dict[dt.datetime, dict[str, float | None]], int, float]:
    """Rows with ERA5's documented spurious winds set to missing, how many hours that were, and the highest speed kept."""
    out, removed, over, top = {}, 0, 0, 0.0
    for t, r in rows.items():
        u, v = r.get("u10"), r.get("v10")
        if u is not None and v is not None:
            too_high = max(abs(u), abs(v)) > WIND_COMPONENT_MAX
            over += too_high
            if too_high or (t.date() in SPURIOUS_WIND_EVENINGS and t.hour in SPURIOUS_WIND_HOURS_UTC):
                r = {**r, "u10": None, "v10": None}
                removed += 1
            else:
                top = max(top, math.hypot(u, v))
        out[t] = r
    if over > MAX_WINDS_OVER_LIMIT:
        raise SeriesError(f"{over} hours with a wind component above {WIND_COMPONENT_MAX:.0f} m/s (units?)")
    return out, removed, top


def _local_window(day: dt.date) -> dt.datetime:
    return dt.datetime(day.year, day.month, day.day) - dt.timedelta(hours=UTC_OFFSET_H)  # L-1 18:00 UTC


def _trapezoid_mean(xs: list[float]) -> float:
    return (0.5 * xs[0] + sum(xs[1:-1]) + 0.5 * xs[-1]) / (len(xs) - 1)


def daily_values(rows: dict[dt.datetime, dict[str, float | None]], day: dt.date) -> dict[str, float | None]:
    """One local day's values (keys as ``weather.WeatherDay``). Missing hours make the affected values None."""
    start = _local_window(day)
    inst = [rows.get(start + dt.timedelta(hours=h)) for h in range(25)]
    acc = [rows.get(start + dt.timedelta(hours=h)) for h in range(1, 25)]

    def series(rs, var):
        xs = [None if r is None else r.get(var) for r in rs]
        return None if any(x is None for x in xs) else xs

    out: dict[str, float | None] = {}
    tp, ssrd = series(acc, "tp"), series(acc, "ssrd")
    out["precip_mm"] = None if tp is None else 1000.0 * sum(tp)
    out["rs_mj"] = None if ssrd is None else sum(ssrd) / 1e6
    t, td, sp = series(inst, "t2m"), series(inst, "d2m"), series(inst, "sp")
    u, v = series(inst, "u10"), series(inst, "v10")
    out["tmax"] = None if t is None else max(t) - 273.15
    out["tmin"] = None if t is None else min(t) - 273.15
    out["tdew"] = None if td is None else _trapezoid_mean(td) - 273.15
    out["pressure_kpa"] = None if sp is None else _trapezoid_mean(sp) / 1000.0
    out["wind10"] = None if u is None or v is None else _trapezoid_mean([math.hypot(a, b) for a, b in zip(u, v)])
    return out


def elevation_from_pressure(p_kpa: float) -> float:
    """FAO-56 eq. 7, P = 101.3 ((293 - 0.0065 z) / 293)^5.26, solved for z (m)."""
    return 293.0 / 0.0065 * (1.0 - (p_kpa / 101.3) ** (1.0 / 5.26))


def check_plausible(dates: list[dt.date], vals: list[dict], lat: float, elev: float) -> None:
    """Refuse a converted series whose radiation or precipitation is physically or climatically impossible:
    the signature of a units or accumulation convention other than the one this module assumes."""
    ratios, over = [], []
    for d, v in zip(dates, vals):
        if v["rs_mj"] is None:
            continue
        ra = fao56.extraterrestrial_radiation(lat, d.timetuple().tm_yday)
        rso = fao56.clear_sky_radiation(ra, elev)
        if v["rs_mj"] > RS_MAX_FRACTION_OF_RA * ra:
            raise SeriesError(f"Rs {v['rs_mj']:.1f} MJ m-2 on {d} exceeds Ra {ra:.1f} (radiation units or accumulation?)")
        if v["rs_mj"] > RS_MAX_FRACTION_OF_RSO * rso:
            over.append(d)
        ratios.append(v["rs_mj"] / ra)
    if len(over) > RS_OVER_RSO_MAX_SHARE * len(ratios):
        raise SeriesError(f"Rs exceeds {RS_MAX_FRACTION_OF_RSO} x Rso on {len(over)} of {len(ratios)} days, first {over[0]} "
                          "(radiation units or accumulation?)")
    if len(ratios) >= RS_RA_MIN_DAYS:
        m = sum(ratios) / len(ratios)
        lo, hi = RS_RA_MEAN_RANGE
        if not lo <= m <= hi:
            raise SeriesError(f"mean Rs/Ra {m:.3f} outside {lo}..{hi} (radiation units?)")
    ps = [v["precip_mm"] for v in vals if v["precip_mm"] is not None]
    if len(ps) >= ANNUAL_P_MIN_DAYS:
        annual = sum(ps) / len(ps) * 365.25
        lo, hi = ANNUAL_P_RANGE_MM
        if not lo <= annual <= hi:
            raise SeriesError(f"mean annual precipitation {annual:.0f} mm outside {lo:.0f}..{hi:.0f} "
                              "(precipitation units or accumulation?)")


def point_series(rows: dict[dt.datetime, dict[str, float | None]], lat: float, start: dt.date, end: dt.date) -> dict:
    """Daily precipitation and DALA FAO-56 ET0 (mm) for local days start..end, plus the grid height used."""
    rows, wind_removed, wind_top = without_spurious_wind(rows)
    dates = [start + dt.timedelta(days=k) for k in range((end - start).days + 1)]
    vals = [daily_values(rows, d) for d in dates]
    ps = [v["pressure_kpa"] for v in vals if v["pressure_kpa"] is not None]
    if not ps:
        raise SeriesError("no complete day in the series")
    elev = elevation_from_pressure(sum(ps) / len(ps))
    days = [wx.WeatherDay(date=d.isoformat(), kind="reanalysis", tmax=v["tmax"], tmin=v["tmin"], rh_max=None,
                          rh_min=None, tdew=v["tdew"], pressure_kpa=v["pressure_kpa"], wind10=v["wind10"],
                          rs_mj=v["rs_mj"], rain_liquid_mm=None, snow_we_mm=None, snow_cm=None,
                          precip_mm=v["precip_mm"], et0_provider_mm=None) for d, v in zip(dates, vals)]
    check_plausible(dates, vals, lat, elev)
    wx.compute_et0(days, lat, elev, ea_preference=("dewpoint",))
    for name, xs in (("precipitation", [d.precip_mm for d in days]), ("ET0", [d.et0_mm for d in days])):
        missing = sum(x is None for x in xs)
        if len(xs) >= ANNUAL_P_MIN_DAYS and missing > MISSING_DAYS_MAX_SHARE * len(xs):
            raise SeriesError(f"{name} missing on {missing} of {len(xs)} days")
    return {"elevationM": elev, "precipMm": [d.precip_mm for d in days], "et0Mm": [d.et0_mm for d in days],
            "windHoursRemoved": wind_removed, "maxWindMs": wind_top}


# ---------------------------------------------------------------- stored tiles (read by the backend)

POINTS_PER_TILE = 16
# Plausibility bounds for stored daily values (mm). Anything outside, or not finite, refuses the tile:
# a wrong or tampered file must not become a percentile.
P_MAX_MM = 1000.0
ET0_MAX_MM = 30.0

def _num(x) -> float | None:
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) else x


def extract_point(tile: dict, k: int, glat: float, glon: float) -> dict:
    """One grid point of a stored tile, checked (schema, point count, coordinates, lengths, value ranges) and
    packed as ``array('d')`` with NaN for missing (about 0.2 MB per point instead of ~1.6 MB of lists).
    Returns a one-point tile that ``windows(..., 0, ...)`` reads. Raises ValueError on anything unexpected."""
    from array import array

    if tile.get("schema") != BASELINE_SCHEMA:
        raise ValueError(f"unexpected baseline schema {tile.get('schema')!r}")
    pts = tile["points"]
    if not isinstance(pts, list) or len(pts) != POINTS_PER_TILE:
        raise ValueError("unexpected number of points")
    pt = pts[k]

    def num(x) -> bool:
        return isinstance(x, (int, float)) and not isinstance(x, bool)
    if not (num(pt["lat"]) and num(pt["lon"])) or not (abs(pt["lat"] - glat) <= 1e-6 and abs(pt["lon"] - glon) <= 1e-6):
        raise ValueError("tile point does not match the requested grid point")  # also refuses NaN coordinates
    n = (dt.date.fromisoformat(tile["end"]) - dt.date.fromisoformat(tile["start"])).days + 1
    out = {}
    for key, hi in (("precipMm", P_MAX_MM), ("et0Mm", ET0_MAX_MM)):
        vals = pt[key]
        if not isinstance(vals, list) or len(vals) != n:
            raise ValueError("baseline arrays do not match the date range")
        if any(v is not None and not num(v) for v in vals):
            raise ValueError(f"{key} holds a non-number")
        arr = array("d", (math.nan if v is None else float(v) for v in vals))
        if any(not (0.0 <= v <= hi) for v in arr if not math.isnan(v)):  # also refuses +-inf
            raise ValueError(f"{key} value outside 0..{hi}")
        out[key] = arr
    return {"schema": BASELINE_SCHEMA, "start": tile["start"], "end": tile["end"],
            "points": [{"lat": pt["lat"], "lon": pt["lon"], **out}]}


def windows(tile: dict, k: int, ref_day: dt.date, last_year: int) -> dict:
    """30-day sums of P and P - ET0 ending on ``ref_day``'s calendar day in each year FIRST_YEAR..last_year
    that the tile covers completely. Feb 29 maps to Feb 28 in other years (as ``service._baseline``)."""
    if tile.get("schema") != BASELINE_SCHEMA:
        raise ValueError(f"unexpected baseline schema {tile.get('schema')!r}")
    start = dt.date.fromisoformat(tile["start"])
    end = dt.date.fromisoformat(tile["end"])
    pt = tile["points"][k]
    p, e = pt["precipMm"], pt["et0Mm"]  # lists (tiles) or arrays with NaN (``extract_point``)
    if len(p) != (end - start).days + 1 or len(e) != len(p):
        raise ValueError("baseline arrays do not match the date range")
    p30, cwb30, years = [], [], []
    for y in range(max(FIRST_YEAR, start.year), min(last_year, end.year) + 1):
        try:
            w_end = ref_day.replace(year=y)
        except ValueError:
            w_end = ref_day.replace(year=y, day=28)
        i_end = (w_end - start).days
        i0 = i_end - 29
        if i0 < 0 or i_end >= len(p):
            continue
        pv = [_num(x) for x in p[i0:i_end + 1]]
        ev = [_num(x) for x in e[i0:i_end + 1]]
        if any(x is None for x in pv + ev):
            continue
        p30.append(sum(pv))
        cwb30.append(sum(a - b for a, b in zip(pv, ev)))
        years.append(y)
    return {"p30": p30, "cwb30": cwb30, "yearsUsed": years}
