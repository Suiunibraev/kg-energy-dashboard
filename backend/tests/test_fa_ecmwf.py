"""ECMWF daily weather: window arithmetic, aggregation against hand calculations, tile reading, the
service's ECMWF path and its Open-Meteo fallback. All field values here are SYNTHETIC test inputs."""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pytest

from app.fieldanalysis import ecmwf_daily as ed
from app.fieldanalysis import service
from app.fieldanalysis.providers import ecmwf_store
from app.fieldanalysis.providers.http import ProviderError

UTC = dt.timezone.utc


def es_hand(t):  # FAO-56 eq. 11 written out independently of the module
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


# ------------------------------------------------------------------ windows and steps

def test_step_grid_matches_open_data():
    assert ed.is_open_data_step(0) and ed.is_open_data_step(144) and ed.is_open_data_step(150)
    assert not ed.is_open_data_step(147) and not ed.is_open_data_step(4) and not ed.is_open_data_step(366)


def test_local_day_windows_for_a_12utc_run():
    run = dt.datetime(2026, 12, 19, 12, tzinfo=UTC)
    w = ed.local_dates(run, 8)
    assert w[0] == (dt.date(2026, 12, 20), 6)  # 2026-12-19 18:00 UTC = 2026-12-20 00:00 in Bishkek
    assert [a for _, a in w] == [6, 30, 54, 78, 102, 126, 150, 174]
    assert ed.FIRST_LEAD_H == 6
    with pytest.raises(ValueError):
        ed.window_lead(dt.datetime(2026, 12, 19, 12), dt.date(2026, 12, 20))  # naive time refused


def test_required_fields_cover_the_window_once():
    need = ed.required_fields(6)
    assert ("tp", 6) in need and ("tp", 30) in need
    assert sorted(s for p, s in need if p == "mx2t3") == list(range(9, 31, 3))
    assert sorted(s for p, s in need if p == "2t") == list(range(6, 31, 3))
    across = ed.required_fields(126)  # 126..150 crosses the 3 h -> 6 h change at 144
    assert ("mx2t6", 150) in across and ("mx2t3", 144) in across and ("mx2t3", 147) not in across
    assert len(need) == len(set(need))


def test_trapezoid_weights():
    w = ed.trapezoid_weights(list(range(6, 31, 3)))
    assert w.sum() == pytest.approx(1.0) and w[0] == pytest.approx(1.5 / 24) and w[1] == pytest.approx(3 / 24)
    w2 = ed.trapezoid_weights([126, 129, 132, 135, 138, 141, 144, 150])
    assert w2.sum() == pytest.approx(1.0) and w2[-1] == pytest.approx(3 / 24) and w2[-2] == pytest.approx(4.5 / 24)


# ------------------------------------------------------------------ aggregation vs hand calculation

def synthetic_fields(a: int, override: dict | None = None):
    """Fields for the window starting at lead a, one grid point. Linear pressure, constant others."""
    f = {}
    f[("tp", a)], f[("tp", a + 24)] = 0.0020, 0.0071          # 5.1 mm
    f[("sf", a)], f[("sf", a + 24)] = 0.0005, 0.0015          # 1.0 mm water equivalent
    f[("ssrd", a)], f[("ssrd", a + 24)] = 1.0e6, 13.5e6       # 12.5 MJ m-2
    for s in ed.steps_between(a, a + 24):
        f[("2t", s)], f[("2d", s)] = 293.15, 283.15           # 20 C, dew point 10 C
        f[("10u", s)], f[("10v", s)] = 3.0, 4.0               # 5 m/s
        f[("sp", s)] = 88000.0 + 20.0 * (s - a)               # 88.00 -> 88.48 kPa, linear
    for s in ed.steps_between(a + 1, a + 24):
        mx, mn = ("mx2t3", "mn2t3") if s <= 144 else ("mx2t6", "mn2t6")
        f[(mx, s)] = 290.15 + (10.0 if s == a + 12 else 0.0)  # peak 27 C at one step
        f[(mn, s)] = 285.15 - (2.0 if s == a + 6 else 0.0)    # low 10 C
    f.update(override or {})
    return lambda p, s: None if f.get((p, s)) is None else np.array([f[(p, s)]], dtype=float)


