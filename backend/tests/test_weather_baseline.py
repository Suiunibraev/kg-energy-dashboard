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
    assert sorted(p.name for p in out.iterdir()) == ["manifest.json", "n42e073-2020-2020.json", "previous-manifest.json"]


def test_time_budget_stops_before_starting_a_tile(tmp_path):
    assert bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                    "--max-minutes", "1e-12", "--from-csv", str(tmp_path / "none")]) == 0
    assert not (tmp_path / "out/manifest.json").exists()


def test_a_bad_point_stops_its_tile_only(tmp_path):
    write_csvs(tmp_path / "csv")
    p = tmp_path / "csv/42.75_74.50.csv"
    p.write_text(p.read_text().replace(",85000,", ",850,", 1))  # hPa: refused
    assert bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                    "--from-csv", str(tmp_path / "csv")]) == 1  # nothing built, something failed
    assert not (tmp_path / "out/manifest.json").exists()


def test_a_failing_tile_does_not_discard_or_block_the_others(tmp_path):
    # pre-check review of 00d24a7, F1: one missing series used to end the run and lose every finished tile
    write_csvs(tmp_path / "csv", 42, 74)
    write_csvs(tmp_path / "csv", 42, 75)
    (tmp_path / "csv/42.00_74.00.csv").unlink()  # n42e074 is built first and now fails
    out = tmp_path / "out"
    assert bl.main(["--out", str(out), "--years", "2020-2020", "--tiles", "n42e074,n42e075",
                    "--from-csv", str(tmp_path / "csv")]) == 1  # red run, but the good tile is kept for publishing
    man = json.loads((out / "manifest.json").read_text())
    assert man["tiles"] == {"n42e075": "n42e075-2020-2020.json"}
    assert sorted(p.name for p in out.iterdir()) == ["manifest.json", "n42e075-2020-2020.json"]  # no .tmp/.part


def test_manifest_rebuilt_from_release_assets_when_missing(tmp_path):
    # security pre-check S1: a lost manifest must not make published tiles look absent (and then pruned)
    prev = tmp_path / "prev"
    prev.mkdir()
    (prev / "release.json").write_text(json.dumps({"assets": [
        {"name": "n42e074-1991-2024.json"}, {"name": "n42e074-1991-2025.json"}, {"name": "n41e074-1991-2024.json"},
        {"name": "notes.txt"}, {"name": "n42e074-1991-2025.json.bak"}]}))
    assert bl.load_previous(prev) == ({"n41e074": "n41e074-1991-2024.json", "n42e074": "n42e074-1991-2025.json"}, True)
    out = tmp_path / "out"
    assert bl.main(["--out", str(out), "--previous", str(prev), "--years", "1991-2025", "--tiles", "n42e074",
                    "--from-csv", str(tmp_path / "none")]) == 0
    # nothing to build, but the lost manifest is republished (round-2 review, M1); only the manifest is written
    assert sorted(p.name for p in out.iterdir()) == ["manifest.json"]
    assert json.loads((out / "manifest.json").read_text())["tiles"] == {
        "n41e074": "n41e074-1991-2024.json", "n42e074": "n42e074-1991-2025.json"}


def test_previous_manifest_is_written_for_the_prune_step(tmp_path):
    prev = tmp_path / "prev"
    prev.mkdir()
    (prev / "manifest.json").write_text(json.dumps(
        {"schema": e5.BASELINE_SCHEMA, "tiles": {"n42e073": "n42e073-1991-2019.json"}}))
    write_csvs(tmp_path / "csv", 42, 73)
    out = tmp_path / "out"
    assert bl.main(["--out", str(out), "--previous", str(prev), "--years", "2020-2020", "--tiles", "n42e073",
                    "--from-csv", str(tmp_path / "csv")]) == 0
    assert json.loads((out / "previous-manifest.json").read_text())["tiles"] == {"n42e073": "n42e073-1991-2019.json"}


def test_key_is_sent_only_to_the_cds(tmp_path):
    with pytest.raises(SystemExit, match="CDSAPI_URL"):
        bl.Fetcher(None, "k", "https://example.org/api")


