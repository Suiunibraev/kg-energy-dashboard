"""Root-zone water balance (FAO-56 chapter 8) and irrigation arithmetic.

Units: depths in mm, soil water content theta in m3/m3, root depth and layer depths in m,
area in ha, flow in L/s, volume in m3. Every daily term is mm/day.

Daily step convention (stated once, used everywhere; matches FAO-56 Example 38 where rain and
irrigation occur early in the day):

  1. Root growth: D <- D + 1000 (theta_FC - theta_sub) dZr. With the subsoil at field capacity
     (Example 38 assumption) this adds nothing; TAW and RAW grow with Zr.
  2. Inputs early in the day: liquid rain minus runoff, net irrigation, capillary rise.
     D <- D - (P_liquid - RO) - I_net - CR. Any water beyond field capacity drains:
     DP = max(0, -D), D <- max(D, 0). (Drainage before ET, as in Example 38's DP column;
     FAO eq. 88 nets ETc first, which gives a smaller DP on irrigation days.)
  3. Ks from D after inputs (eq. 84): 1 if D <= RAW else (TAW - D) / (TAW - RAW), clamped 0..1.
  4. ETa = Ks Kc ET0 (single-coefficient approximation), capped at the water left (TAW - D);
     the uncapped remainder is reported as unmet demand.
  5. D_end = D + ETa.

Mass balance identity checked for every day:
  D_end = D_start - (P_liquid - RO) - I_net - CR + ETa + DP   (+ root-growth term)
Snowfall is never counted as liquid water; it is reported separately.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from .fao56 import InputError

MASS_BALANCE_TOLERANCE_MM = 1e-6


@dataclass(frozen=True)
class SoilLayer:
    top_m: float
    bottom_m: float
    theta_fc: float
    theta_wp: float

    def validate(self) -> None:
        if not (0 <= self.top_m < self.bottom_m <= 5.0):
            raise InputError("soil_depth", f"layer {self.top_m}-{self.bottom_m} m is not a plausible depth")
        if not (0 <= self.theta_wp < self.theta_fc <= 1):
            raise InputError(
                "soil_theta", f"need 0 <= theta_WP < theta_FC <= 1 (m3/m3), got WP={self.theta_wp}, FC={self.theta_fc}"
            )


PROFILE_TOLERANCE_M = 1e-6  # layer boundaries must meet within 1 micrometre


def validate_profile(layers: list[SoilLayer]) -> list[SoilLayer]:
    """Return the layers sorted by depth after checking they form one continuous profile from the
    surface: first top at 0, each top equal to the previous bottom (no gaps, overlaps or repeats).
    Ambiguous profiles are rejected rather than guessed (an overlap would count water twice)."""
    if not layers:
        raise InputError("soil_missing", "no soil layers")
    ordered = sorted(layers, key=lambda x: (x.top_m, x.bottom_m))
    for layer in ordered:
        layer.validate()
    if abs(ordered[0].top_m) > PROFILE_TOLERANCE_M:
        raise InputError("soil_profile_gap", f"the first soil layer must start at 0 m, not {ordered[0].top_m} m")
    for a, b in zip(ordered, ordered[1:]):
        if b.top_m < a.bottom_m - PROFILE_TOLERANCE_M:
            raise InputError("soil_profile_overlap", f"soil layers {a.top_m}-{a.bottom_m} m and {b.top_m}-{b.bottom_m} m overlap")
        if b.top_m > a.bottom_m + PROFILE_TOLERANCE_M:
            raise InputError("soil_profile_gap", f"no soil described between {a.bottom_m} m and {b.top_m} m")
    return ordered


def taw_mm(layers: list[SoilLayer], zr_m: float) -> float:
    """TAW = 1000 sum((theta_FC - theta_WP) h_j) over the rooted part of each layer (eq. 82 generalised)."""
    ordered = validate_profile(layers)
    if not (0 < zr_m <= 5.0):
        raise InputError("root_depth", f"root depth {zr_m} m is not plausible")
    if ordered[-1].bottom_m + PROFILE_TOLERANCE_M < zr_m:
        raise InputError("soil_too_shallow", f"soil layers cover {ordered[-1].bottom_m:.2f} m but roots reach {zr_m:.2f} m")
    total = capacity_between(ordered, 0.0, zr_m)
    if total <= 0:
        raise InputError("zero_capacity", "total available water is zero")
    return total


def capacity_between(layers: list[SoilLayer], z0: float, z1: float) -> float:
    """1000 sum((theta_FC - theta_WP) * overlap) for the slice z0..z1 m, layer by layer (mm)."""
    total = 0.0
    for layer in layers:
        h = max(0.0, min(layer.bottom_m, z1) - max(layer.top_m, z0))
        total += (layer.theta_fc - layer.theta_wp) * h
    return 1000.0 * total


THETA_MAX_PLAUSIBLE = 0.65  # m3/m3; above this a reading is almost certainly a unit or sensor error


def depletion_from_theta(layers: list[SoilLayer], zr_m: float, theta_measured: list[float]) -> tuple[float, list[str]]:
    """Initial depletion from measured volumetric water content per layer, same geometry as TAW:
    D = 1000 sum((theta_FC - theta) h_j). Readings are paired with layers *before* sorting, so the
    order in which layers are listed cannot change the result. A reading below the wilting point is
    outside the model (TAW assumes theta >= theta_WP) and is rejected; a reading above field
    capacity is allowed (that water drains) and D is floored at 0 with a flag."""
    if len(theta_measured) != len(layers):
        raise InputError("theta_layers", "one measured theta per soil layer is required")
    pairs = sorted(zip(layers, theta_measured), key=lambda p: (p[0].top_m, p[0].bottom_m))
    validate_profile([p[0] for p in pairs])
    flags: list[str] = []
    d = 0.0
    for layer, th in pairs:
        if th is None or not math.isfinite(th) or not 0 <= th <= 1:
            raise InputError("theta_units", "measured theta must be m3/m3 (0..1); convert percent first")
        h = max(0.0, min(layer.bottom_m, zr_m) - layer.top_m)
        if h <= 0:
            continue
        if th < layer.theta_wp - 1e-9:
            raise InputError("theta_below_wilting_point", f"measured theta {th} is below the wilting point {layer.theta_wp} of layer {layer.top_m}-{layer.bottom_m} m; check the reading or the soil values")
        if th > THETA_MAX_PLAUSIBLE:
            raise InputError("theta_implausible", f"measured theta {th} m3/m3 is above {THETA_MAX_PLAUSIBLE}; check units")
        if th > layer.theta_fc:
            flags.append("theta_above_field_capacity")
        d += (layer.theta_fc - th) * h
    if d < 0:
        flags.append("initial_depletion_floored_at_zero")
    return max(0.0, 1000.0 * d), flags


def raw_mm(p: float, taw: float) -> float:
    if not 0 < p < 1:
        raise InputError("p_range", "depletion fraction p must be in (0, 1)")
    return p * taw


def ks(depletion: float, taw: float, raw: float) -> float:
    """Eq. 84."""
    if taw <= 0:
        raise InputError("zero_capacity", "TAW must be positive")
    if depletion <= raw:
        return 1.0
    if taw - raw <= 0:
        return 0.0
    return min(max((taw - depletion) / (taw - raw), 0.0), 1.0)


@dataclass
class DayInput:
    date: str
    et0: float | None  # mm/day; None = unknown day
    rain: float | None  # liquid precipitation, mm/day
    snow_we: float = 0.0  # snowfall water equivalent, mm/day (reported, not infiltrated)
    irrigation_net: float = 0.0  # net depth reaching the root zone, mm
    kc: float = math.nan
    zr_m: float = math.nan
    p: float = math.nan  # depletion fraction for this day (already adjusted)
    kind: str = "observed"  # observed | forecast | scenario


@dataclass
class DayResult:
    date: str
    kind: str
    d_start: float
    root_growth_term: float
    rain_liquid: float
    runoff: float
    irrigation_net: float
    capillary_rise: float
    deep_percolation: float
    d_after_inputs: float
    taw: float
    raw: float
    ks: float
    kc: float
    et0: float
    etc_potential: float
    eta: float
    unmet: float
    d_end: float
    snow_we: float
    residual: float
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class BalanceParams:
    layers: list[SoilLayer]
    runoff_fraction: float = 0.0  # share of liquid rain lost as surface runoff (0 = none; sensitivity tested)
    capillary_rise_mm: float = 0.0  # per day; 0 assumes deep groundwater (documented)
    subsoil_depletion_fraction: float = 0.0  # 0 = subsoil at FC when roots grow into it (Example 38)

    def validate(self) -> None:
        if not 0 <= self.runoff_fraction < 1:
            raise InputError("runoff_fraction", "runoff fraction must be in [0, 1)")
        if self.capillary_rise_mm < 0:
            raise InputError("capillary_rise", "capillary rise must be >= 0")
        if not 0 <= self.subsoil_depletion_fraction <= 1:
            raise InputError("subsoil", "subsoil depletion fraction must be in [0, 1]")


def simulate(days: list[DayInput], params: BalanceParams, d_initial: float, zr_initial: float | None = None) -> list[DayResult]:
    """Run the daily balance. An unknown day (et0 or rain None) stops the run: later states would
    be unknown, so they are not invented. Callers decide whether to fill with scenarios."""
    params.validate()
    ordered = validate_profile(params.layers)
    if d_initial < 0:
        raise InputError("initial_depletion", "initial depletion must be >= 0")
    out: list[DayResult] = []
    d = d_initial
    zr_prev = zr_initial if zr_initial is not None else (days[0].zr_m if days else math.nan)
    seen: set[str] = set()
    for day in days:
        if day.date in seen:
            raise InputError("duplicate_date", f"duplicate date {day.date}")
        seen.add(day.date)
        if day.et0 is None or day.rain is None or not math.isfinite(day.kc) or not math.isfinite(day.zr_m):
            break
        vals = (day.et0, day.rain, day.irrigation_net, day.snow_we)
        if any(not math.isfinite(v) for v in vals):
            raise InputError("non_finite_input", f"non-finite input on {day.date}")
        if any(v < 0 for v in vals):
            raise InputError("negative_flux", f"negative input on {day.date}")
        flags: list[str] = []
        d_start = d
        taw = taw_mm(params.layers, day.zr_m)
        # 1. root growth: newly rooted soil brings its own water. Integrated layer by layer over the
        #    newly rooted slice (a slice can span a layer boundary).
        if d > taw_mm(ordered, zr_prev) + MASS_BALANCE_TOLERANCE_MM:
            raise InputError("initial_depletion" if not out else "depletion_exceeds_taw",
                             f"depletion {d:.3f} mm exceeds TAW at the start of {day.date}")
        growth = 0.0
        if day.zr_m > zr_prev + 1e-12:
            growth = capacity_between(ordered, zr_prev, day.zr_m) * params.subsoil_depletion_fraction
        elif day.zr_m < zr_prev - 1e-12:
            raise InputError("root_depth_decreased", f"root depth decreases on {day.date}; the model needs non-decreasing roots")
        d = d + growth
        # 2. inputs early in the day, then drainage of any excess
        runoff = day.rain * params.runoff_fraction
        inflow = (day.rain - runoff) + day.irrigation_net + params.capillary_rise_mm
        d_after = d - inflow
        dp = 0.0
        if d_after < 0:
            dp = -d_after
            d_after = 0.0
        # 3-4. stress and actual ET
        raw = raw_mm(day.p, taw)
        k = ks(d_after, taw, raw)
        etc = day.kc * day.et0
        eta = k * etc
        available = taw - d_after
        unmet = etc - eta
        if eta > available:
            unmet += eta - available
            eta = available
            flags.append("eta_capped_at_available_water")
        d_end = d_after + eta
        residual = d_end - (d_start + growth - (day.rain - runoff) - day.irrigation_net - params.capillary_rise_mm + eta + dp)
        # growth clipped by taw (rare) would show up here; record it instead of hiding it
        if abs(residual) > MASS_BALANCE_TOLERANCE_MM:
            flags.append("mass_balance_residual")
        if day.snow_we > 0:
            flags.append("snow_not_counted_as_liquid")
        out.append(
            DayResult(
                date=day.date, kind=day.kind, d_start=d_start, root_growth_term=growth, rain_liquid=day.rain, runoff=runoff,
                irrigation_net=day.irrigation_net, capillary_rise=params.capillary_rise_mm, deep_percolation=dp,
                d_after_inputs=d_after, taw=taw, raw=raw, ks=k, kc=day.kc, et0=day.et0, etc_potential=etc, eta=eta,
                unmet=unmet, d_end=d_end, snow_we=day.snow_we, residual=residual, flags=flags,
            )
        )
        d = d_end
        zr_prev = day.zr_m
    return out


def first_raw_crossing(rows: list[DayResult]) -> str | None:
    """First date whose end-of-day depletion exceeds RAW."""
    for r in rows:
        if r.d_end > r.raw + 1e-9:
            return r.date
    return None


# ----------------------------------------------------------------- irrigation arithmetic

@dataclass
class IrrigationAmount:
    net_mm: float
    gross_mm: float | None
    volume_m3: float | None  # gross volume to the irrigated area
    hours: float | None
    notes: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def net_refill(d_before: float, d_target: float, max_net_mm: float | None = None) -> float:
    """max(0, D_before - D_target), capped by a delivery limit. D_target >= 0."""
    if d_target < 0:
        raise InputError("target", "target depletion must be >= 0")
    net = max(0.0, d_before - d_target)
    if max_net_mm is not None:
        net = min(net, max_net_mm)
    return net


def irrigation_amount(net_mm: float, area_ha: float, efficiency: float | None, flow_l_s: float | None) -> IrrigationAmount:
    """Gross = net / efficiency (0 < eta <= 1). Volume m3 = depth mm x area ha x 10.
    Hours = volume / (3.6 x flow L/s) only for a verified non-zero flow to the irrigated area."""
    notes: list[str] = []
    if net_mm < 0:
        raise InputError("net", "net depth must be >= 0")
    if area_ha <= 0:
        raise InputError("area", "irrigated area must be positive")
    if efficiency is None:
        notes.append("efficiency_unknown_net_only")
        return IrrigationAmount(net_mm, None, None, None, notes)
    if not 0 < efficiency <= 1:
        raise InputError("efficiency", "efficiency must be in (0, 1]")
    gross = net_mm / efficiency
    volume = gross * area_ha * 10.0
    hours = None
    if flow_l_s is not None:
        if flow_l_s <= 0:
            raise InputError("flow", "flow must be > 0 L/s")
        hours = volume / (3.6 * flow_l_s)
    else:
        notes.append("flow_unknown_no_duration")
    return IrrigationAmount(net_mm, gross, volume, hours, notes)


def validate_supply(area_ha: float, efficiency: float | None, flow_l_s: float | None, hours: float = 24.0) -> bool:
    """Check a stated water supply. Returns False when flow or efficiency is unknown (None: no pump check is
    possible), True when the supply is fully stated and valid. Raises InputError for a stated supply that is
    impossible: area, flow or efficiency <= 0 or non-finite, efficiency > 1, or hours < 0 or non-finite.
    hours = 0 is valid and means the pump is not available that day (capacity 0). Shared by the scheduler
    and its exhaustive check so both refuse the same inputs; the capacity arithmetic itself is not shared."""
    if flow_l_s is None or efficiency is None:
        return False
    for v, name, allow_zero in ((area_ha, "area", False), (flow_l_s, "flow", False), (efficiency, "efficiency", False),
                                (hours, "hours", True)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 or (v == 0 and not allow_zero):
            kind = "a non-negative" if allow_zero else "a positive"
            raise InputError(name, f"{name} must be {kind} finite number, got {v!r}")
    if efficiency > 1:
        raise InputError("efficiency", "efficiency must be in (0, 1]")
    return True


def daily_net_capacity_mm(area_ha: float, efficiency: float | None, flow_l_s: float | None, hours: float = 24.0) -> float | None:
    """Largest net depth (mm) one supply at ``flow_l_s`` can put on ``area_ha`` in ``hours`` on one calendar day.

    net = hours x 3.6 m3/h per L/s x flow x efficiency / (area ha x 10 m3 per mm-ha). None when flow or
    efficiency is unknown. Example: 10 L/s, efficiency 0.8, 2 ha, 24 h -> 24 x 36 x 0.8 / 20 = 34.56 mm.

    A stated supply that can deliver nothing (flow <= 0, efficiency outside (0, 1], area <= 0, non-finite) is an
    error, not "unknown": returning None for it would let callers skip the pump check (review L-8, PR #27).
    hours = 0 (pump unavailable) gives 0 mm (review L2, PR #27)."""
    if not validate_supply(area_ha, efficiency, flow_l_s, hours):
        return None
    return hours * 3.6 * flow_l_s * efficiency / (area_ha * 10.0)

