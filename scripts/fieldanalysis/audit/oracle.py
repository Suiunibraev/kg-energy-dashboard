"""Independent reference calculations for the DALA field-analysis audit.

Written from the FAO-56 text (Allen et al. 1998, FAO Irrigation and Drainage Paper 56,
https://www.fao.org/4/x0490e/) without importing any production module, so expected values never
come from the code under test. Only the Python standard library is used.

Conventions are restated here on purpose (a reviewer can diff them against waterbalance.py):
  * Daily root-zone depletion Dr (mm below field capacity), FAO-56 eq. 85.
  * Order within a day: root growth adds newly rooted water deficit, then liquid rain minus runoff,
    irrigation and capillary rise enter; water above field capacity drains (DP); then ET is taken
    with Ks evaluated on the post-input depletion (eq. 84), capped at the water that is left.
"""
from __future__ import annotations

import math

SIGMA = 4.903e-9  # MJ K-4 m-2 day-1 (FAO-56 p. 52)
GSC = 0.0820      # MJ m-2 min-1, solar constant (eq. 21)


# ------------------------------------------------------------------ ET0 (FAO-56 chapter 3)

def e0(t):  # eq. 11, kPa
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def et0_daily(tmax, tmin, rhmax, rhmin, uz, zw, n_hours, lat_deg, doy, z):
    """FAO-56 eq. 6 with every term computed from raw inputs; returns (ET0, intermediates)."""
    P = 101.3 * ((293.0 - 0.0065 * z) / 293.0) ** 5.26               # eq. 7
    gamma = 0.665e-3 * P                                            # eq. 8
    tmean = (tmax + tmin) / 2.0                                     # eq. 9
    es = (e0(tmax) + e0(tmin)) / 2.0                                # eq. 12
    ea = (e0(tmin) * rhmax / 100.0 + e0(tmax) * rhmin / 100.0) / 2  # eq. 17
    delta = 4098.0 * e0(tmean) / (tmean + 237.3) ** 2               # eq. 13
    phi = math.radians(lat_deg)
    dr = 1 + 0.033 * math.cos(2 * math.pi * doy / 365)              # eq. 23
    dec = 0.409 * math.sin(2 * math.pi * doy / 365 - 1.39)          # eq. 24
    ws = math.acos(-math.tan(phi) * math.tan(dec))                  # eq. 25
    Ra = 24 * 60 / math.pi * GSC * dr * (ws * math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.sin(ws))  # eq. 21
    N = 24 / math.pi * ws                                           # eq. 34
    Rs = (0.25 + 0.50 * n_hours / N) * Ra                           # eq. 35
    Rso = (0.75 + 2e-5 * z) * Ra                                    # eq. 37
    Rns = (1 - 0.23) * Rs                                           # eq. 38
    Rnl = SIGMA * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * Rs / Rso - 0.35)  # eq. 39
    Rn = Rns - Rnl                                                  # eq. 40
    u2 = uz * 4.87 / math.log(67.8 * zw - 5.42)                     # eq. 47
    G = 0.0                                                         # eq. 42 (daily)
    et0 = (0.408 * delta * (Rn - G) + gamma * 900 / (tmean + 273) * u2 * (es - ea)) / (delta + gamma * (1 + 0.34 * u2))
    return et0, dict(P=P, gamma=gamma, es=es, ea=ea, delta=delta, Ra=Ra, N=N, Rs=Rs, Rso=Rso, Rns=Rns, Rnl=Rnl, Rn=Rn, u2=u2)


# ------------------------------------------------------------------ crop coefficients and stress

def kc_eq66(i_day, L, kc_ini, kc_mid, kc_end):
    """i_day: 1-based day of the season. L = (Lini, Ldev, Lmid, Llate). Returns None out of season."""
    a, b, c, d = L[0], L[0] + L[1], L[0] + L[1] + L[2], sum(L)
    if i_day < 1 or i_day > d:
        return None
    if i_day <= a:
        return kc_ini
    if i_day <= b:
        return kc_ini + (i_day - a) / L[1] * (kc_mid - kc_ini)
    if i_day <= c:
        return kc_mid
    return kc_mid + (i_day - c) / L[3] * (kc_end - kc_mid)


def kc_mid_eq62(kc_tab, u2, rhmin, h):
    return kc_tab + (0.04 * (u2 - 2) - 0.004 * (rhmin - 45)) * (h / 3) ** 0.3


def p_adjusted(p_tab, etc):
    return min(0.8, max(0.1, p_tab + 0.04 * (5 - etc)))


def ks_eq84(dr, taw, raw):
    if dr <= raw:
        return 1.0
    if taw <= raw:
        return 0.0
    return max(0.0, (taw - dr) / (taw - raw))


# ------------------------------------------------------------------ soil capacity

def taw_layers(layers, zr):
    """layers: list of (top, bottom, fc, wp) in m and m3/m3. TAW = 1000 * integral_0^zr (fc - wp) dz."""
    tot = 0.0
    for top, bot, fc, wp in layers:
        lo, hi = max(0.0, top), min(zr, bot)
        if hi > lo:
            tot += 1000.0 * (fc - wp) * (hi - lo)
    return tot


# ------------------------------------------------------------------ daily balance

def balance(days, layers, d0, zr0, runoff_frac=0.0, cr=0.0, subsoil_frac=0.0, round_to=None):
    """days: list of dicts with et0, rain, irr, kc, zr, p. Returns per-day dicts.
    round_to: None (exact) or 1.0 to imitate a table that rounds and carries whole millimetres."""
    rnd = (lambda x: x) if round_to is None else (lambda x: round(x / round_to) * round_to)
    out = []
    d, zr_prev = d0, zr0
    for day in days:
        zr = day["zr"]
        taw_prev, taw = taw_layers(layers, zr_prev), taw_layers(layers, zr)
        growth = (taw - taw_prev) * subsoil_frac if zr > zr_prev else 0.0
        d1 = d + growth
        ro = day["rain"] * runoff_frac
        inflow = day["rain"] - ro + day["irr"] + cr
        d2 = d1 - inflow
        dp = max(0.0, -d2)
        d2 = max(0.0, d2)
        raw = day["p"] * taw
        k = ks_eq84(d2, taw, raw)
        etc = day["kc"] * day["et0"]
        eta = min(k * etc, taw - d2)
        d_end = rnd(d2 + eta)
        out.append(dict(d_start=d, growth=growth, runoff=ro, dp=rnd(dp), taw=taw, raw=rnd(raw), ks=k, etc=etc, eta=eta, d_end=d_end,
                        residual=d_end - (d + growth - (day["rain"] - ro) - day["irr"] - cr + eta + dp)))
        d, zr_prev = d_end, zr
    return out


def irrigation(net_mm, eff, area_ha, flow_lps):
    gross = net_mm / eff
    vol = gross * area_ha * 10.0          # 1 mm over 1 ha = 10 m3
    hours = vol / (flow_lps * 3.6)        # 1 L/s = 3.6 m3/h
    return gross, vol, hours