def test_series_for_another_location_is_refused(tmp_path, capsys):
    write_csvs(tmp_path / "csv")
    p = tmp_path / "csv/42.75_74.50.csv"
    p.write_text(p.read_text().replace(",42.75,74.5,", ",42.5,74.5,"))
    assert bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                    "--from-csv", str(tmp_path / "csv")]) == 1
    assert "series is for" in capsys.readouterr().out
    assert not (tmp_path / "out/manifest.json").exists()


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
    (prev / "manifest.json").write_text(json.dumps({"schema": e5.BASELINE_SCHEMA, "tiles": {"n42e074": "n42e075-1991-2025.json"}}))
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
    assert set(doc[True]) == {"schedule", "workflow_dispatch"}  # no pull_request trigger can reach the secret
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
    # pre-check F1: whatever was built is uploaded and published even if the build step failed or timed out
    mark = next(st for st in jobs["build"]["steps"] if st.get("id") == "mark")
    assert mark["if"] == "always()" and jobs["build"]["outputs"]["built"] == "${{ steps.mark.outputs.built }}"
    assert jobs["publish"]["if"].startswith("always()")
    # S1/S4: names are checked before upload; prune keeps the previous manifest and skips without one
    assert "unexpected file" in cmds and "previous-manifest.json" in cmds and "nothing removed" in cmds


def test_publish_uploads_only_manifest_named_files():
    wf = (ROOT / ".github/workflows/weather-baseline.yml").read_text()
    assert "out/n*.json" not in wf and '["tiles"].values()' in wf


# ---------------------------------------------------------------- cross-check with Open-Meteo's ERA5
# Review of 92523a1, M1. The reference answers below are SYNTHETIC stand-ins for Open-Meteo's archive.

def _point(p=1.0, e=4.0, years=(2019, 2020)):
    n = (dt.date(years[1], 12, 31) - dt.date(years[0], 1, 1)).days + 1
    return {"lat": 42.0, "lon": 74.0, "precipMm": [p] * n, "et0Mm": [e] * n}


def _om(p=1.0, e=4.0, n=366, seen=None):
    def get(params):
        if seen is not None:
            seen.append(params)
        return {"daily": {"precipitation_sum": [p] * n, "et0_fao_evapotranspiration": [e] * n}}
    return get


def test_crosscheck_passes_and_sends_only_coordinates_and_dates():
    seen = []
    r = bl.crosscheck(_point(), (2019, 2020), _om(1.02, 3.6, seen=seen))  # ET0 from hourly sums: 10 % lower
    assert r["status"] == "passed" and r["year"] == 2020 and r["days"] == 366
    assert r["precipMm"] == 366.0 and r["precipReferenceMm"] == pytest.approx(373.3, abs=0.05)
    p = seen[0]
    assert (p["start_date"], p["end_date"], p["models"], p["timezone"]) == ("2020-01-01", "2020-12-31", "era5", "Asia/Bishkek")
    assert set(p) == {"latitude", "longitude", "start_date", "end_date", "daily", "timezone", "models", "elevation"}


@pytest.mark.parametrize("mine,ref,why", [
    ({"e": 1.75}, {"e": 4.0}, "mean ET0"),            # radiation read as a mean flux: ET0 less than half
    ({"p": 6.0}, {"p": 1.0}, "annual precipitation"),  # run-accumulated precipitation summed as hourly
    ({"p": 1.0}, {"p": 1.25}, "annual precipitation"),  # 25 % off, beyond the 10 % rounding allowance
])
def test_crosscheck_fails_on_a_convention_error(mine, ref, why):
    r = bl.crosscheck(_point(**mine), (2019, 2020), _om(**ref))
    assert r["status"] == "failed" and why in r["reason"]


def test_crosscheck_daily_shift_is_caught():
    pt = _point()
    om = _om()
    shifted = [0.0, 0.0, 3.0] * 122  # same annual total on the wrong days: daily MAE 1.33 mm
    r = bl.crosscheck({**pt, "precipMm": pt["precipMm"][:365] + shifted}, (2019, 2020), om)
    assert r["status"] == "failed" and r["reason"] == "daily precipitation"


