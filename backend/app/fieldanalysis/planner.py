"""Water-balance planning: replay recorded history, then branch into explicit future scenarios.

Pure functions over numbers. Definitions shown to the grower:
  potential demand      ETc = Kc ET0 (no water stress)
  actual modelled use   ETa = Ks Kc ET0 (single-coefficient approximation; never stacked with
                        the dual model, never Kc from NDVI)
  current depletion     D at the START of ``today`` (= end of the last complete local day)
  additional irrigation net/gross depths of a candidate schedule beyond recorded applications

Time convention (v2, Dec 2026 audit). All dates are local calendar days (Asia/Bishkek).
  * Complete past days are dates strictly before ``today``. They form the replay.
  * ``today`` is a partial day: its weather is a model estimate for the whole day. It is the
    first day of the projection, never part of the "current" state.
  * The projection covers today plus ``horizon_days`` (default 7) complete future days.
  * An initial observation dated D0 describes the soil at the START of D0 (before that day's
    rain, irrigation and ET). D0 may not be after today. Root depth and TAW are taken at D0.
  * Every day from D0 up to yesterday must be present with known ET0 and rain. A missing or null
    day stops the replay: the current state is then unknown and no recommendation is made.
    Missing is never treated as zero.
  * Weather rows before D0 are discarded before any calculation, so they cannot change results.
  * The Kc climate adjustment (eq. 62/65) for day t uses mean u2 and RHmin of days D0..t only
    (trailing, at most 30 days), so forecast days cannot rewrite the replay or the current state.

Recorded irrigation is applied once (replay, or today's projection day for an application already
made today). Scenario events must fall inside the projection (today .. today + horizon).
"""

from __future__ import annotations

import copy
import datetime as dt
import math
from dataclasses import dataclass, field, replace
from typing import Callable

from . import crops, scheduler, winter_wheat
from .fao56 import InputError
from .waterbalance import (
    BalanceParams, DayInput, DayResult, SoilLayer, daily_net_capacity_mm, depletion_from_theta, first_raw_crossing, irrigation_amount, net_refill,
    raw_mm, simulate, taw_mm, validate_profile,
)

PLAN_SCHEMA = "dala.waterbalance.v2"
INIT_SCENARIOS = {"wet": 0.0, "intermediate": 0.5, "dry": 0.9}  # fractions of TAW, named, not probabilities
HORIZON_DAYS = 7
MAX_EVENT_MM = 300.0
KC_CLIMATE_WINDOW_DAYS = 30
RESERVED_BRANCHES = frozenset({
    "no_additional_irrigation", "refill_at_raw", "refill_at_raw_rain_aware", "refill_on_rotation_days", "optimized",
})


@dataclass
class WeatherInput:
    date: str
    kind: str
    et0: float | None
    rain: float | None
    snow_we: float = 0.0
    u2: float | None = None
    rh_min: float | None = None


@dataclass
class PlanRequest:
    crop: str
    planting_date: str
    today: str
    weather: list[WeatherInput]
    layers: list[SoilLayer]
    area_ha: float
    initial_kind: str = "unknown"  # depletion | theta | unknown
    initial_date: str | None = None
    initial_depletion_mm: float | None = None
    initial_theta: list[float] | None = None
    efficiency: float | None = None
    flow_l_s: float | None = None
    rain_fed: bool = False
    runoff_fraction: float = 0.0
    capillary_rise_mm: float = 0.0
    zr_max_m: float | None = None
    stage_override: str | None = None  # stage at ``today`` chosen by the grower
    kc_climate_adjust: bool = True
    user_rain: dict[str, float] = field(default_factory=dict)
    irrigation_log: dict[str, float] = field(default_factory=dict)  # net mm by date (past or today)
    schedules: dict[str, dict[str, float]] = field(default_factory=dict)  # name -> {date: net mm} (today..horizon)
    refill_target_fraction_of_raw: float | None = 0.0  # refill to this fraction of RAW (0 = field capacity)
    max_net_per_event_mm: float | None = None
    rotation_dates: list[str] = field(default_factory=list)
    horizon_days: int = HORIZON_DAYS
    experimental_optimizer: bool = False  # constrained scheduler (scheduler.py); off by default, not validated on farms
    optimizer_step_mm: float = 5.0
    winter_wheat: winter_wheat.WinterWheatInput | None = None  # experimental (winter_wheat.py); required for crop 'winter_wheat'
    subsoil_depletion_fraction: float | None = None  # set by ``sensitivity`` only; see BalanceParams


# --------------------------------------------------------------------------- validation helpers

def _date(s: str | None, what: str) -> dt.date:
    try:
        d = dt.date.fromisoformat(str(s))
    except (TypeError, ValueError):
        raise InputError("invalid_date", f"{what} '{s}' is not a valid YYYY-MM-DD date") from None
    if not 1900 <= d.year <= 2200:  # date arithmetic overflows near year 9999
        raise InputError("invalid_date", f"{what} '{s}' is not a plausible date")
    return d


def _amount(v, what: str, *, allow_zero: bool = True, upper: float = MAX_EVENT_MM) -> float:
    if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError("non_finite_input", f"{what} must be a finite number")
    if v < 0 or (v == 0 and not allow_zero):
        raise InputError("negative_flux", f"{what} must be {'>= 0' if allow_zero else '> 0'}")
    if v > upper:
        raise InputError("amount_too_large", f"{what} {v} exceeds {upper}")
    return float(v)


def _opt(v, what: str) -> float | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError("non_finite_input", f"{what} must be a finite number or null")
    if v < 0:
        raise InputError("negative_flux", f"{what} must be >= 0")
    return float(v)


def _weather_map(rows: list[WeatherInput]) -> dict[dt.date, WeatherInput]:
    out: dict[dt.date, WeatherInput] = {}
    for w in rows:
        d = _date(w.date, "weather date")
        if d in out:
            raise InputError("duplicate_date", f"weather has two rows for {d}")
        out[d] = WeatherInput(d.isoformat(), w.kind, _opt(w.et0, f"ET0 on {d}"), _opt(w.rain, f"rain on {d}"),
                              _opt(w.snow_we, f"snow on {d}") or 0.0, _opt(w.u2, f"u2 on {d}"), _opt(w.rh_min, f"RHmin on {d}"))
    return out


