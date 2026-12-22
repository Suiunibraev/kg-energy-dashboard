"""Offline tests for scene analysis, providers (fixtures), drought, soil, planner and the API."""

import copy
import datetime as dt
import json
import logging
from pathlib import Path

import numpy as np
import pytest
import shapely
from pyproj import Transformer
from shapely import affinity

from app.fieldanalysis import drought, planner, service, soil as soilmod, weather as wx
from app.fieldanalysis.fao56 import InputError
from app.fieldanalysis.geometry import coarse_point, mgrs_tile, parse_boundary, to_crs, utm_epsg
from app.fieldanalysis.providers.http import ProviderError
from app.fieldanalysis.providers.raster import MAX_WINDOW_PIXELS, snap_bounds, window_for_bounds
from app.fieldanalysis.providers.sentinel import deduplicate, parse_item, same_pass_groups
from app.fieldanalysis.satellite import CLOUD_BUFFER_PX_20M, analyze_scene
from app.fieldanalysis.waterbalance import SoilLayer

from fa_synthetic import SyntheticReader, make_scene, utm_square_lonlat

FIX = Path(__file__).parent / "fixtures" / "fieldanalysis"


def fixture(name):
    return json.loads((FIX / name).read_text())


# ----------------------------------------------------------------- satellite (synthetic)

def test_scene_analysis_on_synthetic_ramp():
    geo = utm_square_lonlat(470000, 4740000, 400, 200)  # 8 ha, grid-aligned
    b = parse_boundary(geo)
    obs = analyze_scene(make_scene(), b, reader=SyntheticReader(x0=470000))
    ndvi = next(i for i in obs["indices"] if i["name"] == "NDVI")
    ndmi = next(i for i in obs["indices"] if i["name"] == "NDMI")
    assert ndvi["status"] == "ok" and ndmi["status"] == "ok"
    # independent expectation: mean of per-pixel NDVI along the ramp over the polygon columns
    xs = 470000 + 5 + 10 * np.arange(40)
    nir = 0.10 + 0.4 * np.clip((xs - 470000) / 1000, 0, 1)
    expected = np.mean((nir - 0.10) / (nir + 0.10))
    assert ndvi["stats"]["mean"] == pytest.approx(expected, abs=1e-3)  # DN rounding 1e-4 reflectance
    assert ndvi["support"]["validAreaFraction"] == pytest.approx(1.0, abs=1e-6)
    assert ndvi["stats"]["pixel_count"] == 800 and ndmi["stats"]["pixel_count"] == 200
    assert obs["quality"]["cloudFraction"] == 0
    assert ndvi["layer"]["png"].startswith("data:image/png;base64,")


def test_all_cloud_scene_returns_reason_not_value():
    geo = utm_square_lonlat(470000, 4740000, 400, 200)
    obs = analyze_scene(make_scene(), parse_boundary(geo), reader=SyntheticReader(cloud_box=(469000, 4739000, 471000, 4741000)))
    assert obs["quality"]["cloudFraction"] == pytest.approx(1.0)
    for i in obs["indices"]:
        assert i["status"] == "unavailable" and i["stats"] is None and i["reasons"] == ["no_valid_pixels"]


def test_cloud_edge_buffer_and_partial_cloud():
    geo = utm_square_lonlat(470000, 4740000, 400, 200)
    obs = analyze_scene(make_scene(), parse_boundary(geo), reader=SyntheticReader(cloud_box=(470000, 4740000, 470100, 4740200)))
    ndvi = next(i for i in obs["indices"] if i["name"] == "NDVI")
    # cloud covers 100 of 400 m (25 %); 1 x 20 m buffer removes another 20 m strip -> 70 % valid
    assert obs["quality"]["cloudFraction"] == pytest.approx(0.25, abs=0.02)
    assert ndvi["support"]["validAreaFraction"] == pytest.approx(0.70, abs=0.03)


def test_tile_nodata_edge_lowers_coverage():
    geo = utm_square_lonlat(470000, 4740000, 400, 200)
    obs = analyze_scene(make_scene(), parse_boundary(geo), reader=SyntheticReader(nodata_box=(470200, 4739000, 471000, 4741000)))
    assert obs["quality"]["nodataFraction"] == pytest.approx(0.5, abs=0.02)
    ndvi = next(i for i in obs["indices"] if i["name"] == "NDVI")
    assert ndvi["status"] == "unavailable" and "low_valid_area_fraction" in ndvi["reasons"]


