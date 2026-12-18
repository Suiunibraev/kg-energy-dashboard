"""Production vs independent implementation on pinned real Sentinel-2 windows (offline)."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def report():
    sys.path.insert(0, str(ROOT / "scripts/fieldanalysis"))
    spec = importlib.util.spec_from_file_location("spatial_audit", ROOT / "scripts/fieldanalysis/spatial_audit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.run_audit()


def test_audit_agreement_within_tolerance(report):
    for name, f in report["fields"].items():
        for idx, e in f["indices"].items():
            d = e["difference"]
            assert d, (name, idx)
            for k in ("mean", "median", "p10", "p90"):
                assert abs(d[k]) <= 0.003, (name, idx, k, d[k])
            assert abs(d["valid_area_fraction"]) <= 0.005
            assert abs(d["pixel_count"]) <= 5


def test_audit_gates(report):
    tiny = report["fields"]["tiny_0p06ha"]["indices"]
    assert tiny["NDVI"]["production"]["status"] == "unavailable"
    assert tiny["NDMI"]["production"]["status"] == "unavailable"
    assert report["fields"]["large_48ha"]["indices"]["NDVI"]["production"]["status"] == "ok"
