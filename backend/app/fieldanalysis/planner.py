"""Water-balance planning: replay recorded history, then branch into explicit future scenarios.

Pure functions over numbers. Definitions shown to the grower:
  potential demand      ETc = Kc ET0 (no water stress)
  actual modelled use   ETa = Ks Kc ET0 (single-coefficient approximation; never stacked with
                        the dual model, never Kc from NDVI)
  current depletion     D at the end of the last replayed day
  additional irrigation net/gross depths of a candidate schedule beyond recorded applications
Recorded irrigation is applied once, in the replay. Scenario events must be dated after the
replay ends, so a scenario can never modify the past.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

from . import crops
from .fao56 import InputError
from .waterbalance import (
    BalanceParams, DayInput, DayResult, SoilLayer, first_raw_crossing, irrigation_amount, ks, net_refill, raw_mm, simulate, taw_mm,
)

PLAN_SCHEMA = "dala.waterbalance.v1"
INIT_SCENARIOS = {"wet": 0.0, "intermediate": 0.5, "dry": 0.9}  # fractions of TAW, named, not probabilities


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
    irrigation_log: dict[str, float] = field(default_factory=dict)  # net mm by date (past)
    schedules: dict[str, dict[str, float]] = field(default_factory=dict)  # name -> {date: net mm} (future)
    refill_target_fraction_of_raw: float | None = 0.0  # refill to this fraction of RAW (0 = field capacity)
    max_net_per_event_mm: float | None = None
    rotation_dates: list[str] = field(default_factory=list)


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def build_days(req: PlanRequest, kc_mid: float, kc_end: float, crop: crops.CropParams, offset_days: int) -> list[DayInput]:
    days = []
    # Roots cannot be modelled below the described soil profile (shallow soil or rock limits them).
    soil_bottom = max(l.bottom_m for l in req.layers)
    for w in sorted(req.weather, key=lambda x: x.date):
        dap = (_d(w.date) - _d(req.planting_date)).days + offset_days
        stage, kc = crops.kc_curve(crop, dap, kc_mid, kc_end)
        zr = min(crops.root_depth(crop, dap, req.zr_max_m), soil_bottom)
        rain = req.user_rain.get(w.date, w.rain)
        etc = kc * w.et0 if (w.et0 is not None and not math.isnan(kc)) else None
        p = crops.adjusted_p(crop.p_table, etc) if etc is not None else crop.p_table
        days.append(DayInput(date=w.date, et0=w.et0, rain=rain, snow_we=w.snow_we or 0.0,
                             irrigation_net=req.irrigation_log.get(w.date, 0.0) if w.date <= req.today else 0.0,
                             kc=kc, zr_m=zr, p=p, kind=w.kind if w.date <= req.today else "forecast"))
    return days


def kc_adjusted(req: PlanRequest, crop: crops.CropParams) -> tuple[float, float, list[str]]:
    flags: list[str] = []
    if not req.kc_climate_adjust:
        return crop.kc_mid, crop.kc_end, flags
    u2 = [w.u2 for w in req.weather if w.u2 is not None]
    rh = [w.rh_min for w in req.weather if w.rh_min is not None]
    if not u2 or not rh:
        return crop.kc_mid, crop.kc_end, ["kc_not_climate_adjusted_missing_inputs"]
    um, rm = sum(u2) / len(u2), sum(rh) / len(rh)
    kmid, f1 = crops.adjust_kc_mid(crop.kc_mid, um, rm, crop.height_m)
    kend, f2 = crops.adjust_kc_end(crop.kc_end, um, rm, crop.height_m)
    flags += f1 + f2 + ["kc_adjusted_with_window_mean_climate"]
    return kmid, kend, flags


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
        "maxAbsResidualMm": max((abs(r.residual) for r in rows), default=0.0),
    }


def _run_branch(future: list[DayInput], params: BalanceParams, d0: float, zr0: float, events: dict[str, float]) -> list[DayResult]:
    days = [DayInput(**{**d.__dict__, "irrigation_net": events.get(d.date, 0.0)}) for d in future]
    return simulate(days, params, d0, zr0)


def _refill_rule(future: list[DayInput], params: BalanceParams, d0: float, zr0: float, target_frac: float,
                 max_net: float | None, allowed: set[str] | None) -> tuple[list[DayResult], dict[str, float], bool]:
    """Simple rule: irrigate early on a day when the previous day ended above RAW (and the day is
    allowed), refilling to target_frac * RAW. Greedy day by day; transparent, not optimised."""
    events: dict[str, float] = {}
    d, zr = d0, zr0
    rows: list[DayResult] = []
    feasible = True
    for day in future:
        if day.et0 is None or day.rain is None:
            break
        taw = taw_mm(params.layers, day.zr_m)
        raw = raw_mm(day.p, taw)
        amount = 0.0
        if d > raw and (allowed is None or day.date in allowed):
            amount = net_refill(d, target_frac * raw, max_net)
        r = simulate([DayInput(**{**day.__dict__, "irrigation_net": amount})], params, d, zr)[0]
        if amount > 0:
            events[day.date] = amount
        if r.ks < 1.0:
            feasible = False
        rows.append(r)
        d, zr = r.d_end, day.zr_m
    return rows, events, feasible


def plan(req: PlanRequest) -> dict:
    crop = crops.get_crop(req.crop)
    params = BalanceParams(req.layers, req.runoff_fraction, req.capillary_rise_mm)
    params.validate()
    flags: list[str] = []
    offset = 0
    if req.stage_override:
        dap_today = (_d(req.today) - _d(req.planting_date)).days
        offset = crops.stage_offset(crop, req.stage_override) - dap_today
        flags.append("stage_overridden_by_grower")
    kc_mid, kc_end, kflags = kc_adjusted(req, crop)
    flags += kflags
    days = build_days(req, kc_mid, kc_end, crop, offset)
    if (req.zr_max_m or crop.zr_max_m) > max(l.bottom_m for l in req.layers):
        flags.append("root_depth_limited_to_described_soil_depth")
    if not days:
        raise InputError("no_weather", "no weather days supplied")
    season = [d for d in days if math.isfinite(d.kc)]
    if not season:
        return {"schema": PLAN_SCHEMA, "status": "out_of_season", "reason": "No day in the window falls inside the crop season; winter and fallow periods are not modelled.", "flags": flags}
    if any(d.snow_we > 0 for d in season):
        flags.append("snow_in_window_not_counted_as_liquid")
    past = [d for d in season if d.date <= req.today]
    future = [d for d in season if d.date > req.today]
    for name, ev in req.schedules.items():
        for date in ev:
            if date <= req.today:
                raise InputError("schedule_in_past", f"scenario '{name}' has an event on {date}; recorded irrigation goes in the log")
    # initial state
    zr_first = (past or future)[0].zr_m
    taw0 = taw_mm(req.layers, zr_first)
    inits: dict[str, float]
    start_from = req.initial_date
    if req.initial_kind == "depletion":
        if req.initial_depletion_mm is None or not 0 <= req.initial_depletion_mm <= taw0:
            raise InputError("initial_depletion", f"initial depletion must be within 0..TAW ({taw0:.1f} mm)")
        inits = {"recorded": req.initial_depletion_mm}
    elif req.initial_kind == "theta":
        from .waterbalance import depletion_from_theta

        inits = {"recorded": depletion_from_theta(req.layers, zr_first, req.initial_theta or [])}
    else:
        inits = {k: f * taw0 for k, f in INIT_SCENARIOS.items()}
        flags.append("initial_state_unknown_named_scenarios")
    if start_from:
        past = [d for d in past if d.date >= start_from]
        future = [d for d in future if d.date >= start_from]
    results = {}
    for init_name, d0 in inits.items():
        replay = simulate(past, params, d0, past[0].zr_m if past else zr_first) if past else []
        if past and len(replay) < len(past):
            flags.append(f"replay_stopped_missing_day_{past[len(replay)].date}")
        d_now = replay[-1].d_end if replay else d0
        zr_now = past[len(replay) - 1].zr_m if replay else zr_first
        branches = {"no_additional_irrigation": _run_branch(future, params, d_now, zr_now, {})}
        for name, ev in req.schedules.items():
            branches[name] = _run_branch(future, params, d_now, zr_now, ev)
        rule_events: dict[str, float] = {}
        if not req.rain_fed and req.refill_target_fraction_of_raw is not None:
            rows, rule_events, feasible = _refill_rule(future, params, d_now, zr_now, req.refill_target_fraction_of_raw,
                                                       req.max_net_per_event_mm, None)
            branches["refill_at_raw"] = rows
            if req.rotation_dates:
                rows2, _, feas2 = _refill_rule(future, params, d_now, zr_now, req.refill_target_fraction_of_raw,
                                               req.max_net_per_event_mm, set(req.rotation_dates))
                branches["refill_on_rotation_days"] = rows2
        out_br = {}
        for name, rows in branches.items():
            tot = _totals(rows, req.area_ha, None if req.rain_fed else req.efficiency, req.flow_l_s)
            out_br[name] = {
                "rows": [r.to_dict() for r in rows],
                "firstRawCrossing": first_raw_crossing(rows),
                "totals": tot,
                "events": rule_events if name == "refill_at_raw" else req.schedules.get(name, {}),
                "feasibleWithoutStress": tot["stressDays"] == 0 if rows else None,
            }
        results[init_name] = {
            "initialDepletionMm": d0,
            "replay": [r.to_dict() for r in replay],
            "replayTotals": _totals(replay, req.area_ha, req.efficiency, req.flow_l_s) if replay else None,
            "currentDepletionMm": d_now,
            "currentTawMm": replay[-1].taw if replay else taw0,
            "currentRawMm": replay[-1].raw if replay else None,
            "branches": out_br,
        }
    single = req.initial_kind in ("depletion", "theta")
    return {
        "schema": PLAN_SCHEMA, "status": "ok", "crop": {"key": crop.key, "label": crop.label, "kcMid": kc_mid, "kcEnd": kc_end,
        "kcIni": crop.kc_ini, "pTable": crop.p_table, "stages": [crop.l_ini, crop.l_dev, crop.l_mid, crop.l_late],
        "sources": list(crop.sources), "notes": list(crop.notes), "provisional": True},
        "initialStates": results, "singlePrescriptionAllowed": single and not req.rain_fed,
        "rainFed": req.rain_fed, "flags": flags,
        "assumptions": {
            "model": "FAO-56 single crop coefficient; ETa = Ks Kc ET0",
            "stepOrder": "rain and irrigation early in the day, drainage of excess, then ET with Ks from post-input depletion",
            "runoffFraction": req.runoff_fraction, "capillaryRiseMmPerDay": req.capillary_rise_mm,
            "subsoilAtFieldCapacityWhenRootsGrow": True, "snow": "not counted as liquid water",
        },
    }


def sensitivity(req: PlanRequest, base_depletion: float) -> list[dict]:
    """Paired one-at-a-time perturbations of the no-irrigation path from a fixed initial depletion.
    Metric: change in projected end-of-window depletion relative to RAW and in days to the RAW
    crossing. Ranks which missing measurement would change the decision most."""
    import copy

    def run(r: PlanRequest, d0: float) -> tuple[float, int | None]:
        r = copy.deepcopy(r)
        r.initial_kind, r.initial_depletion_mm, r.schedules, r.refill_target_fraction_of_raw = "depletion", d0, {}, None
        res = plan(r)
        if res["status"] != "ok":
            return math.nan, None
        st = res["initialStates"]["recorded"]
        rows = st["branches"]["no_additional_irrigation"]["rows"] or st["replay"]
        if not rows:
            return math.nan, None
        last = rows[-1]
        crossing = next((i for i, x in enumerate(st["replay"] + st["branches"]["no_additional_irrigation"]["rows"]) if x["d_end"] > x["raw"]), None)
        return last["d_end"] / last["raw"] if last["raw"] else math.nan, crossing

    base_ratio, base_cross = run(req, base_depletion)
    zr_today = crops.root_depth(crops.get_crop(req.crop), max(0, (_d(req.today) - _d(req.planting_date)).days), req.zr_max_m)
    taw = taw_mm(req.layers, min(zr_today, max(l.bottom_m for l in req.layers)))
    tests = []

    def variant(label: str, measurement: str, mutate):
        lo_hi = []
        for sign in (-1, 1):
            r = copy.deepcopy(req)
            d = mutate(r, sign)  # mutates r in place; returns a new initial depletion or None
            if d is None:
                d = base_depletion
            ratio, cross = run(r, max(0.0, min(d, taw)))
            lo_hi.append((ratio, cross))
        spread = abs(lo_hi[1][0] - lo_hi[0][0]) if all(math.isfinite(x[0]) for x in lo_hi) else math.nan
        tests.append({"input": label, "measurement": measurement, "lowRatio": lo_hi[0][0], "highRatio": lo_hi[1][0],
                      "lowCrossingDay": lo_hi[0][1], "highCrossingDay": lo_hi[1][1], "spread": spread})

    def m_init(r, s):
        return base_depletion + s * 0.25 * taw
    variant("starting soil water (+-25% of TAW)", "measure soil moisture now (probe or gravimetric sample)", m_init)

    def m_soil(r, s):
        r.layers = [SoilLayer(l.top_m, l.bottom_m, min(0.99, max(l.theta_wp + 0.01, l.theta_fc + s * 0.03)), l.theta_wp) for l in r.layers]
    variant("field capacity (+-0.03 m3/m3)", "soil texture / water-retention test", m_soil)

    def m_root(r, s):
        crop = crops.get_crop(r.crop)
        r.zr_max_m = (r.zr_max_m or crop.zr_max_m) * (1 + 0.2 * s)
    variant("maximum root depth (+-20%)", "dig to check rooting depth", m_root)

    def m_et0(r, s):
        r.weather = [WeatherInput(**{**w.__dict__, "et0": None if w.et0 is None else w.et0 * (1 + 0.1 * s)}) for w in r.weather]
    variant("ET0 / crop coefficient (+-10%)", "confirm crop stage and canopy cover", m_et0)

    def m_rain(r, s):
        r.weather = [WeatherInput(**{**w.__dict__, "rain": None if w.rain is None else w.rain * (1 + 0.3 * s)}) for w in r.weather]
    variant("rainfall at the field (+-30%)", "rain gauge at the field", m_rain)
    tests.sort(key=lambda t: -(t["spread"] if math.isfinite(t["spread"]) else -1))
    for t in tests:
        t["baseRatio"] = base_ratio
        t["baseCrossingDay"] = base_cross
    return tests