def test_snow_and_water_flagged_separately():
    geo = utm_square_lonlat(470000, 4740000, 400, 200)
    obs = analyze_scene(make_scene(), parse_boundary(geo), reader=SyntheticReader(scl_value_box=((470000, 4740000, 470200, 4740200), 11)))
    assert "snow_present" in obs["flags"] and obs["quality"]["snowFraction"] == pytest.approx(0.5, abs=0.02)


def test_tiny_plot_is_rejected_with_reason():
    geo = utm_square_lonlat(470003, 4740003, 15, 15)  # 225 m2, no full 10 m pixel inside
    obs = analyze_scene(make_scene(), parse_boundary(geo), reader=SyntheticReader())
    ndvi = next(i for i in obs["indices"] if i["name"] == "NDVI")
    assert ndvi["status"] == "unavailable" and ndvi["stats"] is None
    assert "no_interior_pixels" in ndvi["reasons"] or "too_few_pixels" in ndvi["reasons"]


def test_coordinate_reversal_rejected():
    geo = utm_square_lonlat(470000, 4740000, 400, 200)
    swapped = {"type": "Polygon", "coordinates": [[[p[1], p[0]] for p in geo["coordinates"][0]]]}
    with pytest.raises(InputError) as e:
        parse_boundary(swapped)
    assert e.value.code == "outside_supported_region"


def test_boundary_validation_limits():
    with pytest.raises(InputError):
        parse_boundary({"type": "Polygon", "coordinates": [[[74.6, 42.8], [74.7, 42.8], [74.6, 42.9], [74.7, 42.9], [74.6, 42.8]]]})  # bow-tie
    with pytest.raises(InputError) as e:
        parse_boundary(utm_square_lonlat(470000, 4740000, 3000, 3000))  # 900 ha
    assert e.value.code == "too_large"


def strip(length, width, angle, x=470000, y=4740000, epsg=32643):
    """FICTIONAL rectangle turned by ``angle`` degrees, as GeoJSON."""
    box = affinity.rotate(shapely.box(x, y, x + length, y + width), angle)
    to_lonlat = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)
    return {"type": "Polygon", "coordinates": [[list(to_lonlat.transform(*c)) for c in box.exterior.coords]]}


def accepted(geo):
    try:
        return parse_boundary(geo)
    except InputError as e:
        assert e.code == "too_spread_out"
        return None


@pytest.mark.parametrize("length,width,angle,ok", [
    (2230, 2230, 45, True), (9900, 500, 0, True), (9900, 500, 90, True), (10100, 100, 0, False), (10100, 100, 90, False),
    (5100, 300, 45, True), (5700, 300, 45, False), (9000, 500, 45, False),
])
def test_how_far_a_field_may_stretch(length, width, angle, ok):
    assert (accepted(strip(length, width, angle)) is not None) == ok


@pytest.mark.parametrize("x,epsg", [(470000, 32643), (257000, 32643), (742000, 32642), (742000, 32643)])  # the last three are beside a zone edge
def test_every_accepted_field_fits_in_one_satellite_read(x, epsg):
    rng = np.random.default_rng(7)
    seen = {True: 0, False: 0}
    for _ in range(150):
        length = rng.uniform(3000, 9900)
        b = accepted(strip(length, min(4.9e6 / length, rng.uniform(50, 1500)), rng.uniform(0, 180), x, epsg=epsg))
        seen[b is not None] += 1
        for zone in {utm_epsg(b.centroid[0] + d, b.centroid[1]) for d in (-0.5, 0.5)} if b else ():
            bounds = snap_bounds(to_crs(b.polygon, zone).bounds, 200000.0, 4900000.0)
            win = window_for_bounds(bounds, (20.0, 0, 200000.0, 0, -20.0, 4900000.0), (50000, 50000), CLOUD_BUFFER_PX_20M + 1)
            assert 4 * win.width * win.height <= MAX_WINDOW_PIXELS
    assert min(seen.values()) >= 20


