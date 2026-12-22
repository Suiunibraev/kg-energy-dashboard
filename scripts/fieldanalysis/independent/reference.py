"""Independent reference calculations for the mathematics verification of 2026-12-20.

Rules of this file (so that an expected value never comes from the code under test):
  * It imports nothing from ``backend/app`` or ``energy_dashboard`` and nothing from
    ``scripts/fieldanalysis/audit`` (the earlier oracle). Standard library only.
  * Published numbers are copied from FAO Irrigation and Drainage Paper 56 (Allen, Pereira, Raes,
    Smith 1998), read on 2026-12-20 from https://www.fao.org/4/x0490e/ (chapter 3 = x0490e07.htm,
    chapter 4 = x0490e08.htm, chapter 6 = x0490e0b.htm, chapter 8 = x0490e0e.htm, Annex 8 = x0490e0p.htm).
  * Where a second method exists it is used instead of repeating the production formula:
    extraterrestrial radiation is integrated numerically over the day, the slope of the vapour
    pressure curve is a finite difference, the root-zone balance is written in terms of stored water
    (not depletion), irrigation arithmetic is carried in SI base units with exact fractions, and
    pixel overlaps are clipped with Sutherland-Hodgman instead of a geometry library.

Everything here is arithmetic on stated inputs. Nothing is a field measurement.
"""
from __future__ import annotations

import math
from fractions import Fraction
from itertools import product

# --------------------------------------------------------------------------- physical constants
LAMBDA = 2.45            # MJ/kg, latent heat of vaporisation at 20 degC (FAO-56 eq. 8 text)
CP = 1.013e-3            # MJ/kg/degC, specific heat of moist air
EPSILON = 0.622          # ratio of molecular weights water vapour / dry air
R_SPECIFIC = 0.287       # kJ/kg/K, specific gas constant of dry air
GSC_MIN = 0.0820         # MJ/m2/min, solar constant (1367 W/m2 = 0.08202 MJ/m2/min)
SIGMA_DAY = 4.903e-9     # MJ/K4/m2/day  (5.6704e-8 W/m2/K4 x 86400 s = 4.899e-9; FAO prints 4.903e-9)


# --------------------------------------------------------------------------- chapter 3
def e0(t_c: float) -> float:
    """FAO-56 eq. 11 (Tetens form), kPa."""
    return 0.6108 * math.exp(17.27 * t_c / (t_c + 237.3))


# Saturation vapour pressure over water from the IAPWS-95 formulation as tabulated in standard
# steam tables (kPa). Used only as a physical plausibility bound on eq. 11, not as the specification.
IAPWS_ES_KPA = {0.01: 0.61166, 10.0: 1.2282, 20.0: 2.3393, 30.0: 4.2470, 40.0: 7.3849}


def slope_fd(t_c: float, h: float = 1e-4) -> float:
    """d e0 / dT by central difference (kPa/degC); independent of the analytic eq. 13."""
    return (e0(t_c + h) - e0(t_c - h)) / (2 * h)


def pressure_barometric(z_m: float) -> float:
    """Hydrostatic atmosphere with constant lapse rate, written from physics (not eq. 7's rounded
    exponent): P = P0 (1 - L z / T0)^(g / (L R)), T0 = 293 K, L = 0.0065 K/m, g = 9.807 m/s2,
    R = 287 J/kg/K, P0 = 101.3 kPa. FAO rounds the exponent 5.2567 to 5.26."""
    return 101.3 * (1 - 0.0065 * z_m / 293.0) ** (9.807 / (0.0065 * 287.0))


def gamma_physical(p_kpa: float) -> float:
    """gamma = cp P / (epsilon lambda), kPa/degC. FAO eq. 8 prints 0.665e-3 P."""
    return CP * p_kpa / (EPSILON * LAMBDA)