def _days(a: dt.date, b: dt.date) -> list[dt.date]:
    """Inclusive list of dates a..b (empty if b < a)."""
    return [a + dt.timedelta(days=i) for i in range((b - a).days + 1)]


# --------------------------------------------------------------------------- Kc, days

def kc_adjusted(req: PlanRequest, crop: crops.CropParams) -> tuple[float, float, list[str]]:
    """Window-mean adjustment kept for callers that need one pair (reporting); per-day values come
    from :func:`_kc_for_day`."""
    if not req.kc_climate_adjust:
        return crop.kc_mid, crop.kc_end, []
    u2 = [w.u2 for w in req.weather if w.u2 is not None]
    rh = [w.rh_min for w in req.weather if w.rh_min is not None]
    if not u2 or not rh:
        return crop.kc_mid, crop.kc_end, ["kc_not_climate_adjusted_missing_inputs"]
    um, rm = sum(u2) / len(u2), sum(rh) / len(rh)
    kmid, f1 = crops.adjust_kc_mid(crop.kc_mid, um, rm, crop.height_m)
    kend, f2 = crops.adjust_kc_end(crop.kc_end, um, rm, crop.height_m)
    return kmid, kend, f1 + f2


def _climate_means(wx: dict[dt.date, WeatherInput], start: dt.date, day: dt.date) -> tuple[float, float] | None:
    lo = max(start, day - dt.timedelta(days=KC_CLIMATE_WINDOW_DAYS - 1))
    pts = [(wx[d].u2, wx[d].rh_min) for d in _days(lo, day) if d in wx and wx[d].u2 is not None and wx[d].rh_min is not None]
    if not pts:
        return None
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


@dataclass
class _Ctx:
    crop: crops.CropParams
    planting: dt.date
    today: dt.date
    start: dt.date
    offset: int
    soil_bottom: float
    wx: dict[dt.date, WeatherInput]
    flags: set[str]
    season: winter_wheat.Season | None = None  # winter wheat only: stages from temperature instead of days


def _dap(ctx: _Ctx, d: dt.date) -> int:
    return (d - ctx.planting).days + ctx.offset


def _zr(ctx: _Ctx, req: PlanRequest, d: dt.date) -> float:
    if ctx.season is not None:
        return min(ctx.season.root_depth(d, req.zr_max_m), ctx.soil_bottom)
    return min(crops.root_depth(ctx.crop, _dap(ctx, d), req.zr_max_m), ctx.soil_bottom)


def _day_input(ctx: _Ctx, req: PlanRequest, d: dt.date) -> DayInput | None:
    """DayInput for date d, or None when the date is missing or has unknown ET0/rain."""
    w = ctx.wx.get(d)
    iso = d.isoformat()
    rain = req.user_rain.get(iso, w.rain if w else None)
    if w is None or w.et0 is None or rain is None:
        return None
    if ctx.season is not None and d not in ctx.season.development.days:
        return None  # no temperature for this day: the growth stage is unknown
    kmid, kend = ctx.crop.kc_mid, ctx.crop.kc_end
    if req.kc_climate_adjust:
        m = _climate_means(ctx.wx, ctx.start, d)
        if m is None:
            ctx.flags.add("kc_not_climate_adjusted_missing_inputs")
        else:
            kmid, f1 = crops.adjust_kc_mid(ctx.crop.kc_mid, m[0], m[1], ctx.crop.height_m)
            kend, f2 = crops.adjust_kc_end(ctx.crop.kc_end, m[0], m[1], ctx.crop.height_m)
            ctx.flags.update(f1 + f2)
            ctx.flags.add("kc_adjusted_with_trailing_climate_mean")
    if ctx.season is not None:
        _stage, kc = ctx.season.stage(d, kmid, kend)
    else:
        _stage, kc = crops.kc_curve(ctx.crop, _dap(ctx, d), kmid, kend)
    etc = kc * w.et0 if math.isfinite(kc) else None
    p = crops.adjusted_p(ctx.crop.p_table, etc) if etc is not None else ctx.crop.p_table
    kind = w.kind if d < ctx.today else ("today_partial" if d == ctx.today else "forecast")
    irr = req.irrigation_log.get(iso, 0.0) if d <= ctx.today else 0.0
    return DayInput(date=iso, et0=w.et0, rain=rain, snow_we=w.snow_we or 0.0, irrigation_net=irr, kc=kc, zr_m=_zr(ctx, req, d),
                    p=p, kind=kind)


def build_days(req: PlanRequest, kc_mid: float, kc_end: float, crop: crops.CropParams, offset_days: int) -> list[DayInput]:
    """Compatibility helper (uncertainty script): DayInputs for every supplied weather row, no checks."""
    soil_bottom = max(l.bottom_m for l in req.layers)
    out = []
    for w in sorted(req.weather, key=lambda x: x.date):
        dap = (_date(w.date, "date") - _date(req.planting_date, "planting date")).days + offset_days
        _s, kc = crops.kc_curve(crop, dap, kc_mid, kc_end)
        zr = min(crops.root_depth(crop, dap, req.zr_max_m), soil_bottom)
        rain = req.user_rain.get(w.date, w.rain)
        etc = kc * w.et0 if (w.et0 is not None and math.isfinite(kc)) else None
        p = crops.adjusted_p(crop.p_table, etc) if etc is not None else crop.p_table
        out.append(DayInput(w.date, w.et0, rain, w.snow_we or 0.0, req.irrigation_log.get(w.date, 0.0) if w.date <= req.today else 0.0,
                            kc, zr, p, w.kind if w.date <= req.today else "forecast"))
    return out


# --------------------------------------------------------------------------- branches