@pytest.mark.parametrize("a", [6, 126, 150])
def test_aggregate_window_matches_hand_values(a):
    out = ed.aggregate_window(synthetic_fields(a), a, (1,))
    assert out["precip_mm"][0] == pytest.approx(5.1)
    assert out["snow_we_mm"][0] == pytest.approx(1.0)
    assert out["rain_liquid_mm"][0] == pytest.approx(4.1)
    assert out["rs_mj"][0] == pytest.approx(12.5)
    assert out["tmax"][0] == pytest.approx(27.0) and out["tmin"][0] == pytest.approx(10.0)
    assert out["tdew"][0] == pytest.approx(10.0)
    assert out["wind10"][0] == pytest.approx(5.0)
    assert out["pressure_kpa"][0] == pytest.approx(88.24)  # mean of a linear ramp, exact under trapezoid
    rh = 100 * es_hand(10.0) / es_hand(20.0)
    assert rh == pytest.approx(52.51, abs=0.01)
    assert out["rh_max"][0] == pytest.approx(rh) and out["rh_min"][0] == pytest.approx(rh)


def test_packing_noise_is_zero_but_real_negatives_are_missing():
    small = ed.aggregate_window(synthetic_fields(6, {("tp", 30): 0.00199}), 6, (1,))  # -0.01 mm
    assert small["precip_mm"][0] == 0.0
    big = ed.aggregate_window(synthetic_fields(6, {("tp", 30): 0.0018}), 6, (1,))  # -0.2 mm
    assert math.isnan(big["precip_mm"][0]) and math.isnan(big["rain_liquid_mm"][0])


def test_packing_step_sets_the_tolerance():
    """Regression: run 2026-12-13 12 UTC packs tp in 12 bits (step 2^-12 m = 0.244 mm). At 42.25 N 74.25 E
    tp was 6.1e-05 m at +6 h and 0 at +30 h, so the day's difference was -0.061 mm and a fixed 0.05 mm
    tolerance turned a dry day into a missing one (and blanked the 7- and 30-day sums)."""
    f = synthetic_fields(6, {("tp", 6): 6.103515625e-05, ("tp", 30): 0.0})
    q = {("tp", 6): 2.0 ** -14, ("tp", 30): 2.0 ** -12, ("sf", 6): 2.0 ** -21, ("sf", 30): 2.0 ** -19}
    out = ed.aggregate_window(f, 6, (1,), lambda p, s: q.get((p, s)))
    assert out["precip_mm"][0] == 0.0
    assert ed.resolution(lambda p, s: q.get((p, s)), "tp", 6, 1000.0) == pytest.approx(0.0610 + 0.2441, abs=1e-4)
    assert math.isnan(ed.aggregate_window(f, 6, (1,))["precip_mm"][0])  # without packing information: missing
    big = synthetic_fields(6, {("tp", 6): 0.0010, ("tp", 30): 0.0})  # -1 mm is far beyond packing noise
    assert math.isnan(ed.aggregate_window(big, 6, (1,), lambda p, s: q.get((p, s)))["precip_mm"][0])


def test_snow_is_capped_at_total_precipitation():
    out = ed.aggregate_window(synthetic_fields(6, {("sf", 30): 0.0005 + 0.00516}), 6, (1,))  # sf 5.16 > tp 5.1
    assert out["snow_we_mm"][0] == pytest.approx(5.1) and out["rain_liquid_mm"][0] == 0.0


def test_missing_field_leaves_only_its_variables_missing():
    out = ed.aggregate_window(synthetic_fields(6, {("2d", 18): None}), 6, (1,))
    assert math.isnan(out["tdew"][0]) and math.isnan(out["rh_max"][0])
    assert out["tmax"][0] == pytest.approx(27.0) and out["precip_mm"][0] == pytest.approx(5.1)
    out = ed.aggregate_window(synthetic_fields(6, {("mx2t3", 30): None}), 6, (1,))
    assert math.isnan(out["tmax"][0]) and out["tmin"][0] == pytest.approx(10.0)
    out = ed.aggregate_window(synthetic_fields(6, {("tp", 30): None}), 6, (1,))
    assert math.isnan(out["precip_mm"][0]) and math.isnan(out["snow_we_mm"][0]) and math.isnan(out["rain_liquid_mm"][0])