def wind_factor_log_profile(z_m: float, crop_h: float = 0.12) -> float:
    """u2 / uz from the logarithmic profile over the reference grass (h = 0.12 m): zero-plane
    displacement d = 2h/3, momentum roughness z0m = 0.123 h. FAO eq. 47 prints 4.87 / ln(67.8 z - 5.42)."""
    d, z0 = 2.0 * crop_h / 3.0, 0.123 * crop_h
    return math.log((2.0 - d) / z0) / math.log((z_m - d) / z0)


def pm_coefficients() -> dict:
    """The three printed coefficients of eq. 6 re-derived from the Penman-Monteith form with
    rs = 70 s/m, ra = 208/u2 s/m, lambda = 2.45 MJ/kg, Tv = 1.01 (T + 273)."""
    return {
        "0.408": 1.0 / LAMBDA,
        "900": 86400.0 * EPSILON / (1.01 * R_SPECIFIC * 208.0),
        "0.34": 70.0 / 208.0,
    }


def dr_decl(doy: int) -> tuple[float, float]:
    return 1 + 0.033 * math.cos(2 * math.pi * doy / 365), 0.409 * math.sin(2 * math.pi * doy / 365 - 1.39)


def ra_numeric(lat_deg: float, doy: int, steps: int = 86400) -> float:
    """Extraterrestrial radiation (MJ/m2/day) by integrating Gsc dr cos(zenith) over the 24 hours
    wherever the sun is above the horizon. No sunset-hour-angle formula is used."""
    phi = math.radians(lat_deg)
    dr, dec = dr_decl(doy)
    total = 0.0
    dt_min = 1440.0 / steps
    for i in range(steps):
        omega = -math.pi + 2 * math.pi * (i + 0.5) / steps  # solar time angle at the midpoint
        cz = math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(omega)
        if cz > 0:
            total += cz * dt_min
    return GSC_MIN * dr * total


def daylight_numeric(lat_deg: float, doy: int, steps: int = 86400) -> float:
    phi = math.radians(lat_deg)
    _dr, dec = dr_decl(doy)
    up = sum(1 for i in range(steps)
             if math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(-math.pi + 2 * math.pi * (i + 0.5) / steps) > 0)
    return 24.0 * up / steps


def et0_reference(*, tmax, tmin, ea, u2, rs, lat_deg, doy, z, g=0.0, steps=86400) -> dict:
    """Daily FAO-56 eq. 6 with Ra integrated numerically and Delta by finite difference."""
    tmean = (tmax + tmin) / 2
    p = 101.3 * ((293 - 0.0065 * z) / 293) ** 5.26
    gam = 0.665e-3 * p
    delta = slope_fd(tmean)
    es = (e0(tmax) + e0(tmin)) / 2
    ra = ra_numeric(lat_deg, doy, steps)
    rso = (0.75 + 2e-5 * z) * ra
    rns = 0.77 * rs
    # Cloudiness ratio limited to 0.3..1.0: upper limit FAO-56 eq. 39 text, lower limit ASCE-EWRI (2005)
    # "The ASCE Standardized Reference Evapotranspiration Equation", eq. 18 ("limited to 0.3 < Rs/Rso <= 1.0").
    ratio = min(max(rs / rso, 0.3), 1.0)
    rnl = SIGMA_DAY * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * ratio - 0.35)
    rn = rns - rnl
    den = delta + gam * (1 + 0.34 * u2)
    et0 = (0.408 * delta * (rn - g) + gam * 900 / (tmean + 273) * u2 * (es - ea)) / den
    return dict(et0=et0, p=p, gamma=gam, delta=delta, es=es, ra=ra, rso=rso, rns=rns, rnl=rnl, rn=rn)


def tdew_from_ea(ea: float) -> float:
    """Inverse of eq. 11 (FAO-56 Annex 3 eq. 3-11)."""
    ln = math.log(ea / 0.6108)
    return 237.3 * ln / (17.27 - ln)


