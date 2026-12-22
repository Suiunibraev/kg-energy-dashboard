"""Build backend/app/fieldanalysis/data/forecast_rain_misses.json: how far ECMWF daily rain forecasts were from
the same model's day-0 value for the same local day, by lead day and by how much rain was forecast.

This is forecast-against-later-forecast, not forecast against rain gauges: it says nothing about a bias that
every run of the model shares. Used by backend/app/fieldanalysis/ranges.py (docs/MATHEMATICS.md section 15.13).

  python scripts/fieldanalysis/forecast_misses.py fetch --from 2026-05-01 --days 123 --out DIR/pairs.json
  python scripts/fieldanalysis/forecast_misses.py table --pairs DIR/pairs.json

``fetch`` reads the ECMWF open-data archive by byte range (about 0.5 GB for 123 runs) and needs the packages in
scripts/weather/requirements.txt. ``table`` needs numpy only. The points are model grid cells in valleys,
not fields.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "backend/app/fieldanalysis/data/forecast_rain_misses.json"
POINTS = [(42.75, 74.5), (42.75, 73.75), (42.5, 72.25), (41.0, 73.0), (40.5, 72.75), (40.0, 70.75), (42.5, 78.0), (41.5, 76.0)]
LEADS = 8
BINS_MM = [0.0, 0.2, 1.0, 5.0, 10.0]  # lower edges of the forecast-rain classes; the last is open and kept as a share of the forecast
QUANTILES = 41


def fetch(first: dt.date, days: int, out: Path) -> None:
    if days <= LEADS:
        raise SystemExit(f"--days must be more than {LEADS}: each forecast is compared with a run up to {LEADS - 1} days later")
    sys.path.insert(0, str(ROOT / "scripts/weather"))
    import ecmwf_ingest as ingest  # noqa: PLC0415  (needs eccodes)

    cells = [(int(np.argmin(abs(ingest.LATS - a))), int(np.argmin(abs(ingest.LONS - b)))) for a, b in POINTS]
    local = threading.local()

    def job(key):
        run, step = key
        if not hasattr(local, "od"):
            local.od = ingest.OpenData(retries=3)
        when = dt.datetime.combine(run, dt.time(12), dt.timezone.utc)
        grid = ingest.crop(local.od.field(when, "tp", step), "tp")
        return key, [float(grid[c]) for c in cells]

    runs = [first + dt.timedelta(days=i) for i in range(days)]
    keys = [(r, 6 + 24 * k) for i, r in enumerate(runs) for k in range(min(LEADS, days - i) + 1)]
    with ThreadPoolExecutor(8) as ex:
        tp = dict(ex.map(job, keys))

    def rain(run, k, j):  # local day k (Bishkek, UTC+6) after a 12 UTC run is steps 6 + 24k to 30 + 24k
        return max(0.0, 1000 * (tp[run, 30 + 24 * k][j] - tp[run, 6 + 24 * k][j]))

    pairs = []
    for k in range(LEADS):
        f = [rain(r, k, j) for r in runs[: days - k] for j in range(len(POINTS))]
        t = [rain(r + dt.timedelta(days=k), 0, j) for r in runs[: days - k] for j in range(len(POINTS))]
        pairs.append([f, t])
    out.write_text(json.dumps({"rain": pairs, "from": first.isoformat(), "days": days}))


def table(pairs: Path, out: Path) -> None:
    q = np.linspace(0, 1, QUANTILES)
    edges = BINS_MM + [np.inf]
    leads = []
    data = json.loads(pairs.read_text())
    first = dt.date.fromisoformat(data["from"])
    for k, (f, t) in enumerate(data["rain"][:LEADS]):
        f, t = np.array(f, float), np.array(t, float)
        if not (np.isfinite(f).all() and np.isfinite(t).all()):
            raise SystemExit("the pairs hold a value that is not a finite number; nothing written")
        rows = []
        for lo, hi in zip(edges, edges[1:]):
            m = (f >= lo) & (f < hi)
            if m.sum() < QUANTILES - 1:
                raise SystemExit(f"only {m.sum()} forecasts of {lo} mm or more at lead {k}; nothing written")
            top = hi == np.inf
            x = t[m] / f[m] if top else t[m]
            rows.append({"n": int(x.size), "ofForecast" if top else "mm": [round(float(v), 3 if top else 2) for v in np.quantile(x, q)]})
        leads.append({"leadDay": k, "classes": rows})
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "what": "Quantiles of day-0 rain (mm/day) given the rain forecast for that day, by lead day and forecast class; in the top class as a share of the forecast",
        "source": "Contains modified ECMWF open data (CC BY 4.0), IFS 12 UTC runs, 8 valley grid cells in Kyrgyzstan",
        "period": f"{first} to {first + dt.timedelta(days=data['days'] - 1)}",
        "classLowerEdgesMm": BINS_MM, "leads": leads,
    }, separators=(",", ":")) + "\n")
    print(out, out.stat().st_size, "bytes", [[c["n"] for c in x["classes"]] for x in leads])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("fetch")
    a.add_argument("--from", dest="first", type=dt.date.fromisoformat, default=dt.date(2026, 5, 1))
    a.add_argument("--days", type=int, default=123)
    a.add_argument("--out", type=Path, required=True)
    b = sub.add_parser("table")
    b.add_argument("--pairs", type=Path, required=True)
    b.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    fetch(args.first, args.days, args.out) if args.cmd == "fetch" else table(args.pairs, args.out)


if __name__ == "__main__":
    main()