@pytest.mark.parametrize("get", [
    lambda params: (_ for _ in ()).throw(OSError("429 quota")),  # unreachable or quota spent
    lambda params: {"daily": {"precipitation_sum": [1.0] * 10, "et0_fao_evapotranspiration": [4.0] * 10}},
    lambda params: {"daily": {"precipitation_sum": [None] * 366, "et0_fao_evapotranspiration": [None] * 366}},
    lambda params: {"error": True},
])
def test_crosscheck_that_cannot_run_never_passes(get):
    assert bl.crosscheck(_point(), (2019, 2020), get)["status"] == "not_run"


def _build(tmp_path, mode, cross_result):
    write_csvs(tmp_path / "csv")
    calls = []

    def fake(point, years, get=None):
        calls.append(point)
        return {"status": cross_result, "reason": "x"}
    orig, bl.crosscheck = bl.crosscheck, fake
    try:
        rc = bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                      "--from-csv", str(tmp_path / "csv"), "--crosscheck", mode])
    finally:
        bl.crosscheck = orig
    return rc, calls


def test_crosscheck_failure_publishes_nothing(tmp_path):
    rc, calls = _build(tmp_path, "optional", "failed")
    assert rc == 2 and len(calls) == 1 and not (tmp_path / "out/manifest.json").exists()
    assert not list((tmp_path / "out").glob("n*.json"))


@pytest.mark.parametrize("mode,rc", [("optional", 0), ("required", 2)])
def test_crosscheck_not_run(tmp_path, mode, rc):
    got, _ = _build(tmp_path, mode, "not_run")
    assert got == rc
    man = tmp_path / "out/manifest.json"
    assert man.exists() == (rc == 0)
    if rc == 0:
        assert json.loads(man.read_text())["crossCheck"]["status"] == "not_run"  # recorded, never hidden


def test_crosscheck_pass_is_recorded_and_off_by_default(tmp_path):
    rc, calls = _build(tmp_path, "optional", "passed")
    assert rc == 0 and calls[0]["lat"] == 42.0 and calls[0]["lon"] == 74.0
    assert json.loads((tmp_path / "out/manifest.json").read_text())["crossCheck"]["status"] == "passed"
    wf = (ROOT / ".github/workflows/weather-baseline.yml").read_text()
    assert "--crosscheck auto" in wf


# ---------------------------------------------------------------- pre-check of d8f0eb6, F1 and F4

def _prev_manifest(d: Path, cross: dict | None):
    d.mkdir(parents=True, exist_ok=True)
    body = {"schema": e5.BASELINE_SCHEMA, "tiles": {"n43e074": "n43e074-2020-2020.json"}}
    if cross is not None:
        body["crossCheck"] = cross
    (d / "manifest.json").write_text(json.dumps(body))


def _build_auto(tmp_path, prev_cross, result):
    write_csvs(tmp_path / "csv")
    if prev_cross != "none":
        _prev_manifest(tmp_path / "prev", prev_cross)
    calls = []

    def fake(point, years, get=None):
        calls.append(point)
        return {"status": result, "reason": "x"}
    orig, bl.crosscheck = bl.crosscheck, fake
    try:
        args = ["--out", str(tmp_path / "out"), "--years", "2020-2020", "--tiles", "n42e074",
                "--from-csv", str(tmp_path / "csv"), "--crosscheck", "auto"]
        if prev_cross != "none":
            args += ["--previous", str(tmp_path / "prev")]
        rc = bl.main(args)
    finally:
        bl.crosscheck = orig
    return rc, calls


@pytest.mark.parametrize("prev", ["none", None, {"status": "not_run", "reason": "429"}])
def test_auto_requires_a_crosscheck_until_one_has_passed(tmp_path, prev):
    # Open-Meteo unreachable on a first build: nothing is published, so a dry point cannot carry a wrong
    # accumulation convention into the release unchecked.
    rc, calls = _build_auto(tmp_path, prev, "not_run")
    assert rc == 2 and len(calls) == 1 and not (tmp_path / "out/manifest.json").exists()