# --------------------------------------------------------------------------- chapter 6
def kc_day(i: int, lengths: tuple[int, int, int, int], kc_ini: float, kc_mid: float, kc_end: float) -> float | None:
    """FAO-56 eq. 66, i = day number within the season counted from 1 (Example 28)."""
    li, ld, lm, ll = lengths
    if i < 1 or i > li + ld + lm + ll:
        return None
    if i <= li:
        return kc_ini
    if i <= li + ld:
        return kc_ini + (i - li) / ld * (kc_mid - kc_ini)
    if i <= li + ld + lm:
        return kc_mid
    return kc_mid + (i - (li + ld + lm)) / ll * (kc_end - kc_mid)


def kc_climate(kc_tab: float, u2: float, rhmin: float, h: float) -> float:
    """FAO-56 eq. 62 / 65."""
    return kc_tab + (0.04 * (u2 - 2) - 0.004 * (rhmin - 45)) * (h / 3) ** 0.3


def kc_ini_annex7(et0: float, tw: float, curve: str) -> float:
    """FAO-56 Annex 7 eq. 7-3 / 7-4 with the parameters that reproduce Figures 29 and 30
    (https://www.fao.org/4/x0490e/x0490e0o.htm). ``curve``: 'fig29' (light wettings < 10 mm, any soil),
    'fig30a' (>= 40 mm, coarse soil), 'fig30b' (>= 40 mm, medium and fine soil). tw = days between wettings."""
    if curve == "fig29":
        tew, rew = 10.0, min(max(2.5, 6 / et0 ** 0.5), 7.0)
    elif curve == "fig30a":
        tew = min(15.0, 7 * et0 ** 0.5)
        rew = min(6.0, tew - 0.01)
    elif curve == "fig30b":
        tew = min(28.0, 13 * et0 ** 0.5)
        rew = min(9.0, tew - 0.01)
    else:
        raise ValueError(curve)
    eso = 1.15 * et0
    t1 = rew / eso
    if tw < t1:
        return 1.15
    k = (tew - (tew - rew) * math.exp(-(tw - t1) * eso * (1 + rew / (tew - rew)) / tew)) / (tw * et0)
    return min(k, 1.15)


# --------------------------------------------------------------------------- chapter 8: storage form
def capacity_mm(layers, z0: float, z1: float) -> float:
    """Plant-available water capacity (mm) of the slice z0..z1 m; layers = (top, bottom, fc, wp)."""
    return sum(1000.0 * (fc - wp) * max(0.0, min(bot, z1) - max(top, z0)) for top, bot, fc, wp in layers)


def bucket(days, layers, d0: float, zr0: float, runoff_frac: float = 0.0, cr: float = 0.0, f_sub: float = 0.0):
    """Daily root-zone balance in terms of STORED water W (mm above wilting point), the mirror image
    of the production depletion form. days: dicts with et0, rain, irr, kc, zr, p.

      root growth   the newly rooted slice brings capacity dC and water dC (1 - f_sub)
      inputs        W += (rain - runoff) + irrigation + capillary rise; anything above capacity drains
      stress        threshold W* = (1 - p) C; Ks = 1 if W >= W*, else W / W*   (eq. 84 rewritten)
      ET            ETa = min(Ks Kc ET0, W)
    Returns per day: depletion at end, drainage, Ks, ETa, capacity, RAW."""
    cap = capacity_mm(layers, 0.0, zr0)
    w = cap - d0
    zr_prev = zr0
    out = []
    for day in days:
        zr = day["zr"]
        if zr > zr_prev:
            dc = capacity_mm(layers, zr_prev, zr)
            cap += dc
            w += dc * (1.0 - f_sub)
        w += day["rain"] * (1 - runoff_frac) + day["irr"] + cr
        dp = max(0.0, w - cap)
        w -= dp
        w_star = (1 - day["p"]) * cap
        ks = 1.0 if w >= w_star else (w / w_star if w_star > 0 else 0.0)
        etc = day["kc"] * day["et0"]
        eta = min(ks * etc, w)
        w -= eta
        out.append(dict(d_end=cap - w, dp=dp, ks=ks, eta=eta, taw=cap, raw=day["p"] * cap, stored=w))
        zr_prev = zr
    return out


