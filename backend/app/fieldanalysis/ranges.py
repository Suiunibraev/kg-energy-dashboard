"""Ranges for the watering date and amount: the planner's calculation repeated with inputs varied together.

The planner gives one date and one amount. Both move by days and by hundreds of cubic metres when soil, weather
and crop values change within published ranges. This module repeats the same daily balance ``RUNS`` times with
values drawn from those ranges and reports the middle 80 % of the outcomes (10th to 90th percentile).

This is input spread carried through the model. It is NOT accuracy and NOT a calibrated probability: no field
in Kyrgyzstan has been compared with it, an error every weather model run shares is not in it, and several
ranges are judgements (marked J). Definitions, sources and limits: docs/MATHEMATICS.md section 15.13.

The planner's own result is the "best estimate" and is never changed here. A reported range always contains it.
The draws use a fixed seed, so the same request always gives the same answer. No network, no clock.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import threading
from dataclasses import dataclass, fields, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import crops, planner
from .waterbalance import SoilLayer, irrigation_amount

log = logging.getLogger("kg-api.ranges")
VERSION = "dala.ranges.v1"
RUNS = 4000
SEED = 20261222
LOW_PCT, HIGH_PCT = 10.0, 90.0
# One at a time per process: a whole season needs about 26 MB while it runs, on a server with 512 MB in all.
PLACE = threading.Semaphore(1)
QUEUE = threading.Semaphore(8)  # running and waiting; the next is told "busy" at once, so few server threads are held
WAIT_S = 2.0
MIN_DAYS_CANNOT_TELL = 4  # with fewer projected days left, "today or tomorrow" is still an answer (J)
MIN_USABLE = 200  # fewer distinct usable draws than this: no range
RAIN_TABLE = Path(__file__).resolve().parent / "data" / "forecast_rain_misses.json"

# Kc_mid as a factor of the table value (low, most likely, high). Maize and wheat: span of published single Kc_mid
# values; potato: +-15 % (J).
KC_MID_FACTOR = {"maize": (0.95 / 1.20, 1.0, 1.28 / 1.20), "spring_wheat": (1.00 / 1.15, 1.0, 1.36 / 1.15), "potato": (0.85, 1.0, 1.15)}
# Days from planting to full cover in FAO-56 Table 11, relative to the default: maize rows 55 to 80 of 70; potato rows 55
# to 75 of 55, with 0.9 (J) as low end so that an early crop is possible; wheat rows without the 100-day one 40 to 70 of 45.
STAGE_LENGTH_FACTOR = {"maize": (0.79, 1.0, 1.14), "potato": (0.90, 1.0, 1.36), "spring_wheat": (0.89, 1.0, 1.56)}
KC_INI_REFERENCE = 0.30  # Table 12 value near which the bare-soil draws lie; other crops are scaled by their own value (J)
WETTING_INTERVAL_D = (4.0, 14.0)  # days between wettings while the crop is small (J), used in FAO-56 Annex 7
WETTED_FRACTION = (0.6, 1.0)  # FAO-56 Table 20, furrow to basin
P_FACTOR = (0.9, 1.1)  # J
ET0_STANDING_SD = 0.09  # error that stays the same for the whole season
ET0_DAILY_SD = 0.107  # extra error of one day
ET0_FORECAST_LOG_SD = (0.0, 0.085, 0.10, 0.116, 0.143, 0.171, 0.19, 0.21)  # by lead day; 1, 3 and 5 measured, the rest J
ET0_FORECAST_SHARED = 0.7  # part of the forecast error that is common to all days (J)
RAIN_STANDING_LOG_SD = 0.316  # grid cell against field, whole season
RUNOFF_EXTRA = (0.0, 0.2)  # share of rain lost on top of the stated runoff (J)
SUBSOIL_DRYNESS = (0.0, 0.5)  # dryness of the soil that new roots reach, share of its capacity (J)
REFILL_SHORTFALL = 0.25  # "refilled" may have stopped up to this share of TAW short of full (J)
READING_SD = 0.03  # m3/m3, soil-moisture reading
EFFICIENCY_FACTOR = (0.40 / 0.60, 0.75 / 0.60)  # around the stated efficiency; net water already recorded moves with it
SOIL_CORRELATION = 0.8  # between errors of field capacity and wilting point (J)
FINE_EARTH_AWC = (0.05, 0.20)  # FAO-56 Table 19, all textures
OWN_SOIL_FACTOR = (0.13 / 0.155, 0.18 / 0.155)  # FAO-56 Table 19, spread inside one texture class (loam)
OWN_ROOT_FACTOR = (0.8, 1.2)  # maximum root depth stated by the grower (same as planner.sensitivity)


@dataclass(frozen=True)
class SoilMapLayer:
    """Low, middle and high map value of one layer: fine-earth theta at field capacity and wilting point
    (m3/m3) and the stone fraction. Low and high are the map's 5th and 95th percentiles."""
    top_m: float
    bottom_m: float
    fc: tuple[float, float, float]
    wp: tuple[float, float, float]
    stones: tuple[float, float, float]


