"""Fictional audit polygons (not farms). Coordinates in UTM 43N (EPSG:32643) on tile 43TDH."""

from pyproj import Transformer

_T = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)


def lonlat(points):
    ring = [list(_T.transform(x, y)) for x, y in points]
    ring.append(ring[0])
    return {"type": "Polygon", "coordinates": [ring]}


# x0, y0 chosen inside the Chuy valley part of 43TDH; deliberately not aligned to the 10 m grid.
POLYGONS = {
    "tiny_0p06ha": [(467003.0, 4739003.0), (467028.0, 4739003.0), (467028.0, 4739027.0), (467003.0, 4739027.0)],
    "narrow_irregular_1p1ha": [(467503.0, 4739103.0), (467903.0, 4739113.0), (467908.0, 4739141.0), (467700.0, 4739150.0), (467498.0, 4739133.0)],
    "large_48ha": [(468007.0, 4738007.0), (468807.0, 4738057.0), (468757.0, 4738607.0), (467997.0, 4738587.0)],
}