def ks_decay_closed_form(taw: float, raw: float, etc: float, d_k: float, n: int) -> float:
    """With constant ETc and no inputs, once D > RAW the balance D' = D + ETc (TAW - D)/(TAW - RAW)
    is a linear recurrence, so TAW - D_(k+n) = (TAW - D_k) (1 - ETc/(TAW - RAW))^n."""
    return taw - (taw - d_k) * (1 - etc / (taw - raw)) ** n


# --------------------------------------------------------------------------- irrigation in SI units
def irrigation_si(net_mm, area_ha, efficiency, flow_l_s) -> dict:
    """Exact fractions in base units: depth m, area m2, volume m3, flow m3/s, time s."""
    net_m = Fraction(str(net_mm)) / 1000
    gross_m = net_m / Fraction(str(efficiency))
    area_m2 = Fraction(str(area_ha)) * 10_000
    volume_m3 = gross_m * area_m2
    flow_m3_s = Fraction(str(flow_l_s)) / 1000
    seconds = volume_m3 / flow_m3_s
    return dict(gross_mm=gross_m * 1000, volume_m3=volume_m3, hours=seconds / 3600)


def daily_capacity_si(area_ha, efficiency, flow_l_s, hours=24) -> Fraction:
    """Largest net depth (mm) deliverable in ``hours``: volume pumped x efficiency / area."""
    pumped_m3 = Fraction(str(flow_l_s)) / 1000 * Fraction(str(hours)) * 3600
    return pumped_m3 * Fraction(str(efficiency)) / (Fraction(str(area_ha)) * 10_000) * 1000


# --------------------------------------------------------------------------- exhaustive schedule search
def exhaustive_schedule(days, layers, d0, zr0, *, step, cap_event=None, allowed=None, area_ha=1.0, efficiency=None,
                        flow_l_s=None, max_hours=24.0, hard_cap=300.0, recorded=None):
    """Cheapest grid schedule that keeps Ks = 1 every day, respects access days, the per-event cap and
    the pump seconds available per calendar date (recorded + additional water), and ends no drier than
    min(max(D0, Kc ET0 on the last day), RAW on the last day). Uses ``bucket`` above. Returns the
    minimum total net depth (mm) or None when no grid schedule is feasible."""
    recorded = recorded or [0.0] * len(days)
    last = days[-1]
    raw_last = last["p"] * capacity_mm(layers, 0.0, last["zr"])
    terminal = min(max(d0, last["kc"] * last["et0"]), raw_last)
    grids = []
    for i, day in enumerate(days):
        if allowed is not None and i not in allowed:
            grids.append([0.0])
            continue
        top = hard_cap if cap_event is None else min(hard_cap, cap_event)
        g = []
        for k in range(int(math.floor(top / step + 1e-9)) + 1):
            a = k * step
            if a > 0 and flow_l_s and efficiency:
                secs = (recorded[i] + a) / 1000.0 / efficiency * area_ha * 10_000.0 / (flow_l_s / 1000.0)
                if secs > max_hours * 3600.0 + 1e-6:
                    continue
            g.append(a)
        grids.append(g)
    best = None
    for combo in product(*grids):
        rows = bucket([dict(d, irr=d["irr"] + a) for d, a in zip(days, combo)], layers, d0, zr0)
        if any(r["ks"] < 1 - 1e-9 for r in rows) or rows[-1]["d_end"] > terminal + 1e-9:
            continue
        c = sum(combo)
        if best is None or c < best - 1e-9:
            best = c
    return best


