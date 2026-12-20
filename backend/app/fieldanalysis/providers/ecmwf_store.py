"""Reader for DALA's daily ECMWF weather tiles (built by ``scripts/weather/ecmwf_ingest.py``).

The tiles are public, non-field data: 1 x 1 degree JSON files for Kyrgyzstan, published once a day
as assets of the GitHub release ``weather-data`` together with ``manifest.json``, which names the
current tile files. Only the tile holding the requested grid point is downloaded. Tile file names
carry their run and the workflow never rebuilds a published run, so a tile does not change after upload
and can be cached for the day. Names are checked against the scheme ``n42e074-2026121912.json``.

``DALA_WEATHER_STORE_URL`` overrides the location (an https base URL on an allow-listed host).
"""

from __future__ import annotations

import os

from .. import ecmwf_daily as ed
from .http import ProviderError, get_json

PROVIDER = "ecmwf-store"
DEFAULT_URL = "https://github.com/Suiunibraev/kg-energy-dashboard/releases/download/weather-data"
ALLOWED_HOSTS = frozenset({"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"})
MAX_TILE_BYTES = 2_000_000


def base_url() -> str:
    return os.environ.get("DALA_WEATHER_STORE_URL", DEFAULT_URL).rstrip("/")


def fetch_manifest(session=None) -> dict:
    m = get_json(f"{base_url()}/manifest.json", provider=PROVIDER, allowed=ALLOWED_HOSTS, timeout=15,
                 max_bytes=200_000, session=session)
    if not isinstance(m, dict) or m.get("schema") != ed.STORE_SCHEMA or not isinstance(m.get("tiles"), dict) or not m.get("run"):
        raise ProviderError(PROVIDER, "bad_response", "unexpected manifest")
    return m


def fetch_tile(manifest: dict, lat0: int, lon0: int, session=None) -> dict:
    fname = manifest["tiles"].get(ed.tile_name(lat0, lon0))
    if fname is None:
        raise ProviderError(PROVIDER, "outside_coverage", "point is outside the stored weather area")
    if not isinstance(fname, str) or not ed.tile_file_ok(fname, lat0, lon0):  # allow-list of the name scheme
        raise ProviderError(PROVIDER, "bad_response", "unexpected tile name")
    t = get_json(f"{base_url()}/{fname}", provider=PROVIDER, allowed=ALLOWED_HOSTS, timeout=20,
                 max_bytes=MAX_TILE_BYTES, session=session)
    if not isinstance(t, dict) or t.get("schema") != ed.STORE_SCHEMA or t.get("lat0") != lat0 or t.get("lon0") != lon0:
        raise ProviderError(PROVIDER, "bad_response", "unexpected tile")
    return t
