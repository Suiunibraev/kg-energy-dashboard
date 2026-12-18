#!/usr/bin/env python3
"""Generate geodesic reference values for the My Land geometry tests (Reference A).

Usage (from the repository root):

    pip install pyproj
    python3 tools/land/make_geodesic_fixtures.py

Writes frontend/lib/land/__tests__/fixtures/geodesic-reference.json.

pyproj.Geod(ellps="WGS84") wraps PROJ's geodesic module, which is the C implementation of
GeographicLib by C. F. F. Karney ("Algorithms for geodesics", J. Geodesy 87:43-55, 2013).
The frontend uses the JavaScript port (geographiclib-geodesic). These values are therefore an
independent *implementation* of the same algorithm (different language, different code base,
different floating-point evaluation order), not an independent *algorithm*. The independent
method check (authalic-latitude quadrangle formula) lives in geometry.test.ts.

Coordinates are [lon, lat] in degrees, rounded to 8 decimals so that the frontend's
normalisation (also 8 decimals) does not alter them.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pyproj
from pyproj import Geod

GEOD = Geod(ellps="WGS84")
OUT = Path(__file__).resolve().parents[2] / "frontend/lib/land/__tests__/fixtures/geodesic-reference.json"


def r8(v: float) -> float:
    return round(v, 8)


def ring(points: list[tuple[float, float]]) -> list[list[float]]:
    pts = [[r8(lon), r8(lat)] for lon, lat in points]
    return pts + [pts[0]]


def geodesic_square(lon0: float, lat0: float, side: float) -> list[tuple[float, float]]:
    """Start at (lon0, lat0), go `side` metres east, north, west (geodesic direct problem)."""
    lon1, lat1, _ = GEOD.fwd(lon0, lat0, 90, side)
    lon2, lat2, _ = GEOD.fwd(lon1, lat1, 0, side)
    lon3, lat3, _ = GEOD.fwd(lon0, lat0, 0, side)
    return [(lon0, lat0), (lon1, lat1), (lon2, lat2), (lon3, lat3)]


FIXTURES: dict[str, tuple[str, list[tuple[float, float]]]] = {
    "square_1ha_chuy": (
        "~100 m x 100 m square near Bishkek (Chuy valley), ~1 ha",
        [(74.6, 42.85), (74.60122545, 42.85), (74.60122545, 42.85089932), (74.6, 42.85089932)],
    ),
    "irregular_100ha_chuy": (
        "irregular 7-vertex field ~100 ha, Chuy valley ~42.8N 74.6E (counter-clockwise)",
        [
            (74.5900, 42.8000), (74.6020, 42.7985), (74.6045, 42.8040), (74.6030, 42.8085),
            (74.5975, 42.8092), (74.5912, 42.8070), (74.5890, 42.8030),
        ],
    ),
    "irregular_100ha_chuy_cw": (
        "same field as irregular_100ha_chuy, clockwise vertex order",
        [
            (74.5890, 42.8030), (74.5912, 42.8070), (74.5975, 42.8092), (74.6030, 42.8085),
            (74.6045, 42.8040), (74.6020, 42.7985), (74.5900, 42.8000),
        ],
    ),
    "thin_strip": (
        "long thin strip ~2 km x 10 m near Tokmok",
        [(75.3000, 42.8300), (75.3245, 42.8300), (75.3245, 42.83009), (75.3000, 42.83009)],
    ),
    "l_shape_concave": (
        "concave L-shaped field, ~600 m arms, near Kant",
        [
            (74.8500, 42.8900), (74.8574, 42.8900), (74.8574, 42.8927), (74.8537, 42.8927),
            (74.8537, 42.8954), (74.8500, 42.8954),
        ],
    ),
    "osh_10km2": (
        "~10 km2 hexagon near Osh ~40.5N 72.8E",
        [
            (72.7800, 40.4850), (72.8150, 40.4820), (72.8240, 40.4990), (72.8160, 40.5140),
            (72.7820, 40.5160), (72.7730, 40.5000),
        ],
    ),
    "high_latitude": (
        "~1 km2 field at 69.6N (northern Norway)",
        [(18.9000, 69.6000), (18.9260, 69.6000), (18.9260, 69.6090), (18.9000, 69.6090)],
    ),
    "equator": (
        "~1.2 km2 field straddling the equator, Kenya 37E",
        [(37.0000, -0.0050), (37.0100, -0.0050), (37.0110, 0.0055), (36.9995, 0.0050)],
    ),
    "southern_western": (
        "field in the southern/western hemispheres (Pampas, Argentina)",
        [(-60.5000, -34.6000), (-60.4880, -34.6010), (-60.4870, -34.5910), (-60.4995, -34.5900)],
    ),
    "geodesic_square_100m": (
        "100 m x 100 m square built by the geodesic direct problem from 42.85N 74.6E",
        geodesic_square(74.6, 42.85, 100.0),
    ),
}

LINES: dict[str, list[tuple[float, float]]] = {
    "bishkek_osh": [(74.5698, 42.8746), (72.7985, 40.5283)],
    "field_edge_3pt": [(74.59, 42.80), (74.602, 42.7985), (74.6045, 42.804)],
}


def main() -> None:
    out: dict = {
        "generator": "tools/land/make_geodesic_fixtures.py",
        "pyproj_version": pyproj.__version__,
        "proj_version": pyproj.proj_version_str,
        "ellipsoid": {"name": "WGS84", "a": GEOD.a, "f": GEOD.f},
        "note": (
            "pyproj.Geod wraps PROJ's geodesic.c, the C implementation of GeographicLib (Karney 2013). "
            "Independent implementation of the same algorithm, not an independent algorithm."
        ),
        "polygons": {},
        "lines": {},
    }
    for key, (desc, pts) in FIXTURES.items():
        coords = ring(pts)
        lons = [p[0] for p in coords]
        lats = [p[1] for p in coords]
        signed_area, perimeter = GEOD.polygon_area_perimeter(lons, lats)
        out["polygons"][key] = {
            "description": desc,
            "coordinates": coords,
            "signedAreaM2": signed_area,
            "areaM2": abs(signed_area),
            "perimeterM": perimeter,
        }
    for key, pts in LINES.items():
        lons = [r8(p[0]) for p in pts]
        lats = [r8(p[1]) for p in pts]
        out["lines"][key] = {"coordinates": [[a, b] for a, b in zip(lons, lats)], "lengthM": GEOD.line_length(lons, lats)}

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    for key, v in out["polygons"].items():
        print(f"{key:28s} area {v['areaM2']:>16.4f} m2  perimeter {v['perimeterM']:>12.4f} m")
    assert math.isfinite(out["polygons"]["square_1ha_chuy"]["areaM2"])


if __name__ == "__main__":
    main()
