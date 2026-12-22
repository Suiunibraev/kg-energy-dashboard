"""Sentinel-2 L2A scene discovery and windowed reads.

Source: Element 84 Earth Search, collection ``sentinel-2-c1-l2a`` (Sentinel-2 Collection 1 Level-2A
COGs in the AWS Open Data bucket ``e84-earth-search-sentinel-data``). Copernicus Sentinel data
are free and open (Copernicus legal notice); attribution "Contains modified Copernicus Sentinel
data [year]". No account or key is needed. Accessed 2026-12-18.

Discovery has two interchangeable adapters:
  * ``EarthSearchStac``: STAC API search (``earth-search.aws.element84.com``), the normal path.
  * ``S3Inventory``: lists the public bucket by MGRS tile and month and reads each item's own STAC
    JSON. Same items, same metadata; used when the STAC API is unreachable.
Both return :class:`SceneRef`. Reads are windowed COG range requests through GDAL/rasterio: only
the blocks under the field are fetched, never a whole tile.
"""

from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Iterable

import requests

from ..indices import BandMeta, MetadataError, check_band_meta
from .http import ProviderError, check_host, get_json

PROVIDER = "earth-search"
COLLECTION = "sentinel-2-c1-l2a"
STAC_URL = "https://earth-search.aws.element84.com/v1/search"
BUCKET_URL = "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com"
ALLOWED_HOSTS = frozenset({"earth-search.aws.element84.com", "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com"})
ASSETS = ("red", "nir", "nir08", "swir16", "scl")
MAX_ITEMS = 60  # discovery cap per request


@dataclass
class AssetRef:
    href: str
    meta: BandMeta | None  # None for SCL (categorical)
    resolution_m: int
    transform: tuple[float, ...]
    shape: tuple[int, int]
    checksum: str | None


@dataclass
class SceneRef:
    id: str
    collection: str
    datetime: str  # acquisition UTC, ISO 8601
    platform: str
    mgrs_tile: str
    epsg: int
    processing_baseline: str | None
    cloud_cover: float | None
    updated: str | None
    datatake_id: str | None
    assets: dict[str, AssetRef] = field(default_factory=dict)
    provider: str = PROVIDER

    @property
    def date(self) -> str:
        return self.datetime[:10]


def parse_item(item: dict) -> SceneRef:
    """STAC item -> SceneRef, validating band metadata (raises MetadataError on ambiguity)."""
    props = item.get("properties") or {}
    baseline = props.get("s2:processing_baseline")
    if not item.get("id") or not isinstance(props.get("datetime"), str):
        raise MetadataError("ambiguous_metadata", "missing id or acquisition time")
    epsg = props.get("proj:epsg")
    if epsg is None:
        code = props.get("proj:code")  # newer STAC projection extension
        if isinstance(code, str) and code.startswith("EPSG:"):
            epsg = int(code.split(":")[1])
    if epsg is None:
        raise MetadataError("ambiguous_metadata", "missing projection")
    assets: dict[str, AssetRef] = {}
    for key in ASSETS:
        a = item.get("assets", {}).get(key)
        if not a or not a.get("href"):
            raise MetadataError("missing_asset", f"asset {key} missing")
        bands = a.get("raster:bands") or [{}]
        meta = None if key == "scl" else check_band_meta(bands[0], baseline)
        res = int(bands[0].get("spatial_resolution") or a.get("gsd") or 0)
        transform = tuple(a.get("proj:transform") or ())
        shape = tuple(a.get("proj:shape") or ())
        if res not in (10, 20) or len(transform) < 6 or len(shape) != 2:
            raise MetadataError("ambiguous_metadata", f"asset {key} lacks grid metadata")
        check_host(a["href"], ALLOWED_HOSTS, PROVIDER)
        assets[key] = AssetRef(a["href"], meta, res, transform[:6], (int(shape[0]), int(shape[1])), a.get("file:checksum"))
    if assets["red"].resolution_m != 10 or assets["nir"].resolution_m != 10:
        raise MetadataError("ambiguous_metadata", "B04/B08 are not 10 m")
    if any(assets[k].resolution_m != 20 for k in ("nir08", "swir16", "scl")):
        raise MetadataError("ambiguous_metadata", "B8A/B11/SCL are not 20 m")
    tile = props.get("grid:code", "").replace("MGRS-", "") or (
        f"{props.get('mgrs:utm_zone')}{props.get('mgrs:latitude_band')}{props.get('mgrs:grid_square')}"
    )
    return SceneRef(
        id=item["id"], collection=item.get("collection", COLLECTION), datetime=props["datetime"],
        platform=props.get("platform", ""), mgrs_tile=tile, epsg=int(epsg), processing_baseline=baseline,
        cloud_cover=props.get("eo:cloud_cover"), updated=props.get("updated"), datatake_id=props.get("s2:datatake_id"),
        assets=assets,
    )


