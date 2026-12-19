#!/usr/bin/env python3
"""Independent irrigation arithmetic check (used by the dala-math skill and by a regression test).

Deliberately does NOT import the DALA engine: it is the second, independent calculation that the
engine's results are compared against. Arithmetic only. It says nothing about field accuracy.

Definitions and units
  net depth   d_net  [mm]    water that must reach the root zone
  area        A      [ha]    1 ha = 10 000 m2, so 1 mm over 1 ha = 10 m3 (exact)
  efficiency  eta    [-]     fraction of pumped water reaching the root zone, 0 < eta <= 1
  flow        Q      [m3/h]  delivery rate at the field (1 L/s = 3.6 m3/h, exact)
  window      H      [h]     pumping hours available on one calendar date, 0 < H <= 24

  V_net   = 10 * d_net * A          [m3]
  V_gross = V_net / eta             [m3]
  hours   = V_gross / Q             [h]
  feasible within the window  <=>  hours <= H

Example: python scripts/dala/irrigation_check.py --net-mm 10 --area-ha 1 --efficiency 0.8 --flow-m3h 10
Exit code: 0 feasible, 1 not feasible within the window, 2 invalid input.
"""

from __future__ import annotations

import argparse
import json
import math
import sys

M3_PER_MM_HA = 10.0  # exact: 0.001 m * 10 000 m2
M3H_PER_LS = 3.6  # exact: 0.001 m3 * 3600 s
FEASIBILITY_TOLERANCE_H = 1e-9  # floating-point slack only; not an agronomic tolerance


def irrigation_check(net_mm: float, area_ha: float, efficiency: float, flow_m3h: float, hours_available: float = 24.0) -> dict:
    """Return volumes, pumping hours and feasibility. Raises ValueError on impossible inputs."""
    for name, v in (("net_mm", net_mm), ("area_ha", area_ha), ("efficiency", efficiency), ("flow_m3h", flow_m3h), ("hours_available", hours_available)):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
            raise ValueError(f"{name} must be a finite number")
    if net_mm < 0:
        raise ValueError("net_mm must be >= 0")
    if area_ha <= 0:
        raise ValueError("area_ha must be > 0")
    if not 0 < efficiency <= 1:
        raise ValueError("efficiency is a fraction in (0, 1]; 80 % is 0.8, not 80")
    if flow_m3h <= 0:
        raise ValueError("flow_m3h must be > 0 (an unknown flow is unknown, not zero)")
    if not 0 < hours_available <= 24:
        raise ValueError("hours_available must be in (0, 24] for one calendar date")
    v_net = M3_PER_MM_HA * net_mm * area_ha
    v_gross = v_net / efficiency
    hours = v_gross / flow_m3h
    return {
        "netVolumeM3": v_net,
        "grossVolumeM3": v_gross,
        "grossDepthMm": net_mm / efficiency,
        "pumpHours": hours,
        "hoursAvailable": hours_available,
        "feasible": hours <= hours_available + FEASIBILITY_TOLERANCE_H,
        "maxNetMmInWindow": hours_available * flow_m3h * efficiency / (M3_PER_MM_HA * area_ha),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--net-mm", type=float, required=True)
    ap.add_argument("--area-ha", type=float, required=True)
    ap.add_argument("--efficiency", type=float, required=True, help="fraction, e.g. 0.8")
    flow = ap.add_mutually_exclusive_group(required=True)
    flow.add_argument("--flow-m3h", type=float)
    flow.add_argument("--flow-ls", type=float)
    ap.add_argument("--hours-available", type=float, default=24.0)
    a = ap.parse_args(argv)
    q = a.flow_m3h if a.flow_m3h is not None else a.flow_ls * M3H_PER_LS
    try:
        out = irrigation_check(a.net_mm, a.area_ha, a.efficiency, q, a.hours_available)
    except ValueError as e:
        print(f"invalid input: {e}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2))
    if not out["feasible"]:
        print(f"NOT FEASIBLE: {out['pumpHours']:.2f} h needed, {out['hoursAvailable']:g} h available on one date", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
