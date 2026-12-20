#!/usr/bin/env python3
"""Build DALA's ERA5 past-years baseline tiles for Kyrgyzstan.

Runs in GitHub Actions (``.github/workflows/weather-baseline.yml``), never on the backend. For every
0.25 deg grid point of the daily ECMWF tile area it downloads the ERA5 hourly time series
(Copernicus Climate Data Store dataset ``reanalysis-era5-single-levels-timeseries``), forms Asia/Bishkek
local days and DALA's FAO-56 ET0 (``backend/app/fieldanalysis/era5_daily.py``, the same ET0 function the
backend uses for the current window) and writes one JSON file per 1 x 1 degree tile:

    python scripts/weather/era5_baseline.py --out OUT [--previous PREV] [--years 1991-2025]
                                            [--tiles n42e074,...] [--max-minutes 300] [--from-csv DIR]

The work is resumable: tiles that ``--previous`` already holds for the same years are skipped, tiles are
built nearest to the Chuy valley first, and no new tile is started after ``--max-minutes``. ``OUT`` gets
the new tiles and a manifest naming every finished tile (earlier ones included), or nothing when there
was nothing to do. A point whose series cannot be read stops its tile: a tile is complete or not written.

Needs ``CDSAPI_KEY`` (a free Climate Data Store account's API key, with the ERA5 licence accepted) unless
``--from-csv`` gives local files named ``<lat>_<lon>.csv`` (tests). Licence CC BY 4.0 (Copernicus).
Packages: ``scripts/weather/requirements-era5.txt``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import os
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.fieldanalysis import ecmwf_daily as ed  # noqa: E402
from app.fieldanalysis import era5_daily as e5  # noqa: E402

LAT_TILES = range(39, 44)  # the daily ECMWF tile area (scripts/weather/ecmwf_ingest.py)
LON_TILES = range(69, 81)
CENTRE = (42.85, 74.6)  # Chuy valley: built first
CDS_URL = "https://cds.climate.copernicus.eu/api"
MAX_TILE_BYTES = 8_000_000  # backend/app/fieldanalysis/providers/era5_store.py


def default_years(today: dt.date) -> tuple[int, int]:
    """Last year whose December is at least 90 days old, so ERA5T (preliminary) has become final ERA5."""
    last = (today - dt.timedelta(days=90)).year - 1
    return e5.FIRST_YEAR, last


def parse_years(s: str) -> tuple[int, int]:
    a, _, b = s.partition("-")
    y0, y1 = int(a), int(b)
    if not (1940 <= y0 <= y1 <= dt.date.today().year - 1):
        raise argparse.ArgumentTypeError("years must be FIRST-LAST, 1940 <= FIRST <= LAST < this year")
    return y0, y1


def tile_file(name: str, years: tuple[int, int]) -> str:
    return f"{name}-{years[0]}-{years[1]}.json"


def all_tiles() -> list[tuple[int, int]]:
    tiles = [(la, lo) for la in LAT_TILES for lo in LON_TILES]
    return sorted(tiles, key=lambda t: (math.hypot(t[0] + 0.5 - CENTRE[0], t[1] + 0.5 - CENTRE[1]), t))


def tile_points(lat0: int, lon0: int) -> list[tuple[float, float]]:
    """Grid points in ``ed.tile_index`` order (lat ascending, then lon ascending)."""
    n = int(round(1 / ed.GRID_STEP))
    return [(round(lat0 + j * ed.GRID_STEP, 2), round(lon0 + i * ed.GRID_STEP, 2)) for j in range(n) for i in range(n)]


def _csv_text(blob: bytes) -> str:
    if blob[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".csv")]
            if len(names) != 1:
                raise e5.SeriesError(f"expected one CSV in the download, found {names}")
            return z.read(names[0]).decode("utf-8")
    return blob.decode("utf-8")


class Fetcher:
    """One hourly series per point, from the CDS or from local CSV files."""

    def __init__(self, from_csv: Path | None = None, key: str | None = None, url: str = CDS_URL):
        self.from_csv = from_csv
        self.client = None
        if from_csv is None:
            if not key:
                raise SystemExit("CDSAPI_KEY is not set (or pass --from-csv)")
            import cdsapi
            self.client = cdsapi.Client(url=url, key=key, quiet=True, progress=False, retry_max=20, sleep_max=60)

    def series(self, lat: float, lon: float, years: tuple[int, int]) -> str:
        if self.from_csv is not None:
            return (self.from_csv / f"{lat:.2f}_{lon:.2f}.csv").read_text()
        # The first local day (1 Jan) starts at 18:00 UTC on 31 Dec of the year before.
        request = {"variable": list(e5.VARIABLES), "location": {"latitude": lat, "longitude": lon},
                   "date": [f"{years[0] - 1}-12-31/{years[1]}-12-31"], "data_format": "csv"}
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "series"
            for attempt in range(3):
                try:
                    self.client.retrieve(e5.DATASET, request).download(str(target))
                    return _csv_text(target.read_bytes())
                except e5.SeriesError:
                    raise
                except Exception as exc:  # network or service errors: retry, then give up on this tile
                    if attempt == 2:
                        raise RuntimeError(f"CDS request failed for {lat:.2f},{lon:.2f}: {type(exc).__name__}") from None
                    time.sleep(30 * (attempt + 1))
        raise AssertionError("unreachable")


def build_point(fetcher: Fetcher, lat: float, lon: float, years: tuple[int, int]) -> dict:
    rows, info = e5.parse_csv(fetcher.series(lat, lon, years))
    if info and (abs(info["latitude"] - lat) > 1e-3 or abs(info["longitude"] - lon) > 1e-3):
        raise e5.SeriesError(f"series is for {info}, not {lat},{lon}")
    s = e5.point_series(rows, lat, dt.date(years[0], 1, 1), dt.date(years[1], 12, 31))
    rnd = lambda xs: [None if x is None else round(x, 2) for x in xs]  # noqa: E731  0.01 mm
    return {"lat": lat, "lon": lon, "elevationM": round(s["elevationM"], 1),
            "precipMm": rnd(s["precipMm"]), "et0Mm": rnd(s["et0Mm"])}


def build_tile(fetcher: Fetcher, lat0: int, lon0: int, years: tuple[int, int], workers: int, generated: str) -> dict:
    pts = tile_points(lat0, lon0)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        points = list(ex.map(lambda p: build_point(fetcher, p[0], p[1], years), pts))
    return {"schema": e5.BASELINE_SCHEMA, "lat0": lat0, "lon0": lon0, "start": f"{years[0]}-01-01",
            "end": f"{years[1]}-12-31", "generatedAt": generated, "dataset": e5.DATASET, "source": e5.SOURCE,
            "units": {"precipMm": "mm per local day", "et0Mm": "mm per local day (FAO-56, DALA)"},
            "timezone": "Asia/Bishkek", "points": points}


def load_previous(prev: Path | None) -> dict[str, str]:
    """Tile name -> published file name, only for files present and well named."""
    if prev is None or not (prev / "manifest.json").exists():
        return {}
    m = json.loads((prev / "manifest.json").read_text())
    if m.get("schema") != e5.BASELINE_SCHEMA or not isinstance(m.get("tiles"), dict):
        raise SystemExit("previous manifest is not a baseline manifest")
    out = {}
    for name, f in m["tiles"].items():
        lat0, lon0 = int(name[1:3]) * (1 if name[0] == "n" else -1), int(name[4:7]) * (1 if name[3] == "e" else -1)
        if ed.tile_name(lat0, lon0) != name or not isinstance(f, str) or not f.startswith(name + "-"):
            raise SystemExit(f"unexpected entry in previous manifest: {name!r}: {f!r}")
        out[name] = f
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--previous", type=Path)
    ap.add_argument("--years", type=parse_years)
    ap.add_argument("--tiles", help="comma-separated tile names, e.g. n42e074 (default: all)")
    ap.add_argument("--max-minutes", type=float, default=300.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--from-csv", type=Path)
    a = ap.parse_args(argv)
    if a.max_minutes <= 0 or not 1 <= a.workers <= 8:
        ap.error("--max-minutes must be > 0 and --workers 1..8")
    years = a.years or default_years(dt.date.today())
    tiles = all_tiles()
    if a.tiles:
        wanted = set(a.tiles.split(","))
        unknown = wanted - {ed.tile_name(*t) for t in tiles}
        if unknown:
            ap.error(f"unknown tiles: {sorted(unknown)}")
        tiles = [t for t in tiles if ed.tile_name(*t) in wanted]
    published = load_previous(a.previous)
    todo = [t for t in tiles if published.get(ed.tile_name(*t)) != tile_file(ed.tile_name(*t), years)]
    print(f"years {years[0]}-{years[1]}: {len(tiles) - len(todo)} tiles already published, {len(todo)} to build")
    if not todo:
        return 0
    fetcher = Fetcher(a.from_csv, os.environ.get("CDSAPI_KEY"), os.environ.get("CDSAPI_URL", CDS_URL))
    a.out.mkdir(parents=True, exist_ok=True)
    generated = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    t0 = time.monotonic()
    manifest_tiles = dict(published)
    built = 0
    for lat0, lon0 in todo:
        if (time.monotonic() - t0) / 60 > a.max_minutes:
            print(f"time budget reached; {len(todo) - built} tiles left for the next run")
            break
        name = ed.tile_name(lat0, lon0)
        t1 = time.monotonic()
        tile = build_tile(fetcher, lat0, lon0, years, a.workers, generated)
        body = json.dumps(tile, separators=(",", ":"), allow_nan=False)
        if len(body) > MAX_TILE_BYTES:
            raise SystemExit(f"{name}: {len(body)} bytes is over the backend's limit")
        fname = tile_file(name, years)
        (a.out / fname).write_text(body)
        manifest_tiles[name] = fname
        built += 1
        print(f"{name}: {len(body) / 1e6:.1f} MB in {time.monotonic() - t1:.0f} s")
    if built:
        (a.out / "manifest.json").write_text(json.dumps(
            {"schema": e5.BASELINE_SCHEMA, "generatedAt": generated, "source": e5.SOURCE,
             "tiles": dict(sorted(manifest_tiles.items()))}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