# ------------------------------------------------------------------ tiles

def test_tile_addressing():
    assert ed.nearest_grid(42.87, 74.59) == (42.75, 74.5)
    assert ed.tile_origin(42.87, 74.59) == (42, 74)
    assert ed.tile_origin(42.9, 74.9) == (43, 75)  # nearest grid point 43.0, 75.0 starts the next tile
    assert ed.tile_name(42, 74) == "n42e074" and ed.tile_name(-5, -70) == "s05w070"
    assert ed.tile_index(42, 74, 42.75, 74.5) == 3 * 4 + 2
    with pytest.raises(ValueError):
        ed.tile_index(42, 74, 43.0, 74.5)


def make_tile(lat0=42, lon0=74, run="2026121912", dates=None, missing_dates=(), elev=1202.8, gen="2026-12-19T21:40:00+00:00"):
    """SYNTHETIC tile: every point gets the same plausible winter values."""
    dates = dates or [(dt.date(2026, 12, 20) + dt.timedelta(days=k)).isoformat() for k in range(-62, 8)]
    days = []
    for d in dates:
        if d in missing_dates:
            continue
        lead = 6 + 24 * max(0, (dt.date.fromisoformat(d) - dt.date(2026, 12, 20)).days)
        r = run if d >= "2026-12-20" else (dt.date.fromisoformat(d) - dt.timedelta(days=1)).strftime("%Y%m%d") + "12"
        vals = {"tmax": 2.0, "tmin": -6.0, "rh_max": 90.0, "rh_min": 45.0, "tdew": -7.0, "pressure_kpa": 88.5,
                "wind10": 1.5, "rs_mj": 7.5, "rain_liquid_mm": 0.5, "snow_we_mm": 0.3, "precip_mm": 0.8}
        days.append({"date": d, "run": r, "leadStartH": lead, "values": {k: [v] * 16 for k, v in vals.items()}})
    return {"schema": ed.STORE_SCHEMA, "lat0": lat0, "lon0": lon0, "step": 0.25, "run": run, "generatedAt": gen,
            "source": {}, "elevationM": [elev] * 16, "days": days}


def test_point_days_keeps_missing_as_none():
    t = make_tile(dates=["2026-12-20"])
    t["days"][0]["values"]["precip_mm"][14] = None
    del t["days"][0]["values"]["tdew"]
    rec = ed.point_days(t, 42.75, 74.5)[0]
    assert rec["precip_mm"] is None and rec["tdew"] is None and rec["tmax"] == 2.0
    with pytest.raises(ValueError):
        ed.point_days(dict(t, schema="other"), 42.75, 74.5)


# ------------------------------------------------------------------ service

def down(*a, **k):
    raise ProviderError("open-meteo", "unreachable", "offline")


def no_era5(lat0, lon0):
    raise ProviderError("era5-baseline-store", "outside_coverage", "no baseline tile (test)")


def run_ecmwf(tile, today="2026-12-20", past=60, fc=8, **kw):
    service.WEATHER_CACHE.clear()
    service.SOIL_CACHE.clear()
    kw.setdefault("fetch_elevation", lambda lat, lon: tile["elevationM"][0])  # field at grid height: no correction
    kw.setdefault("fetch_baseline", no_era5)  # ERA5 baseline tiles: tests/test_fa_era5.py
    service.BASELINE_CACHE.clear()
    service.ERA5_POINT_CACHE.clear()
    service.ERA5_FAILURES.clear()
    manifest = {"schema": ed.STORE_SCHEMA, "run": tile["run"], "tiles": {}}
    return service.weather_summary(42.8701, 74.5902, past, fc, fetch_store=lambda lat0, lon0: (manifest, tile),
                                   fetch_forecast=down, fetch_archive=down, today=today, source="ecmwf", **kw)


