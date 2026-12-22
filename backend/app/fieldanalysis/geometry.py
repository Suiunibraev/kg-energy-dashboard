"""Server-side validation of an analysis boundary and projection helpers.

The boundary arrives as a GeoJSON Polygon in WGS 84 with [lon, lat] order. It is validated,
measured on the ellipsoid and projected with pyproj (always_xy=True so axis order is lon, lat
regardless of CRS definitions). It is never logged or stored.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from pyproj import Geod, Transformer
from shapely.geometry import Polygon, shape
import numpy as np
import shapely

from .fao56 import InputError
from .providers.raster import MAX_WINDOW_PIXELS

# Central Asia window that contains Kyrgyzstan with margin. A [lat, lon] swap of a Kyrgyz field
# lands at lon 39-43, lat 69-80 and is rejected here.
SUPPORTED_BBOX = (66.0, 36.0, 82.0, 46.0)
MAX_VERTICES = 2000
MIN_AREA_M2 = 100.0
MAX_AREA_HA = 500.0  # bounds pixels per request: 500 ha = 50,000 pixels at 10 m
MAX_ACROSS_M = 10_000.0  # corner to corner of the bounding box; a square 500 ha field has 3.2 km (DECISIONS D-PERF-05)
READ_MARGIN_M = 120.0  # a read is up to this much wider and higher than the field: 20 m alignment and the cloud buffer

_GEOD = Geod(ellps="WGS84")


@dataclass
class Boundary:
    polygon: Polygon  # lon/lat
    area_m2: float
    centroid: tuple[float, float]  # lon, lat
    bbox: tuple[float, float, float, float]

    @property
    def area_ha(self) -> float:
        return self.area_m2 / 1e4


def parse_boundary(geojson: dict) -> Boundary:
    if not isinstance(geojson, dict) or geojson.get("type") != "Polygon":
        raise InputError("not_polygon", "boundary must be a GeoJSON Polygon")
    coords = geojson.get("coordinates")
    if not isinstance(coords, list) or len(coords) != 1:
        raise InputError("holes_not_supported", "exactly one ring is required")
    ring = coords[0]
    if not isinstance(ring, list) or len(ring) < 4:
        raise InputError("too_few_vertices", "a polygon ring needs at least 4 positions")
    if len(ring) > MAX_VERTICES + 1:
        raise InputError("too_many_vertices", f"at most {MAX_VERTICES} vertices")
    pts = []
    for p in ring:
        if not (isinstance(p, (list, tuple)) and len(p) >= 2):
            raise InputError("invalid_coordinate", "each position must be [lon, lat]")
        lon, lat = float(p[0]), float(p[1])
        if not (math.isfinite(lon) and math.isfinite(lat)) or not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise InputError("invalid_coordinate", "coordinate out of range")
        pts.append((lon, lat))
    if pts[0] != pts[-1]:
        raise InputError("not_closed", "ring must be closed")
    w, s, e, n = SUPPORTED_BBOX
    if not all(w <= lon <= e and s <= lat <= n for lon, lat in pts):
        raise InputError(
            "outside_supported_region",
            "boundary is outside the supported region (Kyrgyzstan and surroundings); check [lon, lat] order",
        )
    poly = shape({"type": "Polygon", "coordinates": [pts]})
    if not poly.is_valid:
        raise InputError("self_intersection", "boundary is not a valid simple polygon")
    area, _ = _GEOD.polygon_area_perimeter([p[0] for p in pts], [p[1] for p in pts])
    area = abs(area)
    if area < MIN_AREA_M2:
        raise InputError("too_small", f"field smaller than {MIN_AREA_M2:.0f} m2")
    if area > MAX_AREA_HA * 1e4:
        raise InputError("too_large", f"analysis is limited to {MAX_AREA_HA:.0f} ha per field")
    w, s, e, n = poly.bounds
    if _GEOD.inv(w, s, e, n)[2] > MAX_ACROSS_M or not _fits_one_read(poly):
        raise InputError("too_spread_out", "The field is too long or too spread out for one satellite image. Draw it as separate parts.")
    c = poly.centroid
    return Boundary(polygon=poly, area_m2=area, centroid=(c.x, c.y), bbox=poly.bounds)


def _fits_one_read(poly_lonlat: Polygon) -> bool:
    """Whether the 10 m window around the field stays within the read limit, on the grid of every UTM zone whose images
    may cover it (near a zone edge also the neighbour's). Otherwise every read would be refused later."""
    lon, lat = poly_lonlat.centroid.coords[0]
    for epsg in {utm_epsg(lon + d, lat) for d in (-0.5, 0.0, 0.5)}:
        x0, y0, x1, y1 = to_crs(poly_lonlat, epsg).bounds
        if (x1 - x0 + READ_MARGIN_M) * (y1 - y0 + READ_MARGIN_M) > MAX_WINDOW_PIXELS * 100:
            return False
    return True


def to_crs(poly_lonlat: Polygon, epsg: int) -> Polygon:
    t = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    return shapely.transform(poly_lonlat, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))


