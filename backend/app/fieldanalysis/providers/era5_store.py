"""Reader for DALA's ERA5 baseline tiles (built by ``scripts/weather/era5_baseline.py``).

Public, non-field data: one JSON file per 1 x 1 degree tile with daily precipitation and DALA FAO-56 ET0
for each 0.25 deg grid point and every local day of the baseline years, published as assets of the GitHub
release ``weather-baseline`` with ``manifest.json``. A tile's name carries its years
(``n42e074-1991-2025.json``) and a published name is never rewritten, so a tile can be cached for the
life of the process. A separate release from the daily ECMWF tiles, whose publish step prunes every
asset its manifest does not name.

``DALA_BASELINE_STORE_URL`` overrides the location (an https base URL on an allow-listed host).
"""

from __future__ import annotations

import os
import re

from .. import ecmwf_daily as ed
from .. import era5_daily as e5
from .http import ProviderError, get_json

PROVIDER = "era5-baseline-store"
DEFAULT_URL = "https://github.com/Suiunibraev/kg-energy-dashboard/releases/download/weather-baseline"
ALLOWED_HOSTS = frozenset({"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"})
MAX_TILE_BYTES = 4_000_000  # a full 35-year tile is about 1.6-2.5 MB; also bounds parse memory
TILE_FILE_RE = r"[ns][0-9]{2}[ew][0-9]{3}-[0-9]{4}-[0-9]{4}\.json"  # ASCII digits only


def tile_file_ok(fname: str, lat0: int, lon0: int) -> bool:
    return bool(re.fullmatch(TILE_FILE_RE, fname)) and fname.startswith(ed.tile_name(lat0, lon0) + "-")


def base_url() -> str:
    return os.environ.get("DALA_BASELINE_STORE_URL", DEFAULT_URL).rstrip("/")


def fetch_manifest(session=None) -> dict:
    m = get_json(f"{base_url()}/manifest.json", provider=PROVIDER, allowed=ALLOWED_HOSTS, timeout=15,
                 max_bytes=200_000, session=session)
    if not isinstance(m, dict) or m.get("schema") != e5.BASELINE_SCHEMA or not isinstance(m.get("tiles"), dict):
        raise ProviderError(PROVIDER, "bad_response", "unexpected manifest")
    return m


def fetch_tile(manifest: dict, lat0: int, lon0: int, session=None) -> dict:
    fname = manifest["tiles"].get(ed.tile_name(lat0, lon0))
    if fname is None:
        raise ProviderError(PROVIDER, "outside_coverage", "no baseline tile for this point yet")
    if not isinstance(fname, str) or not tile_file_ok(fname, lat0, lon0):
        raise ProviderError(PROVIDER, "bad_response", "unexpected tile name")
    t = get_json(f"{base_url()}/{fname}", provider=PROVIDER, allowed=ALLOWED_HOSTS, timeout=30,
                 max_bytes=MAX_TILE_BYTES, session=session)
    if (not isinstance(t, dict) or t.get("schema") != e5.BASELINE_SCHEMA or t.get("lat0") != lat0
            or t.get("lon0") != lon0 or not isinstance(t.get("points"), list)):
        raise ProviderError(PROVIDER, "bad_response", "unexpected tile")
    return t