@dataclass
class Case:
    """What one request fixes: nominal daily values, dates and the crop."""
    crop: crops.CropParams
    top: np.ndarray
    bottom: np.ndarray
    dap: np.ndarray  # nominal day after planting (stage override included), one per day
    et0: np.ndarray
    rain: np.ndarray
    gauge: np.ndarray  # True where the grower's own rain reading replaced the model value
    irrigation: np.ndarray  # recorded net depth
    kc_mid: np.ndarray  # climate-adjusted table values, one per day
    kc_end: np.ndarray
    n_past: int  # days before today
    cr: float
    zr_max: float


@dataclass
class Draws:
    """One value per run (first axis), or per run and day."""
    fc: np.ndarray  # runs x layers
    wp: np.ndarray
    start: np.ndarray  # depletion at the start of the first day, mm (below 0 means wetter than full: the excess drains)
    zr_max: np.ndarray
    subsoil: np.ndarray
    kc_ini: np.ndarray
    kc_mid: np.ndarray  # factor
    stage_scale: np.ndarray
    dap_shift: np.ndarray  # days added to the crop's age
    p: np.ndarray  # factor
    et0: np.ndarray  # runs x days, factor
    rain: np.ndarray  # runs x days, mm reaching the soil after runoff
    irrigation: np.ndarray  # factor on recorded net depth


def _capacity(aw: np.ndarray, top: np.ndarray, bottom: np.ndarray, z0, z1) -> np.ndarray:
    """mm of plant-available water between depths z0 and z1 (one pair per run)."""
    h = np.minimum(bottom, np.asarray(z1)[:, None]) - np.maximum(top, np.asarray(z0)[:, None])
    return 1000.0 * (aw * np.maximum(0.0, h)).sum(axis=1)


def _root_depth(case: Case, d: Draws, day: int) -> np.ndarray:
    full = (case.crop.l_ini + case.crop.l_dev) * d.stage_scale
    z = case.crop.zr_min_m + (d.zr_max - case.crop.zr_min_m) * np.clip((case.dap[day] + d.dap_shift) / full, 0.0, 1.0)
    return np.minimum(z, case.bottom[-1])


def _kc(case: Case, d: Draws, day: int) -> np.ndarray:
    c, dap = case.crop, case.dap[day] + d.dap_shift
    a = c.l_ini * d.stage_scale
    b = a + c.l_dev * d.stage_scale
    e = b + c.l_mid * d.stage_scale
    mid, end = case.kc_mid[day] * d.kc_mid, case.kc_end[day]
    # The +1 day of planner's curve can pass 1 for a fractional stage length: hold the ramp at its end.
    up = d.kc_ini + np.clip((dap - a + 1) / (c.l_dev * d.stage_scale), 0, 1) * (mid - d.kc_ini)
    down = mid + np.clip((dap - e + 1) / (c.l_late * d.stage_scale), 0, 1) * (end - mid)
    return np.where(dap < a, d.kc_ini, np.where(dap < b, up, np.where(dap < e, mid, down)))