def test_auto_keeps_a_passed_record_and_does_not_ask_again(tmp_path):
    passed = {"status": "passed", "year": 2020, "lat": 42.0, "lon": 74.0, "days": 366}
    rc, calls = _build_auto(tmp_path, passed, "failed")  # would fail if it were asked
    man = json.loads((tmp_path / "out/manifest.json").read_text())
    assert rc == 0 and calls == [] and man["crossCheck"] == passed
    assert set(man["tiles"]) == {"n42e074", "n43e074"}


def test_auto_first_build_publishes_after_a_pass(tmp_path):
    rc, calls = _build_auto(tmp_path, "none", "passed")
    man = json.loads((tmp_path / "out/manifest.json").read_text())
    assert rc == 0 and len(calls) == 1 and man["crossCheck"]["status"] == "passed"



def test_auto_checks_again_when_the_year_range_moves(tmp_path):
    # re-review of bc3ac40, R2: a pass for 2019 does not cover a 2020 build
    rc, calls = _build_auto(tmp_path, {"status": "passed", "year": 2019}, "passed")
    man = json.loads((tmp_path / "out/manifest.json").read_text())
    assert rc == 0 and len(calls) == 1 and man["crossCheck"] == {"status": "passed", "reason": "x"}


# ---------------------------------------------------------------- CDS rate limits (first real run, 2026-12-22)

class _Cds:
    """Stand-in for ecmwf.datastores.Client: ``outcomes`` are exceptions or CSV texts, the last one repeats. An
    exception about a job (its URL holds /jobs/) is raised while waiting, any other at the submission. SYNTHETIC.
    The real client is tested in test_weather_cds_client.py."""

    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def get_jobs(self, **k):
        return type("Jobs", (), {"json": {"jobs": []}})()

    def submit(self, dataset, request):
        self.calls += 1
        out = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        in_job = "/jobs/" in getattr(getattr(out, "response", None), "url", "")
        if isinstance(out, Exception) and not in_job:
            raise out

        class Job:
            @property
            def results_ready(self):
                if in_job:
                    raise out
                return True

            def download(self, target):
                Path(target).write_text(out)

            def delete(self):
                pass
        return Job()


@pytest.fixture
def waits(monkeypatch):
    got = []
    monkeypatch.setattr(bl.time, "sleep", got.append)
    return got


def _cds_fetcher(cds, key="SECRET-KEY"):
    f = bl.Fetcher(from_csv=Path("."), key=key)
    f.from_csv, f.client = None, cds
    return f


def test_a_rejected_request_is_retried_after_minutes(waits):
    cds = _Cds(RuntimeError("too many queued requests"), RuntimeError("too many queued requests"), "csv")
    assert _cds_fetcher(cds).series(42.0, 74.0, YEARS) == "csv"
    assert waits == [60, 300] and cds.calls == 3


def test_the_rejection_reason_is_reported_without_the_key(waits, capsys):
    with pytest.raises(bl.CdsError, match="too many queued requests") as e:
        _cds_fetcher(_Cds(RuntimeError("too many\nqueued requests SECRET-KEY"))).series(42.0, 74.0, YEARS)
    assert waits == list(bl.RETRY_WAITS_S) and not e.value.fatal
    assert "SECRET-KEY" not in str(e.value) + capsys.readouterr().out


@pytest.mark.parametrize("status,fatal", [(400, True), (401, True), (403, True), (408, False), (429, False), (503, False)])
def test_a_refused_key_licence_or_request_is_not_repeated(waits, status, fatal):
    class HTTPError(Exception):
        response = type("R", (), {"status_code": status, "url": "https://cds/processes/x/execution?a=1"})
    cds = _Cds(HTTPError("no"))
    with pytest.raises(bl.CdsError) as e:
        _cds_fetcher(cds).series(42.0, 74.0, YEARS)
    assert e.value.fatal is fatal and cds.calls == (1 if fatal else 4)