def test_dedup_and_same_pass_grouping():
    a = make_scene("A", baseline="05.10", updated="2025-07-05T09:00:00Z")
    b = make_scene("B", baseline="05.11", updated="2025-07-05T10:00:00Z")
    c = make_scene("C", tile="43TEH")
    kept, dropped = deduplicate([a, b, c])
    assert {s.id for s in kept} == {"B", "C"} and dropped == [{"id": "A", "reason": "reprocessed_duplicate"}]
    assert len(same_pass_groups(kept)) == 1  # two tiles, one pass


def test_parse_real_item_fixture_metadata():
    item = fixture("earthsearch_item_S2A_T43TDH_20250705.json")
    s = parse_item(item)
    assert s.epsg == 32643 and s.processing_baseline == "05.11" and s.mgrs_tile == "43TDH"
    assert s.assets["red"].meta.offset == pytest.approx(-0.1) and s.assets["red"].meta.scale == pytest.approx(0.0001)
    bad = copy.deepcopy(item)
    del bad["assets"]["red"]["raster:bands"][0]["offset"]
    from app.fieldanalysis.indices import MetadataError
    with pytest.raises(MetadataError):
        parse_item(bad)
    evil = copy.deepcopy(item)
    evil["assets"]["red"]["href"] = "https://evil.example.com/B04.tif"
    with pytest.raises(ProviderError):
        parse_item(evil)


def test_mgrs_tiles():
    assert mgrs_tile(74.6, 42.8) == "43TDH"
    assert coarse_point(74.60437, 42.80119) == (74.6, 42.8)


# ----------------------------------------------------------------- weather, drought, soil

def test_weather_parse_and_independent_et0_on_recorded_era5():
    resp = fixture("openmeteo_archive_era5_2025jja.json")
    days, meta = wx.parse_daily(resp, source="archive")
    assert len(days) == 92 and all(d.kind == "reanalysis" for d in days)
    assert meta["gridElevationM"] == 1034
    wx.compute_et0(days, resp["latitude"], meta["gridElevationM"])
    cmp = wx.compare_et0(days)
    assert cmp["n"] == 92
    # documented expectation: daily-aggregate FAO-56 vs Open-Meteo's hourly-based ET0
    assert abs(cmp["meanDifferenceMm"]) < 0.6 and cmp["meanAbsDifferenceMm"] < 0.8


def test_weather_kinds_and_snow_split_on_recorded_forecast():
    resp = fixture("openmeteo_forecast_20261218.json")
    days, _ = wx.parse_daily(resp, source="forecast", today="2026-12-18")
    kinds = [d.kind for d in days]
    assert kinds.count("model_past") == 7 and kinds.count("today_partial") == 1 and kinds.count("forecast") == 6
    d11 = days[0]
    assert d11.rain_liquid_mm == pytest.approx(1.3) and d11.snow_we_mm == pytest.approx(3.4)  # 4.7 - 1.3
    with pytest.raises(InputError):
        bad = copy.deepcopy(resp)
        bad["daily_units"]["wind_speed_10m_mean"] = "km/h"
        wx.parse_daily(bad, source="forecast")


def test_drought_baseline_from_recorded_era5_window():
    base = fixture("openmeteo_era5_baseline_jul17_aug15_1991_2025.json")
    p30 = {y: sum(v[0]) for y, v in base["years"].items()}
    vals = [p30[y] for y in sorted(p30) if y != "2025"]
    pct = drought.empirical_percentile(p30["2025"], vals)
    assert len(vals) == 34 and 0 <= pct <= 100
    assert drought.window_sum([1.0, None]).value is None
    loo = drought.leave_one_out_rate(list(p30.values()))
    assert 0.1 <= loo["rate"] <= 0.3  # empirical percentile flags ~20 % of held-out years
    assert drought.dry_notice(10.0, 10, "x") is None  # too few years -> no notice
    assert drought.dry_notice(10.0, 34, "x")["level"] == "dry_period"


def test_soilgrids_parse_units():
    rows = soilmod.parse(fixture("soilgrids_demo_point.json"))
    assert rows[0]["wv0033"]["mean"] == pytest.approx(0.330) and rows[0]["wv1500"]["mean"] == pytest.approx(0.171)
    layers = soilmod.to_layers(rows, whole_soil=False)
    assert layers[0].theta_fc == pytest.approx(0.33)
    whole = soilmod.to_layers(rows)
    assert whole[0].theta_fc == pytest.approx(0.33 * 0.85)


