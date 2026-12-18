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


def taw_mm(layers: list[SoilLayer], zr_m: float) -> float:
    """TAW = 1000 sum((theta_FC - theta_WP) h_j) over the rooted part of each layer (eq. 82 generalised)."""
    if not layers:
        raise InputError("soil_missing", "no soil layers")
    if not (0 < zr_m <= 5.0):
        raise InputError("root_depth", f"root depth {zr_m} m is not plausible")
    total = 0.0
    covered = 0.0
    for layer in sorted(layers, key=lambda x: x.top_m):
        layer.validate()
        h = max(0.0, min(layer.bottom_m, zr_m) - layer.top_m)
        total += (layer.theta_fc - layer.theta_wp) * h
        covered += h
    if covered + 1e-9 < zr_m:
        raise InputError("soil_too_shallow", f"soil layers cover {covered:.2f} m but roots reach {zr_m:.2f} m")
    if total <= 0:
        raise InputError("zero_capacity", "total available water is zero")
    return 1000.0 * total


def depletion_from_theta(layers: list[SoilLayer], zr_m: float, theta_measured: list[float]) -> float:
    """Initial depletion from measured volumetric water content per layer, same geometry as TAW:
    D = 1000 sum((theta_FC - theta) h_j), floored at 0 (wetter than FC drains)."""
    if len(theta_measured) != len(layers):
        raise InputError("theta_layers", "one measured theta per soil layer is required")
    d = 0.0
    for layer, th in zip(sorted(layers, key=lambda x: x.top_m), theta_measured):
        if not 0 <= th <= 1:
            raise InputError("theta_units", "measured theta must be m3/m3 (0..1); convert percent first")
        h = max(0.0, min(layer.bottom_m, zr_m) - layer.top_m)
        d += (layer.theta_fc - th) * h
    return max(0.0, 1000.0 * d)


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


def theta_fc_at(layers: list[SoilLayer], depth_m: float) -> tuple[float, float]:
    for layer in layers:
        if layer.top_m <= depth_m < layer.bottom_m or math.isclose(depth_m, layer.bottom_m):
            return layer.theta_fc, layer.theta_wp
    last = max(layers, key=lambda x: x.bottom_m)
    return last.theta_fc, last.theta_wp


def simulate(days: list[DayInput], params: BalanceParams, d_initial: float, zr_initial: float | None = None) -> list[DayResult]:
    """Run the daily balance. An unknown day (et0 or rain None) stops the run: later states would
    be unknown, so they are not invented. Callers decide whether to fill with scenarios."""
    params.validate()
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
        if day.et0 < 0 or day.rain < 0 or day.irrigation_net < 0 or day.snow_we < 0:
            raise InputError("negative_flux", f"negative input on {day.date}")
        flags: list[str] = []
        d_start = d
        taw = taw_mm(params.layers, day.zr_m)
        # 1. root growth: newly rooted soil brings its own water (subsoil at FC -> no change in D)
        growth = 0.0
        if day.zr_m > zr_prev:
            fc, wp = theta_fc_at(params.layers, zr_prev)
            growth = 1000.0 * (fc - wp) * params.subsoil_depletion_fraction * (day.zr_m - zr_prev)
        elif day.zr_m < zr_prev:
            flags.append("root_depth_decreased")
        d = d + growth
        d = min(d, taw)  # cannot be drier than wilting point over the new depth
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
