"""scripts/weather/era5_baseline.py without network: offline build from local CSV files, resume rules,
refusals and the workflow's permissions. All series are SYNTHETIC."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from app.fieldanalysis import ecmwf_daily as ed, era5_daily as e5
from app.fieldanalysis.providers import era5_store

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("era5_baseline", ROOT / "scripts/weather/era5_baseline.py")
bl = importlib.util.module_from_spec(spec)
sys.modules["era5_baseline"] = bl
spec.loader.exec_module(bl)

YEARS = (2020, 2020)


def write_csvs(d: Path, lat0=42, lon0=74, tp_m=0.0001):
    """Hourly SYNTHETIC series for 31 Dec 2019 .. 31 Dec 2020 at each point of one tile."""
    d.mkdir(parents=True, exist_ok=True)
    t0 = dt.datetime(2019, 12, 31)
    n = (dt.datetime(2021, 1, 1) - t0).days * 24
    for lat, lon in bl.tile_points(lat0, lon0):
        lines = ["valid_time,latitude,longitude,t2m,d2m,u10,v10,sp,tp,ssrd"]
        for h in range(n):
            t = t0 + dt.timedelta(hours=h)
            warm = 285.0 + 5.0 * ((t.hour + 6) % 24 >= 12)
            lines.append(f"{t:%Y-%m-%d %H:%M:%S},{lat},{lon},{warm},270.0,2.0,0.0,85000,{tp_m},400000")
        (d / f"{lat:.2f}_{lon:.2f}.csv").write_text("\n".join(lines) + "\n")


def test_default_years_wait_for_final_era5():
    assert bl.default_years(dt.date(2026, 12, 20)) == (1991, 2025)
    assert bl.default_years(dt.date(2027, 3, 1)) == (1991, 2025)  # Dec 2026 still preliminary (ERA5T)
    assert bl.default_years(dt.date(2027, 4, 15)) == (1991, 2026)


def test_tile_points_follow_the_backend_index():
    pts = bl.tile_points(42, 74)
    assert len(pts) == 16 and all(ed.tile_index(42, 74, la, lo) == k for k, (la, lo) in enumerate(pts))


def test_tiles_cover_the_daily_area_nearest_first():
    tiles = bl.all_tiles()
    assert len(tiles) == 60 and tiles[0] == (42, 74)  # Chuy valley first


def test_offline_build_writes_a_tile_the_backend_reads(tmp_path):
    write_csvs(tmp_path / "csv")
    assert bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                    "--from-csv", str(tmp_path / "csv")]) == 0
    man = json.loads((tmp_path / "out/manifest.json").read_text())
    assert man["schema"] == e5.BASELINE_SCHEMA and man["tiles"] == {"n42e074": "n42e074-2020-2020.json"}
    assert era5_store.tile_file_ok(man["tiles"]["n42e074"], 42, 74)
    tile = json.loads((tmp_path / "out/n42e074-2020-2020.json").read_text())
    assert tile["start"] == "2020-01-01" and tile["end"] == "2020-12-31" and len(tile["points"]) == 16
    pt = tile["points"][ed.tile_index(42, 74, 42.75, 74.5)]
    assert (pt["lat"], pt["lon"]) == (42.75, 74.5) and len(pt["precipMm"]) == 366
    assert set(pt["precipMm"]) == {2.4}  # 24 h x 0.1 mm, by hand
    assert all(e is not None and 0 < e < 10 for e in pt["et0Mm"])
    assert pt["elevationM"] == pytest.approx(e5.elevation_from_pressure(85.0), abs=0.05)
    w = e5.windows(tile, ed.tile_index(42, 74, 42.75, 74.5), dt.date(2021, 7, 1), 2020)
    assert w["yearsUsed"] == [2020] and w["p30"] == [pytest.approx(72.0)]


def test_resume_skips_published_tiles_and_keeps_them_in_the_manifest(tmp_path):
    prev = tmp_path / "prev"
    prev.mkdir()
    (prev / "manifest.json").write_text(json.dumps(
        {"schema": e5.BASELINE_SCHEMA, "tiles": {"n42e074": "n42e074-2020-2020.json", "n42e073": "n42e073-1991-2019.json"}}))
    out = tmp_path / "out"
    assert bl.main(["--out", str(out), "--previous", str(prev), "--years", "2020-2020", "--tiles", "n42e074",
                    "--from-csv", str(tmp_path / "none")]) == 0
    assert not out.exists()  # nothing to do: nothing written
    write_csvs(tmp_path / "csv", 42, 73)
    assert bl.main(["--out", str(out), "--previous", str(prev), "--years", "2020-2020", "--tiles", "n42e074,n42e073",
                    "--from-csv", str(tmp_path / "csv")]) == 0
    man = json.loads((out / "manifest.json").read_text())
    # the older-years tile is replaced; the published one stays named
    assert man["tiles"] == {"n42e073": "n42e073-2020-2020.json", "n42e074": "n42e074-2020-2020.json"}
    assert sorted(p.name for p in out.iterdir()) == ["manifest.json", "n42e073-2020-2020.json"]


def test_time_budget_stops_before_starting_a_tile(tmp_path):
    assert bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                    "--max-minutes", "1e-12", "--from-csv", str(tmp_path / "none")]) == 0
    assert not (tmp_path / "out/manifest.json").exists()


def test_a_bad_point_stops_the_tile(tmp_path):
    write_csvs(tmp_path / "csv")
    p = tmp_path / "csv/42.75_74.50.csv"
    p.write_text(p.read_text().replace(",85000,", ",850,", 1))  # hPa: refused
    with pytest.raises(e5.SeriesError):
        bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                 "--from-csv", str(tmp_path / "csv")])
    assert not (tmp_path / "out/manifest.json").exists()


def test_series_for_another_location_is_refused(tmp_path):
    write_csvs(tmp_path / "csv")
    p = tmp_path / "csv/42.75_74.50.csv"
    p.write_text(p.read_text().replace(",42.75,74.5,", ",42.5,74.5,"))
    with pytest.raises(e5.SeriesError, match="series is for"):
        bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                 "--from-csv", str(tmp_path / "csv")])


@pytest.mark.parametrize("args", [
    ["--years", "2020"], ["--years", "1930-1990"], ["--years", "2020-2019"], ["--years", "2020-2099"],
    ["--tiles", "n50e074"], ["--max-minutes", "0"], ["--workers", "9"]])
def test_cli_refusals(tmp_path, args):
    with pytest.raises(SystemExit):
        bl.main(["--out", str(tmp_path / "out"), *args])


def test_missing_key_is_refused(tmp_path, monkeypatch):
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    with pytest.raises(SystemExit, match="CDSAPI_KEY"):
        bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074"])


def test_bad_previous_manifest_is_refused(tmp_path):
    prev = tmp_path / "prev"
    prev.mkdir()
    (prev / "manifest.json").write_text(json.dumps({"schema": e5.BASELINE_SCHEMA, "tiles": {"n42e074": "../x.json"}}))
    with pytest.raises(SystemExit, match="unexpected entry"):
        bl.main(["--out", str(tmp_path / "out"), "--previous", str(prev), "--years", "2020-2020"])


def test_zip_download_is_unpacked():
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("reanalysis.csv", "a,b\n")
    assert bl._csv_text(buf.getvalue()) == "a,b\n" and bl._csv_text(b"x,y\n") == "x,y\n"


def test_full_tile_fits_the_backend_size_limit():
    # 35 years x 16 points x 2 arrays at the longest realistic value text ("12.34,")
    n = (dt.date(2025, 12, 31) - dt.date(1991, 1, 1)).days + 1
    assert n * 16 * 2 * len("12.34,") < era5_store.MAX_TILE_BYTES == bl.MAX_TILE_BYTES


def test_workflow_least_privilege_and_separate_release():
    import yaml
    wf = (ROOT / ".github/workflows/weather-baseline.yml").read_text()
    doc = yaml.safe_load(wf)
    jobs = doc["jobs"]
    assert doc["permissions"] == {} and jobs["build"]["permissions"] == {"contents": "read"}
    assert jobs["publish"]["permissions"] == {"contents": "write", "actions": "read"}
    assert all("uses" not in st for st in jobs["publish"]["steps"])
    cmds = " ".join(st["run"] for st in jobs["publish"]["steps"])
    assert "git " not in cmds and "curl" not in cmds and "gh api" not in cmds and "weather-data" not in cmds
    assert "weather-baseline" in cmds and "git push" not in wf
    assert jobs["build"]["steps"][0]["with"]["persist-credentials"] is False
    # the CDS key is given to the build step only, never to publish or to the whole job
    with_secret = [st for st in jobs["build"]["steps"] if "secrets." in json.dumps(st)]
    assert len(with_secret) == 1 and with_secret[0]["id"] == "build"
    assert "secrets." not in json.dumps(jobs["publish"]) and "env" not in jobs["build"]
    assert "--require-hashes" in wf and "requirements-era5.txt" in wf
    assert 'exit 1' in jobs["build"]["steps"][3]["run"]  # a failed manifest download stops the run