def test_a_job_rejected_after_submission_is_retried_though_it_is_http_400(waits):
    # ecmwf-datastores-client reads a rejected job's results, which the service answers with HTTP 400
    class HTTPError(Exception):
        response = type("R", (), {"status_code": 400, "url": "https://cds/jobs/j1/results"})
    cds = _Cds(HTTPError("The job has been rejected"), "csv")
    assert _cds_fetcher(cds).series(42.0, 74.0, YEARS) == "csv" and waits == [60]


@pytest.mark.parametrize("key", ["  abc-123\n", "abc-123"])
def test_the_key_is_stripped(tmp_path, key):
    assert bl.Fetcher(from_csv=tmp_path, key=key).key == "abc-123"


def test_a_key_with_inner_whitespace_is_refused_without_quoting_it():
    with pytest.raises(SystemExit) as e:
        bl.Fetcher(key="abc\n123")
    assert "abc" not in str(e.value) and "123" not in str(e.value)


@pytest.mark.parametrize("url,calls", [("https://cds/processes/x/execution", 1), ("https://cds/jobs/1/results", 4)])
def test_nothing_more_is_requested_after_a_refusal(waits, tmp_path, url, calls):
    class HTTPError(Exception):
        response = type("R", (), {"status_code": 400, "url": url})
    cds = _Cds(HTTPError("no"))
    with pytest.raises(bl.CdsError):
        bl.build_tile(_cds_fetcher(cds), 42, 74, YEARS, 1, "g", bl.PointStore(None))
    assert cds.calls == calls  # the tile's next 15 points are not asked for


def _fake_point(calls):
    def f(fetcher, lat, lon, years):
        if len(calls) >= f.limit:
            raise bl.BudgetReached
        calls.append((lat, lon))
        n = (bl.dt.date(years[1], 12, 31) - bl.dt.date(years[0], 1, 1)).days + 1
        return {"lat": lat, "lon": lon, "elevationM": 1.0, "precipMm": [1.0] * n, "et0Mm": [None] * n}
    return f


def _resp(status):
    return type("R", (), {"status_code": status, "text": "too many", "url": "https://cds/processes/x/execution"})()


@pytest.mark.parametrize("answer", [429, 503, 408, ConnectionError("reset"), TimeoutError("read")])
def test_a_failed_submission_is_sent_once_and_left_to_the_long_waits(answer):
    sent = []

    def send(method, url, **k):
        sent.append(method)
        if isinstance(answer, Exception):
            raise answer
        return _resp(answer)
    with pytest.raises(bl.SubmitError) as e:  # not a type that the client's own retry loop repeats
        bl.submit_once(send)("post", "https://cds/processes/x/execution", json={})
    assert sent == ["post"] and getattr(e.value.response, "status_code", None) == (answer if isinstance(answer, int) else None)


def test_other_answers_reach_the_client_unchanged():
    assert bl.submit_once(lambda m, u: _resp(401))("post", "u").status_code == 401
    assert bl.submit_once(lambda m, u: _resp(503))("get", "u").status_code == 503  # polling keeps the client's retries


def test_a_failed_crosscheck_drops_the_kept_points(tmp_path, monkeypatch):
    store = tmp_path / "points"
    monkeypatch.setattr(bl, "build_point", lambda f, la, lo, y: {
        "lat": la, "lon": lo, "elevationM": 1.0, "precipMm": [1.0] * 366, "et0Mm": [1.0] * 366})
    monkeypatch.setattr(bl, "crosscheck", lambda p, y: {"status": status, "reason": "x", "year": 2020})
    monkeypatch.setattr(bl, "Fetcher", lambda *a: type("F", (), {"fetched": 1})())
    for status, kept in (("not_run", 16), ("failed", 0)):
        assert bl.main(["--out", str(tmp_path / "o"), "--years", "2020-2020", "--tiles", "n42e074", "--points", str(store),
                        "--crosscheck", "auto"]) == 2
        assert len(list(store.glob("*.json"))) == kept and (store / "store").exists()