def test_service_ecmwf_days_kinds_and_provenance():
    out = run_ecmwf(make_tile())
    days = out["days"]
    assert len(days) == 60 + 8 and days[0]["date"] == "2026-10-21" and days[-1]["date"] == "2026-12-27"
    assert {d["kind"] for d in days if d["date"] < "2026-12-20"} == {"model_past"}
    assert [d["kind"] for d in days if d["date"] >= "2026-12-20"][:2] == ["today_partial", "forecast"]
    assert out["issueTime"] == "2026-12-19T12:00:00Z" and "fallbackFrom" not in out
    assert out["grid"]["gridLatitude"] == 42.75 and out["grid"]["gridElevationM"] == 1202.8
    assert days[-1]["run"] == "2026121912" and days[-1]["lead_start_h"] == 174
    assert all(d["et0_provider_mm"] is None and d["snow_cm"] is None for d in days)
    assert out["source"]["licence"] == "CC BY 4.0" and "ECMWF" in out["source"]["name"]


def test_service_ecmwf_et0_uses_dew_point_and_cwb_uses_dala_et0():
    out = run_ecmwf(make_tile())
    d = out["days"][0]
    assert d["et0_mm"] is not None and d["et0_mm"] > 0
    ind = out["indicators"]
    assert ind["cwbEt0"] == "dala" and ind["p30Mm"] == pytest.approx(30 * 0.8)
    et0s = [x["et0_mm"] for x in out["days"] if x["date"] < "2026-12-20"][-30:]
    assert ind["cwb30Mm"] == pytest.approx(sum(0.8 - e for e in et0s))
    assert out["et0Comparison"]["n"] == 0 and "no ET0 field" in out["et0Comparison"]["note"]
    # the method is recorded by the FAO-56 trace: same inputs through eq. 14 give this ET0
    from app.fieldanalysis import fao56
    tr = fao56.et0_penman_monteith(tmax_c=2.0, tmin_c=-6.0, u_z_ms=1.5, z_wind_m=10.0, rs_mj=7.5, lat_deg=42.87,
                                   doy=dt.date.fromisoformat(d["date"]).timetuple().tm_yday, elevation_m=1202.8,
                                   tdew_c=-7.0, rh_max_pct=90.0, rh_min_pct=45.0, pressure_kpa=88.5,
                                   ea_preference=("dewpoint",))
    assert d["et0_mm"] == pytest.approx(tr.et0_mm)


def test_service_ecmwf_missing_past_day_is_missing_not_skipped():
    out = run_ecmwf(make_tile(missing_dates={"2026-12-10"}))
    days = {d["date"]: d for d in out["days"]}
    assert len(out["days"]) == 68
    gap = days["2026-12-10"]
    assert gap["precip_mm"] is None and gap["et0_mm"] is None and gap["kind"] == "model_past"
    assert out["indicators"]["p30Mm"] is None and out["indicators"]["missingDays30"] == 1
    assert out["indicators"]["p7Mm"] == pytest.approx(7 * 0.8)


def test_service_ecmwf_shorter_forecast_is_flagged_not_padded():
    dates = [(dt.date(2026, 12, 20) + dt.timedelta(days=k)).isoformat() for k in range(-62, 5)]
    out = run_ecmwf(make_tile(dates=dates))
    assert out["days"][-1]["date"] == "2026-12-24" and "forecast_shorter_than_requested" in out["flags"]


def test_service_ecmwf_without_era5_tiles_withholds_cwb_percentile(monkeypatch):
    def fake_baseline(lat, lon, ref, fetch):
        return {"years": "1991-2025", "n": 35, "p30": [float(i) for i in range(35)], "cwb30": [float(-i) for i in range(35)],
                "source": "SYNTHETIC baseline"}
    monkeypatch.setattr(service, "_baseline", fake_baseline)
    monkeypatch.setattr(service.drought, "COMPARABLE_PRECIP", frozenset({  # not so today: WX-12
        ("ecmwf-ifs", "era5-tiles"), ("ecmwf-ifs", "era5-open-meteo-archive")}))
    out = run_ecmwf(make_tile())
    b = out["baseline"]
    assert b["status"] == "ok" and b["p30Percentile"] is not None
    assert b["cwb30Percentile"] is None and b["cwb30PercentileReason"] == "baseline_et0_definition_differs"
    assert b["fallbackFrom"] == {"source": "era5", "reason": "outside_coverage"}


@pytest.mark.parametrize("problem,code", [
    ("raise", "unreachable"), ("stale", "stale"), ("no_today", "stale"), ("bad", "bad_response")])