# ----------------------------------------------------------------- planner end to end (fixture weather)

def demo_plan_request(**kw):
    resp = fixture("openmeteo_archive_era5_2025jja.json")
    days, meta = wx.parse_daily(resp, source="archive")
    wx.compute_et0(days, resp["latitude"], meta["gridElevationM"])
    weather = [planner.WeatherInput(d.date, "model_past" if d.date <= "2025-07-20" else "forecast", d.et0_mm, d.rain_liquid_mm,
                                    d.snow_we_mm or 0.0, None, d.rh_min) for d in days if "2025-07-01" <= d.date <= "2025-07-27"]
    base = dict(crop="maize", planting_date="2025-05-01", today="2025-07-20", weather=weather,
                layers=[SoilLayer(0, 0.3, 0.30, 0.15), SoilLayer(0.3, 1.5, 0.28, 0.14)], area_ha=2.0)
    base.update(kw)
    return planner.PlanRequest(**base)


def test_planner_unknown_initial_gives_named_scenarios_only():
    out = planner.plan(demo_plan_request())
    assert set(out["initialStates"]) == {"wet", "intermediate", "dry"}
    assert out["singlePrescriptionAllowed"] is False
    for st in out["initialStates"].values():
        for br in st["branches"].values():
            assert br["totals"]["maxAbsResidualMm"] < 1e-6


def test_planner_recorded_state_scenarios_do_not_change_past():
    req = demo_plan_request(initial_kind="depletion", initial_depletion_mm=40.0, initial_date="2025-07-01",
                            irrigation_log={"2025-07-05": 30.0}, efficiency=0.7, flow_l_s=20.0,
                            schedules={"water_on_22nd": {"2025-07-22": 35.0}})
    out = planner.plan(req)
    st = out["initialStates"]["recorded"]
    assert st["replayTotals"]["netIrrigationMm"] == pytest.approx(30.0)  # counted once
    b0 = st["branches"]["no_additional_irrigation"]
    b1 = st["branches"]["water_on_22nd"]
    assert b1["totals"]["netIrrigationMm"] == pytest.approx(35.0)
    assert b1["totals"]["grossVolumeM3"] == pytest.approx(35 / 0.7 * 2 * 10)
    assert b0["rows"][0]["d_start"] == b1["rows"][0]["d_start"] == pytest.approx(st["currentDepletionMm"])
    with pytest.raises(InputError):
        planner.plan(demo_plan_request(initial_kind="depletion", initial_depletion_mm=10, schedules={"x": {"2025-07-10": 5}}))
    assert out["singlePrescriptionAllowed"] is True


def test_planner_rain_fed_has_no_volumes_and_out_of_season():
    out = planner.plan(demo_plan_request(rain_fed=True, initial_kind="depletion", initial_depletion_mm=20))
    br = out["initialStates"]["recorded"]["branches"]
    assert "refill_at_raw" not in br and br["no_additional_irrigation"]["totals"]["grossVolumeM3"] is None
    winter = planner.plan(demo_plan_request(planting_date="2026-04-01"))
    assert winter["status"] == "out_of_season"


def test_sensitivity_ranks_inputs():
    req = demo_plan_request(initial_kind="depletion", initial_depletion_mm=30.0)
    out = planner.sensitivity(req, 30.0, "2025-07-20")
    res = out["ranked"]
    assert out["status"] == "ok" and len(res) == 5 and res[0]["spread"] >= res[-1]["spread"]
    assert {r["measurement"] for r in res} >= {"rain gauge at the field"}


# ----------------------------------------------------------------- API

@pytest.fixture()
def api(client, monkeypatch):
    def fake_forecast(lat, lon, past_days=45, forecast_days=7, session=None):
        assert round(lat, 2) == lat and round(lon, 2) == lon  # coarse point only
        return fixture("openmeteo_forecast_20261218.json")

    def fake_archive(*a, **k):
        raise ProviderError("open-meteo", "unreachable", "offline test")

    monkeypatch.setattr(service.openmeteo, "fetch_forecast", fake_forecast)
    monkeypatch.setattr(service.openmeteo, "fetch_archive", fake_archive)
    monkeypatch.setattr(service.weather_summary, "__defaults__", None, raising=False)
    monkeypatch.setenv("DALA_WEATHER_SOURCE", "openmeteo")  # these fixtures are Open-Meteo responses
    service.WEATHER_CACHE.clear()
    return client