def deduplicate(scenes: Iterable[SceneRef]) -> tuple[list[SceneRef], list[dict]]:
    """Keep one item per (tile, platform, sensing time to the minute). Reprocessed copies of the
    same pass (other processing baseline or later ``updated``) are dropped in favour of the newest
    baseline. Different MGRS tiles of the same pass are kept here and resolved per field by
    coverage in the analysis step. Returns (kept, dropped-with-reason)."""
    best: dict[tuple, SceneRef] = {}
    dropped: list[dict] = []
    for s in scenes:
        key = (s.mgrs_tile, s.platform, s.datetime[:16])
        cur = best.get(key)
        if cur is None:
            best[key] = s
            continue
        newer = (s.processing_baseline or "", s.updated or "") > (cur.processing_baseline or "", cur.updated or "")
        loser = cur if newer else s
        if newer:
            best[key] = s
        dropped.append({"id": loser.id, "reason": "reprocessed_duplicate"})
    kept = sorted(best.values(), key=lambda x: (x.datetime, x.mgrs_tile))
    return kept, dropped


def same_pass_groups(scenes: list[SceneRef]) -> dict[tuple, list[SceneRef]]:
    """Overlapping tiles from one orbit pass share platform and datatake (or sensing minute)."""
    groups: dict[tuple, list[SceneRef]] = {}
    for s in scenes:
        key = (s.platform, s.datatake_id or s.datetime[:16])
        groups.setdefault(key, []).append(s)
    return groups


class EarthSearchStac:
    name = "earth-search-stac"

    def __init__(self, session: requests.Session | None = None, timeout: float = 20.0):
        self.session = session
        self.timeout = timeout

    def search(self, bbox: tuple[float, float, float, float], start: str, end: str, limit: int = MAX_ITEMS) -> list[dict]:
        body = {
            "collections": [COLLECTION],
            "bbox": list(bbox),
            "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
            "limit": min(limit, MAX_ITEMS),
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        }
        data = get_json(STAC_URL, provider=PROVIDER, allowed=ALLOWED_HOSTS, method="POST", json_body=body,
                        timeout=self.timeout, session=self.session)
        return list(data.get("features", []))[:limit]


class S3Inventory:
    """Lists ``sentinel-2-c1-l2a/{zone}/{band}/{square}/{year}/{month}/`` and fetches item JSONs."""

    name = "earth-search-s3-inventory"
    _ID = re.compile(r"S2[ABC]_T(\d{2}[A-Z]{3})_(\d{8})T(\d{6})_L2A")

    def __init__(self, session: requests.Session | None = None, timeout: float = 15.0):
        self.session = session or requests.Session()
        self.timeout = timeout

    def _list(self, prefix: str) -> list[str]:
        url = f"{BUCKET_URL}/"
        check_host(url, ALLOWED_HOSTS, PROVIDER)
        try:
            r = self.session.get(url, params={"list-type": "2", "prefix": prefix, "delimiter": "/"}, timeout=(5, self.timeout))
        except (requests.Timeout, requests.ConnectionError) as e:
            raise ProviderError(PROVIDER, "unreachable", type(e).__name__) from None
        if r.status_code != 200:
            raise ProviderError(PROVIDER, "http_error", f"HTTP {r.status_code}")
        root = ET.fromstring(r.content)
        ns = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
        return [p.text for p in root.findall("s3:CommonPrefixes/s3:Prefix", ns) if p.text]

    def search(self, tiles: list[str], start: str, end: str, limit: int = MAX_ITEMS) -> list[dict]:
        d0 = dt.date.fromisoformat(start)
        d1 = dt.date.fromisoformat(end)
        months = []
        y, m = d0.year, d0.month
        while (y, m) <= (d1.year, d1.month):
            months.append((y, m))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        if len(months) * len(tiles) > 48:
            raise ProviderError(PROVIDER, "too_many_requests", "date range too long for the inventory adapter")
        prefixes = []
        for tile in tiles:
            zone, band, sq = tile[:2], tile[2], tile[3:]
            for y, m in months:
                for p in self._list(f"{COLLECTION}/{zone}/{band}/{sq}/{y}/{m}/"):
                    mt = self._ID.search(p)
                    if not mt:
                        continue
                    day = dt.datetime.strptime(mt.group(2), "%Y%m%d").date()
                    if d0 <= day <= d1:
                        prefixes.append((mt.group(2) + mt.group(3), p))
        prefixes.sort(reverse=True)
        items = []
        for _, p in prefixes[:limit]:
            item_id = p.rstrip("/").split("/")[-1]
            items.append(get_json(f"{BUCKET_URL}/{p}{item_id}.json", provider=PROVIDER, allowed=ALLOWED_HOSTS,
                                  timeout=self.timeout, session=self.session))
        return items
