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
was nothing to do. A point whose series cannot be read stops its tile (a tile is complete or not written); the
run goes on with the next tile, publishes what it built and exits 1 if any tile failed. Requests go to the
CDS one at a time; a refused one is retried after minutes, and the run stops when the CDS keeps refusing. The manifest is
rewritten after every finished tile, and a manifest lost from the release is rebuilt from its asset names.

Needs ``CDSAPI_KEY`` (a free Climate Data Store account's API key, with the ERA5 licence accepted) unless
``--from-csv`` gives local files named ``<lat>_<lon>.csv`` (tests). Licence CC BY 4.0 (Copernicus).
Packages: ``scripts/weather/requirements-era5.txt``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.fieldanalysis import ecmwf_daily as ed  # noqa: E402
from app.fieldanalysis import era5_daily as e5  # noqa: E402
from app.fieldanalysis.providers.era5_store import MAX_TILE_BYTES  # noqa: E402  the backend's download limit

LAT_TILES = range(39, 44)  # the daily ECMWF tile area (scripts/weather/ecmwf_ingest.py)
LON_TILES = range(69, 81)
CENTRE = (42.85, 74.6)  # Chuy valley: built first
CDS_URL = "https://cds.climate.copernicus.eu/api"
# Cross-check against the same reanalysis as served by Open-Meteo (review of 92523a1, M1): catches a units or
# accumulation convention that differs from the one assumed here, which the CSV layout alone cannot show.
CROSSCHECK_URL = "https://archive-api.open-meteo.com/v1/archive"
CROSSCHECK_P_RATIO = (0.9, 1.1)      # same ERA5 field, same local days: only rounding and grid choice differ
CROSSCHECK_P_ABS_MM = 10.0           # or within 10 mm a year, for very dry points
CROSSCHECK_ET0_RATIO = (0.8, 1.25)   # Open-Meteo sums hourly FAO-56, DALA uses daily aggregates (few tenths/day)
CROSSCHECK_P_DAILY_MAE_MM = 1.0
CROSSCHECK_MIN_DAYS = 300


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


# Requests go to the CDS one after another: its operators ask for sequential requests, not parallel ones, and may
# suspend accounts that do not comply (forum.ecmwf.int/t/15481). A refused or failed request is tried again after
# these waits; a rejection for "too many requests" needs minutes, not seconds.
RETRY_WAITS_S = (60, 300, 900)
JOB_GRACE_MINUTES = 20  # a job submitted before the deadline is waited for this long after it, then deleted
MAX_CDS_FAILURES_IN_A_ROW = 2  # tiles; then the service is refusing us, and asking on would only make it worse


class CdsError(RuntimeError):
    """The CDS did not deliver one series. ``fatal``: every other request would fail the same way."""

    def __init__(self, message: str, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


class BudgetReached(Exception):
    """The run's time is over in the middle of a tile."""


class SubmitError(RuntimeError):
    """A submission that got no job; ``response`` is the service's answer, if there was one."""

    def __init__(self, message: str, response=None):
        super().__init__(message)
        self.response = response


def submit_once(send, open_=lambda: True):
    """Wrap the client session's ``request``: a POST (it queues a job) that fails is not repeated by the client's own
    retry loop, which would ask again every 60 s and could queue a second job. The caller waits minutes instead.
    Nothing is submitted once ``open_`` is false."""
    def request(method, *args, **kwargs):
        if method.upper() != "POST":
            return send(method, *args, **kwargs)
        if not open_():  # the client's own retries before the submission can take minutes
            raise BudgetReached
        try:
            r = send(method, *args, **kwargs)
        except Exception as exc:
            raise SubmitError(f"submission failed: {type(exc).__name__}: {exc}") from None
        if r.status_code in (408, 429) or r.status_code >= 500:
            raise SubmitError(f"submission answered HTTP {r.status_code}: {r.text[:200]}", r)
        return r
    return request


class Fetcher:
    """One hourly series per point, from the CDS or from local CSV files."""

    deadline = math.inf  # time.monotonic() after which nothing is submitted
    not_before = 0.0     # and before which nothing is (a pause after the CDS refused a whole tile)

    def __init__(self, from_csv: Path | None = None, key: str | None = None, url: str = CDS_URL):
        self.from_csv = from_csv
        self.client = None
        self.key = key = (key or "").strip()  # a pasted newline would make the HTTP client quote the key in an error
        self.fetched = 0  # series received in this run
        if from_csv is None:
            if not key:
                raise SystemExit("CDSAPI_KEY is not set (or pass --from-csv)")
            if not key.isascii() or not key.isprintable() or " " in key:
                raise SystemExit("CDSAPI_KEY contains a space, a line break or another character no key has")
            if not url.startswith("https://cds.climate.copernicus.eu/"):  # the key goes only to the CDS
                raise SystemExit("CDSAPI_URL must be on https://cds.climate.copernicus.eu/")
            import cdsapi
            if ":" in key:
                raise SystemExit("CDSAPI_KEY has the form of the old CDS (user:key); use the current API key")
            self.client = cdsapi.Client(url=url, key=key, quiet=True, progress=False, retry_max=6, sleep_max=60).client
            self.client.session.request = submit_once(self.client.session.request,
                                                      lambda: time.monotonic() <= self.deadline)

    def _reason(self, exc: Exception) -> str:
        """The service's own words on one line (why a request was rejected), never the key."""
        text = " ".join(str(exc).split())
        return (text.replace(self.key, "***") if self.key else text)[:300]

    def series(self, lat: float, lon: float, years: tuple[int, int]) -> str:
        if self.from_csv is not None:
            return (self.from_csv / f"{lat:.2f}_{lon:.2f}.csv").read_text()
        # The first local day (1 Jan) starts at 18:00 UTC on 31 Dec of the year before.
        request = {"variable": list(e5.VARIABLES), "location": {"latitude": lat, "longitude": lon},
                   "date": [f"{years[0] - 1}-12-31/{years[1]}-12-31"], "data_format": "csv"}
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "series"
            return self._from_cds(request, target, f"{lat:.2f},{lon:.2f}")

    def _from_cds(self, request: dict, target: Path, where: str) -> str:
        """Submit, wait and download, with retries. At most one job of the account is active at any time."""
        job = None  # kept while it may still deliver: a lost connection is no reason to ask for the same data again
        try:
            for wait in (*RETRY_WAITS_S, None):
                t0 = time.monotonic()
                try:
                    if job is None:
                        self._until_free()
                        job = self.client.submit(e5.DATASET, request)
                    self._until_ready(job)
                    job.download(str(target))
                    self.fetched += 1
                    print(f"{where}: series received in {time.monotonic() - t0:.0f} s", flush=True)
                    return _csv_text(target.read_bytes())
                except (e5.SeriesError, BudgetReached):
                    raise
                except Exception as exc:  # network or service errors: wait and retry, then give up on this tile
                    text = f"{where}: {type(exc).__name__}: {self._reason(exc)}"
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    final = status is not None and 400 <= status < 500 and status not in (408, 429)
                    if job is None and final:
                        # The key, licence or request was refused: the same for every point, and repeated invalid
                        # requests can get the account disabled.
                        raise CdsError(f"CDS refused the request for {text}", fatal=True) from None
                    if final or type(exc).__name__ == "ProcessingFailedError":
                        job = None  # this job was rejected, failed or is gone (the client reports it in both ways)
                    if wait is None:
                        self.not_before = time.monotonic() + RETRY_WAITS_S[-1]  # the next tile waits as well
                        raise CdsError(f"CDS request failed for {text}") from None
                    if time.monotonic() + wait > self.deadline:
                        raise BudgetReached from None
                    print(f"CDS request for {text}; trying again in {wait} s", flush=True)
                    time.sleep(wait)
        except (CdsError, BudgetReached):
            if job is not None:
                self._delete(job)
            raise
        raise AssertionError("unreachable")

    def _until_free(self) -> None:
        """Return when the account has no queued or running job. One can be left by a submission whose answer was
        lost, or by a run that was stopped. It is waited for, not deleted: it may be the owner's own request."""
        told = False
        while True:
            now = time.monotonic()
            if now > self.deadline or self.not_before > self.deadline:
                raise BudgetReached
            if now < self.not_before:
                time.sleep(self.not_before - now)
                continue
            jobs = self.client.get_jobs(limit=100, sortby="-created", status=["accepted", "running"]).json["jobs"]
            if not any(j["status"] in ("accepted", "running") for j in jobs):
                return
            if not told:
                print("another job of this Copernicus account is still queued or running; waiting for it", flush=True)
                told = True
            time.sleep(60)

    def _until_ready(self, job) -> None:
        pause = 2.0
        while not job.results_ready:  # raises when the job was rejected or failed
            if time.monotonic() > self.deadline + JOB_GRACE_MINUTES * 60:
                raise BudgetReached
            time.sleep(pause)
            pause = min(pause * 1.5, 60.0)

    def _delete(self, job) -> None:
        try:
            job.delete()
        except Exception as exc:  # then the next submission waits until it is no longer active
            print(f"could not delete the abandoned job: {type(exc).__name__}: {self._reason(exc)}", flush=True)


def build_point(fetcher: Fetcher, lat: float, lon: float, years: tuple[int, int]) -> dict:
    rows, info = e5.parse_csv(fetcher.series(lat, lon, years))
    if info and (abs(info["latitude"] - lat) > 1e-3 or abs(info["longitude"] - lon) > 1e-3):
        raise e5.SeriesError(f"series is for {info}, not {lat},{lon}")
    s = e5.point_series(rows, lat, dt.date(years[0], 1, 1), dt.date(years[1], 12, 31))
    print(f"{lat:.2f},{lon:.2f}: {s['windHoursRemoved']} spurious wind hours removed, highest wind kept "
          f"{s['maxWindMs']:.1f} m/s", flush=True)
    rnd = lambda xs: [None if x is None else round(x, 2) for x in xs]  # noqa: E731  0.01 mm
    return {"lat": lat, "lon": lon, "elevationM": round(s["elevationM"], 1),
            "precipMm": rnd(s["precipMm"]), "et0Mm": rnd(s["et0Mm"])}


def _open_meteo_get(params: dict) -> dict:
    import requests
    r = requests.get(CROSSCHECK_URL, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def crosscheck(point: dict, years: tuple[int, int], get=None) -> dict:
    """Compare one built point's last year with Open-Meteo's ERA5 for the same local days.

    Returns ``status`` passed / failed / not_run with the numbers compared. Only coordinates and dates are sent."""
    y = years[1]
    off = (dt.date(y, 1, 1) - dt.date(years[0], 1, 1)).days
    n = (dt.date(y + 1, 1, 1) - dt.date(y, 1, 1)).days
    out = {"year": y, "lat": point["lat"], "lon": point["lon"], "reference": "Open-Meteo archive, models=era5"}
    params = {"latitude": point["lat"], "longitude": point["lon"], "start_date": f"{y}-01-01",
              "end_date": f"{y}-12-31", "daily": "precipitation_sum,et0_fao_evapotranspiration",
              "timezone": "Asia/Bishkek", "models": "era5", "elevation": "nan"}
    try:
        daily = (get or _open_meteo_get)(params)["daily"]
        om_p, om_e = daily["precipitation_sum"], daily["et0_fao_evapotranspiration"]
        if len(om_p) != n or len(om_e) != n:
            raise ValueError(f"{len(om_p)} days returned, {n} expected")
    except Exception as exc:  # unreachable, quota spent or an unexpected answer: say so, never pass
        return {**out, "status": "not_run", "reason": f"{type(exc).__name__}: {str(exc)[:120]}"}
    mine_p, mine_e = point["precipMm"][off:off + n], point["et0Mm"][off:off + n]
    pp = [(a, b) for a, b in zip(mine_p, om_p) if a is not None and b is not None]
    ee = [(a, b) for a, b in zip(mine_e, om_e) if a is not None and b is not None]
    if min(len(pp), len(ee)) < CROSSCHECK_MIN_DAYS:
        return {**out, "status": "not_run", "reason": f"only {min(len(pp), len(ee))} matched days"}
    p_mine, p_om = sum(a for a, _ in pp), sum(b for _, b in pp)
    e_mine, e_om = sum(a for a, _ in ee) / len(ee), sum(b for _, b in ee) / len(ee)
    mae = sum(abs(a - b) for a, b in pp) / len(pp)
    out.update({"days": len(pp), "precipMm": round(p_mine, 1), "precipReferenceMm": round(p_om, 1),
                "et0MeanMm": round(e_mine, 3), "et0MeanReferenceMm": round(e_om, 3), "precipDailyMaeMm": round(mae, 3)})
    problems = []
    if abs(p_mine - p_om) > CROSSCHECK_P_ABS_MM and not (
            p_om > 0 and CROSSCHECK_P_RATIO[0] <= p_mine / p_om <= CROSSCHECK_P_RATIO[1]):
        problems.append("annual precipitation")
    if not (e_om > 0 and CROSSCHECK_ET0_RATIO[0] <= e_mine / e_om <= CROSSCHECK_ET0_RATIO[1]):
        problems.append("mean ET0")
    if mae > CROSSCHECK_P_DAILY_MAE_MM:
        problems.append("daily precipitation")
    return {**out, "status": "failed" if problems else "passed", **({"reason": ", ".join(problems)} if problems else {})}


def _no_nan(name: str):
    raise ValueError(f"{name} in a stored point")


class PointStore:
    """Finished points of tiles that are not published yet, kept between runs: one CDS request can take many minutes,
    so a tile of 16 may not fit into one run. A point made by other code (``stamp``) is not used."""

    def __init__(self, folder: Path | None):
        self.folder = folder
        fa = Path(e5.__file__).parent
        code = ("era5_daily.py", "weather.py", "fao56.py", "providers/openmeteo.py")
        self.stamp = hashlib.sha256(b"".join((fa / f).read_bytes() for f in code)
                                    + Path(__file__).read_bytes()).hexdigest()
        if folder is not None:
            folder.mkdir(parents=True, exist_ok=True)
            # The workflow caches the folder when this file is there: an emptied store must replace the older cache.
            (folder / "store").touch()

    def _file(self, lat: float, lon: float) -> Path:
        return self.folder / f"{lat:.2f}_{lon:.2f}.json"

    def get(self, lat: float, lon: float, years: tuple[int, int]) -> dict | None:
        if self.folder is None:
            return None
        try:
            d = json.loads(self._file(lat, lon).read_text(), parse_constant=_no_nan)
            point = d["point"]
            if (d["stamp"], d["years"]) != (self.stamp, list(years)) or not math.isfinite(point["elevationM"]):
                return None
            # the backend's own checks of a stored point: place, number of days, numbers within plausible limits
            e5.extract_point({"schema": e5.BASELINE_SCHEMA, "start": f"{years[0]}-01-01", "end": f"{years[1]}-12-31",
                              "points": [point] * e5.POINTS_PER_TILE}, 0, lat, lon)
            return point
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def put(self, point: dict, years: tuple[int, int]) -> None:
        if self.folder is not None:
            part = self.folder / "point.part"
            part.write_text(json.dumps({"stamp": self.stamp, "years": list(years), "point": point}, allow_nan=False))
            part.replace(self._file(point["lat"], point["lon"]))

    def drop(self, pts: list[tuple[float, float]]) -> None:
        if self.folder is not None:
            for lat, lon in pts:
                self._file(lat, lon).unlink(missing_ok=True)


def build_tile(fetcher: Fetcher, lat0: int, lon0: int, years: tuple[int, int], workers: int, generated: str,
               store: PointStore) -> dict:
    pts = tile_points(lat0, lon0)
    if workers == 1:  # a plain loop: after a refusal nothing more is requested
        points = []
        for la, lo in pts:
            point = store.get(la, lo, years)
            if point is None:
                point = build_point(fetcher, la, lo, years)
                store.put(point, years)
            points.append(point)
    else:  # local CSV files only
        with ThreadPoolExecutor(max_workers=workers) as ex:
            points = list(ex.map(lambda p: build_point(fetcher, *p, years), pts))
    return {"schema": e5.BASELINE_SCHEMA, "lat0": lat0, "lon0": lon0, "start": f"{years[0]}-01-01",
            "end": f"{years[1]}-12-31", "generatedAt": generated, "dataset": e5.DATASET, "source": e5.SOURCE,
            "units": {"precipMm": "mm per local day", "et0Mm": "mm per local day (FAO-56, DALA)"},
            "timezone": "UTC+06:00 (fixed; Asia/Bishkek's offset since 2005)", "points": points}


TILE_ASSET_RE = re.compile(r"([ns][0-9]{2}[ew][0-9]{3})-([0-9]{4})-([0-9]{4})\.json")


def manifest_from_assets(names: list[str]) -> dict[str, str]:
    """Tile name -> file, rebuilt from a release's asset names (latest end year, then latest start year)."""
    best: dict[str, tuple[tuple[str, str], str]] = {}
    for n in names:
        m = TILE_ASSET_RE.fullmatch(n) if isinstance(n, str) else None
        if m and (m.group(1) not in best or (m.group(3), m.group(2)) > best[m.group(1)][0]):
            best[m.group(1)] = ((m.group(3), m.group(2)), n)
    return {k: v[1] for k, v in sorted(best.items())}


def write_manifest(out: Path, tiles: dict[str, str], generated: str, cross: dict | None = None) -> None:
    tmp = out / "manifest.json.tmp"
    body = {"schema": e5.BASELINE_SCHEMA, "generatedAt": generated, "source": e5.SOURCE,
            "tiles": dict(sorted(tiles.items()))}
    if cross is not None:
        body["crossCheck"] = cross
    tmp.write_text(json.dumps(body, indent=1))
    tmp.replace(out / "manifest.json")


def load_previous(prev: Path | None) -> tuple[dict[str, str], bool]:
    """(tile name -> published file name, rebuilt?) from ``manifest.json``, or else rebuilt from ``release.json``
    (the GitHub API's release object) when the release has tiles but lost its manifest."""
    if prev is None:
        return {}, False
    if not (prev / "manifest.json").exists():
        if (prev / "release.json").exists():
            tiles = manifest_from_assets([a.get("name") for a in json.loads((prev / "release.json").read_text())["assets"]])
            print(f"manifest missing; rebuilt from {len(tiles)} published tile(s)")
            return tiles, True
        return {}, False
    m = json.loads((prev / "manifest.json").read_text())
    if m.get("schema") != e5.BASELINE_SCHEMA or not isinstance(m.get("tiles"), dict):
        raise SystemExit("previous manifest is not a baseline manifest")
    out = {}
    for name, f in m["tiles"].items():
        if not isinstance(f, str) or not TILE_ASSET_RE.fullmatch(f) or TILE_ASSET_RE.fullmatch(f).group(1) != name:
            raise SystemExit(f"unexpected entry in previous manifest: {name!r}: {f!r}")
        out[name] = f
    return out, False


def previous_crosscheck(prev: Path | None) -> dict | None:
    """The cross-check recorded in the previous manifest, if it passed (pre-check of d8f0eb6, F1/F4)."""
    if prev is None or not (prev / "manifest.json").exists():
        return None
    c = json.loads((prev / "manifest.json").read_text()).get("crossCheck")
    return c if isinstance(c, dict) and c.get("status") == "passed" else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--previous", type=Path)
    ap.add_argument("--years", type=parse_years)
    ap.add_argument("--tiles", help="comma-separated tile names, e.g. n42e074 (default: all)")
    ap.add_argument("--max-minutes", type=float, default=300.0)
    ap.add_argument("--workers", type=int, default=1, help="only with --from-csv; CDS requests are sequential")
    ap.add_argument("--from-csv", type=Path)
    ap.add_argument("--points", type=Path, help="folder for the finished points of unfinished tiles, kept between runs")
    ap.add_argument("--crosscheck", choices=("off", "optional", "required", "auto"), default="off",
                    help="compare the first built tile with Open-Meteo's ERA5; a mismatch always stops the run, "
                         "'required' also stops it when the comparison cannot run; 'auto' is 'required' until a "
                         "published manifest records a passed cross-check for the same last year, then keeps that record")
    a = ap.parse_args(argv)
    if a.max_minutes <= 0 or not 1 <= a.workers <= 8:
        ap.error("--max-minutes must be > 0 and --workers 1..8")
    if a.workers > 1 and a.from_csv is None:
        ap.error("CDS requests must be sequential: --workers above 1 needs --from-csv")
    years = a.years or default_years(dt.date.today())
    tiles = all_tiles()
    if a.tiles:
        wanted = set(a.tiles.split(","))
        unknown = wanted - {ed.tile_name(*t) for t in tiles}
        if unknown:
            ap.error(f"unknown tiles: {sorted(unknown)}")
        tiles = [t for t in tiles if ed.tile_name(*t) in wanted]
    published, rebuilt = load_previous(a.previous)
    store = PointStore(a.points)
    for t in tiles:  # points are kept until the published manifest names their tile: publishing can fail
        if published.get(ed.tile_name(*t)) == tile_file(ed.tile_name(*t), years):
            store.drop(tile_points(*t))
    todo = [t for t in tiles if published.get(ed.tile_name(*t)) != tile_file(ed.tile_name(*t), years)]
    print(f"years {years[0]}-{years[1]}: {len(tiles) - len(todo)} tiles already published, {len(todo)} to build")
    if not todo:
        if rebuilt and published:  # the release lost its manifest: publish the rebuilt one (round-2 review, M1)
            a.out.mkdir(parents=True, exist_ok=True)
            write_manifest(a.out, published, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
            print("republishing the manifest rebuilt from the release's assets")
        return 0
    fetcher = Fetcher(a.from_csv, os.environ.get("CDSAPI_KEY"), os.environ.get("CDSAPI_URL", CDS_URL))
    a.out.mkdir(parents=True, exist_ok=True)
    generated = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    t0 = time.monotonic()
    manifest_tiles = dict(published)
    fetcher.deadline = t0 + a.max_minutes * 60  # finished points are kept, so nothing is started late
    built, failed, refused = 0, [], 0
    cross, mode = None, a.crosscheck
    if mode == "auto":
        # The conventions are the same for every tile and run: once a cross-check has passed, its record is kept
        # and later runs need none. Until then no tile is published unchecked (a dry point can hide a wrong
        # accumulation convention from the plausibility limits; pre-check of d8f0eb6, F1).
        # A new year range (one new year each spring) is checked again: one request a year, and it would notice
        # a change in the CDS format (re-review of bc3ac40, R2).
        cross = previous_crosscheck(a.previous)
        if cross is not None and cross.get("year") != years[1]:
            cross = None
        mode = "off" if cross else "required"
        print("cross-check: " + ("passed in an earlier run for these years, record kept" if cross
                                 else "required (none has passed for these years yet)"))
    for lat0, lon0 in todo:
        if (time.monotonic() - t0) / 60 > a.max_minutes:
            print(f"time budget reached; {len(todo) - built - len(failed)} tiles left for the next run")
            break
        name = ed.tile_name(lat0, lon0)
        t1, fetched = time.monotonic(), fetcher.fetched
        try:
            tile = build_tile(fetcher, lat0, lon0, years, a.workers, generated, store)
            refused = 0
        except BudgetReached:
            print(f"::warning::{name} not finished within the time budget; the next run continues it")
            if built == 0 and fetcher.fetched == 0:
                failed.append(name)  # a run that achieved nothing must not look green
            break
        except CdsError as exc:
            failed.append(name)
            refused = 1 if fetcher.fetched > fetched else refused + 1  # points received in between: not in a row
            print(f"::warning::{name} not built: {exc}", flush=True)
            if exc.fatal or refused >= MAX_CDS_FAILURES_IN_A_ROW:
                print("::error::the Climate Data Store is refusing requests; stopping. Finished tiles are published "
                      "and the next daily run continues")
                break
            continue
        except (e5.SeriesError, RuntimeError, OSError, ValueError) as exc:
            refused = 0  # the CDS did answer
            # One bad point must not discard the tiles already built, nor block the tiles after it
            # (pre-check review of 00d24a7, F1); the next run tries this tile again.
            failed.append(name)
            print(f"::warning::{name} not built: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
            continue
        if mode != "off" and cross is None:
            cross = crosscheck(tile["points"][0], years)
            print(f"cross-check with Open-Meteo's ERA5: {json.dumps(cross)}")
            if cross["status"] == "failed" or (cross["status"] == "not_run" and mode == "required"):
                # A convention error affects every tile: publish nothing from this run.
                if cross["status"] == "failed":  # or the next run would compare the same kept points again
                    store.drop(tile_points(lat0, lon0))
                print(f"::error::cross-check {cross['status']}: {cross.get('reason')}; nothing from this run is published")
                return 2
            if cross["status"] == "not_run":
                print(f"::warning::cross-check not run ({cross['reason']}); the daily plausibility checks still applied")
        body = json.dumps(tile, separators=(",", ":"), allow_nan=False)
        if len(body) > MAX_TILE_BYTES:
            failed.append(name)
            print(f"::warning::{name}: {len(body)} bytes is over the backend's limit; not written")
            continue
        fname = tile_file(name, years)
        part = a.out / (fname + ".part")  # renamed only when complete: an interrupted write is never a tile
        part.write_text(body)
        part.replace(a.out / fname)
        manifest_tiles[name] = fname
        built += 1
        # Written after every tile, so a run stopped by the job's time limit still publishes what it built.
        if built == 1 and published:  # what was published before this run: kept one more run by the prune step
            (a.out / "previous-manifest.json").write_text(json.dumps(
                {"schema": e5.BASELINE_SCHEMA, "tiles": dict(sorted(published.items()))}, indent=1))
        write_manifest(a.out, manifest_tiles, generated, cross)
        print(f"{name}: {len(body) / 1e6:.1f} MB in {time.monotonic() - t1:.0f} s", flush=True)
    if failed:
        print(f"{len(failed)} tile(s) failed: {', '.join(failed)}")
    return 1 if failed else 0  # a red run shows a tile that keeps failing; what was built is still published


if __name__ == "__main__":
    sys.exit(main())
