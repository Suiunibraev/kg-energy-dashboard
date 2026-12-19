"""Local latency check against the fixture backend (python scripts/fieldanalysis/fixture_backend.py --port 8000).
Bounded fixture workloads only; never point this at a deployed server.
Writes docs/reports/fieldanalysis/audit2/perf.json"""
from __future__ import annotations

import concurrent.futures as cf
import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/api/v1/fields/analysis"
ROOT = Path(__file__).resolve().parents[3]


def post(path, body):
    t = time.perf_counter()
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        n = len(r.read())
    return time.perf_counter() - t, n


def get(path):
    t = time.perf_counter()
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        r.read()
    return time.perf_counter() - t


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


point = {"lat": 42.81, "lon": 74.64, "pastDays": 60, "forecastDays": 8}
_, _ = post("/weather", point)
wx = json.loads(urllib.request.urlopen(urllib.request.Request(BASE + "/weather", data=json.dumps(point).encode(), headers={"content-type": "application/json"})).read())
days = [{"date": d["date"], "kind": d["kind"], "et0": d["et0_mm"], "rain": d["rain_liquid_mm"], "snowWe": d["snow_we_mm"] or 0, "rhMin": d["rh_min"], "u2": d.get("u2_ms")} for d in wx["days"]]
wb = {"crop": "maize", "plantingDate": "2025-05-01", "today": wx["today"], "weather": days, "areaHa": 10,
      "layers": [{"topM": 0, "bottomM": 2, "thetaFc": 0.3, "thetaWp": 0.15}], "efficiency": 0.7, "flowLps": 20}
res = {"base": BASE, "note": "fixture providers, local machine; cold = first request after start is not separately isolated here"}
for label, body in (("water_balance_sensitivity_on", {**wb, "sensitivity": True}), ("water_balance_sensitivity_off", {**wb, "sensitivity": False}),
                    ("weather", None)):
    ts, size = [], 0
    for _ in range(30):
        t, size = post("/weather", point) if body is None else post("/water-balance", body)
        ts.append(t)
    res[label] = {"n": 30, "p50_ms": 1000 * statistics.median(ts), "p95_ms": 1000 * q(ts, 0.95), "max_ms": 1000 * max(ts), "bytes": size}

# event-loop responsiveness: /status while 8 water-balance requests run in parallel
idle = [get("/status") for _ in range(20)]
with cf.ThreadPoolExecutor(9) as ex:
    futs = [ex.submit(post, "/water-balance", {**wb, "sensitivity": True}) for _ in range(8)]
    busy = []
    while not all(f.done() for f in futs):
        busy.append(get("/status"))
res["status_idle_p50_ms"] = 1000 * statistics.median(idle)
res["status_during_8_parallel_balances_p50_ms"] = 1000 * statistics.median(busy) if busy else None
res["status_during_8_parallel_balances_max_ms"] = 1000 * max(busy) if busy else None
res["status_samples_during_load"] = len(busy)
print(json.dumps(res, indent=1))
(ROOT / "docs/reports/fieldanalysis/audit2/perf.json").write_text(json.dumps(res, indent=1))
