#!/usr/bin/env python3
"""Build DALA's daily ECMWF weather tiles for Kyrgyzstan.

Runs once a day in GitHub Actions (``.github/workflows/weather-ingest.yml``), not on the backend:
a run needs a few hundred field downloads, far too many for one web request.

For the newest complete 12 UTC IFS open-data run it reads only the surface fields that the daily
aggregation needs (byte ranges listed in each step's ``.index``), crops them to the Kyrgyzstan box,
aggregates local days (``backend/app/fieldanalysis/ecmwf_daily.py``), merges them with the previous
tiles and writes 1 x 1 degree tiles plus a manifest:

    python scripts/weather/ecmwf_ingest.py --out OUT_DIR [--previous PREV_DIR] [--run 2026121912]
                                           [--backfill-days 62] [--forecast-days 8] [--force]

Exits 0 without writing anything when ``--previous`` already holds the newest run.

Past days come from the run issued 12 h before each day began (lead 6-30 h); missing past days are
backfilled from the archive, which goes back to 2023. Nothing is invented: a field that cannot be
read leaves its days missing.

Sources (same files): Google Cloud ``storage.googleapis.com/ecmwf-open-data`` first, then AWS
``ecmwf-forecasts.s3.eu-central-1.amazonaws.com``. Licence CC BY 4.0, attribution "ECMWF".
Needs ``eccodes``, ``numpy`` and ``requests`` (``scripts/weather/requirements.txt``).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.fieldanalysis import ecmwf_daily as ed  # noqa: E402

MIRRORS = (
    "https://storage.googleapis.com/ecmwf-open-data",
    "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com",
)
# Kyrgyzstan (39.2-43.3 N, 69.2-80.3 E) with margin; whole 1-degree tiles.
LAT_TILES = range(39, 44)
LON_TILES = range(69, 81)
LATS = np.round(np.arange(LAT_TILES.start, LAT_TILES.stop, ed.GRID_STEP), 2)
LONS = np.round(np.arange(LON_TILES.start, LON_TILES.stop, ed.GRID_STEP), 2)
PAST_KEEP_DAYS = 65
SOURCE = {
    "name": "ECMWF IFS HRES open data (0.25 deg)",
    "url": "https://www.ecmwf.int/en/forecasts/datasets/open-data",
    "licence": "CC BY 4.0",
    "attribution": "Contains ECMWF open data, licensed under CC BY 4.0",
}
UA = "DALA-weather-ingest/1 (+https://github.com/Suiunibraev/kg-energy-dashboard)"


class FetchError(RuntimeError):
    pass


def run_id(t: dt.datetime) -> str:
    return t.strftime("%Y%m%d%H")


def parse_run(s: str) -> dt.datetime:
    t = dt.datetime.strptime(s, "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
    if t.hour != ed.RUN_HOUR_UTC:
        raise SystemExit(f"--run must be a {ed.RUN_HOUR_UTC:02d} UTC run, got {s}")
    return t


class OpenData:
    """Reads single GRIB fields by byte range, with retries (S3 answers 503 SlowDown to bursts)."""

    def __init__(self, session: requests.Session | None = None, retries: int = 6):
        self.s = session or requests.Session()
        self.s.headers["User-Agent"] = UA
        self.retries = retries
        self._index: dict = {}

    def _path(self, run: dt.datetime, step: int, ext: str) -> str:
        d, h = run.strftime("%Y%m%d"), run.strftime("%H")
        return f"/{d}/{h}z/ifs/0p25/oper/{d}{h}0000-{step}h-oper-fc.{ext}"

    def _get(self, path: str, headers: dict | None = None) -> bytes:
        last = "unknown"
        for mirror in MIRRORS:
            delay = 2.0
            for _ in range(self.retries):
                try:
                    r = self.s.get(mirror + path, headers=headers or {}, timeout=(10, 120))
                except requests.RequestException as e:
                    last = type(e).__name__
                else:
                    if r.status_code in (200, 206):
                        return r.content
                    last = f"HTTP {r.status_code}"
                    if r.status_code in (403, 404):
                        break  # not on this mirror
                time.sleep(delay)
                delay = min(delay * 2, 60)
        raise FetchError(f"{path}: {last}")

    def index(self, run: dt.datetime, step: int) -> dict[str, dict]:
        key = (run, step)
        if key not in self._index:
            rows = [json.loads(line) for line in self._get(self._path(run, step, "index")).decode().splitlines() if line]
            self._index[key] = {r["param"]: r for r in rows if r.get("levtype") == "sfc"}
        return self._index[key]

    def available(self, run: dt.datetime, last_step: int) -> bool:
        try:
            self.index(run, last_step)
            return True
        except FetchError:
            return False

    def field(self, run: dt.datetime, param: str, step: int) -> bytes:
        r = self.index(run, step).get(param)
        if r is None:
            raise FetchError(f"{param} missing at step {step}")
        a, n = int(r["_offset"]), int(r["_length"])
        return self._get(self._path(run, step, "grib2"), {"Range": f"bytes={a}-{a + n - 1}"})


def crop(grib: bytes, expect_param: str) -> np.ndarray:
    """Decode one GRIB2 message and return values on (LATS x LONS), lat and lon ascending."""
    return crop_q(grib, expect_param)[0]


def crop_q(grib: bytes, expect_param: str) -> tuple[np.ndarray, float | None]:
    """As ``crop``, plus the packing step (2^E x 10^-D, in the field's units) when simple or CCSDS packed."""
    import eccodes

    h = eccodes.codes_new_from_message(grib)
    try:
        name = eccodes.codes_get(h, "shortName")
        if name != expect_param:
            raise FetchError(f"expected {expect_param}, got {name}")
        if eccodes.codes_get(h, "gridType") != "regular_ll":
            raise FetchError("unexpected grid type")
        ni, nj = eccodes.codes_get(h, "Ni"), eccodes.codes_get(h, "Nj")
        lat0 = eccodes.codes_get(h, "latitudeOfFirstGridPointInDegrees")
        lon0 = eccodes.codes_get(h, "longitudeOfFirstGridPointInDegrees")
        di = eccodes.codes_get(h, "iDirectionIncrementInDegrees")
        dj = eccodes.codes_get(h, "jDirectionIncrementInDegrees")
        if abs(di - ed.GRID_STEP) > 1e-9 or abs(dj - ed.GRID_STEP) > 1e-9:
            raise FetchError("unexpected grid spacing")
        j_scans_pos = eccodes.codes_get(h, "jScansPositively")
        vals = eccodes.codes_get_values(h).reshape(nj, ni)
        missing = eccodes.codes_get(h, "missingValue")
        bitmap = eccodes.codes_get(h, "bitmapPresent")
        quantum = None
        if eccodes.codes_get(h, "packingType") in ("grid_simple", "grid_ccsds"):
            quantum = 2.0 ** eccodes.codes_get(h, "binaryScaleFactor") * 10.0 ** -eccodes.codes_get(h, "decimalScaleFactor")
    finally:
        eccodes.codes_release(h)
    vals = vals.astype(float)
    if bitmap:
        vals[vals == missing] = np.nan
    sign = 1 if j_scans_pos else -1
    jj = np.rint((LATS - lat0) / (sign * dj)).astype(int)
    ii = np.rint(((LONS - lon0) % 360.0) / di).astype(int) % ni
    if jj.min() < 0 or jj.max() >= nj:
        raise FetchError("box outside grid")
    return vals[np.ix_(jj, ii)], quantum


def read_fields(od: OpenData, run: dt.datetime, need: list[tuple[str, int]], workers: int = 8) -> dict:
    """{(param, step): (values on the box, packing step)}; a field that cannot be read maps to None."""
    def one(ps):
        p, s = ps
        try:
            return ps, crop_q(od.field(run, p, s), p)
        except FetchError as e:
            print(f"  missing {p}@{s}h of {run_id(run)}: {e}", file=sys.stderr)
            return ps, None

    with ThreadPoolExecutor(workers) as ex:
        return dict(ex.map(one, need))


def days_from_run(od: OpenData, run: dt.datetime, n_days: int, with_elevation: bool = False):
    windows = ed.local_dates(run, n_days)
    need = [f for _, a in windows for f in ed.required_fields(a)]
    if with_elevation:
        need.append(("z", 0))
    fields = read_fields(od, run, list(dict.fromkeys(need)))
    shape = (len(LATS), len(LONS))
    get = lambda p, s: None if fields.get((p, s)) is None else fields[(p, s)][0]  # noqa: E731
    quantum = lambda p, s: None if fields.get((p, s)) is None else fields[(p, s)][1]  # noqa: E731
    days = []
    for d, a in windows:
        vals = ed.aggregate_window(get, a, shape, quantum)
        res = {"precip_mm": ed.resolution(quantum, "tp", a, 1000.0), "snow_we_mm": ed.resolution(quantum, "sf", a, 1000.0),
               "rs_mj": ed.resolution(quantum, "ssrd", a, 1e-6)}
        days.append({"date": d.isoformat(), "run": run_id(run), "leadStartH": a, "values": vals,
                     "resolution": {k: (None if v is None else round(v, 4)) for k, v in res.items()}})
    elev = None
    if with_elevation and fields.get(("z", 0)) is not None:
        elev = fields[("z", 0)][0] / 9.80665
    return days, elev


# ------------------------------------------------------------------ tiles

def _round_list(a: np.ndarray, nd: int) -> list:
    return [None if not np.isfinite(x) else round(float(x), nd) for x in a.ravel()]


DECIMALS = {"pressure_kpa": 3, "rs_mj": 3, "precip_mm": 2, "snow_we_mm": 2, "rain_liquid_mm": 2}


def write_tiles(out: Path, days: list[dict], elev: np.ndarray, run: dt.datetime, generated: str) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    n = int(round(1 / ed.GRID_STEP))
    files = {}
    for lat0 in LAT_TILES:
        for lon0 in LON_TILES:
            j = int(round((lat0 - LATS[0]) / ed.GRID_STEP))
            i = int(round((lon0 - LONS[0]) / ed.GRID_STEP))
            sl = (slice(j, j + n), slice(i, i + n))
            tile = {
                "schema": ed.STORE_SCHEMA, "lat0": lat0, "lon0": lon0, "step": ed.GRID_STEP, "run": run_id(run),
                "generatedAt": generated, "source": SOURCE,
                "elevationM": _round_list(elev[sl], 1),
                "days": [{"date": d["date"], "run": d["run"], "leadStartH": d["leadStartH"],
                          "resolution": d.get("resolution", {}),
                          "values": {v: _round_list(d["values"][v][sl], DECIMALS.get(v, 2)) for v in ed.VARS}}
                         for d in days],
            }
            name = f"{ed.tile_name(lat0, lon0)}-{run_id(run)}.json"
            (out / name).write_text(json.dumps(tile, separators=(",", ":"), allow_nan=False))
            files[ed.tile_name(lat0, lon0)] = name
    manifest = {
        "schema": ed.STORE_SCHEMA, "run": run_id(run), "generatedAt": generated, "tiles": files,
        "firstDate": days[0]["date"], "lastDate": days[-1]["date"], "source": SOURCE,
        "box": {"lat": [float(LATS[0]), float(LATS[-1])], "lon": [float(LONS[0]), float(LONS[-1])]},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def load_previous(prev: Path | None) -> tuple[dict[str, dict], np.ndarray | None]:
    """Previous days by date, as full-box arrays, from a directory holding manifest.json and its tiles."""
    if prev is None or not (prev / "manifest.json").exists():
        return {}, None
    man = json.loads((prev / "manifest.json").read_text())
    if man.get("schema") != ed.STORE_SCHEMA:
        print(f"previous store has schema {man.get('schema')!r}; starting fresh", file=sys.stderr)
        return {}, None
    n = int(round(1 / ed.GRID_STEP))
    shape = (len(LATS), len(LONS))
    by_date: dict[str, dict] = {}
    elev = np.full(shape, np.nan)
    for name, fname in man["tiles"].items():
        p = prev / fname
        if not p.exists():
            continue
        t = json.loads(p.read_text())
        j = int(round((t["lat0"] - LATS[0]) / ed.GRID_STEP))
        i = int(round((t["lon0"] - LONS[0]) / ed.GRID_STEP))
        if j < 0 or i < 0 or j + n > shape[0] or i + n > shape[1]:
            continue
        sl = (slice(j, j + n), slice(i, i + n))
        elev[sl] = np.array([np.nan if x is None else x for x in t["elevationM"]]).reshape(n, n)
        for d in t["days"]:
            rec = by_date.setdefault(d["date"], {"date": d["date"], "run": d["run"], "leadStartH": d["leadStartH"],
                                                 "resolution": d.get("resolution", {}), "values": {v: np.full(shape, np.nan) for v in ed.VARS}})
            for v in ed.VARS:
                arr = d["values"].get(v)
                if arr is not None:
                    rec["values"][v][sl] = np.array([np.nan if x is None else x for x in arr]).reshape(n, n)
    return by_date, (elev if np.isfinite(elev).any() else None)


def merge(previous: dict[str, dict], new_days: list[dict], today: dt.date) -> list[dict]:
    """Newest run wins for the dates it covers; earlier dates keep their lead-6 h records."""
    by = {d: r for d, r in previous.items() if dt.date.fromisoformat(d) >= today - dt.timedelta(days=PAST_KEEP_DAYS)}
    first_new = min(d["date"] for d in new_days)
    by = {d: r for d, r in by.items() if d < first_new}  # stale forecasts for future dates are dropped
    for d in new_days:
        by[d["date"]] = d
    return [by[k] for k in sorted(by)]


def latest_run(od: OpenData, now: dt.datetime, last_step: int) -> dt.datetime:
    t = now.replace(minute=0, second=0, microsecond=0, hour=ed.RUN_HOUR_UTC)
    if t > now:
        t -= dt.timedelta(days=1)
    for _ in range(4):
        if od.available(t, last_step):
            return t
        t -= dt.timedelta(days=1)
    raise SystemExit("no complete 12 UTC run found in the last 4 days")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--previous", type=Path)
    ap.add_argument("--run", help="12 UTC run as YYYYMMDDHH (default: newest complete run)")
    ap.add_argument("--forecast-days", type=int, default=8)
    ap.add_argument("--backfill-days", type=int, default=62, help="past days to fill when missing")
    ap.add_argument("--force", action="store_true", help="rebuild even if --previous already holds this run (local use only: the workflow never rebuilds a published run, so published tiles never change)")
    a = ap.parse_args(argv)
    if not 1 <= a.forecast_days <= 8:
        raise SystemExit("--forecast-days must be 1..8")
    if not 0 <= a.backfill_days <= PAST_KEEP_DAYS:
        raise SystemExit(f"--backfill-days must be 0..{PAST_KEEP_DAYS}")
    od = OpenData()
    last_lead = ed.local_dates(dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc), a.forecast_days)[-1][1] + 24
    run = parse_run(a.run) if a.run else latest_run(od, dt.datetime.now(dt.timezone.utc), last_lead)
    prev_man = a.previous / "manifest.json" if a.previous else None
    if not a.force and prev_man is not None and prev_man.exists() and json.loads(prev_man.read_text()).get("run") == run_id(run):
        print(f"run {run_id(run)} is already published; nothing to do (use --force to rebuild)")
        return 0
    print(f"run {run_id(run)}: {a.forecast_days} days")
    new_days, elev = days_from_run(od, run, a.forecast_days, with_elevation=True)
    if elev is None:
        raise SystemExit("could not read the model orography (z at step 0)")
    previous, _ = load_previous(a.previous)
    today = dt.date.fromisoformat(new_days[0]["date"])
    for k in range(a.backfill_days, 0, -1):
        d = today - dt.timedelta(days=k)
        kept = previous.get(d.isoformat())
        if kept is not None and kept["leadStartH"] == ed.FIRST_LEAD_H:
            continue  # a longer-lead record (left by missed runs) is replaced when the right run can be read
        past_run = dt.datetime.combine(d - dt.timedelta(days=1), dt.time(ed.RUN_HOUR_UTC), tzinfo=dt.timezone.utc)
        print(f"backfill {d} from run {run_id(past_run)}")
        try:
            days, _ = days_from_run(od, past_run, 1)
        except FetchError as e:
            print(f"  skipped: {e}" + (" (keeping the longer-lead record)" if kept else ""), file=sys.stderr)
            continue
        assert days[0]["date"] == d.isoformat() and days[0]["leadStartH"] == ed.FIRST_LEAD_H
        previous[d.isoformat()] = days[0]
    days = merge(previous, new_days, today)
    generated = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    man = write_tiles(a.out, days, elev, run, generated)
    print(json.dumps({k: man[k] for k in ("run", "firstDate", "lastDate")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