# --------------------------------------------------------------------------- satellite and statistics
def clip_area(poly, x0, y0, x1, y1) -> float:
    """Area of a convex or concave simple polygon clipped to the box [x0,x1] x [y0,y1]
    (Sutherland-Hodgman against the four half-planes, then the shoelace formula)."""
    def clip(pts, inside, cross):
        out = []
        for i, cur in enumerate(pts):
            prev = pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cross(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cross(prev, cur))
        return out

    def xcut(xc):
        return lambda a, b: (xc, a[1] + (b[1] - a[1]) * (xc - a[0]) / (b[0] - a[0]))

    def ycut(yc):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (yc - a[1]) / (b[1] - a[1]), yc)

    # Work relative to the box corner: with UTM coordinates (~5e5, ~5e6) the shoelace products reach
    # 1e12 and lose about 1e-4 m2 to rounding; local coordinates keep the area exact to ~1e-12 m2.
    ox, oy = x0, y0
    pts = [(px - ox, py - oy) for px, py in poly]
    x0, y0, x1, y1 = 0.0, 0.0, x1 - ox, y1 - oy
    for inside, cross in ((lambda p: p[0] >= x0, xcut(x0)), (lambda p: p[0] <= x1, xcut(x1)),
                          (lambda p: p[1] >= y0, ycut(y0)), (lambda p: p[1] <= y1, ycut(y1))):
        pts = clip(pts, inside, cross)
        if not pts:
            return 0.0
    return abs(sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts)))) / 2


def weighted_stats(xs, ws) -> dict:
    """Area-weighted mean, population variance, Kish effective size and the 'lower' weighted quantile
    from its definition: the smallest value whose cumulative weight reaches q W."""
    big_w = math.fsum(ws)
    mean = math.fsum(w * x for x, w in zip(xs, ws)) / big_w
    var = math.fsum(w * (x - mean) ** 2 for x, w in zip(xs, ws)) / big_w

    def q(level):
        for v in sorted(set(xs)):
            if math.fsum(w for x, w in zip(xs, ws) if x <= v) >= level * big_w - 1e-12 * big_w:
                return v
        return max(xs)

    return dict(mean=mean, var=var, n_eff=big_w ** 2 / math.fsum(w * w for w in ws), p10=q(0.1), median=q(0.5), p90=q(0.9), W=big_w)


def theil_sen_slope(x, y) -> float:
    slopes = sorted((y[j] - y[i]) / (x[j] - x[i]) for i in range(len(x)) for j in range(i + 1, len(x)) if x[j] != x[i])
    n = len(slopes)
    return slopes[n // 2] if n % 2 else (slopes[n // 2 - 1] + slopes[n // 2]) / 2


def quantile_type7(xs, q: float) -> float:
    """Hyndman and Fan (1996) definition 7 written through the plotting position p_k = (k - 1)/(n - 1)."""
    s = sorted(xs)
    n = len(s)
    if n == 1:
        return s[0]
    for k in range(1, n):
        lo, hi = (k - 1) / (n - 1), k / (n - 1)
        if lo <= q <= hi:
            return s[k - 1] + (q - lo) / (hi - lo) * (s[k] - s[k - 1])
    return s[-1]


# --------------------------------------------------------------------------- WGS 84
WGS84_A = 6378137.0
WGS84_F = 1 / 298.257223563


def authalic_radius() -> float:
    e2 = WGS84_F * (2 - WGS84_F)
    e = math.sqrt(e2)
    qp = 1 + (1 - e2) / (2 * e) * math.log((1 + e) / (1 - e))
    return WGS84_A * math.sqrt(qp / 2)


def metres_per_degree(lat_deg: float) -> tuple[float, float]:
    """(east-west, north-south) length of one degree on the WGS 84 ellipsoid at a latitude."""
    e2 = WGS84_F * (2 - WGS84_F)
    s = math.sin(math.radians(lat_deg))
    n = WGS84_A / math.sqrt(1 - e2 * s * s)
    m = WGS84_A * (1 - e2) / (1 - e2 * s * s) ** 1.5
    return n * math.cos(math.radians(lat_deg)) * math.pi / 180, m * math.pi / 180
