"""Terrain height around a coarse point from the Copernicus DEM GLO-90 (3 arc-second COGs on AWS).

Used to bring ECMWF grid-cell weather down (or up) to the field's height (``downscale.py``). The value
is the mean over a 0.01 deg box centred on the already-rounded point (about 1.1 x 0.8 km, ~12 x 12
pixels), the same resolution at which the point itself is known. Only blocks under that box are read.

Licence: Copernicus DEM GLO-90, free for any use including commercial, attribution
"© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the
European Union and ESA; all rights reserved" (https://spacedata.copernicus.eu/collections/copernicus-digital-elevation-model).
"""

from __future__ import annotations

import math

from .raster import GDAL_ENV, ReadError

PROVIDER = "copernicus-dem"
BASE = "https://copernicus-dem-90m.s3.amazonaws.com"
HALF_BOX_DEG = 0.005
ATTRIBUTION = ("Copernicus DEM GLO-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, "
               "provided under COPERNICUS by the European Union and ESA")


def tile_url(lat: float, lon: float) -> str:
    la, lo = math.floor(lat), math.floor(lon)
    ns, ew = ("N" if la >= 0 else "S"), ("E" if lo >= 0 else "W")
    name = f"Copernicus_DSM_COG_30_{ns}{abs(la):02d}_00_{ew}{abs(lo):03d}_00_DEM"
    return f"{BASE}/{name}/{name}.tif"


def elevation_m(lat: float, lon: float) -> float:
    """Mean terrain height (m, EGM2008) in a 0.01 deg box around (lat, lon). Raises ReadError."""
    import numpy as np
    import rasterio
    from rasterio.windows import from_bounds

    if math.floor(lat - HALF_BOX_DEG) != math.floor(lat + HALF_BOX_DEG) or math.floor(lon - HALF_BOX_DEG) != math.floor(lon + HALF_BOX_DEG):
        lat = min(max(lat, math.floor(lat) + HALF_BOX_DEG), math.floor(lat) + 1 - HALF_BOX_DEG)  # keep the box in one tile
        lon = min(max(lon, math.floor(lon) + HALF_BOX_DEG), math.floor(lon) + 1 - HALF_BOX_DEG)
    try:
        with rasterio.Env(**GDAL_ENV):
            with rasterio.open(tile_url(lat, lon)) as ds:
                w = from_bounds(lon - HALF_BOX_DEG, lat - HALF_BOX_DEG, lon + HALF_BOX_DEG, lat + HALF_BOX_DEG, ds.transform)
                a = ds.read(1, window=w.round_offsets().round_lengths()).astype(float)
                if ds.nodata is not None:
                    a[a == ds.nodata] = np.nan
    except Exception as e:  # noqa: BLE001 - rasterio raises many types; never echo the URL (it holds the point)
        raise ReadError("dem_unavailable", type(e).__name__) from None
    if a.size == 0 or not np.isfinite(a).any() or np.isfinite(a).mean() < 0.5:
        raise ReadError("dem_unavailable", "no valid terrain heights")
    return float(np.nanmean(a))