def test_points_are_kept_until_the_published_manifest_names_their_tile(tmp_path, monkeypatch):
    calls = []
    f = _fake_point(calls)
    f.limit = 99
    monkeypatch.setattr(bl, "build_point", f)
    monkeypatch.setattr(bl, "Fetcher", lambda *a: type("F", (), {"fetched": 0})())
    args = ["--years", "2020-2020", "--tiles", "n42e074", "--points", str(tmp_path / "p"), "--out"]
    kept = lambda: len(list((tmp_path / "p").glob("*.json")))  # noqa: E731
    assert bl.main([*args, str(tmp_path / "run1")]) == 0 and len(calls) == kept() == 16
    assert bl.main([*args, str(tmp_path / "run2")]) == 0 and len(calls) == kept() == 16  # run 1 was never published
    assert (tmp_path / "run2/n42e074-2020-2020.json").exists()
    assert bl.main([*args, str(tmp_path / "run3"), "--previous", str(tmp_path / "run2")]) == 0 and kept() == 0


@pytest.mark.parametrize("bad", ["-999.0", '"oops"', "NaN", "Infinity", "1e9", "true"])
def test_a_kept_point_with_impossible_values_is_requested_again(tmp_path, bad):
    n = (bl.dt.date(YEARS[1], 12, 31) - bl.dt.date(YEARS[0], 1, 1)).days + 1
    store = bl.PointStore(tmp_path)
    store.put({"lat": 42.0, "lon": 74.0, "elevationM": 1.0, "precipMm": [1.0] * n, "et0Mm": [None] * n}, YEARS)
    assert store.get(42.0, 74.0, YEARS)
    f = tmp_path / "42.00_74.00.json"
    f.write_text(f.read_text().replace("[1.0,", f"[{bad},", 1))
    assert store.get(42.0, 74.0, YEARS) is None


def test_refused_tiles_that_received_points_are_not_in_a_row(tmp_path, monkeypatch):
    f, tried = type("F", (), {"fetched": 0})(), []

    def fake(fetcher, *a):
        tried.append(a)
        f.fetched += len(tried) <= 3  # the first three tiles each receive a point before the refusal
        raise bl.CdsError("rejected")
    monkeypatch.setattr(bl, "build_tile", fake)
    monkeypatch.setattr(bl, "Fetcher", lambda *a: f)
    assert bl.main(["--out", str(tmp_path / "o"), "--years", "2020-2020"]) == 1 and len(tried) == 4


def test_points_of_an_unfinished_tile_are_kept_for_the_next_run(tmp_path, monkeypatch):
    calls = []
    f = _fake_point(calls)
    monkeypatch.setattr(bl, "build_point", f)
    f.limit = 10
    with pytest.raises(bl.BudgetReached):
        bl.build_tile(None, 42, 74, YEARS, 1, "g", bl.PointStore(tmp_path))
    f.limit = 99
    store = bl.PointStore(tmp_path)
    tile = bl.build_tile(None, 42, 74, YEARS, 1, "g", store)
    assert calls == bl.tile_points(42, 74) and [(p["lat"], p["lon"]) for p in tile["points"]] == calls
    assert store.get(42.0, 74.0, YEARS) and store.get(42.0, 74.0, (1991, 2020)) is None  # other years: not used
    store.stamp = "other code"
    assert store.get(42.0, 74.0, YEARS) is None
    kept = tmp_path / "42.00_74.00.json"
    kept.write_text(kept.read_text().replace("[1.0, ", "[", 1))  # one day short
    assert bl.PointStore(tmp_path).get(42.0, 74.0, YEARS) is None
    kept.write_text("{")
    assert bl.PointStore(tmp_path).get(42.0, 74.0, YEARS) is None
    store.drop(bl.tile_points(42, 74))
    assert [f.name for f in tmp_path.iterdir()] == ["store"]  # and the emptied store is still cached:
    assert "hashFiles('points/store')" in (ROOT / ".github/workflows/weather-baseline.yml").read_text()


