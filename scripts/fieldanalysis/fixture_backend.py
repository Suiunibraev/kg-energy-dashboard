"""Run the real FastAPI backend with field-analysis providers replaced by recorded fixtures.

For browser tests and screenshots only. Nothing here reaches the network:
  * Sentinel-2: synthetic scenes (backend/tests/fa_synthetic.py), fictional values that vary by year.
  * Weather: the recorded ERA5 2025 Jun-Aug response re-served as a forecast-API response with
    "today" frozen at 2025-08-16 (past days up to 08-15, "forecast" 08-16..08-22 are ERA5 values).
  * Baseline: the recorded ERA5 17 Jul-15 Aug windows for 1991-2025.
  * Soil: the recorded SoilGrids response for the fictional demo point.
Every response is real engine output computed from these inputs; the inputs are fixtures.

Usage: python scripts/fieldanalysis/fixture_backend.py [--port 8000]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "tests"))
FIX = ROOT / "backend" / "tests" / "fixtures" / "fieldanalysis"
TODAY = "2025-08-16"


def _load(name):
    return json.loads((FIX / name).read_text())


def install():
    import numpy as np
    from app.fieldanalysis import service
    from app.fieldanalysis.providers.http import ProviderError
    from app.fieldanalysis.providers.sentinel import SceneRef
    import fa_synthetic as syn

    archive = _load("openmeteo_archive_era5_2025jja.json")
    base = _load("openmeteo_era5_baseline_jul17_aug15_1991_2025.json")
    soil = _load("soilgrids_demo_point.json")

    def fake_forecast(lat, lon, past_days=45, forecast_days=7, session=None):
        t = archive["daily"]["time"]
        i0 = t.index(TODAY)
        lo, hi = max(0, i0 - past_days), min(len(t), i0 + forecast_days)
        daily = {k: v[lo:hi] for k, v in archive["daily"].items()}
        return {k: v for k, v in archive.items() if k not in ("daily", "_fixture")} | {"daily": daily}

    def fake_archive(lat, lon, start, end, daily=None, **k):
        if daily != ("precipitation_sum", "et0_fao_evapotranspiration"):
            raise ProviderError("open-meteo", "unreachable", "fixture backend serves the baseline only")
        times, p, e = [], [], []
        s0 = dt.date(2025, 7, 17)
        for y, (pv, ev) in base["years"].items():
            if int(y) > int(end[:4]):
                continue
            d0 = s0.replace(year=int(y))
            for k2 in range(30):
                times.append((d0 + dt.timedelta(days=k2)).isoformat())
                p.append(pv[k2])
                e.append(ev[k2])
        return {"daily": {"time": times, "precipitation_sum": p, "et0_fao_evapotranspiration": e}}

    class FixtureStac:
        name = "fixture-synthetic"

        def search(self, bbox, start, end, limit=20):
            d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
            out, d = [], d1
            while d >= d0 and len(out) < limit:
                cloudy = d.day % 3 == 0
                sid = f"SYN{'CLOUDY' if cloudy else ''}_T43TDH_{d:%Y%m%d}"
                out.append(syn.make_scene(sid, f"{d}T05:57:31Z", cloud=60.0 if cloudy else 2.0, updated=f"{d}T10:00:00Z"))
                d -= dt.timedelta(days=5)
            return out

    class YearReader(syn.SyntheticReader):
        """Synthetic ramp field; NIR lowered a little in older years; 'CLOUDY' scenes are fully cloudy."""

        def __call__(self, href, win, t):
            arr, st = super().__call__(href, win, t)
            name = href.rsplit("/", 2)[-2]
            key = href.rsplit("/", 1)[-1].split(".")[0]
            if "CLOUDY" in name and key == "scl":
                arr = np.full(arr.shape, 9, dtype=np.uint8)
            year = int(name.split("_")[-1][:4])
            if key in ("nir", "nir08") and year < 2025:
                arr = np.where(arr > 0, arr - (2025 - year) * 150, 0).astype(np.uint16)
            return arr, st

    reader = YearReader()
    service.parse_item = lambda it: it if isinstance(it, SceneRef) else (_ for _ in ()).throw(ValueError("fixture"))
    real_obs, real_hist = service.observations, service.field_history

    def observations(*a, **k):
        return real_obs(*a, stac=FixtureStac(), reader=reader, **k)

    def field_history(*a, **k):
        return real_hist(*a, stac=FixtureStac(), reader=reader, **k)

    service.observations = observations
    service.field_history = field_history
    service.openmeteo.fetch_forecast = fake_forecast
    service.today_bishkek = lambda: TODAY
    real_wx = service.weather_summary

    def weather_summary(lat, lon, past_days=45, forecast_days=7, **k):
        # The recorded weather fixtures are Open-Meteo responses, so the fixture backend serves that source.
        return real_wx(lat, lon, past_days, forecast_days, fetch_forecast=fake_forecast, fetch_archive=fake_archive, today=TODAY,
                       source="openmeteo", **k)

    service.weather_summary = weather_summary
    real_soil = service.soil_prior
    service.soil_prior = lambda lat, lon: real_soil(lat, lon, fetch=lambda *a, **k: soil)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    install()
    import uvicorn
    from app.main import app
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