def from_crs_points(points: list[tuple[float, float]], epsg: int) -> list[tuple[float, float]]:
    t = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)
    return [t.transform(x, y) for x, y in points]


def utm_epsg(lon: float, lat: float) -> int:
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


def coarse_point(lon: float, lat: float, step: float = 0.01) -> tuple[float, float]:
    """Round to a ~1 km grid before any provider query, so a point query does not reveal the field."""
    return round(round(lon / step) * step, 4), round(round(lat / step) * step, 4)


def coarse_bbox(bbox: tuple[float, float, float, float], step: float = 0.01) -> tuple[float, float, float, float]:
    w, s, e, n = bbox
    return (
        math.floor(w / step) * step, math.floor(s / step) * step, math.ceil(e / step) * step, math.ceil(n / step) * step,
    )


_LAT_BANDS = "CDEFGHJKLMNPQRSTUVWX"
_ROW_LETTERS = "ABCDEFGHJKLMNPQRSTUV"
_COL_SETS = {1: "ABCDEFGH", 2: "JKLMNPQR", 0: "STUVWXYZ"}


def mgrs_tile(lon: float, lat: float, zone: int | None = None) -> str:
    """MGRS 100 km square id (e.g. '43TDH') for latitudes 0-84 N (Sentinel-2 tiling).
    Norway/Svalbard zone exceptions are irrelevant for Central Asia and not handled."""
    if not 0 <= lat < 84:
        raise InputError("mgrs_range", "MGRS helper supports 0-84 N only")
    zone = zone or int((lon + 180) // 6) + 1
    band = _LAT_BANDS[int((lat + 80) // 8)]
    t = Transformer.from_crs("EPSG:4326", f"EPSG:{32600 + zone}", always_xy=True)
    x, y = t.transform(lon, lat)
    col = _COL_SETS[zone % 3][int(x // 100000) - 1]
    row_idx = int(y // 100000) % 20
    if zone % 2 == 0:
        row_idx = (row_idx + 5) % 20
    return f"{zone}{band}{col}{_ROW_LETTERS[row_idx]}"


def mgrs_tiles_for_bbox(bbox: tuple[float, float, float, float], samples: int = 5) -> list[str]:
    w, s, e, n = bbox
    tiles = set()
    for i in range(samples):
        for j in range(samples):
            lon = w + (e - w) * i / (samples - 1)
            lat = s + (n - s) * j / (samples - 1)
            tiles.add(mgrs_tile(lon, lat))
            # Near a zone edge the neighbouring zone's tiles (which overlap by ~10 km) also cover it.
            zone = int((lon + 180) // 6) + 1
            west_edge = (zone - 1) * 6 - 180
            if lon - west_edge < 0.5:
                tiles.add(mgrs_tile(lon, lat, zone - 1))
            elif west_edge + 6 - lon < 0.5:
                tiles.add(mgrs_tile(lon, lat, zone + 1))
    return sorted(tiles)


def union_area_ha(boundaries: list[dict]) -> tuple[float, float]:
    """(sum of areas, area of the union) in ha, projected to a common equal-area CRS (EPSG:6933
    is global; for Kyrgyzstan a local LAEA keeps error < 1e-4). Use the union for totals so
    overlapping fields are not counted twice."""
    from shapely.ops import unary_union

    polys = [parse_boundary(b) for b in boundaries]
    lon0 = sum(p.centroid[0] for p in polys) / len(polys)
    lat0 = sum(p.centroid[1] for p in polys) / len(polys)
    t = Transformer.from_crs("EPSG:4326", f"+proj=laea +lat_0={lat0} +lon_0={lon0} +datum=WGS84 +units=m", always_xy=True)
    proj = [shapely.transform(p.polygon, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1]))) for p in polys]
    return sum(p.area for p in proj) / 1e4, unary_union(proj).area / 1e4
