"""ERA5 past-years baseline: hourly -> local days, ET0, stored windows, store reader, service use.

All series here are SYNTHETIC (hand-made numbers, not ERA5 data); they test arithmetic and wiring only.
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from app.fieldanalysis import drought, ecmwf_daily as ed, era5_daily as e5, fao56, service
from app.fieldanalysis.providers import era5_store
from app.fieldanalysis.providers.http import ProviderError
from tests.test_fa_ecmwf import make_tile, run_ecmwf

HEADER = "valid_time,latitude,longitude,t2m,d2m,u10,v10,sp,tp,ssrd\n"


def hourly_rows(start: dt.datetime, hours: int, f=None) -> dict:
    """Synthetic hourly rows; ``f(t)`` may override any value."""
    rows = {}
    for h in range(hours):
        t = start + dt.timedelta(hours=h)
        r = {"t2m": 283.15, "d2m": 273.15, "u10": 3.0, "v10": 4.0, "sp": 90_000.0, "tp": 0.0, "ssrd": 500_000.0}
        if f:
            r.update(f(t))
        rows[t] = r
    return rows


def to_csv(rows: dict, lat=42.75, lon=74.5) -> str:
    out = [HEADER]
    for t, r in sorted(rows.items()):
        vals = ["" if r[k] is None else repr(r[k]) for k in ("t2m", "d2m", "u10", "v10", "sp", "tp", "ssrd")]
        out.append(f"{t:%Y-%m-%d %H:%M:%S},{lat},{lon}," + ",".join(vals) + "\n")
    return "".join(out)


# ---------------------------------------------------------------- CSV parsing

def test_parse_csv_reads_rows_and_location():
    rows = hourly_rows(dt.datetime(2020, 6, 1), 3)
    parsed, info = e5.parse_csv(to_csv(rows))
    assert parsed == rows and info == {"latitude": 42.75, "longitude": 74.5}


def test_parse_csv_accepts_long_names_iso_t_and_blank_as_missing():
    text = ("time,2m_temperature,2m_dewpoint_temperature,10m_u_component_of_wind,10m_v_component_of_wind,"
            "surface_pressure,total_precipitation,surface_solar_radiation_downwards\n"
            "2020-06-01T00:00:00Z,283.15,,1,1,90000,0.001,0\n")
    parsed, info = e5.parse_csv(text)
    r = parsed[dt.datetime(2020, 6, 1)]
    assert r["d2m"] is None and r["tp"] == 0.001 and info == {}


@pytest.mark.parametrize("text,match", [
    ("valid_time,t2m\n2020-01-01 00:00:00,280\n", "column d2m missing"),
    ("x,t2m\n", "no time column"),
    (HEADER + "2020-01-01 00:00:00,42.75,74.5,10.0,0,1,1,90000,0,0\n", "t2m=10.0"),  # Celsius, not kelvin
    (HEADER + "2020-01-01 00:00:00,42.75,74.5,280,270,1,1,900,0,0\n", "sp=900.0"),  # hPa, not Pa
    (HEADER + "2020-01-01 00:00:00,42.75,74.5,280,270,1,1,90000,1.5,0\n", "tp=1.5"),  # mm, not m
    (HEADER + "2020-01-01 00:00:00,42.75,74.5,280,270,1,1,90000,0,0\n"
              "2020-01-01 01:00:00,43.0,74.5,280,270,1,1,90000,0,0\n", "more than one location"),
])
def test_parse_csv_refuses_what_it_cannot_interpret(text, match):
    with pytest.raises(e5.SeriesError, match=match):
        e5.parse_csv(text)


def test_parse_csv_clamps_only_tiny_negative_accumulations():
    parsed, _ = e5.parse_csv(HEADER + "2020-01-01 00:00:00,42.75,74.5,280,270,1,1,90000,-1e-7,-0.5\n")
    r = parsed[dt.datetime(2020, 1, 1)]
    assert r["tp"] == 0.0 and r["ssrd"] == 0.0
    with pytest.raises(e5.SeriesError):
        e5.parse_csv(HEADER + "2020-01-01 00:00:00,42.75,74.5,280,270,1,1,90000,-0.001,0\n")


@pytest.mark.parametrize("ssrd,tp,ok", [
    (-1.1655092, 0.0, True),   # REAL: ERA5 at 2011-12-16 21 UTC; refused every tile of run 51291530517
    (-76.2, 0.0, True), (-76.4, 0.0, False),      # one 16-bit packing step of 5e6 J m-2 is 76.29
    (0.0, -1.52e-6, True), (0.0, -1.54e-6, False),  # and of 0.1 m is 1.526e-6
])
def test_accumulations_may_be_one_packing_step_below_zero(ssrd, tp, ok):
    text = HEADER + f"2011-12-16 21:00:00,42.0,74.0,263,258,1,1,85000,{tp},{ssrd}\n"
    if ok:
        r = e5.parse_csv(text)[0][dt.datetime(2011, 12, 16, 21)]
        assert r["ssrd"] == 0.0 and r["tp"] == 0.0
    else:
        with pytest.raises(e5.SeriesError, match="outside"):
            e5.parse_csv(text)


def test_a_refusal_names_every_variable_out_of_range():
    text = (HEADER + "2020-01-01 00:00:00,42.75,74.5,280,270,1,1,900,0,0\n"
                     "2020-01-01 01:00:00,42.75,74.5,280,270,1,1,901,1.5,0\n")
    with pytest.raises(e5.SeriesError) as e:
        e5.parse_csv(text)
    assert "sp=900.0 at 2020-01-01T00:00:00" in str(e.value) and len(str(e.value)) <= 200  # the log cuts at 200
    assert "sp 2 h (900 to 901), tp 1 h (1.5 to 1.5)" in str(e.value)


# ---------------------------------------------------------------- ERA5's documented spurious winds

# REAL ERA5 u10, v10 at 43.00 N 75.00 E on 18 December 2009, 19-23 UTC (ARCO-ERA5; the 21 UTC v10 is also in the log of
# run 51291530517). The other variables in these tests are SYNTHETIC.
WIND_2009 = {19: (-11.542165, -9.704586), 20: (-24.064697, -46.01838), 21: (-51.378113, -119.02084),
             22: (-2.4687662, 1.0498276), 23: (-2.6396694, 1.1423264)}


def december_rows(wind: dict, day=dt.date(2009, 12, 18)) -> dict:
    def f(t):
        r = {"ssrd": 200_000.0}  # 4.8 MJ m-2 a day, possible in December
        if t.date() == day and t.hour in wind:
            r["u10"], r["v10"] = wind[t.hour]
        return r
    return hourly_rows(dt.datetime(day.year, day.month, day.day) - dt.timedelta(hours=6), 24 * 3 + 1, f)


def test_spurious_wind_makes_its_local_day_missing_and_no_other():
    rows, _ = e5.parse_csv(to_csv(december_rows(WIND_2009), 43.0, 75.0))  # refused by the old +-80 m/s range
    s = e5.point_series(rows, 43.0, dt.date(2009, 12, 18), dt.date(2009, 12, 20))
    # 19-21 UTC on the 18th is 01-03 h on the 19th in Kyrgyzstan
    assert [e is None for e in s["et0Mm"]] == [False, True, False]
    assert s["precipMm"] == [0.0, 0.0, 0.0]  # precipitation does not depend on the wind
    assert s["windHoursRemoved"] == 3
    normal = e5.point_series(december_rows({}), 43.0, dt.date(2009, 12, 18), dt.date(2009, 12, 20))
    assert (s["et0Mm"][0], s["et0Mm"][2]) == (normal["et0Mm"][0], normal["et0Mm"][2])


def test_a_listed_evening_is_removed_where_the_excess_stays_below_the_limit():
    rows = december_rows({20: (0.0, -30.0), 21: (0.0, -45.0)})
    s = e5.point_series(rows, 42.0, dt.date(2009, 12, 19), dt.date(2009, 12, 19))
    assert s["et0Mm"] == [None]


@pytest.mark.parametrize("v,missing", [(50.0, False), (50.1, True), (-50.1, True), (-49.9, False)])
def test_wind_limit_on_an_unlisted_day(v, missing):
    day = dt.date(2015, 3, 10)
    s = e5.point_series(december_rows({21: (0.0, v)}, day), 42.0, dt.date(2015, 3, 11), dt.date(2015, 3, 11))
    assert (s["et0Mm"][0] is None) is missing
    assert s["maxWindMs"] == pytest.approx(5.0 if missing else abs(v))


def test_many_winds_over_the_limit_mean_wrong_units():
    def rows(n):
        return {t: {**r, "u10": 60.0} if k < n else r
                for k, (t, r) in enumerate(hourly_rows(dt.datetime(2015, 3, 9, 18), 24 * 4 + 1).items())}
    e5.point_series(rows(24), 42.0, dt.date(2015, 3, 10), dt.date(2015, 3, 13))
    with pytest.raises(e5.SeriesError, match="wind component"):
        e5.point_series(rows(25), 42.0, dt.date(2015, 3, 10), dt.date(2015, 3, 13))


def test_a_window_with_a_spurious_wind_day_leaves_that_year_out():
    # end to end on SYNTHETIC years: the ranking has one year fewer, not a year with an invented ET0
    rows = {}
    for y in (2008, 2009):
        rows.update(plausible_year(y))
    s = e5.point_series(rows, 42.75, dt.date(2008, 1, 1), dt.date(2009, 12, 31))
    tile = {"schema": e5.BASELINE_SCHEMA, "start": "2008-01-01", "end": "2009-12-31", "points": [s]}
    assert e5.windows(tile, 0, dt.date(2026, 12, 25), 2025)["yearsUsed"] == [2008]
    assert e5.windows(tile, 0, dt.date(2026, 12, 18), 2025)["yearsUsed"] == [2008, 2009]


# ---------------------------------------------------------------- local days

DAY = dt.date(2020, 6, 2)
START = dt.datetime(2020, 6, 1, 18)  # local day 2020-06-02 begins at 18:00 UTC the day before


def test_daily_values_window_boundaries_by_hand():
    # 1 mm valid at 18:00 UTC on 1 June covers 17-18 UTC: the previous local day. 2 mm at 19:00 UTC and
    # 4 mm at 18:00 UTC on 2 June are both inside local day 2 June. Hand total: 6 mm.
    def f(t):
        r = {}
        if t == START:
            r["tp"] = 0.001
        if t in (START + dt.timedelta(hours=1), START + dt.timedelta(hours=24)):
            r["tp"] = 0.002 if t == START + dt.timedelta(hours=1) else 0.004
        if t == START:
            r["t2m"] = 300.15  # the 18:00 UTC sample opens the day: Tmax 27 C
        if t == START + dt.timedelta(hours=24):
            r["t2m"] = 263.15  # and the closing sample counts too: Tmin -10 C
        if t == START + dt.timedelta(hours=25):
            r["t2m"] = 200.0  # outside the window
        return r
    rows = hourly_rows(START - dt.timedelta(hours=2), 30, f)
    v = e5.daily_values(rows, DAY)
    assert v["precip_mm"] == pytest.approx(6.0, abs=1e-9)
    assert v["tmax"] == pytest.approx(27.0) and v["tmin"] == pytest.approx(-10.0)
    assert v["rs_mj"] == pytest.approx(24 * 0.5)  # 24 hourly accumulations of 0.5 MJ
    assert v["wind10"] == pytest.approx(5.0)  # |(3, 4)|
    assert v["pressure_kpa"] == pytest.approx(90.0) and v["tdew"] == pytest.approx(0.0)


def test_daily_values_trapezoid_mean_by_hand():
    # dew point 0 C everywhere except 24 C at the closing 18:00 UTC sample (weight 1/2 of 24 intervals):
    # mean = 0.5 * 24 / 24 = 0.5 C.
    rows = hourly_rows(START, 25, lambda t: {"d2m": 297.15} if t == START + dt.timedelta(hours=24) else {})
    assert e5.daily_values(rows, DAY)["tdew"] == pytest.approx(0.5)


def test_missing_hour_makes_only_affected_values_missing_never_zero():
    rows = hourly_rows(START, 25)
    rows[START + dt.timedelta(hours=5)]["tp"] = None
    v = e5.daily_values(rows, DAY)
    assert v["precip_mm"] is None and v["tmax"] is not None
    del rows[START + dt.timedelta(hours=7)]
    v = e5.daily_values(rows, DAY)
    assert all(v[k] is None for k in v)


def test_elevation_from_pressure_inverts_fao56_eq7():
    for z in (0.0, 750.0, 2500.0):
        assert e5.elevation_from_pressure(fao56.atmospheric_pressure(z)) == pytest.approx(z, abs=1e-6)


def test_point_series_et0_matches_direct_fao56_call():
    # Two complete local days; ET0 of the second, computed directly from the hand-aggregated inputs.
    rows = hourly_rows(START - dt.timedelta(days=1), 24 * 3)
    s = e5.point_series(rows, 42.75, dt.date(2020, 6, 1), dt.date(2020, 6, 2))
    elev = e5.elevation_from_pressure(90.0)
    assert s["elevationM"] == pytest.approx(elev)
    ref = fao56.et0_penman_monteith(tmax_c=10.0, tmin_c=10.0, u_z_ms=5.0, z_wind_m=10.0, rs_mj=12.0, lat_deg=42.75,
                                    doy=DAY.timetuple().tm_yday, elevation_m=elev, tdew_c=0.0, pressure_kpa=90.0,
                                    ea_preference=("dewpoint",))
    assert s["et0Mm"][1] == pytest.approx(ref.et0_mm, rel=1e-12)
    assert s["precipMm"] == [0.0, 0.0]


def test_point_series_without_any_complete_day_is_refused():
    with pytest.raises(e5.SeriesError):
        e5.point_series({}, 42.75, DAY, DAY)


# ---------------------------------------------------------------- stored windows

def synthetic_tile(start="1991-01-01", end="2025-12-31", p=1.0, e=3.0, lat0=42, lon0=74, holes=()):
    s, en = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    n = (en - s).days + 1
    pts = []
    for k in range(16):
        pv = [p] * n
        for h in holes:
            pv[(dt.date.fromisoformat(h) - s).days] = None
        pts.append({"lat": lat0 + (k // 4) * 0.25, "lon": lon0 + (k % 4) * 0.25, "elevationM": 1000.0,
                    "precipMm": pv, "et0Mm": [e] * n})
    return {"schema": e5.BASELINE_SCHEMA, "lat0": lat0, "lon0": lon0, "start": start, "end": end, "points": pts}


def test_windows_sum_30_days_per_year_and_skip_incomplete_years():
    tile = synthetic_tile(holes=("2000-06-10",))
    w = e5.windows(tile, 0, dt.date(2026, 6, 20), 2025)
    assert len(w["yearsUsed"]) == 34 and 2000 not in w["yearsUsed"]
    assert w["yearsUsed"][0] == 1991 and w["yearsUsed"][-1] == 2025
    assert set(w["p30"]) == {30.0} and set(w["cwb30"]) == {-60.0}


def test_windows_use_only_years_before_the_reference_and_inside_the_tile():
    tile = synthetic_tile(start="1991-01-01", end="2026-12-31")
    w = e5.windows(tile, 0, dt.date(2026, 12, 19), 2025)
    assert w["yearsUsed"][-1] == 2025  # 2026 exists in the tile but is the reference year
    w = e5.windows(tile, 0, dt.date(1991, 1, 15), 2025)
    assert 1991 not in w["yearsUsed"]  # the 30 days ending 15 Jan 1991 start before the tile


def test_windows_feb_29_maps_to_feb_28_in_other_years():
    w = e5.windows(synthetic_tile(), 0, dt.date(2024, 2, 29), 2023)
    assert len(w["yearsUsed"]) == 33 and set(w["p30"]) == {30.0}


def test_windows_refuse_wrong_schema_or_length():
    tile = synthetic_tile()
    tile["points"][0]["et0Mm"] = tile["points"][0]["et0Mm"][:-1]
    with pytest.raises(ValueError):
        e5.windows(tile, 0, dt.date(2026, 6, 1), 2025)
    with pytest.raises(ValueError):
        e5.windows({**synthetic_tile(), "schema": "x"}, 0, dt.date(2026, 6, 1), 2025)


# ---------------------------------------------------------------- store reader

class FakeResp:
    def __init__(self, body: bytes, status=200):
        import io
        self.status_code, self.headers = status, {}
        self.raw = io.BytesIO(body)
        self.raw.read = (lambda f: (lambda n=-1, decode_content=True: f(n)))(self.raw.read)
        self.url = ""


class FakeSession:
    def __init__(self, bodies: dict):
        self.bodies, self.urls = bodies, []

    def request(self, method, url, **kw):
        self.urls.append(url)
        return FakeResp(json.dumps(self.bodies[url.rsplit("/", 1)[1]]).encode())


@pytest.mark.parametrize("name,ok", [
    ("n42e074-1991-2025.json", True), ("n42e075-1991-2025.json", False), ("n42e074-2026121912.json", False),
    ("n42e074-1991-2025.json.gz", False), ("../n42e074-1991-2025.json", False)])
def test_tile_name_allow_list(name, ok):
    assert era5_store.tile_file_ok(name, 42, 74) is ok


def test_store_reads_manifest_and_tile_and_refuses_mismatches():
    tile = synthetic_tile(start="2020-01-01", end="2020-12-31")
    man = {"schema": e5.BASELINE_SCHEMA, "tiles": {"n42e074": "n42e074-2020-2020.json"}}
    sess = FakeSession({"manifest.json": man, "n42e074-2020-2020.json": tile})
    m = era5_store.fetch_manifest(session=sess)
    assert era5_store.fetch_tile(m, 42, 74, session=sess)["lat0"] == 42
    with pytest.raises(ProviderError) as e:
        era5_store.fetch_tile(m, 41, 74, session=sess)
    assert e.value.code == "outside_coverage"
    sess.bodies["n42e074-2020-2020.json"] = {**tile, "lon0": 75}
    with pytest.raises(ProviderError):
        era5_store.fetch_tile(m, 42, 74, session=sess)
    sess.bodies["manifest.json"] = {**man, "schema": "dala.ecmwf-daily.v1"}
    with pytest.raises(ProviderError):
        era5_store.fetch_manifest(session=sess)
    assert all(u.startswith(era5_store.DEFAULT_URL) for u in sess.urls)


def test_store_is_a_different_release_from_the_daily_tiles():
    # The daily publish step deletes every asset its manifest does not name, so the baseline must not share it.
    from app.fieldanalysis.providers import ecmwf_store
    assert era5_store.DEFAULT_URL != ecmwf_store.DEFAULT_URL


# ---------------------------------------------------------------- service

@pytest.fixture(autouse=True)
def _sources_declared_comparable(monkeypatch):
    """No real pair is comparable today (WX-12, test_fa_rank_withheld.py). These tests keep the ranking itself
    checked for the day one is, so they declare the pairs comparable."""
    monkeypatch.setattr(drought, "COMPARABLE_PRECIP", frozenset({(drought.ECMWF_IFS, drought.ERA5_TILES),
                                                                  (drought.ECMWF_IFS, drought.ERA5_ARCHIVE),
                                                                  (drought.OPEN_METEO_FORECAST, drought.ERA5_ARCHIVE)}))


def era5_fetch(tile):
    calls = []

    def fetch(lat0, lon0):
        calls.append((lat0, lon0))
        return tile
    fetch.calls = calls
    return fetch


def test_service_uses_era5_for_both_percentiles_on_the_grid_height_basis():
    # Synthetic ECMWF tile and a synthetic ERA5 baseline whose 30-day sums are 0..34 mm (P) and 0..17 mm (CWB).
    base = synthetic_tile(p=0.0, e=0.0)
    for y in range(1991, 2026):
        i = (dt.date(y, 12, 19) - dt.date(1991, 1, 1)).days
        base["points"][ed.tile_index(42, 74, 42.75, 74.5)]["precipMm"][i] = float(y - 1991)
        base["points"][ed.tile_index(42, 74, 42.75, 74.5)]["et0Mm"][i] = 0.5 * (y - 1991)
    fetch = era5_fetch(base)
    out = run_ecmwf(make_tile(), fetch_baseline=fetch)
    b = out["baseline"]
    assert fetch.calls == [(42, 74)]
    assert b["status"] == "ok" and b["n"] == 35 and b["years"] == "1991-2025" and "fallbackFrom" not in b
    assert b["source"].startswith("ERA5") and "Copernicus" in b["attribution"]
    p30 = out["indicators"]["p30Mm"]
    assert b["p30Percentile"] == pytest.approx(drought.empirical_percentile(p30, [float(i) for i in range(35)]))
    # Hand value of the comparison CWB: P - ET0 at grid height over the 30 days ending 19 Dec.
    past = [d for d in out["days"] if d["date"] < "2026-12-20"][-30:]
    assert b["cwb30CompareMm"] is not None
    assert b["cwb30Percentile"] == pytest.approx(
        drought.empirical_percentile(b["cwb30CompareMm"], [0.5 * i for i in range(35)]))
    assert "cwb30PercentileReason" not in b and len(past) == 30


def test_comparison_cwb_ignores_the_field_height_adjustment():
    tile = make_tile()
    base = synthetic_tile()
    at_grid = run_ecmwf(tile, fetch_baseline=era5_fetch(base))
    high = run_ecmwf(tile, fetch_baseline=era5_fetch(base), fetch_elevation=lambda lat, lon: tile["elevationM"][0] + 600)
    assert high["grid"]["elevationCorrection"]["applied"] is True
    assert high["indicators"]["cwb30Mm"] != at_grid["indicators"]["cwb30Mm"]  # field-height ET0 differs
    assert high["baseline"]["cwb30CompareMm"] == pytest.approx(at_grid["baseline"]["cwb30CompareMm"], rel=1e-12)
    # the comparison uses the grid point's latitude and height and dew point only, as the ERA5 builder does
    # (maths pre-check F1, F2): recompute it directly with fao56 from the returned days
    days = [d for d in at_grid["days"] if d["date"] < "2026-12-20"][-30:]
    ref = 0.0
    for d in days:
        doy = dt.date.fromisoformat(d["date"]).timetuple().tm_yday
        et0 = fao56.et0_penman_monteith(tmax_c=d["tmax"], tmin_c=d["tmin"], u_z_ms=d["wind10"], z_wind_m=10.0,
                                        rs_mj=d["rs_mj"], lat_deg=42.75, doy=doy, elevation_m=tile["elevationM"][0],
                                        tdew_c=d["tdew"], pressure_kpa=d["pressure_kpa"], ea_preference=("dewpoint",)).et0_mm
        ref += d["precip_mm"] - et0
    assert at_grid["baseline"]["cwb30CompareMm"] == pytest.approx(ref, rel=1e-12)


def test_service_falls_back_to_open_meteo_archive_when_era5_fails(monkeypatch):
    def fake_baseline(lat, lon, ref, fetch):
        return {"years": "1991-2025", "n": 35, "p30": [float(i) for i in range(35)], "cwb30": [0.0] * 35,
                "source": "SYNTHETIC archive baseline"}
    monkeypatch.setattr(service, "_baseline", fake_baseline)

    def broken(lat0, lon0):
        raise ProviderError("era5-baseline-store", "http_error", "HTTP 500")
    b = run_ecmwf(make_tile(), fetch_baseline=broken)["baseline"]
    assert b["fallbackFrom"] == {"source": "era5", "reason": "http_error"}
    assert b["cwb30Percentile"] is None and b["cwb30PercentileReason"] == "baseline_et0_definition_differs"
    assert b["source"] == "SYNTHETIC archive baseline"


def test_service_both_baselines_unavailable_says_so():
    def broken(lat0, lon0):
        raise ProviderError("era5-baseline-store", "http_error", "HTTP 500")
    b = run_ecmwf(make_tile(), fetch_baseline=broken)["baseline"]  # the archive stub is down too
    assert b["status"] == "unavailable" and b["fallbackFrom"]["source"] == "era5"


def test_service_bad_era5_content_is_a_provider_error_not_a_crash(monkeypatch):
    monkeypatch.setattr(service, "_baseline", lambda *a: {"years": None, "n": 0, "p30": [], "cwb30": [], "source": "S"})
    bad = synthetic_tile()
    bad["points"] = bad["points"][:3]  # the point's index is past the end
    b = run_ecmwf(make_tile(), fetch_baseline=era5_fetch(bad))["baseline"]
    assert b["fallbackFrom"] == {"source": "era5", "reason": "bad_response"}


def test_service_caches_one_point_not_the_whole_tile():
    fetch = era5_fetch(synthetic_tile())
    run_ecmwf(make_tile(), fetch_baseline=fetch)
    cached = service.ERA5_POINT_CACHE.get(("era5pt", 42, 74, ed.tile_index(42, 74, 42.75, 74.5)))
    assert cached is not None and len(cached["points"]) == 1


def test_status_lists_the_baseline_and_terrain_providers(client):
    ids = {p["id"] for p in client.get("/api/v1/fields/analysis/status").json()["providers"]}
    assert {"era5-baseline", "copernicus-dem", "ecmwf-open-data", "open-meteo"} <= ids


# ---------------------------------------------------------------- pre-check findings (review of 00d24a7)

def ok_base():
    """A synthetic baseline with 35 usable years at the Bishkek grid point."""
    return synthetic_tile(p=1.0, e=0.5)


def test_reordered_points_are_refused_not_read_as_another_cell():
    bad = ok_base()
    bad["points"] = bad["points"][::-1]
    b = run_ecmwf(make_tile(), fetch_baseline=era5_fetch(bad))["baseline"]
    assert b["fallbackFrom"] == {"source": "era5", "reason": "bad_response"}


@pytest.mark.parametrize("value", [float("inf"), -500.0, 1e6])
def test_implausible_or_infinite_values_are_refused(value):
    bad = ok_base()
    bad["points"][3]["precipMm"][100] = value  # another point of the same tile: the whole tile is refused
    b = run_ecmwf(make_tile(), fetch_baseline=era5_fetch(bad))["baseline"]
    assert b["fallbackFrom"] == {"source": "era5", "reason": "bad_response"}


def test_wrong_point_count_is_refused():
    bad = ok_base()
    bad["points"].append(bad["points"][0])
    with pytest.raises(ValueError, match="number of points"):
        e5.extract_point(bad, 14, 42.75, 74.5)


def test_too_few_years_give_no_percentile():
    base = synthetic_tile(start="2020-01-01", end="2025-12-31")  # 6 years
    b = run_ecmwf(make_tile(), fetch_baseline=era5_fetch(base))["baseline"]
    assert b["n"] == 6 and b["p30Percentile"] is None and b["cwb30Percentile"] is None
    assert b["percentileReason"] == "insufficient_baseline_years"


def test_missing_grid_height_withholds_the_water_balance_percentile():
    tile = make_tile(elev=None)
    b = run_ecmwf(tile, fetch_baseline=era5_fetch(ok_base()), fetch_elevation=lambda lat, lon: 800.0)["baseline"]
    assert b["p30Percentile"] is not None and b["cwb30Percentile"] is None
    assert b["cwb30PercentileReason"] == "grid_elevation_missing"


def test_missing_dew_point_is_not_replaced_by_relative_humidity():
    tile = make_tile()
    for d in tile["days"]:
        if d["date"] == "2026-12-10":
            d["values"]["tdew"] = [None] * 16
    b = run_ecmwf(tile, fetch_baseline=era5_fetch(ok_base()))["baseline"]
    assert b["cwb30CompareMm"] is None and b["cwb30PercentileReason"] == "current_window_incomplete"


def test_one_download_serves_every_point_of_the_tile():
    for c in (service.ERA5_POINT_CACHE, service.ERA5_FAILURES, service.BASELINE_CACHE, service.WEATHER_CACHE):
        c.clear()
    fetch = era5_fetch(ok_base())
    for lat, lon in ((42.87, 74.59), (42.3, 74.1), (42.6, 74.8)):
        service.weather_summary(lat, lon, 60, 8, fetch_store=lambda a, b: ({}, make_tile()), fetch_forecast=None,
                                fetch_archive=None, fetch_elevation=lambda a, b: 1202.8, fetch_baseline=fetch,
                                today="2026-12-20", source="ecmwf")
    assert fetch.calls == [(42, 74)]


def test_a_failed_tile_is_not_retried_for_every_request():
    calls = []

    def broken(lat0, lon0):
        calls.append(1)
        raise ProviderError("era5-baseline-store", "unreachable", "down")
    run_ecmwf(make_tile(), fetch_baseline=broken)
    service.BASELINE_CACHE.clear()
    service.WEATHER_CACHE.clear()
    service.weather_summary(42.87, 74.59, 60, 8, fetch_store=lambda a, b: ({}, make_tile()), fetch_forecast=None,
                            fetch_archive=lambda *a, **k: (_ for _ in ()).throw(ProviderError("o", "unreachable", "x")),
                            fetch_elevation=lambda a, b: 1202.8, fetch_baseline=broken, today="2026-12-20",
                            source="ecmwf")
    assert len(calls) == 1


def test_tile_names_need_ascii_digits():
    assert not era5_store.tile_file_ok("n42e074-\u0661\u0669\u0669\u0661-2025.json", 42, 74)
    assert not ed.tile_file_ok("n42e074-\u0662\u0660\u0662\u0666121912.json", 42, 74)


def test_dropped_download_falls_back_instead_of_a_500():
    import urllib3

    class Raw:
        def read(self, n=-1, decode_content=True):
            raise urllib3.exceptions.ProtocolError("connection broken")

    class Resp:
        status_code, headers, raw = 200, {}, Raw()

    class Sess:
        def request(self, *a, **k):
            return Resp()
    man = {"schema": e5.BASELINE_SCHEMA, "tiles": {"n42e074": "n42e074-1991-2025.json"}}
    with pytest.raises(ProviderError) as e:
        era5_store.fetch_tile(man, 42, 74, session=Sess())
    assert e.value.code == "unreachable"


@pytest.mark.parametrize("body", [b'{"x": Infinity}', b'{"x": NaN}', b'{"x": 1e400}', b"[" * 100_000])
def test_non_finite_or_absurd_json_is_a_provider_error(body):
    class Sess:
        def request(self, *a, **k):
            return FakeResp(body)
    from app.fieldanalysis.providers.http import get_json
    with pytest.raises(ProviderError) as e:
        get_json("https://github.com/x", provider="t", allowed=frozenset({"github.com"}), session=Sess())
    assert e.value.code == "bad_response"


@pytest.mark.parametrize("field,value", [("lat", "NaN"), ("lat", float("nan")), ("lon", True),
                                         ("precipMm", "2.5"), ("et0Mm", True)])
def test_non_numbers_in_a_tile_are_refused(field, value):
    bad = ok_base()
    k = ed.tile_index(42, 74, 42.75, 74.5)
    if field in ("lat", "lon"):
        bad["points"][k][field] = value
    else:
        bad["points"][k][field][5] = value
    with pytest.raises(ValueError):
        e5.extract_point(bad, k, 42.75, 74.5)


def few_years(*a):
    return {"years": "2020-2025", "n": 6, "p30": [1.0] * 6, "cwb30": [0.0] * 6, "source": "SYNTHETIC archive"}


def test_fallback_archive_with_few_years_gives_no_percentile(monkeypatch):
    monkeypatch.setattr(service, "_baseline", few_years)

    def broken(lat0, lon0):
        raise ProviderError("era5-baseline-store", "http_error", "HTTP 500")
    b = run_ecmwf(make_tile(), fetch_baseline=broken)["baseline"]
    assert b["p30Percentile"] is None and b["percentileReason"] == "insufficient_baseline_years"


def test_open_meteo_weather_with_few_years_gives_no_percentile(monkeypatch):
    from app.fieldanalysis import weather as wx
    monkeypatch.setattr(service, "_baseline", few_years)
    days = [wx.WeatherDay(date=(dt.date(2026, 11, 1) + dt.timedelta(days=k)).isoformat(), kind="model_past",
                          tmax=5.0, tmin=-2.0, rh_max=90.0, rh_min=50.0, tdew=-4.0, pressure_kpa=90.0, wind10=2.0,
                          rs_mj=6.0, rain_liquid_mm=0.0, snow_we_mm=0.0, snow_cm=0.0, precip_mm=0.0,
                          et0_provider_mm=0.5, et0_mm=0.5) for k in range(40)]  # SYNTHETIC, Open-Meteo-shaped
    meta = {"gridElevationM": 800.0}
    out = service._summarize(days, meta, 42.8, 74.6, "2026-12-11", None, None, cwb_et0="provider", head={},
                             extra_flags=[], src={})
    b = out["baseline"]
    assert b["status"] == "ok" and b["p30Percentile"] is None and b["cwb30Percentile"] is None
    assert b["percentileReason"] == "insufficient_baseline_years" and out["notice"] is None


def test_a_slow_tile_does_not_hold_up_another_tile():
    import threading
    import time as _t
    for c in (service.ERA5_POINT_CACHE, service.ERA5_FAILURES, service.BASELINE_CACHE):
        c.clear()
    release = threading.Event()

    def fetch(lat0, lon0):
        if (lat0, lon0) == (41, 74):
            release.wait(5)  # a stalled download of tile n41e074
        return synthetic_tile(lat0=lat0, lon0=lon0)
    t = threading.Thread(target=lambda: service._load_era5_points(41, 74, fetch))
    t.start()
    _t.sleep(0.1)
    t0 = _t.monotonic()
    service._load_era5_points(42, 74, fetch)  # another tile: must not wait for n41e074
    assert _t.monotonic() - t0 < 1.0
    release.set()
    t.join()


# ---------------------------------------------------------------- plausibility of the converted series
# Review of 92523a1, M1: a mean flux in W m-2 read as J m-2, or run-accumulated precipitation, passed the
# per-hour ranges and changed ET0 and P silently. These SYNTHETIC years are shaped like plausible ERA5.

def plausible_year(year=2020, lat=42.75, rs_frac=0.55, p_mm_day=1.0, sp=90_000.0) -> dict:
    """Hourly SYNTHETIC rows covering the local days of ``year``: daily Rs = rs_frac x Ra, P = p_mm_day."""
    start = dt.datetime(year - 1, 12, 31, 18)
    n = (dt.datetime(year + 1, 1, 1) - dt.datetime(year, 1, 1)).days * 24 + 1

    def f(t):
        local_day = (t + dt.timedelta(hours=5)).date()  # accumulation valid at t covers local hour t+5..t+6
        ra = fao56.extraterrestrial_radiation(lat, local_day.timetuple().tm_yday)
        return {"ssrd": rs_frac * ra * 1e6 / 24, "tp": p_mm_day / 1000 / 24, "sp": sp}
    return hourly_rows(start, n, f)


YEAR = (dt.date(2020, 1, 1), dt.date(2020, 12, 31))


def test_plausible_synthetic_year_is_accepted():
    s = e5.point_series(plausible_year(), 42.75, *YEAR)
    assert len(s["et0Mm"]) == 366 and all(e is not None for e in s["et0Mm"])
    assert sum(s["precipMm"]) == pytest.approx(366.0)


def test_mean_flux_in_w_m2_read_as_j_m2_is_refused():
    rows = plausible_year()
    for r in rows.values():
        r["ssrd"] /= 3600.0  # the reviewer's reproduction: W m-2 mean flux instead of J m-2 per hour
    with pytest.raises(e5.SeriesError, match="Rs/Ra"):
        e5.point_series(rows, 42.75, *YEAR)


def bright_days(n: int, rs_frac: float) -> dict:
    """The plausible SYNTHETIC year with Rs = rs_frac x Ra on ``n`` days from 1 March."""
    rows, first = plausible_year(), dt.date(2020, 3, 1)
    for t, r in rows.items():
        if 0 <= ((t + dt.timedelta(hours=5)).date() - first).days < n:
            r["ssrd"] *= rs_frac / 0.55
    return rows


def test_a_few_days_above_clear_sky_radiation_are_accepted_but_not_more():
    # A few late-winter days reach about 1.11 x Rso in ERA5 itself (KNOWN_ISSUES WX-10); 0.95 Ra is above 1.1 x Rso here.
    e5.point_series(bright_days(3, 0.95), 42.75, *YEAR)   # 1 % of 366 days is 3.66
    with pytest.raises(e5.SeriesError, match="on 4 of 366 days, first 2020-03-01"):
        e5.point_series(bright_days(4, 0.95), 42.75, *YEAR)


def test_one_day_with_more_radiation_than_the_top_of_the_atmosphere_is_refused():
    e5.point_series(bright_days(1, 0.999), 42.75, *YEAR)
    with pytest.raises(e5.SeriesError, match="exceeds Ra"):
        e5.point_series(bright_days(1, 1.001), 42.75, *YEAR)


def test_rs_at_the_clear_sky_limit_is_accepted():
    # Every day at Rs = 1.1 x Rso -/+ 0.001 Ra, Rso by FAO-56 eq. 37 at the grid height from eq. 7.
    z = e5.elevation_from_pressure(90.0)
    limit = e5.RS_MAX_FRACTION_OF_RSO * (0.75 + 2e-5 * z)
    e5.point_series(plausible_year(rs_frac=limit - 1e-3), 42.75, *YEAR)
    with pytest.raises(e5.SeriesError, match="Rso"):
        e5.point_series(plausible_year(rs_frac=limit + 1e-3), 42.75, *YEAR)


@pytest.mark.parametrize("p,ok", [(0.0, False), (0.027, False), (0.028, True), (8.0, True), (8.3, False)])
def test_annual_precipitation_bounds(p, ok):
    # 0.027 mm/day = 9.9 mm/yr, 0.028 = 10.2; 8.0 mm/day = 2922 mm/yr, 8.3 = 3032 (bounds 10..3000)
    if ok:
        e5.point_series(plausible_year(p_mm_day=p), 42.75, *YEAR)
    else:
        with pytest.raises(e5.SeriesError, match="annual precipitation"):
            e5.point_series(plausible_year(p_mm_day=p), 42.75, *YEAR)


@pytest.mark.parametrize("var,name", [("tp", "precipitation"), ("t2m", "ET0")])
def test_a_series_with_more_than_one_percent_of_days_missing_is_refused(var, name):
    def rows(n):  # noon UTC of the first n days: one local day each
        return {t: {**r, var: None} if t.year == 2020 and t.timetuple().tm_yday <= n and t.hour == 12 else r
                for t, r in plausible_year().items()}
    e5.point_series(rows(3), 42.75, *YEAR)  # 1 % of 366 days is 3.66
    with pytest.raises(e5.SeriesError, match=f"{name} missing on 4 of 366 days"):
        e5.point_series(rows(4), 42.75, *YEAR)


def test_a_cut_off_download_is_refused():
    rows = {t: r for t, r in plausible_year().items() if t < dt.datetime(2020, 11, 1)}
    with pytest.raises(e5.SeriesError, match="missing on 61 of 366 days"):
        e5.point_series(rows, 42.75, *YEAR)


def test_short_series_skips_the_mean_checks_but_not_the_daily_one():
    rows = hourly_rows(START - dt.timedelta(days=1), 24 * 3, lambda t: {"ssrd": 1.0})  # dark days, 2 of them
    e5.point_series(rows, 42.75, dt.date(2020, 6, 1), dt.date(2020, 6, 2))  # too few days to judge a mean


def test_hourly_precipitation_above_100_mm_is_refused():
    rows = hourly_rows(dt.datetime(2020, 6, 1), 2, lambda t: {"tp": 0.11})
    with pytest.raises(e5.SeriesError, match="tp="):
        e5.parse_csv(to_csv(rows))


# ---------------------------------------------------------------- review of 92523a1, m2: no leakage

@pytest.mark.parametrize("ref", [dt.date(2026, 12, 31), dt.date(2026, 7, 15), dt.date(2026, 1, 30)])
def test_service_never_ranks_the_reference_year_against_itself(ref):
    tile = synthetic_tile(end="2026-12-31")
    for pt in tile["points"]:  # the reference year is marked: 9 mm a day instead of 1
        off = (dt.date(2026, 1, 1) - dt.date(1991, 1, 1)).days
        pt["precipMm"][off:] = [9.0] * (len(pt["precipMm"]) - off)
    service.BASELINE_CACHE.clear(), service.ERA5_POINT_CACHE.clear(), service.ERA5_FAILURES.clear()
    out = service._baseline_era5(42.75, 74.5, ref, era5_fetch(tile))
    assert out["years"].endswith("-2025") and 270.0 not in out["p30"] and set(out["p30"]) <= {30.0}


# ---------------------------------------------------------------- review of 92523a1, m4: licence notice

def test_baseline_carries_licence_link_and_citation():
    b = run_ecmwf(make_tile(), fetch_baseline=era5_fetch(ok_base()))["baseline"]
    assert b["licence"] == "CC BY 4.0" and b["licenceUrl"] == "https://creativecommons.org/licenses/by/4.0/"
    assert "10.1002/qj.3803" in b["citation"] and "modified by DALA" in b["attribution"]


def test_fallback_baseline_carries_open_meteo_licence(monkeypatch):
    monkeypatch.setattr(service, "_baseline", lambda lat, lon, ref, fetch: {
        "years": "1991-2025", "n": 35, "p30": [1.0] * 35, "cwb30": [0.0] * 35, "source": "SYNTHETIC archive",
        "licence": "CC BY 4.0", "licenceUrl": "https://creativecommons.org/licenses/by/4.0/"})

    def broken(lat0, lon0):
        raise ProviderError("era5-baseline", "unreachable", "x")
    b = run_ecmwf(make_tile(), fetch_baseline=broken)["baseline"]
    assert b["status"] == "ok" and b["licence"] == "CC BY 4.0" and b["licenceUrl"].endswith("/by/4.0/")
    assert "citation" not in b and b["fallbackFrom"]["reason"] == "unreachable"


def test_open_meteo_archive_baseline_states_its_licence():
    service.BASELINE_CACHE.clear()
    empty = lambda lat, lon, s, e, daily: {"daily": {"time": [], "precipitation_sum": [],  # noqa: E731
                                                     "et0_fao_evapotranspiration": []}}
    b = service._baseline(42.75, 74.5, dt.date(2026, 7, 1), empty)
    assert b["licence"] == "CC BY 4.0" and b["licenceUrl"] == "https://creativecommons.org/licenses/by/4.0/"


# ---------------------------------------------------------------- pre-check of d8f0eb6, F3

def _om_days(et0_missing_day=None):
    from app.fieldanalysis import weather as wx
    days = [wx.WeatherDay(date=(dt.date(2026, 11, 1) + dt.timedelta(days=k)).isoformat(), kind="model_past",
                          tmax=5.0, tmin=-2.0, rh_max=90.0, rh_min=50.0, tdew=-4.0, pressure_kpa=90.0, wind10=2.0,
                          rs_mj=6.0, rain_liquid_mm=0.0, snow_we_mm=0.0, snow_cm=0.0, precip_mm=0.0,
                          et0_provider_mm=0.5, et0_mm=0.5) for k in range(40)]  # SYNTHETIC, Open-Meteo-shaped
    if et0_missing_day is not None:
        days[et0_missing_day].et0_provider_mm = None
        days[et0_missing_day].et0_mm = None
    return days


@pytest.mark.parametrize("years,missing,reason", [
    (5, None, "insufficient_baseline_years"),
    (35, 30, "current_window_incomplete"),
])
def test_open_meteo_path_says_why_the_water_balance_is_withheld(monkeypatch, years, missing, reason):
    monkeypatch.setattr(service, "_baseline", lambda lat, lon, ref, fetch: {
        "years": "1991-2025", "n": years, "p30": [1.0] * years, "cwb30": [0.0] * years, "source": "SYNTHETIC"})
    out = service._summarize(_om_days(missing), {"gridElevationM": 800.0}, 42.8, 74.6, "2026-12-11", None, None,
                             cwb_et0="provider", head={}, extra_flags=[], src={})
    b = out["baseline"]
    assert b["cwb30Percentile"] is None and b["cwb30PercentileReason"] == reason


# ---------------------------------------------------------------- re-review of bc3ac40, L1

@pytest.mark.parametrize("ref", [dt.date(2026, 12, 31), dt.date(2026, 1, 30)])
def test_archive_fallback_never_ranks_the_reference_year_against_itself(ref):
    """The archive stub answers through the reference year whatever it is asked (SYNTHETIC); that year is
    marked with 9 mm a day, so using it would show in p30."""
    start = dt.date(1991, 1, 1)
    n = (dt.date(2026, 12, 31) - start).days + 1
    dates = [(start + dt.timedelta(days=k)).isoformat() for k in range(n)]
    p = [9.0 if d.startswith("2026") else 1.0 for d in dates]

    def fetch(lat, lon, s, e, daily):
        return {"daily": {"time": dates, "precipitation_sum": p, "et0_fao_evapotranspiration": [0.5] * n}}
    service.BASELINE_CACHE.clear()
    b = service._baseline(42.75, 74.5, ref, fetch)
    assert b["years"].endswith("-2025") and b["n"] == 35 and set(b["p30"]) == {30.0}