def balance(case: Case, d: Draws) -> dict[str, np.ndarray]:
    """The daily step of waterbalance.simulate for all runs at once. Returns, per run and day, depletion at the
    start (before root growth) and end of the day, and RAW. No added irrigation."""
    n, days = len(d.start), len(case.et0)
    aw = d.fc - d.wp
    zeros = np.zeros(n)
    z = _root_depth(case, d, 0)
    dep = np.clip(d.start, 0.0, _capacity(aw, case.top, case.bottom, zeros, z))
    out = {k: np.empty((n, days)) for k in ("start", "end", "raw")}
    for i in range(days):
        out["start"][:, i] = dep
        z_new = np.maximum(_root_depth(case, d, i), z)
        dep = dep + _capacity(aw, case.top, case.bottom, z, z_new) * d.subsoil
        z = z_new
        taw = _capacity(aw, case.top, case.bottom, zeros, z)
        dep = np.maximum(0.0, dep - d.rain[:, i] - case.irrigation[i] * d.irrigation - case.cr)
        etc = _kc(case, d, i) * case.et0[i] * d.et0[:, i]
        raw = np.clip(case.crop.p_table * d.p + 0.04 * (5.0 - etc), 0.1, 0.8) * taw
        ks = np.clip((taw - dep) / (taw - raw), 0.0, 1.0)  # above 1 while dep <= RAW, so clipped to no stress
        dep = dep + np.minimum(ks * etc, taw - dep)
        out["end"][:, i], out["raw"][:, i] = dep, raw
    return out


def first_crossing(end: np.ndarray, raw: np.ndarray) -> np.ndarray:
    """Index of the first day that ends above RAW, or the number of days when none does."""
    over = end > raw + 1e-9
    return np.where(over.any(axis=1), over.argmax(axis=1), over.shape[1])


# --------------------------------------------------------------------------- draws

def _triangular(u: np.ndarray, lo: float, mode: float, hi: float) -> np.ndarray:
    c = (mode - lo) / (hi - lo)
    return np.where(u < c, lo + np.sqrt(u * (hi - lo) * (mode - lo)), hi - np.sqrt((1 - u) * (hi - lo) * (hi - mode)))


