"""scripts/weather/ecmwf_ingest.py without network: GRIB cropping (needs eccodes), merge rules, tile round
trip and a full offline run. Field values are SYNTHETIC."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from app.fieldanalysis import ecmwf_daily as ed

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("ecmwf_ingest", ROOT / "scripts/weather/ecmwf_ingest.py")
ingest = importlib.util.module_from_spec(spec)
sys.modules["ecmwf_ingest"] = ingest
spec.loader.exec_module(ingest)
UTC = dt.timezone.utc


def synthetic_global_grib(param="2t", lon_first=180.0):
    """A global 0.25 deg GRIB2 message whose value at (lat, lon) is lat*1000 + (lon mod 360)."""
    eccodes = pytest.importorskip("eccodes")
    h = eccodes.codes_grib_new_from_samples("regular_ll_sfc_grib2")
    try:
        for k, v in (("Ni", 1440), ("Nj", 721), ("latitudeOfFirstGridPointInDegrees", 90.0),
                     ("longitudeOfFirstGridPointInDegrees", lon_first), ("latitudeOfLastGridPointInDegrees", -90.0),
                     ("longitudeOfLastGridPointInDegrees", (lon_first - 0.25) % 360),
                     ("iDirectionIncrementInDegrees", 0.25), ("jDirectionIncrementInDegrees", 0.25)):
            eccodes.codes_set(h, k, v)
        eccodes.codes_set(h, "shortName", param)
        eccodes.codes_set(h, "bitsPerValue", 24)
        lats = 90.0 - 0.25 * np.arange(721)
        lons = (lon_first + 0.25 * np.arange(1440)) % 360
        vals = lats[:, None] * 1000 + lons[None, :]
        eccodes.codes_set_values(h, vals.ravel())
        return eccodes.codes_get_message(h)
    finally:
        eccodes.codes_release(h)


def test_crop_reads_the_kyrgyzstan_box_in_order():
    g = synthetic_global_grib()
    a = ingest.crop(g, "2t")
    assert a.shape == (len(ingest.LATS), len(ingest.LONS)) == (20, 48)
    expect = ingest.LATS[:, None] * 1000 + ingest.LONS[None, :]
    assert np.allclose(a, expect, atol=0.01)
    assert a[0, 0] == pytest.approx(39.0 * 1000 + 69.0, abs=0.01) and a[-1, -1] == pytest.approx(43.75 * 1000 + 80.75, abs=0.01)


def test_crop_handles_a_grid_starting_at_zero_longitude():
    a = ingest.crop(synthetic_global_grib(lon_first=0.0), "2t")
    assert np.allclose(a, ingest.LATS[:, None] * 1000 + ingest.LONS[None, :], atol=0.01)


def test_crop_reports_the_packing_step():
    a, q = ingest.crop_q(synthetic_global_grib(), "2t")
    eccodes = pytest.importorskip("eccodes")
    h = eccodes.codes_new_from_message(synthetic_global_grib())
    try:
        assert q == 2.0 ** eccodes.codes_get(h, "binaryScaleFactor") * 10.0 ** -eccodes.codes_get(h, "decimalScaleFactor")
    finally:
        eccodes.codes_release(h)


def test_crop_refuses_the_wrong_parameter():
    with pytest.raises(ingest.FetchError):
        ingest.crop(synthetic_global_grib("2d"), "2t")


def fake_fields(run, need):
    """Synthetic accumulations growing 1 mm / 3 h and constant instants, for every requested field."""
    shape = (len(ingest.LATS), len(ingest.LONS))
    out = {}
    for p, s in need:
        if p in ("tp", "sf"):
            v = s / 3 * (0.001 if p == "tp" else 0.0002)
        elif p == "ssrd":
            v = s * 0.3e6
        elif p == "z":
            v = 9.80665 * 1000.0
        elif p in ("10u", "10v"):
            v = 1.0
        elif p == "sp":
            v = 88000.0
        elif p == "2d":
            v = 268.15
        else:
            v = 273.15
        out[(p, s)] = (np.full(shape, v), 2.0 ** -20)
    return out


@pytest.fixture()
def offline(monkeypatch):
    monkeypatch.setattr(ingest, "read_fields", lambda od, run, need, workers=8: fake_fields(run, need))
    monkeypatch.setattr(ingest, "OpenData", lambda: object())


def test_days_from_run_daily_values(offline):
    days, elev = ingest.days_from_run(None, dt.datetime(2026, 12, 19, 12, tzinfo=UTC), 2, with_elevation=True)
    assert [d["date"] for d in days] == ["2026-12-20", "2026-12-21"] and elev[0, 0] == pytest.approx(1000.0)
    v = days[0]["values"]
    assert v["precip_mm"][0, 0] == pytest.approx(8.0) and v["snow_we_mm"][0, 0] == pytest.approx(1.6)
    assert v["rs_mj"][0, 0] == pytest.approx(7.2) and v["wind10"][0, 0] == pytest.approx(2 ** 0.5)


def test_merge_newest_run_wins_and_old_forecasts_are_dropped():
    old = {d: {"date": d, "run": "old"} for d in ("2026-10-01", "2026-12-18", "2026-12-19", "2026-12-20", "2026-12-26")}
    new = [{"date": "2026-12-20", "run": "new"}, {"date": "2026-12-21", "run": "new"}]
    out = ingest.merge(old, new, dt.date(2026, 12, 20))
    assert [(d["date"], d["run"]) for d in out] == [("2026-12-18", "old"), ("2026-12-19", "old"), ("2026-12-20", "new"), ("2026-12-21", "new")]


def test_full_offline_run_writes_tiles_and_backfills(offline, tmp_path):
    out1 = tmp_path / "a"
    assert ingest.main(["--out", str(out1), "--run", "2026121912", "--forecast-days", "3", "--backfill-days", "2"]) == 0
    man = json.loads((out1 / "manifest.json").read_text())
    assert man["firstDate"] == "2026-12-18" and man["lastDate"] == "2026-12-22" and len(man["tiles"]) == 60
    tile = json.loads((out1 / man["tiles"]["t+42+074"]).read_text())
    recs = ed.point_days(tile, 42.75, 74.5)
    assert [(r["date"], r["run"], r["leadStartH"]) for r in recs] == [
        ("2026-12-18", "2026121712", 6), ("2026-12-19", "2026121812", 6), ("2026-12-20", "2026121912", 6),
        ("2026-12-21", "2026121912", 30), ("2026-12-22", "2026121912", 54)]
    assert recs[0]["precip_mm"] == pytest.approx(8.0) and tile["elevationM"][0] == pytest.approx(1000.0)
    assert recs[0]["precipResolutionMm"] == pytest.approx(2 * 2.0 ** -20 * 1000, abs=1e-4)
    # next day: previous tiles are reused, no new backfill, newest run replaces the forecast days
    out2 = tmp_path / "b"
    assert ingest.main(["--out", str(out2), "--previous", str(out1), "--run", "2026122012", "--forecast-days", "3",
                        "--backfill-days", "3"]) == 0
    man2 = json.loads((out2 / "manifest.json").read_text())
    tile2 = json.loads((out2 / man2["tiles"]["t+42+074"]).read_text())
    runs = {r["date"]: r["run"] for r in ed.point_days(tile2, 42.75, 74.5)}
    assert runs["2026-12-20"] == "2026121912" and runs["2026-12-21"] == "2026122012" and runs["2026-12-23"] == "2026122012"
    assert "2026-12-18" in runs  # kept from the previous store


@pytest.mark.parametrize("args", [["--run", "2026121900"], ["--forecast-days", "9"], ["--backfill-days", "99"]])
def test_cli_refuses_bad_arguments(offline, tmp_path, args):
    with pytest.raises(SystemExit) as e:
        ingest.main(["--out", str(tmp_path)] + args)
    assert e.value.code not in (0, None)


def test_ci_installs_eccodes_so_grib_tests_run():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "scripts/weather/requirements.txt" in ci


def test_workflow_publishes_only_weather_assets():
    wf = (ROOT / ".github/workflows/weather-ingest.yml").read_text()
    assert "schedule:" in wf and "workflow_dispatch:" in wf and "contents: write" in wf
    assert "weather-data" in wf and "scripts/weather/ecmwf_ingest.py" in wf
    assert "git push" not in wf  # data goes to release assets, never to a branch (a push to main redeploys Render)