def test_api_status_and_validation_does_not_echo(client):
    r = client.get("/api/v1/fields/analysis/status")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    secret = [[74.61234567, 42.81234567]] * 3
    r = client.post("/api/v1/fields/analysis/observations", json={"boundary": {"type": "Polygon", "coordinates": [secret]}, "from": "x", "to": "y", "name": "My field"})
    assert r.status_code == 422 and "74.61234567" not in r.text and "My field" not in r.text


def test_api_rejects_names_and_extra_fields(client):
    geo = utm_square_lonlat(470000, 4740000, 400, 200)
    r = client.post("/api/v1/fields/analysis/observations", json={"boundary": geo, "from": "2025-07-01", "to": "2025-07-10", "fieldId": "abc"})
    assert r.status_code == 422


def test_api_observations_provider_outage_is_explicit(client, monkeypatch, caplog):
    def down(*a, **k):
        raise ProviderError("earth-search", "unreachable", "offline")
    monkeypatch.setattr(service.EarthSearchStac, "search", down)
    monkeypatch.setattr(service.S3Inventory, "search", down)
    geo = utm_square_lonlat(470000, 4740000, 400, 200)
    with caplog.at_level(logging.DEBUG):
        r = client.post("/api/v1/fields/analysis/observations", json={"boundary": geo, "from": "2025-07-01", "to": "2025-07-10"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "unreachable"
    coord = f"{geo['coordinates'][0][0][0]:.5f}"
    assert coord not in caplog.text


def test_api_weather_with_recorded_fixture(client, monkeypatch):
    monkeypatch.setattr(service.openmeteo, "fetch_forecast", lambda *a, **k: fixture("openmeteo_forecast_20261218.json"))
    def down(*a, **k):
        raise ProviderError("open-meteo", "unreachable", "offline")
    monkeypatch.setattr(service.openmeteo, "fetch_archive", down)
    service.WEATHER_CACHE.clear()
    # weather_summary binds the fetchers as defaults; call the service directly with injected fetchers
    out = service.weather_summary(42.8012, 74.6049, 7, 7, fetch_forecast=lambda *a, **k: fixture("openmeteo_forecast_20261218.json"),
                                  fetch_archive=down, today="2026-12-18", source="openmeteo")
    assert out["point"] == {"lat": 42.8, "lon": 74.6, "precision": "0.01 deg (~1 km)"}
    assert out["indicators"]["p7Mm"] == pytest.approx(4.7 + 0.2 + 4.4)
    assert out["indicators"]["p30Mm"] is None  # only 7 past days: unknown, not partial
    assert "snowfall_in_window" in out["flags"] and "freezing_temperatures" in out["flags"]


def test_api_water_balance_roundtrip(client):
    req = demo_plan_request()
    body = {
        "crop": "maize", "plantingDate": "2025-05-01", "today": "2025-07-20", "areaHa": 2.0,
        "weather": [{"date": w.date, "kind": w.kind, "et0": w.et0, "rain": w.rain, "rhMin": w.rh_min} for w in req.weather],
        "layers": [{"topM": 0, "bottomM": 0.3, "thetaFc": 0.30, "thetaWp": 0.15}, {"topM": 0.3, "bottomM": 1.5, "thetaFc": 0.28, "thetaWp": 0.14}],
        "initialKind": "depletion", "initialDepletionMm": 30, "efficiency": 0.75, "flowLps": 15,
    }
    r = client.post("/api/v1/fields/analysis/water-balance", json=body)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "ok" and "sensitivity" in j and j["initialStates"]["recorded"]["branches"]["refill_at_raw"]
    bad = dict(body, layers=[{"topM": 0, "bottomM": 1, "thetaFc": 0.1, "thetaWp": 0.2}])
    assert client.post("/api/v1/fields/analysis/water-balance", json=bad).status_code == 422
    assert client.post("/api/v1/fields/analysis/water-balance", json=dict(body, crop="winter_wheat")).json()["detail"]["code"] == "unsupported_crop"