def _main_with_cds(tmp_path, monkeypatch, fail, *args):
    """main() on three tiles where ``fail(lat0, lon0)`` may raise instead of building."""
    built = []

    def fake(fetcher, lat0, lon0, years, workers, generated, store):
        assert workers == 1
        built.append((lat0, lon0))
        exc = fail(lat0, lon0)
        if exc:
            raise exc
        return {"points": []}
    monkeypatch.setattr(bl, "build_tile", fake)
    monkeypatch.setattr(bl, "Fetcher", lambda *a: type("F", (), {"fetched": 0})())
    rc = bl.main(["--out", str(tmp_path / "out"), "--years", "2020-2020", *args])
    return rc, built


def test_the_run_stops_when_the_cds_keeps_refusing(tmp_path, monkeypatch):
    rc, tried = _main_with_cds(tmp_path, monkeypatch,
                               lambda la, lo: None if (la, lo) == (42, 74) else bl.CdsError("rejected"))
    assert rc == 1 and len(tried) == 3  # one built, then two refused in a row; the other 57 are not asked for
    assert list(json.loads((tmp_path / "out/manifest.json").read_text())["tiles"]) == ["n42e074"]


def test_refusals_that_are_not_in_a_row_do_not_stop_the_run(tmp_path, monkeypatch):
    n = iter(range(100))
    rc, tried = _main_with_cds(tmp_path, monkeypatch, lambda la, lo: bl.CdsError("x") if next(n) % 2 else None)
    assert rc == 1 and len(tried) == 60


def test_a_bad_series_between_two_refusals_means_the_cds_answered(tmp_path, monkeypatch):
    seq = iter([bl.CdsError("x"), e5.SeriesError("bad"), bl.CdsError("x"), bl.CdsError("x")])
    rc, tried = _main_with_cds(tmp_path, monkeypatch, lambda la, lo: next(seq))
    assert rc == 1 and len(tried) == 4


def test_a_fatal_refusal_stops_the_run_at_once(tmp_path, monkeypatch):
    rc, tried = _main_with_cds(tmp_path, monkeypatch, lambda la, lo: bl.CdsError("licence", fatal=True))
    assert rc == 1 and len(tried) == 1


@pytest.mark.parametrize("built_first,rc", [(True, 0), (False, 1)])
def test_a_tile_cut_off_by_the_time_budget(tmp_path, monkeypatch, built_first, rc):
    got, tried = _main_with_cds(tmp_path, monkeypatch, lambda la, lo: None if built_first and (la, lo) == (42, 74)
                                else bl.BudgetReached())
    assert got == rc and len(tried) == 1 + built_first
    assert (tmp_path / "out/manifest.json").exists() == built_first


def test_no_request_or_wait_goes_past_the_deadline(waits):
    cds = _Cds(RuntimeError("rejected"))
    f = _cds_fetcher(cds)
    f.deadline = bl.time.monotonic() + 100  # room for the 60 s wait but not for the 300 s one
    with pytest.raises(bl.BudgetReached):
        f.series(42.0, 74.0, YEARS)
    assert waits == [60] and cds.calls == 2
    f.deadline = bl.time.monotonic() - 1
    with pytest.raises(bl.BudgetReached):
        f.series(42.0, 74.0, YEARS)
    assert cds.calls == 2


def test_cds_requests_are_never_parallel(tmp_path, monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", "k")
    with pytest.raises(SystemExit):
        bl.main(["--out", str(tmp_path / "out"), "--workers", "2"])
    wf = (ROOT / ".github/workflows/weather-baseline.yml").read_text()
    assert "--workers" not in wf
    # the last job's grace, two rounds of the client's retries (last poll, delete; 12 min each), then the step's limit, then the job's
    assert 265 + bl.JOB_GRACE_MINUTES + 24 <= 315 and "timeout-minutes: 315" in wf
    # the job's own limit must leave room for the overrun and the upload
    assert "--max-minutes 265" in wf and "timeout-minutes: 330" in wf