def _totals(rows: list[DayResult], area_ha: float, efficiency: float | None, flow: float | None) -> dict:
    net = sum(r.irrigation_net for r in rows)
    amt = irrigation_amount(net, area_ha, efficiency, flow) if net > 0 else None
    return {
        "potentialEtcMm": sum(r.etc_potential for r in rows),
        "actualEtaMm": sum(r.eta for r in rows),
        "unmetMm": sum(r.unmet for r in rows),
        "rainLiquidMm": sum(r.rain_liquid for r in rows),
        "runoffMm": sum(r.runoff for r in rows),
        "deepPercolationMm": sum(r.deep_percolation for r in rows),
        "netIrrigationMm": net,
        "grossIrrigationMm": amt.gross_mm if amt else (0.0 if efficiency else None),
        "grossVolumeM3": amt.volume_m3 if amt else (0.0 if efficiency else None),
        "pumpHours": amt.hours if amt else None,
        "stressDays": sum(1 for r in rows if r.ks < 1.0),
        "minKs": min((r.ks for r in rows), default=None),
        "endDepletionMm": rows[-1].d_end if rows else None,
        "maxAbsResidualMm": max((abs(r.residual) for r in rows), default=0.0),
    }


def _with_events(days: list[DayInput], events: dict[str, float]) -> list[DayInput]:
    return [DayInput(**{**d.__dict__, "irrigation_net": d.irrigation_net + events.get(d.date, 0.0)}) for d in days]


def _refill_rule(days: list[DayInput], params: BalanceParams, d0: float, zr0: float, target_frac: float,
                 max_net: float | None, allowed: set[str] | None, rain_aware: bool,
                 daily_cap: float | None = None) -> tuple[list[DayResult], dict[str, float]]:
    """Greedy rule: on a day that starts above RAW (and is allowed), irrigate early in the day to
    bring depletion to target_frac * RAW. ``rain_aware`` subtracts that day's known inflows
    (projected rain after runoff, recorded irrigation, capillary rise) before sizing the event.
    ``daily_cap`` is the net depth one supply can deliver per calendar day; the event is limited to
    what is left after water already recorded that day. Transparent benchmark, not an optimiser."""
    events: dict[str, float] = {}
    d, zr = d0, zr0
    rows: list[DayResult] = []
    for day in days:
        taw = taw_mm(params.layers, day.zr_m)
        raw = raw_mm(day.p, taw)
        amount = 0.0
        if d > raw and (allowed is None or day.date in allowed):
            inflow = (day.rain * (1 - params.runoff_fraction) + day.irrigation_net + params.capillary_rise_mm) if rain_aware else 0.0
            amount = net_refill(max(0.0, d - inflow), target_frac * raw, max_net)
            if daily_cap is not None:
                amount = max(0.0, min(amount, daily_cap - day.irrigation_net))
        r = simulate([DayInput(**{**day.__dict__, "irrigation_net": day.irrigation_net + amount})], params, d, zr)[0]
        if amount > 0:
            events[day.date] = amount
        rows.append(r)
        d, zr = r.d_end, day.zr_m
    return rows, events


def _delivery(events: dict[str, float], req: PlanRequest, recorded: dict[str, float]) -> dict:
    """Check additional events against the stated delivery limits.

    * per-event cap (``max_net_per_event_mm``): the additional event alone; a recorded watering is a separate event.
    * rotation days: the additional event's date must be a canal day.
    * pump hours: per CALENDAR DATE, recorded water on that date + additional water <= 24 h at the stated flow.
      Assumption (reported): recorded water on the same date used the same supply.
    ``feasible`` is None when no limit is known (nothing was checked), else True only if every check that
    could be made passed. ``checks`` lists what was checked; ``byDate`` gives the daily pump arithmetic."""
    issues: list[dict] = []
    checks: list[str] = []
    assumptions: list[str] = []
    rot = set(req.rotation_dates)
    if req.max_net_per_event_mm is not None:
        checks.append("per_event_limit")
    if rot:
        checks.append("rotation_days")
    cap = daily_net_capacity_mm(req.area_ha, req.efficiency, req.flow_l_s)
    if cap is not None:
        checks.append("daily_pump_hours")
    by_date: list[dict] = []
    for date, net in sorted(events.items()):
        if req.max_net_per_event_mm is not None and net > req.max_net_per_event_mm + 1e-9:
            issues.append({"date": date, "issue": "exceeds_max_net_per_event", "netMm": net, "limitMm": req.max_net_per_event_mm})
        if rot and date not in rot:
            issues.append({"date": date, "issue": "not_a_rotation_day"})
        if cap is not None:
            rec = recorded.get(date, 0.0)
            total = rec + net
            hrs = irrigation_amount(total, req.area_ha, req.efficiency, req.flow_l_s).hours if total > 0 else 0.0
            row = {"date": date, "recordedNetMm": rec, "additionalNetMm": net, "totalNetMm": total, "pumpHours": hrs,
                   "capacityNetMm": cap, "remainingBeforeNetMm": max(0.0, cap - rec), "fits": hrs <= 24.0 + 1e-9}
            by_date.append(row)
            if rec > 0 and "recorded_water_same_supply" not in assumptions:
                assumptions.append("recorded_water_same_supply")
            if not row["fits"]:
                issues.append({"date": date, "issue": "pump_hours_exceed_one_day", "hours": hrs, "recordedNetMm": rec,
                               "additionalNetMm": net, "remainingNetMm": row["remainingBeforeNetMm"]})
    feasible = (not issues) if checks else None
    return {"feasible": feasible, "issues": issues, "checks": checks, "byDate": by_date, "assumptions": assumptions,
            "dailyCapacityNetMm": cap}


def _amounts(net: float, req: PlanRequest) -> dict:
    eff = None if req.rain_fed else req.efficiency
    if net <= 0:
        return {"netMm": 0.0, "grossMm": 0.0 if eff else None, "volumeM3": 0.0 if eff else None, "pumpHours": 0.0 if (eff and req.flow_l_s) else None}
    a = irrigation_amount(net, req.area_ha, eff, req.flow_l_s)
    return {"netMm": net, "grossMm": a.gross_mm, "volumeM3": a.volume_m3, "pumpHours": a.hours}


# --------------------------------------------------------------------------- plan