def test_service_falls_back_to_open_meteo_with_reason(problem, code):
    from tests.test_fa_service import fixture
    service.WEATHER_CACHE.clear()

    def store(lat0, lon0):
        if problem == "raise":
            raise ProviderError("ecmwf-store", "unreachable", "offline")
        if problem == "stale":
            return {}, make_tile(run="2026121612", dates=["2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20"])
        if problem == "no_today":
            return {}, make_tile(run="2026121612", dates=["2026-12-16", "2026-12-17"])
        t = make_tile()
        t["elevationM"] = []
        return {}, t

    out = service.weather_summary(42.8012, 74.6049, 7, 7, fetch_store=store, source="ecmwf", today="2026-12-18" if problem != "stale" else "2026-12-20",
                                  fetch_forecast=lambda *a, **k: fixture("openmeteo_forecast_20261218.json"), fetch_archive=down)
    assert out["fallbackFrom"] == {"source": "ecmwf", "reason": code}
    assert out["source"]["name"].startswith("Open-Meteo")


def test_weather_source_setting(monkeypatch):
    monkeypatch.delenv("DALA_WEATHER_SOURCE", raising=False)
    assert service.weather_source() == "ecmwf"
    monkeypatch.setenv("DALA_WEATHER_SOURCE", "openmeteo")
    assert service.weather_source() == "openmeteo"
    monkeypatch.setenv("DALA_WEATHER_SOURCE", "nasa")
    with pytest.raises(ValueError):
        service.weather_source()


# ------------------------------------------------------------------ store reader

def test_store_refuses_untrusted_hosts_and_names(monkeypatch):
    monkeypatch.setenv("DALA_WEATHER_STORE_URL", "https://example.com/x")
    with pytest.raises(ProviderError) as e:
        ecmwf_store.fetch_manifest()
    assert e.value.code == "untrusted_host"
    monkeypatch.delenv("DALA_WEATHER_STORE_URL")
    man = {"schema": ed.STORE_SCHEMA, "run": "2026121912", "tiles": {"n42e074": "../evil.json"}}
    with pytest.raises(ProviderError) as e:
        ecmwf_store.fetch_tile(man, 42, 74)
    assert e.value.code == "bad_response"
    with pytest.raises(ProviderError) as e:
        ecmwf_store.fetch_tile(man, 50, 74)
    assert e.value.code == "outside_coverage"


def test_store_checks_manifest_and_tile_identity(monkeypatch):
    calls = []

    def fake_get_json(url, **k):
        calls.append(url)
        if url.endswith("manifest.json"):
            return {"schema": ed.STORE_SCHEMA, "run": "2026121912", "tiles": {"n42e074": "n42e074-2026121912.json"}}
        return make_tile(lat0=41)  # wrong tile served
    monkeypatch.setattr(ecmwf_store, "get_json", fake_get_json)
    man = ecmwf_store.fetch_manifest()
    with pytest.raises(ProviderError):
        ecmwf_store.fetch_tile(man, 42, 74)
    assert calls[-1] == f"{ecmwf_store.DEFAULT_URL}/n42e074-2026121912.json"


def test_status_reports_weather_source(client, monkeypatch):
    monkeypatch.delenv("DALA_WEATHER_SOURCE", raising=False)
    j = client.get("/api/v1/fields/analysis/status").json()
    assert j["weatherSource"] == "ecmwf" and any(p["id"] == "ecmwf-open-data" for p in j["providers"])
    monkeypatch.setenv("DALA_WEATHER_SOURCE", "typo")
    assert client.get("/api/v1/fields/analysis/status").json()["weatherSource"] == "invalid_setting"


@pytest.mark.parametrize("name", ["..", "?x=1", "#frag", "%2e%2e%2fmanifest.json", "n42e074-2026121912.json?x",
                                  "n41e074-2026121912.json", "n42e074-20261219.json", "t+42+074-2026121912.json"])
def test_store_tile_names_are_allow_listed(name):
    """Review of PR #29 (F8): the old check refused only '/' and schemes."""
    with pytest.raises(ProviderError) as e:
        ecmwf_store.fetch_tile({"tiles": {"n42e074": name}}, 42, 74)
    assert e.value.code == "bad_response"