def _two_piece(z: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Normal scores to values through (5 %, middle, 95 %) with a different spread on each side; one score per
    run moves all layers together. ``q`` is 3 x layers."""
    t = z[:, None] / 1.645
    return np.where(t < 0, q[1] + t * (q[1] - q[0]), q[1] + t * (q[2] - q[1]))


def kc_ini_bare(et0: float, interval_d: np.ndarray, deep: bool) -> np.ndarray:
    """FAO-56 Annex 7 eq. 7-3 and 7-4: evaporation from bare soil wetted every ``interval_d`` days, divided by ET0.
    ``deep`` False: light wettings (Figure 29). True: 40 mm or more on medium or fine soil (Figure 30b)."""
    if deep:
        tew = min(28.0, 13.0 * math.sqrt(et0))
        rew = min(9.0, tew - 0.01)
    else:
        tew, rew = 10.0, min(max(2.5, 6.0 / math.sqrt(et0)), 7.0)
    eso = 1.15 * et0
    t1 = rew / eso
    later = np.maximum(interval_d - t1, 0.0)
    total = tew - (tew - rew) * np.exp(-later * eso * (1.0 + rew / (tew - rew)) / tew)
    return np.where(interval_d < t1, 1.15, np.minimum(total / (interval_d * et0), 1.15))


@lru_cache(maxsize=1)
def _rain_misses() -> tuple[np.ndarray, np.ndarray]:
    t = json.loads(RAIN_TABLE.read_text())
    return np.array(t["classLowerEdgesMm"]), np.array([[c.get("mm") or c["ofForecast"] for c in lead["classes"]] for lead in t["leads"]])


def _rain_draws(case: Case, rng: np.random.Generator, n: int) -> np.ndarray:
    """Rain per run and day. A day ahead is redrawn from what followed forecasts of that size at that lead. The top
    class is open, so its table holds shares of the forecast amount instead of mm."""
    edges, table = _rain_misses()
    grid = np.linspace(0, 1, table.shape[2])
    rain = np.tile(case.rain, (n, 1))
    for i in range(case.n_past + 1, len(case.rain)):
        u = rng.random(n)
        if not case.gauge[i]:
            lead = min(i - case.n_past, table.shape[0] - 1)
            k = np.searchsorted(edges, case.rain[i], side="right") - 1
            rain[:, i] = np.interp(u, grid, table[lead, k]) * (case.rain[i] if k == len(edges) - 1 else 1.0)
    return rain


def _soil_draws(layers: list[SoilLayer], soil_map: list[SoilMapLayer] | None, rng: np.random.Generator, n: int):
    """Whole-soil field capacity and wilting point per run, or None when too few map draws are plausible."""
    if soil_map is None:  # the grower's own numbers: the wilting point is kept, the available water varies
        fc, wp = np.array([l.theta_fc for l in layers]), np.array([l.theta_wp for l in layers])
        f = rng.uniform(*OWN_SOIL_FACTOR, n)[:, None]
        return wp + (fc - wp) * f, np.tile(wp, (n, 1))
    m = 4 * n
    q = lambda name: np.array([getattr(l, name) for l in soil_map], float).T  # noqa: E731
    a = rng.standard_normal(m)
    b = SOIL_CORRELATION * a + math.sqrt(1 - SOIL_CORRELATION**2) * rng.standard_normal(m)
    fc, wp = _two_piece(a, q("fc")), _two_piece(b, q("wp"))
    stones = np.clip(_two_piece(rng.standard_normal(m), q("stones")), 0.0, 0.8)
    thickness = np.array([max(0.0, min(l.bottom_m, 1.0) - l.top_m) for l in soil_map])
    weights = thickness / thickness.sum()
    awc = (fc - wp) @ weights
    middle = float((q("fc")[1] - q("wp")[1]) @ weights)
    ok = (awc >= min(FINE_EARTH_AWC[0], middle)) & (awc <= max(FINE_EARTH_AWC[1], middle))
    ok &= ((fc - wp) > planner.MIN_AWC_M3M3).all(axis=1) & (wp > 0).all(axis=1) & (fc < 1).all(axis=1)
    keep = np.flatnonzero(ok)
    if len(keep) < min(MIN_USABLE, n):
        return None
    keep = np.resize(keep, n)
    return fc[keep] * (1 - stones[keep]), wp[keep] * (1 - stones[keep])


def _possible_starts(d: Draws, capacity: np.ndarray) -> Draws | None:
    """Keep the runs whose soil can hold the stated shortage. A field that is 60 mm short cannot be on a soil that
    holds 40 mm, so such a draw is impossible; clipping it to 40 mm would contradict what the grower stated."""
    n = len(d.start)
    keep = np.flatnonzero(d.start <= capacity)
    if len(keep) < min(MIN_USABLE, n):
        return None
    keep = np.resize(keep, n)
    return replace(d, **{f.name: getattr(d, f.name)[keep] for f in fields(d)})


def draw(case: Case, req: planner.PlanRequest, nominal_start: float, soil_map: list[SoilMapLayer] | None, n: int, seed: int) -> Draws | None:
    """All varied inputs, or None when too few draws are physically possible."""
    # One stream per input group, so a change in one group does not reshuffle the others.
    g = dict(zip(("soil", "roots", "crop", "p", "et0", "rain", "irrigation", "start", "stage"),
                 (np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(9))))
    ordered = sorted(req.layers, key=lambda l: l.top_m)
    soil = _soil_draws(ordered, soil_map, g["soil"], n)
    if soil is None:
        return None
    fc, wp = soil
    c, days, past = case.crop, len(case.et0), case.n_past

    if req.zr_max_m is None:
        zr = g["roots"].uniform(*c.zr_max_range_m, n)
    else:
        zr = np.maximum(c.zr_min_m, req.zr_max_m * g["roots"].uniform(*OWN_ROOT_FACTOR, n))
    subsoil = g["roots"].uniform(*SUBSOIL_DRYNESS, n)

    r = g["crop"]
    interval, depth, wetted = r.uniform(*WETTING_INTERVAL_D, n), r.random(n), r.uniform(*WETTED_FRACTION, n)
    et_mean = max(0.5, float(case.et0.mean()))
    kc_ini = wetted * ((1 - depth) * kc_ini_bare(et_mean, interval, False) + depth * kc_ini_bare(et_mean, interval, True))
    kc_ini = np.minimum(kc_ini * c.kc_ini / KC_INI_REFERENCE, 1.15)
    kc_mid = _triangular(r.random(n), *KC_MID_FACTOR[c.key])
    scale = _triangular(r.random(n), *STAGE_LENGTH_FACTOR[c.key])
    shift = np.zeros(n)
    if req.stage_override:  # the grower named today's stage: the crop is somewhere inside it, not always in its middle
        k = crops.STAGES.index(req.stage_override)
        lengths = (c.l_ini, c.l_dev, c.l_mid, c.l_late)
        shift = (sum(lengths[:k]) + g["stage"].random(n) * lengths[k]) * scale - case.dap[past]

    e = g["et0"]
    et0 = np.maximum(0.0, 1 + ET0_STANDING_SD * e.standard_normal(n))[:, None] * np.exp(
        ET0_DAILY_SD * e.standard_normal((n, days)) - ET0_DAILY_SD**2 / 2)
    lead = np.clip(np.arange(days) - past, 0, len(ET0_FORECAST_LOG_SD) - 1)
    shared = e.standard_normal(n)[:, None]
    miss = ET0_FORECAST_SHARED * shared + math.sqrt(1 - ET0_FORECAST_SHARED**2) * e.standard_normal((n, days))
    et0 = et0 * np.exp(np.array(ET0_FORECAST_LOG_SD)[lead] * miss)

    w = g["rain"]
    rain = _rain_draws(case, w, n)
    standing = np.exp(RAIN_STANDING_LOG_SD * w.standard_normal(n))[:, None]
    lost = np.minimum(0.95, req.runoff_fraction + w.uniform(*RUNOFF_EXTRA, n))[:, None]
    rain = rain * np.where(case.gauge, 1.0, standing) * (1 - lost)

    zeros = np.zeros(n)
    trial = Draws(fc, wp, zeros, zr, subsoil, kc_ini, kc_mid, scale, shift, g["p"].uniform(*P_FACTOR, n), et0, rain,
                  g["irrigation"].uniform(*EFFICIENCY_FACTOR, n))
    if req.efficiency:  # no more water can reach the roots than was applied
        trial.irrigation = np.minimum(trial.irrigation, 1.0 / req.efficiency)
    z0 = _root_depth(case, trial, 0)
    capacity = _capacity(fc - wp, case.top, case.bottom, zeros, z0)
    s = g["start"]
    if req.initial_kind == "theta":
        order = sorted(range(len(req.layers)), key=lambda i: req.layers[i].top_m)
        theta = np.array([req.initial_theta[i] for i in order]) + READING_SD * s.standard_normal(n)[:, None]
        trial.start = _capacity(fc - theta, case.top, case.bottom, zeros, z0)
    elif nominal_start == 0:
        trial.start = REFILL_SHORTFALL * s.random(n) * capacity
        return trial
    else:
        trial.start = nominal_start + 1000.0 * READING_SD * z0 * s.standard_normal(n)
    return _possible_starts(trial, capacity)


# --------------------------------------------------------------------------- request -> ranges

def _case(req: planner.PlanRequest, result: dict, rows: list[dict]) -> Case:
    crop = crops.CROPS[req.crop]
    day = dt.date.fromisoformat
    start, today, planting = day(result["window"]["start"]), day(result["window"]["today"]), day(str(req.planting_date))
    offset = crops.stage_offset(crop, req.stage_override) - (today - planting).days if req.stage_override else 0
    dates = [day(r["date"]) for r in rows]
    wx = {d: w for d, w in planner._weather_map(req.weather).items() if d >= start}
    mid, end = [], []
    for d in dates:
        m = planner._climate_means(wx, start, d) if req.kc_climate_adjust else None
        mid.append(crops.adjust_kc_mid(crop.kc_mid, *m, crop.height_m)[0] if m else crop.kc_mid)
        end.append(crops.adjust_kc_end(crop.kc_end, *m, crop.height_m)[0] if m else crop.kc_end)
    gauges = {day(k) for k in req.user_rain}
    ordered = sorted(req.layers, key=lambda l: l.top_m)
    col = lambda k: np.array([r[k] for r in rows], float)  # noqa: E731
    return Case(crop, np.array([l.top_m for l in ordered]), np.array([l.bottom_m for l in ordered]),
                np.array([(d - planting).days + offset for d in dates]), col("et0"), col("rain_liquid"),
                np.array([d in gauges for d in dates]), col("irrigation_net"), np.array(mid), np.array(end),
                sum(d < today for d in dates), req.capillary_rise_mm, crop.zr_max_m if req.zr_max_m is None else req.zr_max_m)


def _map_valid(soil_map: list[SoilMapLayer]) -> bool:
    """Every value finite, in 0..1 and in the order low <= middle <= high; wilting point below field capacity."""
    return all(math.isfinite(v) and 0 <= v <= 1 for l in soil_map for q in (l.fc, l.wp, l.stones) for v in q) and all(
        q[0] <= q[1] <= q[2] for l in soil_map for q in (l.fc, l.wp, l.stones)) and all(l.wp[1] < l.fc[1] for l in soil_map)


def _map_matches(layers: list[SoilLayer], soil_map: list[SoilMapLayer]) -> bool:
    """The map values must describe the same layers the plan used (whole soil = fine earth x (1 - stones))."""
    ordered = sorted(layers, key=lambda l: l.top_m)
    rows = sorted(soil_map, key=lambda l: l.top_m)
    return len(ordered) == len(rows) and all(
        abs(a.top_m - b.top_m) < 1e-6 and abs(a.bottom_m - b.bottom_m) < 1e-6
        and abs(a.theta_fc - b.fc[1] * (1 - b.stones[1])) < 1e-3 and abs(a.theta_wp - b.wp[1] * (1 - b.stones[1])) < 1e-3
        for a, b in zip(ordered, rows))


def verdict_for(lo: int, hi: int, days: int) -> str:
    """What the range of day indices says; index ``days`` means "not within the projected days"."""
    if lo >= days:
        return "none_in_window"
    if lo == 0 and (hi >= days >= 2 or hi == days - 1 >= MIN_DAYS_CANNOT_TELL - 1):
        return "cannot_tell"  # every projected day is possible: the range carries no information
    if hi >= days:
        return "open_ended"
    return "one_day" if lo == hi else "between"


def _unavailable(reason: str) -> dict:
    return {"schema": VERSION, "status": "unavailable", "reason": reason}


def _spread(values: np.ndarray, best: float) -> dict:
    lo, hi = np.percentile(values, [LOW_PCT, HIGH_PCT])
    return {"low": min(float(lo), best), "best": best, "high": max(float(hi), best)}


def ranges_or_reason(req: planner.PlanRequest, result: dict, soil_map: list[SoilMapLayer] | None) -> dict:
    """``irrigation_ranges`` for a server: a failure or a queue here must never remove the base result. The log names the
    kind of failure only, never request data."""
    if not QUEUE.acquire(blocking=False):
        return _unavailable("busy")
    try:
        return _one_at_a_time(req, result, soil_map)
    finally:
        QUEUE.release()


def _one_at_a_time(req: planner.PlanRequest, result: dict, soil_map: list[SoilMapLayer] | None) -> dict:
    if not PLACE.acquire(timeout=WAIT_S):
        return _unavailable("busy")
    try:
        block = irrigation_ranges(req, result, soil_map)
        json.dumps(block, allow_nan=False)  # an infinite value would otherwise fail later, outside this guard
        return block
    except Exception as e:  # noqa: BLE001
        log.error("ranges failed: %s", type(e).__name__)
        return _unavailable("internal_error")
    finally:
        PLACE.release()


def irrigation_ranges(req: planner.PlanRequest, result: dict, soil_map: list[SoilMapLayer] | None, *, runs: int = RUNS, seed: int = SEED) -> dict:
    """Ranges for one finished plan. ``soil_map`` None means the soil values are the grower's own."""
    if result.get("status") != "ok":
        return _unavailable(f"plan_{result.get('status')}")
    state = result["initialStates"].get("recorded")
    if state is None:
        return _unavailable("start_unknown")
    if req.crop not in KC_MID_FACTOR or req.crop not in crops.CROPS:
        return _unavailable("crop_not_covered")
    if "soil_capacity_implausible" in result["quality"]["reasons"]:
        return _unavailable("soil_capacity_implausible")
    if soil_map is not None and not _map_valid(soil_map):
        return _unavailable("soil_map_invalid")
    if soil_map is not None and not _map_matches(req.layers, soil_map):
        return _unavailable("soil_map_mismatch")
    base = state["branches"]["no_additional_irrigation"]
    if not base["rows"]:
        return _unavailable("no_projection")
    case = _case(req, result, state["replay"] + base["rows"])
    draws = draw(case, req, state["initialDepletionMm"], sorted(soil_map, key=lambda l: l.top_m) if soil_map else None, runs, seed)
    if draws is None:
        return _unavailable("too_few_possible_cases")
    out = balance(case, draws)
    past = case.n_past
    dates = [r["date"] for r in base["rows"]]
    days = len(dates)

    crossing = first_crossing(out["end"][:, past:], out["raw"][:, past:])
    best = dates.index(base["firstRawCrossing"]) if base["firstRawCrossing"] else days
    lo, hi = (int(x) for x in np.percentile(crossing, [LOW_PCT, HIGH_PCT], method="inverted_cdf"))
    lo, hi = min(lo, best), max(hi, best)
    verdict = verdict_for(lo, hi, days)
    at = lambda i: dates[i] if i < days else None  # noqa: E731
    lean = "earlier" if (crossing < best).mean() > 0.5 else "later" if (crossing > best).mean() > 0.5 else None
    return {
        "schema": VERSION, "status": "ok", "runs": len(np.unique(draws.p)),  # draws repeated to fill the array count once
        "shortage": {"verdict": verdict, "earliest": at(lo), "latest": at(hi), "best": at(best), "days": days, "lean": lean,
                     "likelyToday": bool((crossing == 0).mean() > 0.5)},
        "refill": None if verdict == "cannot_tell" else _refill(req, state, case, draws, out, dates),
        "basis": {"percentiles": [LOW_PCT, HIGH_PCT], "calibrated": False, "soil": "own" if soil_map is None else "map"},
    }


def _refill(req: planner.PlanRequest, state: dict, case: Case, draws: Draws, out: dict, dates: list[str]) -> dict | None:
    """Water that refills the root zone at the start of the first projected day that is short from its start to its end
    in the planner's balance without added water (its own start for today, else the end of the day before, because RAW
    itself moves from day to day): what the field needs, before any pump or per-watering limit. A day that
    ends without a shortage is passed over because its rain is enough; a day with recorded water is passed over
    because the need after it is not known until the day ends. None when there is no such day."""
    if req.rain_fed or req.refill_target_fraction_of_raw is None:
        return None
    rows = state["branches"]["no_additional_irrigation"]["rows"]
    short = [r["d_end"] > r["raw"] for r in rows]
    starts_short = [r["d_start"] > r["raw"] or (k > 0 and short[k - 1]) for k, r in enumerate(rows)]
    i = next((k for k in range(len(rows)) if starts_short[k] and short[k] and not case.irrigation[case.n_past + k] > 0), None)
    if i is None:
        return None
    row, target = rows[i], req.refill_target_fraction_of_raw
    need = np.maximum(0.0, out["start"][:, case.n_past + i] - target * out["raw"][:, case.n_past + i])
    best = max(0.0, row["d_start"] - target * row["raw"])
    recovers = not all(short[short.index(True):i])
    volume = None
    if req.efficiency is not None:
        efficiency = np.minimum(1.0, req.efficiency * draws.irrigation)
        volume = _spread(need / efficiency * req.area_ha * 10.0, irrigation_amount(best, req.area_ha, req.efficiency, None).volume_m3)
    net = _spread(need, best)
    return {"date": dates[i], "netMm": net, "volumeM3": volume, "moreThanOneDay": _more_than_one_day(req, net, volume),
            "afterRecovery": recovers}  # the first shortage ends before this day (rain, recorded water): a later need


def _more_than_one_day(req: planner.PlanRequest, net: dict, volume: dict | None) -> str:
    """"yes" when even the low end does not fit the per-watering limit or the stated flow over 24 h (the planner's
    day), "maybe" when only the high end does not fit, else "no"."""
    def beyond(end: str) -> bool:
        return (req.max_net_per_event_mm is not None and net[end] > req.max_net_per_event_mm) or (
            req.flow_l_s is not None and volume is not None and volume[end] > req.flow_l_s * 86.4)
    return "yes" if beyond("low") else "maybe" if beyond("high") else "no"