MIN_AWC_M3M3 = 0.02


def _crop(req: PlanRequest) -> crops.CropParams:
    if req.winter_wheat is None:
        return crops.get_crop(req.crop)
    if req.crop != winter_wheat.CROP_KEY:
        raise InputError("winter_wheat_inputs", "winter wheat inputs were sent for another crop")
    if req.stage_override:
        raise InputError("stage_override_unsupported", "winter wheat stages come from temperature; give the observed flowering date instead")
    return winter_wheat.CROP


def _winter_season(req: PlanRequest, planting: dt.date, today: dt.date) -> winter_wheat.Season | None:
    if req.winter_wheat is None:
        return None
    return winter_wheat.build_season(req.winter_wheat, planting, today, today + dt.timedelta(days=req.horizon_days))


def _events_not_used(req: PlanRequest, reason: Callable[[str], str | None]) -> list[dict]:
    """Supplied water events that no balance used. ``reason`` maps a date to why it was not used, or None if it was."""
    rows = [("irrigation", None, k, v) for k, v in req.irrigation_log.items()]
    rows += [("rain", None, k, v) for k, v in req.user_rain.items()]
    rows += [("schedule", name, k, v) for name, ev in req.schedules.items() for k, v in ev.items()]
    return [{"kind": kind, "name": name, "date": k, "amountMm": v, "reason": reason(k)}
            for kind, name, k, v in sorted(rows, key=lambda x: (x[2], x[0], x[1] or "")) if reason(k) is not None]


def _observation(req: PlanRequest, day: dt.date, reason: str) -> dict:
    return {"kind": "observation", "name": None, "date": day.isoformat(),
            "amountMm": req.initial_depletion_mm if req.initial_kind == "depletion" else None, "reason": reason}


def _no_winter_wheat_balance(req: PlanRequest, code: str, reason: str, flags: set[str], phenology: dict | None = None) -> dict:
    events = _events_not_used(req, lambda _: code)
    if req.initial_kind in ("depletion", "theta"):  # the soil-water observation; amountMm is None for water contents
        seen = _date(req.initial_date, "initial date") if req.initial_date else _date(req.today, "today")
        if seen > _date(req.today, "today"):
            raise InputError("initial_date_in_future", f"the soil-water observation is dated {seen}, after today {req.today}")
        events.insert(0, _observation(req, seen, code))
    return {"schema": PLAN_SCHEMA, "status": "out_of_season", "reasonCode": code, "reason": reason,
            "flags": sorted(flags | ({"supplied_events_not_used"} if events else set())), "eventsNotUsed": events,
            **({"phenology": phenology} if phenology else {})}