@pytest.mark.parametrize("body", [[1, 2], "x", None])
def test_store_non_object_json_is_a_provider_error(monkeypatch, body):
    """Review of PR #29 (F4): a list manifest raised AttributeError (HTTP 500) instead of falling back."""
    monkeypatch.setattr(ecmwf_store, "get_json", lambda url, **k: body)
    with pytest.raises(ProviderError):
        ecmwf_store.fetch_manifest()
    with pytest.raises(ProviderError):
        ecmwf_store.fetch_tile({"tiles": {"n42e074": "n42e074-2026121912.json"}}, 42, 74)


def test_service_flags_past_days_from_longer_leads():
    """Review of PR #29 (F6)."""
    t = make_tile()
    for d in t["days"]:
        if d["date"] == "2026-12-15":
            d["leadStartH"] = 54
    assert "past_days_from_longer_leads" in run_ecmwf(t)["flags"]
    assert "past_days_from_longer_leads" not in run_ecmwf(make_tile())["flags"]


def test_fallback_is_logged_and_shown_in_status(client, caplog):
    """Review of PR #29 (F5): a fallback was invisible to the operator."""
    from tests.test_fa_service import fixture
    service.WEATHER_CACHE.clear()

    def store(lat0, lon0):
        raise ProviderError("ecmwf-store", "unreachable", "offline")
    with caplog.at_level("WARNING"):
        service.weather_summary(42.8012, 74.6049, 7, 7, fetch_store=store, source="ecmwf", today="2026-12-18",
                                fetch_forecast=lambda *a, **k: fixture("openmeteo_forecast_20261218.json"), fetch_archive=down)
    assert "falling back to Open-Meteo" in caplog.text and "42.8" not in caplog.text
    last = client.get("/api/v1/fields/analysis/status").json()["weatherLast"]
    assert last["source"] == "openmeteo" and last["fallbackReason"] == "unreachable"
    run_ecmwf(make_tile())
    assert client.get("/api/v1/fields/analysis/status").json()["weatherLast"]["source"] == "ecmwf"
    with pytest.raises(ProviderError):  # both down: the error is Open-Meteo's, the tiles' reason is kept
        service.weather_summary(42.8012, 74.6049, 7, 7, fetch_store=store, source="ecmwf", today="2026-12-18",
                                fetch_forecast=down, fetch_archive=down)
    last = client.get("/api/v1/fields/analysis/status").json()["weatherLast"]
    assert last == {**last, "source": "none", "fallbackReason": "unreachable", "openMeteoReason": "unreachable"}


# ------------------------------------------------------------------ elevation correction (fresh-thread review F1)

from app.fieldanalysis import downscale, weather as wx  # noqa: E402
from app.fieldanalysis.providers import dem  # noqa: E402


def wday(**k):
    base = dict(date="2026-12-19", kind="model_past", tmax=2.0, tmin=-6.0, rh_max=90.0, rh_min=45.0, tdew=-7.0,
                pressure_kpa=88.5, wind10=1.5, rs_mj=7.5, rain_liquid_mm=0.5, snow_we_mm=0.3, snow_cm=None,
                precip_mm=0.8, et0_provider_mm=None)
    base.update(k)
    return wx.WeatherDay(**base)


def test_downscale_hand_values_for_a_valley_403_m_below_its_cell():
    """Bishkek's cell (model orography 1203 m) for a field at 800 m: dz = -403 m. Numbers written out by hand."""
    d = wday()
    downscale.adjust_day(d, -403.0)
    assert d.tmax == pytest.approx(2.0 + 2.6195) and d.tmin == pytest.approx(-6.0 + 2.6195)
    tv = (2.0 + -6.0) / 2 + 2.6195 / 2 + 273.15  # 272.45975 K
    assert d.pressure_kpa == pytest.approx(88.5 * math.exp(9.80665 * 403.0 / (287.05 * tv)))
    # FAO-56 eq. 7 gives nearly the same ratio between the two heights (independent formula)
    eq7 = lambda z: 101.3 * ((293 - 0.0065 * z) / 293) ** 5.26  # noqa: E731
    assert d.pressure_kpa / 88.5 == pytest.approx(eq7(800) / eq7(1203), rel=0.003)
    es_g = (es_hand(2.0) + es_hand(-6.0)) / 2
    es_f = (es_hand(4.6195) + es_hand(-3.3805)) / 2
    assert es_hand(d.tdew) == pytest.approx(es_hand(-7.0) * es_f / es_g)  # relative humidity unchanged
    assert d.rh_max == 90.0 and d.rh_min == 45.0 and d.wind10 == 1.5 and d.rs_mj == 7.5 and d.precip_mm == 0.8


