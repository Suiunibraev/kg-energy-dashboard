"""Experimental constrained 7-day irrigation scheduler (disabled by default).

Problem (stated exactly so a reviewer can check it)
---------------------------------------------------
Given the start-of-today depletion ``d0`` and the projected days (today .. today+7, all known),
choose a net application ``a_t`` for each day t from the grid {0, s, 2s, ...} (``s`` = step_mm) to

    minimise   sum_t a_t / efficiency                      (gross water, mm)
    subject to Ks_t = 1 on every day                        (no crop water stress; d_after_inputs_t <= RAW_t)
               a_t = 0 on days without canal access         (rotation dates, when given)
               a_t <= max_net_per_event_mm                  (when given)
               hours(r_t + a_t) <= max_pump_hours_per_day   (per calendar day, r_t = water already recorded that day)
               d_end(last day) <= terminal_max_mm           (terminal requirement, see below)

using the same forward model (``waterbalance.simulate``), the same starting state and the same
projected weather as every other strategy.

Terminal requirement. Without one, a minimiser simply stops watering on the last days and leaves
the deficit to day 8. Default: the root zone must end the horizon no drier than it started today
and not beyond RAW. Because even a field refilled on the last morning ends that day one day's crop
ET below field capacity, "no drier than today" is measured against max(d0, ETc_last):
``terminal_max_mm = min(max(d0, Kc_last * ET0_last), RAW_last)``. Other choices are passed
explicitly. Every comparison also reports the change in soil storage, so strategies that end
drier are not credited with "saving" water they borrowed from the soil.

Exactness. With Ks = 1 required on every day, the one-day map d_start -> d_end is non-decreasing for
a fixed application on the feasible set (d_end = max(0, d + growth - inflow) + Kc*ET0, where the
constraint keeps d_after <= RAW so Ks = 1). A state that is no drier and no more expensive than
another therefore dominates it, and a Pareto front of (depletion, cost) per day is an exact dynamic
programme over the discrete action grid. The result is optimal *on the grid*; the continuous optimum
can be at most ``step_mm`` lower per applied event. Status values: ``optimal_on_grid``,
``infeasible`` (no grid schedule satisfies the constraints), ``unknown`` (state or time limit hit),
``not_run`` (incomplete projection or rain-fed field). The word "optimal" is used only with the grid.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from .waterbalance import (
    BalanceParams, DayInput, DayResult, daily_net_capacity_mm, irrigation_amount, raw_mm, simulate, taw_mm, validate_supply,
)

SCHEDULER_SCHEMA = "dala.scheduler.v1"
EPS = 1e-9


@dataclass
class SchedulerConfig:
    step_mm: float = 5.0
    max_net_per_event_mm: float | None = None
    allowed_dates: set[str] | None = None  # None = every day has access
    efficiency: float | None = None
    flow_l_s: float | None = None
    area_ha: float = 1.0
    max_pump_hours_per_day: float = 24.0
    terminal_max_mm: float | None = None  # None = min(max(d0, Kc*ET0 on the last day), RAW on the last day); see default_terminal
    max_states: int = 50_000
    time_limit_s: float = 5.0
    hard_cap_mm: float = 300.0  # upper bound of the action grid when nothing else limits it


@dataclass
class _State:
    d: float
    zr: float
    cost: float
    events: tuple[tuple[str, float], ...] = field(default_factory=tuple)


def day_cap(day: DayInput, cfg: SchedulerConfig) -> float:
    """Largest additional net depth deliverable on this calendar day (mm).

    The per-event cap applies to the new event alone. The pump-hour cap is per calendar day and is
    shared with water already recorded on that date (``day.irrigation_net``, the log for today),
    on the stated assumption that the recorded watering used the same supply. Already exhausted -> 0."""
    if cfg.allowed_dates is not None and day.date not in cfg.allowed_dates:
        return 0.0
    cap = cfg.hard_cap_mm
    if cfg.max_net_per_event_mm is not None:
        cap = min(cap, cfg.max_net_per_event_mm)
    net_max = daily_net_capacity_mm(cfg.area_ha, cfg.efficiency, cfg.flow_l_s, cfg.max_pump_hours_per_day)
    if net_max is not None:
        cap = min(cap, net_max - day.irrigation_net)
    return max(0.0, cap)


def default_terminal(days: list[DayInput], params: BalanceParams, d0: float) -> float:
    last = days[-1]
    raw_last = raw_mm(last.p, taw_mm(params.layers, last.zr_m))
    return min(max(d0, last.kc * last.et0), raw_last)


def action_grid(day: DayInput, cfg: SchedulerConfig) -> list[float]:
    cap = day_cap(day, cfg)
    n = int(math.floor(cap / cfg.step_mm + EPS))
    return [k * cfg.step_mm for k in range(n + 1)]


def _step(day: DayInput, params: BalanceParams, d: float, zr: float, a: float) -> DayResult:
    return simulate([DayInput(**{**day.__dict__, "irrigation_net": day.irrigation_net + a})], params, d, zr)[0]


def _prune(states: list[_State]) -> list[_State]:
    """Keep the Pareto front: lower depletion or lower cost (ties: fewer events)."""
    states.sort(key=lambda s: (s.d, s.cost, len(s.events)))
    front: list[_State] = []
    best_cost = math.inf
    for s in states:
        if s.cost < best_cost - EPS:
            front.append(s)
            best_cost = s.cost
    return front


def optimise(days: list[DayInput], params: BalanceParams, d0: float, zr0: float, cfg: SchedulerConfig) -> dict:
    t0 = time.perf_counter()
    if not days:
        return {"schema": SCHEDULER_SCHEMA, "status": "not_run", "reason": "no projected days"}
    if cfg.step_mm <= 0:
        raise ValueError("step_mm must be > 0")
    terminal = cfg.terminal_max_mm if cfg.terminal_max_mm is not None else default_terminal(days, params, d0)
    states = [_State(d0, zr0, 0.0)]
    explored = 0
    for i, day in enumerate(days):
        grid = action_grid(day, cfg)
        nxt: list[_State] = []
        for s in states:
            for a in grid:
                r = _step(day, params, s.d, s.zr, a)
                explored += 1
                if r.ks < 1.0 - EPS:
                    continue
                nxt.append(_State(r.d_end, day.zr_m, s.cost + a, s.events + (((day.date, a),) if a > 0 else ())))
        states = _prune(nxt)
        if not states:
            return {"schema": SCHEDULER_SCHEMA, "status": "infeasible", "reason": f"no schedule on the grid avoids stress on {day.date}",
                    "failedDate": day.date, "terminalMaxMm": terminal, "stepMm": cfg.step_mm, "explored": explored,
                    "seconds": time.perf_counter() - t0}
        if len(states) > cfg.max_states or time.perf_counter() - t0 > cfg.time_limit_s:
            return {"schema": SCHEDULER_SCHEMA, "status": "unknown", "reason": "state or time limit reached", "explored": explored,
                    "stoppedAtDay": i, "seconds": time.perf_counter() - t0}
    ok = [s for s in states if s.d <= terminal + EPS]
    if not ok:
        return {"schema": SCHEDULER_SCHEMA, "status": "infeasible", "reason": "no stress-free schedule meets the terminal requirement",
                "terminalMaxMm": terminal, "stepMm": cfg.step_mm, "explored": explored, "seconds": time.perf_counter() - t0}
    best = min(ok, key=lambda s: (s.cost, len(s.events), s.d))
    events = dict(best.events)
    rows = simulate([DayInput(**{**d.__dict__, "irrigation_net": d.irrigation_net + events.get(d.date, 0.0)}) for d in days], params, d0, zr0)
    assert abs(rows[-1].d_end - best.d) < 1e-6, "replay disagrees with the programme"
    return {
        "schema": SCHEDULER_SCHEMA, "status": "optimal_on_grid", "events": events, "netMm": best.cost,
        "grossMm": (best.cost / cfg.efficiency) if cfg.efficiency else None,
        "endDepletionMm": best.d, "terminalMaxMm": terminal, "stepMm": cfg.step_mm,
        "gridGapBoundMm": cfg.step_mm * max(1, len(events)),
        "explored": explored, "seconds": time.perf_counter() - t0, "rows": rows,
        "objective": "minimum gross water (net / efficiency) with Ks = 1 every day and the terminal requirement",
    }


def enumerate_all(days: list[DayInput], params: BalanceParams, d0: float, zr0: float, cfg: SchedulerConfig) -> float | None:
    """Brute force over every grid schedule (validation only; exponential)."""
    import itertools

    # The grid here deliberately ignores the pump-hour cap (it is not built from day_cap). Each candidate
    # is then checked against an independent per-date hours computation (irrigation_amount: volume /
    # (3.6 x flow)), so a wrong day_cap cannot be shared by the optimiser and this check.
    def loose_grid(day: DayInput) -> list[float]:
        if cfg.allowed_dates is not None and day.date not in cfg.allowed_dates:
            return [0.0]
        cap = cfg.hard_cap_mm if cfg.max_net_per_event_mm is None else min(cfg.hard_cap_mm, cfg.max_net_per_event_mm)
        return [k * cfg.step_mm for k in range(int(math.floor(cap / cfg.step_mm + EPS)) + 1)]

    # Same input rules as the optimiser (a stated zero flow is an error, not "no limit"; review L1, PR #27).
    supply_known = validate_supply(cfg.area_ha, cfg.efficiency, cfg.flow_l_s, cfg.max_pump_hours_per_day)

    def hours_ok(day: DayInput, a: float) -> bool:
        if not supply_known or a <= 0:
            return True
        h = irrigation_amount(day.irrigation_net + a, cfg.area_ha, cfg.efficiency, cfg.flow_l_s).hours
        return h is not None and h <= cfg.max_pump_hours_per_day + 1e-9

    grids = [[a for a in loose_grid(d) if hours_ok(d, a)] for d in days]
    terminal = cfg.terminal_max_mm if cfg.terminal_max_mm is not None else default_terminal(days, params, d0)
    best = None
    for combo in itertools.product(*grids):
        rows = simulate([DayInput(**{**d.__dict__, "irrigation_net": d.irrigation_net + a}) for d, a in zip(days, combo)], params, d0, zr0)
        if any(r.ks < 1.0 - EPS for r in rows) or rows[-1].d_end > terminal + EPS:
            continue
        c = sum(combo)
        if best is None or c < best - EPS:
            best = c
    return best


def strategy_summary(rows: list[DayResult], events: dict[str, float], area_ha: float, efficiency: float | None, flow: float | None) -> dict:
    net = sum(events.values())
    amt = irrigation_amount(net, area_ha, efficiency, flow) if net > 0 else None
    return {
        "netMm": net, "grossMm": (amt.gross_mm if amt else 0.0) if efficiency else None,
        "events": events, "stressDays": sum(1 for r in rows if r.ks < 1.0),
        "unmetMm": sum(r.unmet for r in rows), "deepPercolationMm": sum(r.deep_percolation for r in rows),
        "endDepletionMm": rows[-1].d_end if rows else None,
        "storageDrawdownMm": (rows[-1].d_end - rows[0].d_start) if rows else None,
    }