def plan(req: PlanRequest) -> dict:
    crop = _crop(req)
    params = BalanceParams(req.layers, req.runoff_fraction, req.capillary_rise_mm)
    params.validate()
    ordered = validate_profile(req.layers)
    planting = _date(req.planting_date, "planting date")
    today = _date(req.today, "today")
    if not 1 <= req.horizon_days <= 16:
        raise InputError("horizon", "horizon must be 1..16 days")
    if not (req.area_ha > 0 and math.isfinite(req.area_ha)):
        raise InputError("area", "field area must be > 0 ha")
    if req.zr_max_m is not None and req.zr_max_m < crop.zr_min_m:
        raise InputError("root_depth_max_too_small", f"maximum root depth must be at least the starting depth {crop.zr_min_m} m")
    horizon_end = today + dt.timedelta(days=req.horizon_days)
    flags: set[str] = set()
    # Plant-available water below MIN_AWC_M3M3 (20 mm per metre) in a rooted layer is far below real
    # soils (FAO-56 Table 19: sand θFC − θWP 0.05–0.11; very stony layers after the gravel reduction
    # can approach 0.03) and is usually a typing error such as 0.150 / 0.149. The balance still runs,
    # but no single prescription is offered from such a profile.
    zr_cap = req.zr_max_m if req.zr_max_m is not None else crop.zr_max_m
    low_awc = any(l.theta_fc - l.theta_wp < MIN_AWC_M3M3 for l in ordered if l.top_m < zr_cap)
    if low_awc:
        flags.add("implausibly_low_water_holding_capacity")

    # --- inputs that are not weather
    if req.rain_fed and (req.schedules or any(v > 0 for v in req.irrigation_log.values())):
        raise InputError("rain_fed_conflict", "a rain-fed field cannot have irrigation schedules or recorded irrigation; switch off rain-fed or remove them")
    log: dict[str, float] = {}

    def put(target: dict[str, float], d: dt.date, amount: float, what: str) -> None:
        if d.isoformat() in target:  # the same day written two ways: keeping one would drop the other silently
            raise InputError("duplicate_date", f"{what} has two entries for {d}")
        target[d.isoformat()] = amount

    for k, v in req.irrigation_log.items():
        d = _date(k, "irrigation date")
        if d > today:
            raise InputError("irrigation_log_in_future", f"recorded irrigation on {d} is after today; planned watering goes in a schedule")
        put(log, d, _amount(v, f"recorded irrigation on {d}"), "recorded irrigation")
    user_rain: dict[str, float] = {}
    for k, v in req.user_rain.items():
        put(user_rain, _date(k, "rain date"), _amount(v, f"rain on {k}", upper=1000.0), "rain")
    schedules: dict[str, dict[str, float]] = {}
    for name, ev in req.schedules.items():
        if name in RESERVED_BRANCHES:
            raise InputError("reserved_schedule_name", f"'{name}' is a built-in comparison; choose another name")
        evs = {}
        for k, v in ev.items():
            d = _date(k, f"date in schedule '{name}'")
            if d <= today - dt.timedelta(days=1):
                raise InputError("schedule_in_past", f"scenario '{name}' has an event on {d}; recorded irrigation goes in the log")
            if d > horizon_end:
                raise InputError("schedule_outside_horizon", f"scenario '{name}' has an event on {d}, after the {req.horizon_days}-day projection ends on {horizon_end}")
            put(evs, d, _amount(v, f"event on {d} in '{name}'", allow_zero=False), f"schedule '{name}'")
        schedules[name] = evs
    rotation = sorted({_date(x, "rotation date").isoformat() for x in req.rotation_dates})
    req = copy.copy(req)
    req.irrigation_log, req.user_rain, req.schedules, req.rotation_dates = log, user_rain, schedules, rotation

    wx = _weather_map(req.weather)
    if not wx:
        raise InputError("no_weather", "no weather days supplied")

    season = None
    if req.winter_wheat is not None:
        flags.add("experimental_crop_model")
        if planting > today:
            return _no_winter_wheat_balance(req, "not_sown_yet", "Winter wheat is planned only after sowing.", flags)
        season = _winter_season(req, planting, today)
        if season.second_winter is not None:
            return _no_winter_wheat_balance(
                req, "did_not_ripen", f"By these temperatures the crop had not ripened when the next winter began on {season.second_winter}. "
                "No water balance is given for a second winter.", flags, season.to_dict(today))
        if season.is_dormant:
            return _no_winter_wheat_balance(
                req, "winter_dormancy", "The crop is in its winter rest. Snow and frozen soil are not modelled, so no water "
                "balance is given until spring growth starts.", flags, season.to_dict(today))

    offset = 0
    if req.stage_override:
        offset = crops.stage_offset(crop, req.stage_override) - (today - planting).days
        flags.add("stage_overridden_by_grower")
    if (req.zr_max_m or crop.zr_max_m) > ordered[-1].bottom_m:
        flags.add("root_depth_limited_to_described_soil_depth")

    recorded = req.initial_kind in ("depletion", "theta")
    if req.initial_kind not in ("depletion", "theta", "unknown"):
        raise InputError("initial_kind", "initial kind must be depletion, theta or unknown")
    if recorded:
        if req.initial_date:
            start = _date(req.initial_date, "initial date")
        else:
            start = today
            flags.add("initial_date_assumed_start_of_today")
        if start > today:
            raise InputError("initial_date_in_future", f"the soil-water observation is dated {start}, after today {today}")
    else:
        start = min(min(wx), today)
    season_start = planting - dt.timedelta(days=offset)
    if season is not None and season.balance_start > planting:
        # The balance cannot cross the winter: snow storage, melt and frozen soil are not modelled.
        season_start = season.balance_start
        event = "flowering" if season.observed_flowering is not None else "spring_growth"
        if recorded and start < season_start:
            raise InputError(f"initial_before_{event}", f"the soil-water observation on {start} is before {event.replace('_', ' ')}; winter wheat needs one from {season_start} or later")
        if start < season_start:
            start = season_start
            flags.add(f"history_before_{event}_ignored")
    if recorded and start < season_start:
        raise InputError("initial_before_planting", "the soil-water observation predates the crop season; use one taken after planting")
    if not recorded and start < season_start:
        start = season_start
        flags.add("history_before_planting_ignored")
    if start > horizon_end:
        return {"schema": PLAN_SCHEMA, "status": "out_of_season", "reason": "The crop season starts after the projection window.", "flags": sorted(flags)}
    dropped = sum(1 for d in wx if d < start)
    wx = {d: w for d, w in wx.items() if d >= start}
    if dropped:
        flags.add("weather_before_start_ignored")
    ctx = _Ctx(crop, planting, today, start, offset, ordered[-1].bottom_m, wx, flags, season)

    if season is None:
        season_end = planting + dt.timedelta(days=crop.season_days - 1 - offset)
    else:  # maturity may lie beyond the last temperature: then the end of the season is not known yet
        season_end = season.development.maturity or dt.date.max
    if season is not None and season_end < max(start, today):
        return _no_winter_wheat_balance(req, "after_maturity", "The crop is mature; fallow periods are not modelled.", flags, season.to_dict(today))
    if season_end < max(start, today):
        return {"schema": PLAN_SCHEMA, "status": "out_of_season", "reason": "No day in the window falls inside the crop season; winter and fallow periods are not modelled.", "flags": sorted(flags)}

    # --- initial state at the START of `start`
    zr_start = _zr(ctx, req, start)
    taw_start = taw_mm(ordered, zr_start)
    inits: dict[str, float]
    if req.initial_kind == "depletion":
        if req.initial_depletion_mm is None or not math.isfinite(req.initial_depletion_mm) or not 0 <= req.initial_depletion_mm <= taw_start + 1e-9:
            raise InputError("initial_depletion", f"initial depletion must be within 0..TAW ({taw_start:.1f} mm on {start})")
        inits = {"recorded": float(req.initial_depletion_mm)}
    elif req.initial_kind == "theta":
        d0, tflags = depletion_from_theta(req.layers, zr_start, req.initial_theta or [])
        flags.update(tflags)
        if d0 > taw_start + 1e-9:
            raise InputError("initial_depletion", "measured water content implies depletion beyond TAW")
        inits = {"recorded": d0}
    else:
        inits = {k: f * taw_start for k, f in INIT_SCENARIOS.items()}
        flags.add("initial_state_unknown_named_scenarios")
    for k, v in log.items():
        if _date(k, "") < start:
            flags.add("irrigation_before_start_ignored")

    if season is not None:
        temps = season.temperature
        if any((temps.get(d.isoformat()) or 0.0) < 0.0 for d in _days(start, today - dt.timedelta(days=1))):
            flags.add("freezing_days_after_spring_growth" if season.balance_start > planting else "freezing_days_after_sowing")
        if any((temps.get(d.isoformat()) or 0.0) < 0.0 for d in _days(max(start, today), min(horizon_end, season_end))):
            flags.add("freezing_days_in_projection")
        if season.balance_start == planting and (season.growth_start is None or start < season.growth_start):
            flags.add("autumn_kc_assumes_frozen_soil")  # FAO-56 Table 12: 0.4 on frozen soil, 0.7 where it does not freeze
        if recorded:
            flags.add("subsoil_assumed_at_field_capacity")

    # --- history: start .. yesterday must be complete
    history_dates = _days(start, today - dt.timedelta(days=1))
    hist_days: list[DayInput] = []
    missing_history: list[str] = []
    for d in history_dates:
        di = _day_input(ctx, req, d)
        if di is None:
            missing_history.append(d.isoformat())
        elif not missing_history:
            hist_days.append(di)
    history_complete = not missing_history

    # --- projection: today .. horizon_end (stopping at season end)
    proj_dates = [d for d in _days(today, horizon_end) if d <= season_end]
    proj_days: list[DayInput] = []
    missing_projection: list[str] = []
    for d in proj_dates:
        di = _day_input(ctx, req, d)
        if di is None:
            missing_projection.append(d.isoformat())
        elif not missing_projection:
            proj_days.append(di)
    if season_end < horizon_end:
        flags.add("season_ends_within_projection")
    horizon_complete = not missing_projection and len(proj_days) == len(proj_dates)
    if any(d.snow_we > 0 for d in hist_days + proj_days):
        flags.add("snow_in_window_not_counted_as_liquid")

    results = {}
    excluded_seen = False
    for init_name, d0 in inits.items():
        if req.subsoil_depletion_fraction is not None:
            params = replace(params, subsoil_depletion_fraction=req.subsoil_depletion_fraction)
        elif season is not None and not recorded:
            # Winter wheat roots deepen by about 1 m after winter: an unknown start is unknown below the roots too.
            params = replace(params, subsoil_depletion_fraction=INIT_SCENARIOS[init_name])
        replay = simulate(hist_days, params, d0, zr_start) if hist_days else []
        state = {
            "initialDepletionMm": d0, "initialDate": start.isoformat(), "initialTawMm": taw_start,
            "replay": [r.to_dict() for r in replay],
            "replayTotals": _totals(replay, req.area_ha, None if req.rain_fed else req.efficiency, req.flow_l_s) if replay else None,
        }
        if not history_complete:
            state.update(currentDepletionMm=None, currentTawMm=None, currentRawMm=None, branches={},
                         lastReliableStateDate=(replay[-1].date if replay else None))
            results[init_name] = state
            continue
        d_now = replay[-1].d_end if replay else d0
        zr_now = hist_days[-1].zr_m if hist_days else zr_start
        branches: dict[str, tuple[list[DayResult], dict[str, float]]] = {
            "no_additional_irrigation": (simulate(proj_days, params, d_now, zr_now), {}),
        }
        for name, ev in schedules.items():
            branches[name] = (simulate(_with_events(proj_days, ev), params, d_now, zr_now), ev)
        rain_aware_fail = None
        if not req.rain_fed and req.refill_target_fraction_of_raw is not None and proj_days:
            tgt = req.refill_target_fraction_of_raw
            dcap = daily_net_capacity_mm(req.area_ha, req.efficiency, req.flow_l_s)
            branches["refill_at_raw"] = _refill_rule(proj_days, params, d_now, zr_now, tgt, req.max_net_per_event_mm, None, False, dcap)
            rows_ra, ev_ra = _refill_rule(proj_days, params, d_now, zr_now, tgt, req.max_net_per_event_mm, None, True, dcap)
            branches["refill_at_raw_rain_aware"] = (rows_ra, ev_ra)
            dry = [DayInput(**{**d.__dict__, "rain": 0.0 if d.kind != "model_past" else d.rain}) for d in proj_days]
            fail_rows = simulate(_with_events(dry, ev_ra), params, d_now, zr_now)
            rain_aware_fail = {"stressDays": sum(1 for r in fail_rows if r.ks < 1.0), "endDepletionMm": fail_rows[-1].d_end if fail_rows else None,
                               "minKs": min((r.ks for r in fail_rows), default=None),
                               "note": "Same events, with every projected rain day set to zero (forecast rain fails)."}
            if rotation:
                branches["refill_on_rotation_days"] = _refill_rule(proj_days, params, d_now, zr_now, tgt, req.max_net_per_event_mm, set(rotation), False, dcap)
        opt_info = None
        if req.experimental_optimizer:
            if season is not None:
                opt_info = {"status": "not_run", "reason": "experimental_crop_model"}
            elif req.rain_fed or not horizon_complete or not proj_days:
                opt_info = {"status": "not_run", "reason": "rain_fed" if req.rain_fed else "incomplete_projection"}
            else:
                cfg = scheduler.SchedulerConfig(
                    step_mm=req.optimizer_step_mm, max_net_per_event_mm=req.max_net_per_event_mm,
                    allowed_dates=set(rotation) if rotation else None, efficiency=req.efficiency, flow_l_s=req.flow_l_s, area_ha=req.area_ha)
                res = scheduler.optimise(proj_days, params, d_now, zr_now, cfg)
                opt_info = {k: v for k, v in res.items() if k != "rows"}
                if res["status"] == "optimal_on_grid":
                    branches["optimized"] = (res["rows"], res["events"])
        out_br = {}
        recorded_today = log.get(today.isoformat(), 0.0)
        excluded_any = False
        for name, (rows, events) in branches.items():
            tot = _totals(rows, req.area_ha, None if req.rain_fed else req.efficiency, req.flow_l_s)
            row_dates = {r.date for r in rows}
            applied = {k: v for k, v in events.items() if k in row_dates}
            excluded = []
            for k, v in sorted(events.items()):
                if k in row_dates:
                    continue
                kd = _date(k, "")
                if kd > season_end:
                    excluded.append({"date": k, "netMm": v, "reason": "after_season_end", "seasonEnd": season_end.isoformat()})
                else:
                    excluded.append({"date": k, "netMm": v, "reason": "no_weather_for_date" if season is None or kd not in wx or wx[kd].et0 is None or wx[kd].rain is None
                                     else "no_temperature_for_date"})
            if excluded:
                excluded_any = True
            tot["additionalNetMm"] = sum(applied.values())
            tot["recordedTodayNetMm"] = recorded_today if rows and rows[0].date == today.isoformat() else 0.0
            recon = tot["netIrrigationMm"] - tot["additionalNetMm"] - tot["recordedTodayNetMm"]
            if abs(recon) > 1e-6:
                raise AssertionError(f"event reconciliation failed for {name}: {recon}")
            # Already applied, additional and total are reported separately; volume and hours "to apply"
            # are the additional amounts only (no double counting of water already on the field).
            tot["additional"] = _amounts(tot["additionalNetMm"], req)
            tot["recordedToday"] = _amounts(tot["recordedTodayNetMm"], req)
            tot["total"] = _amounts(tot["netIrrigationMm"], req)
            if name == "no_additional_irrigation":
                dv = {"feasible": None, "issues": [], "checks": [], "byDate": [], "assumptions": [], "dailyCapacityNetMm": daily_net_capacity_mm(req.area_ha, req.efficiency, req.flow_l_s)}
            else:
                dv = _delivery(applied, req, {today.isoformat(): recorded_today} if recorded_today else {})
            out_br[name] = {
                "rows": [r.to_dict() for r in rows],
                "firstRawCrossing": first_raw_crossing(rows),
                "totals": tot,
                "events": applied,
                "excludedEvents": excluded,
                "comparisonComplete": not excluded and horizon_complete,
                "feasibleWithoutStress": (tot["stressDays"] == 0) if (rows and horizon_complete) else None,
                "deliveryFeasible": dv["feasible"],
                "deliveryIssues": dv["issues"],
                "deliveryChecks": dv["checks"],
                "deliveryByDate": dv["byDate"],
                "deliveryAssumptions": dv["assumptions"],
                "dailyCapacityNetMm": dv["dailyCapacityNetMm"],
                "kind": "benchmark_rule" if name.startswith("refill") else ("baseline" if name == "no_additional_irrigation" else ("experimental_optimizer" if name == "optimized" else "user_schedule")),
            }
            if name == "refill_at_raw_rain_aware":
                out_br[name]["ifForecastRainFails"] = rain_aware_fail
            out_br[name]["totals"]["storageDrawdownMm"] = (rows[-1].d_end - d_now) if rows else None
        state.update(
            currentDepletionMm=d_now, currentTawMm=taw_mm(ordered, zr_now),
            currentRawMm=(replay[-1].raw if replay else raw_mm(crop.p_table, taw_start)),
            lastReliableStateDate=today.isoformat(), branches=out_br,
        )
        if opt_info is not None:
            state["optimizer"] = opt_info
        excluded_seen = excluded_seen or excluded_any
        results[init_name] = state

    reasons = []
    if not history_complete:
        reasons.append("missing_history")
    if not horizon_complete:
        reasons.append("incomplete_projection")
    if low_awc:
        reasons.append("soil_capacity_implausible")
    if excluded_seen:
        reasons.append("scheduled_events_not_simulated")
        flags.add("scheduled_events_outside_simulated_days")
    if season is not None:
        reasons.append("experimental_crop_model")  # never a single prescription from an unvalidated stage model
    single = (recorded and not req.rain_fed and history_complete and horizon_complete and not low_awc and not excluded_seen
              and season is None)
    quality = {
        "historyComplete": history_complete, "missingHistoryDates": missing_history[:31], "missingHistoryCount": len(missing_history),
        "firstMissingHistoryDate": missing_history[0] if missing_history else None,
        "projectionDaysExpected": len(proj_dates), "projectionDaysCovered": len(proj_days),
        "missingProjectionDates": missing_projection, "horizonDays": req.horizon_days,
        "projectionStart": today.isoformat(), "projectionEnd": proj_dates[-1].isoformat() if proj_dates else None,
        "todayIsPartial": True, "recommendationWithheld": recorded and not single and not req.rain_fed,
        "reasons": reasons,
    }
    unused: list[dict] = []
    if season is not None:
        used = {d.date for d in hist_days} | ({d.date for d in proj_days} if history_complete else set())

        def why(k: str) -> str | None:
            if k in used:
                return None
            if k < start.isoformat():
                return "before_balance_start"
            if k > season_end.isoformat():
                return "after_season_end"
            if k > horizon_end.isoformat():
                return "after_projection"
            return "incomplete_projection" if history_complete else "missing_history"

        unused = _events_not_used(req, why)
        if recorded and not hist_days and not history_complete:  # the gap is on the observation's own day
            unused.insert(0, _observation(req, start, "missing_history"))
        if unused:
            flags.add("supplied_events_not_used")
    status = "ok" if history_complete and horizon_complete else ("incomplete_history" if not history_complete else "partial_projection")
    kmid_r, kend_r, _ = kc_adjusted(req, crop)
    return {
        "schema": PLAN_SCHEMA, "status": status,
        "crop": {"key": crop.key, "label": crop.label, "kcMid": kmid_r, "kcEnd": kend_r, "kcMidTable": crop.kc_mid, "kcEndTable": crop.kc_end,
                 "kcIni": crop.kc_ini, "pTable": crop.p_table, "stages": [crop.l_ini, crop.l_dev, crop.l_mid, crop.l_late] if season is None else None,
                 "sources": list(crop.sources), "notes": list(crop.notes), "provisional": True},
        "initialStates": results, "singlePrescriptionAllowed": single,
        "rainFed": req.rain_fed, "flags": sorted(flags), "quality": quality,
        "window": {"start": start.isoformat(), "today": today.isoformat(), "horizonEnd": horizon_end.isoformat(), "seasonEnd": season_end.isoformat() if season_end != dt.date.max else None},
        **({"phenology": season.to_dict(today), "eventsNotUsed": unused} if season is not None else {}),
        "assumptions": {
            "model": "FAO-56 single crop coefficient; ETa = Ks Kc ET0",
            "stepOrder": "rain and irrigation early in the day, drainage of excess, then ET with Ks from post-input depletion",
            "timeConvention": "current depletion = start of today; today is a partial (estimated) day and the first projected day",
            "runoffFraction": req.runoff_fraction, "capillaryRiseMmPerDay": req.capillary_rise_mm,
            "subsoilAtFieldCapacityWhenRootsGrow": season is None or recorded, "snow": "not counted as liquid water",
            "kcClimateAdjustment": "eq. 62/65 with trailing mean u2 and RHmin of days from the start date up to each day (max 30 days)" if req.kc_climate_adjust else "off",
        },
    }