def test_downscale_keeps_missing_values_missing():
    d = wday(tmax=None, tdew=None)
    downscale.adjust_day(d, -400.0)
    assert d.tmax is None and d.tdew is None and d.tmin == pytest.approx(-6.0 + 2.6)
    assert d.pressure_kpa == 88.5  # no mean temperature: pressure not adjusted rather than guessed


def test_service_corrects_valley_temperatures_and_et0():
    """Regression for review F1: at 6554b0e a field 403 m below its cell got the cell's (colder) values."""
    t = make_tile(elev=1203.0)
    flat = run_ecmwf(t)  # field at grid height
    out = run_ecmwf(t, fetch_elevation=lambda lat, lon: 800.0)
    d0, d1 = flat["days"][-1], out["days"][-1]
    assert d1["tmax"] == pytest.approx(2.0 + 0.0065 * 403) and d1["tmin"] == pytest.approx(-6.0 + 0.0065 * 403)
    assert d1["et0_mm"] > d0["et0_mm"]
    c = out["grid"]["elevationCorrection"]
    assert c["applied"] and c["dzM"] == pytest.approx(-403.0) and c["fieldElevationSource"] == "Copernicus DEM GLO-90"
    assert out["grid"]["fieldElevationM"] == 800.0 and out["grid"]["gridElevationM"] == 1203.0
    assert "large_elevation_correction" in out["flags"] and "elevationAttribution" in out["source"]
    assert "modified ECMWF" in out["source"]["attribution"]


def test_service_prefers_the_request_elevation_and_survives_a_dem_failure():
    called = []
    out = run_ecmwf(make_tile(elev=1203.0), field_elevation_m=1100.0, fetch_elevation=lambda *a: called.append(a) or 0.0)
    assert not called and out["grid"]["elevationCorrection"]["fieldElevationSource"] == "request"
    assert "large_elevation_correction" not in out["flags"]

    def broken(lat, lon):
        raise service.ReadError("dem_unavailable", "offline")
    out = run_ecmwf(make_tile(elev=1203.0), fetch_elevation=broken)
    assert out["grid"]["elevationCorrection"] == {"applied": False}
    assert "elevation_correction_unavailable" in out["flags"] and out["days"][-1]["tmax"] == 2.0


def test_dem_tile_urls():
    assert dem.tile_url(42.87, 74.59).endswith(
        "/Copernicus_DSM_COG_30_N42_00_E074_00_DEM/Copernicus_DSM_COG_30_N42_00_E074_00_DEM.tif")
    assert "S05_00_W071_00" in dem.tile_url(-4.5, -70.2)


# ------------------------------------------------------------------ staleness boundary (fresh-thread review F3)

@pytest.mark.parametrize("today,stale", [("2026-12-19", False), ("2026-12-20", True)])
def test_staleness_limit_is_two_days(today, stale):
    """Run 2026-12-17 12 UTC: 2 days old on 12-19 (used), 3 days old on 12-20 (refused)."""
    dates = [(dt.date(2026, 12, 17) + dt.timedelta(days=k)).isoformat() for k in range(-62, 8)]
    tile = make_tile(run="2026121712", dates=dates)
    if stale:
        from tests.test_fa_service import fixture
        service.WEATHER_CACHE.clear()
        out = service.weather_summary(42.8012, 74.6049, 7, 7, fetch_store=lambda a, b: ({}, tile), source="ecmwf",
                                      today=today, fetch_forecast=lambda *a, **k: fixture("openmeteo_forecast_20261218.json"),
                                      fetch_archive=down)
        assert out["fallbackFrom"] == {"source": "ecmwf", "reason": "stale"}
    else:
        out = run_ecmwf(tile, today=today, past=7, fc=3)
        assert "fallbackFrom" not in out and out["issueTime"] == "2026-12-17T12:00:00Z"