# --------------------------------------------------------------------------- sensitivity

SENSITIVITY_PARAMETERIZATION = (
    "One input at a time, low and high, from the same start date and the same initial depletion. Starting soil water "
    "is moved by +-25% of TAW at the start date and kept inside 0..TAW (clipping reported). Field capacity +-0.03 m3/m3 "
    "(kept above wilting point), maximum root depth +-20% (kept at or above the starting depth), ET0 (stands for crop "
    "coefficient error) +-10%, rain +-30%. Metric: end-of-projection depletion divided by RAW, without extra irrigation. "
    "A variant that is impossible for its own soil (for example the initial depletion exceeds the smaller capacity) is "
    "skipped and listed, not hidden."
)


def sensitivity(req: PlanRequest, base_depletion: float, start_date: str | None = None) -> dict:
    """Paired one-at-a-time perturbations; never raises for an optional variant."""
    start_date = start_date or req.initial_date
    if req.winter_wheat is not None and req.initial_kind == "unknown":  # callers pass the intermediate state
        req = replace(req, subsoil_depletion_fraction=INIT_SCENARIOS["intermediate"])

    def run(r: PlanRequest, d0: float) -> tuple[float, int | None]:
        r = copy.deepcopy(r)
        r.initial_kind, r.initial_depletion_mm, r.initial_theta = "depletion", d0, None
        r.initial_date = start_date
        r.schedules, r.refill_target_fraction_of_raw, r.rotation_dates = {}, None, []
        res = plan(r)
        if res["status"] != "ok":
            raise InputError(f"variant_{res['status']}", "variant result incomplete")
        st = res["initialStates"]["recorded"]
        rows = st["branches"]["no_additional_irrigation"]["rows"]
        if not rows:
            raise InputError("variant_no_rows", "no projected rows")
        last = rows[-1]
        crossing = next((i for i, x in enumerate(rows) if x["d_end"] > x["raw"]), None)
        return last["d_end"] / last["raw"], crossing

    tests, skipped = [], []
    try:
        base_ratio, base_cross = run(req, base_depletion)
    except InputError as e:
        return {"status": "unavailable", "reason": e.code, "ranked": [], "skipped": [], "parameterization": SENSITIVITY_PARAMETERIZATION}

    def variant(label: str, measurement: str, mutate):
        lo_hi, notes = [], []
        for sign in (-1, 1):
            r = copy.deepcopy(req)
            try:
                d = mutate(r, sign)
                d = base_depletion if d is None else d
                ratio, cross = run(r, d)
                lo_hi.append((ratio, cross))
            except InputError as e:
                skipped.append({"input": label, "side": "low" if sign < 0 else "high", "reason": e.code})
                lo_hi.append((math.nan, None))
        if getattr(mutate, "clipped", False):
            notes.append("clipped_to_capacity")
        spread = abs(lo_hi[1][0] - lo_hi[0][0]) if all(math.isfinite(x[0]) for x in lo_hi) else None
        tests.append({"input": label, "measurement": measurement, "lowRatio": lo_hi[0][0] if math.isfinite(lo_hi[0][0]) else None,
                      "highRatio": lo_hi[1][0] if math.isfinite(lo_hi[1][0]) else None, "lowCrossingDay": lo_hi[0][1],
                      "highCrossingDay": lo_hi[1][1], "spread": spread, "notes": notes})

    crop = _crop(req)
    planting = _date(req.planting_date, "planting date")
    sd = _date(start_date, "start") if start_date else _date(req.today, "today")
    offset = crops.stage_offset(crop, req.stage_override) - (_date(req.today, "today") - planting).days if req.stage_override else 0
    soil_bottom = max(l.bottom_m for l in req.layers)
    season = _winter_season(req, planting, _date(req.today, "today"))
    zr = season.root_depth(sd, req.zr_max_m) if season is not None else crops.root_depth(crop, (sd - planting).days + offset, req.zr_max_m)
    zr0 = min(zr, soil_bottom)
    taw0 = taw_mm(req.layers, zr0)

    def m_init(r, s):
        v = base_depletion + s * 0.25 * taw0
        if v < 0 or v > taw0:
            m_init.clipped = True
        return min(max(v, 0.0), taw0)
    variant("starting soil water (+-25% of TAW)", "measure soil moisture now (probe or gravimetric sample)", m_init)

    def m_soil(r, s):
        r.layers = [SoilLayer(l.top_m, l.bottom_m, min(0.99, max(l.theta_wp + 0.01, l.theta_fc + s * 0.03)), l.theta_wp) for l in r.layers]
    variant("field capacity (+-0.03 m3/m3)", "soil texture / water-retention test", m_soil)

    def m_root(r, s):
        r.zr_max_m = max(crop.zr_min_m, (r.zr_max_m or crop.zr_max_m) * (1 + 0.2 * s))
    variant("maximum root depth (+-20%)", "dig to check rooting depth", m_root)

    def m_et0(r, s):
        r.weather = [WeatherInput(**{**w.__dict__, "et0": None if w.et0 is None else w.et0 * (1 + 0.1 * s)}) for w in r.weather]
    variant("ET0 / crop coefficient (+-10%)", "confirm crop stage and canopy cover", m_et0)

    def m_rain(r, s):
        r.weather = [WeatherInput(**{**w.__dict__, "rain": None if w.rain is None else w.rain * (1 + 0.3 * s)}) for w in r.weather]
    variant("rainfall at the field (+-30%)", "rain gauge at the field", m_rain)

    if season is not None:
        def m_stage(r, s):
            r.winter_wheat.parameter_set = "early" if s < 0 else "late"
        variant("growth stage (early / late published parameters)", "record the flowering date", m_stage)
    tests.sort(key=lambda t: -(t["spread"] if t["spread"] is not None else -1))
    for t in tests:
        t["baseRatio"] = base_ratio
        t["baseCrossingDay"] = base_cross
    return {"status": "ok" if not skipped else "partial", "ranked": tests, "skipped": skipped,
            "parameterization": SENSITIVITY_PARAMETERIZATION}
