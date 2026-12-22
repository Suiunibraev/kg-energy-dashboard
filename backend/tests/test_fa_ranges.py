"""Ranges for the watering date and amount (ranges.py, docs/MATHEMATICS.md section 15.13).

The vectorised balance is compared with the production planner on the same inputs, and the bare-soil Kc with the
separate reference in scripts/fieldanalysis/independent. Weather is recorded ERA5 from the fixtures; fields,
dates and waterings are fictional. Nothing here measures accuracy.
"""

import dataclasses
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.fieldanalysis import crops, planner, ranges, soil
from app.fieldanalysis.waterbalance import SoilLayer

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures" / "fieldanalysis"
sys.path.insert(0, str(ROOT / "scripts" / "fieldanalysis" / "independent"))
import reference  # noqa: E402

ARCHIVE = json.loads((FIX / "openmeteo_archive_era5_2025jja.json").read_text())["daily"]
ROWS = soil.parse(json.loads((FIX / "soilgrids_demo_point.json").read_text()))
LAYERS = soil.to_layers(ROWS)
SOIL_MAP = [ranges.SoilMapLayer(r["top_m"], r["bottom_m"], *(tuple(r[p][s] for s in ("Q0.05", "mean", "Q0.95")) for p in ("wv0033", "wv1500", "cfvo")))
            for r in ROWS]
TODAY = "2025-07-20"
START = "2025-07-05"
CASES = [("maize", "2025-06-28"), ("maize", "2025-06-01"), ("maize", "2025-05-01"), ("maize", "2025-04-05"), ("potato", "2025-05-15"),
         ("spring_wheat", "2025-04-20")]


def weather(start=START, today=TODAY, horizon=7):
    end = (dt.date.fromisoformat(today) + dt.timedelta(days=horizon)).isoformat()
    out = []
    for i, d in enumerate(ARCHIVE["time"]):
        if start <= d <= end:
            # recorded rain and ET0; wind and humidity are made to vary by day
            out.append(planner.WeatherInput(d, "model_past" if d < today else "forecast", ARCHIVE["et0_fao_evapotranspiration"][i],
                                            ARCHIVE["precipitation_sum"][i], 0.0, 1.5 + (i % 5) * 0.4, 25.0 + (i % 7) * 4))
    return out


def request(crop="maize", planting="2025-05-01", **k):
    base = dict(crop=crop, planting_date=planting, today=TODAY, weather=weather(), layers=LAYERS, area_ha=2.0, initial_kind="depletion",
                initial_date=START, initial_depletion_mm=0.0, efficiency=0.6, irrigation_log={"2025-07-12": 25.0})
    return planner.PlanRequest(**{**base, **k})


def case_of(req, res):
    st = res["initialStates"]["recorded"]
    rows = st["replay"] + st["branches"]["no_additional_irrigation"]["rows"]
    return ranges._case(req, res, rows), rows


def neutral(case, req, n=1, **k):
    days = len(case.et0)
    one = np.ones(n)
    layers = sorted(req.layers, key=lambda l: l.top_m)
    base = dict(fc=np.tile([l.theta_fc for l in layers], (n, 1)), wp=np.tile([l.theta_wp for l in layers], (n, 1)),
                start=one * (req.initial_depletion_mm or 0.0), zr_max=one * case.zr_max, subsoil=0 * one, kc_ini=one * case.crop.kc_ini, kc_mid=one,
                stage_scale=one, dap_shift=0 * one, p=one, et0=np.ones((n, days)), rain=np.tile(case.rain * (1 - req.runoff_fraction), (n, 1)),
                irrigation=one)
    return ranges.Draws(**{**base, **k})


# --------------------------------------------------------------- same model as the planner

@pytest.mark.parametrize("crop,planting", CASES)
@pytest.mark.parametrize("extra", [
    {}, {"initial_depletion_mm": 20.0, "runoff_fraction": 0.1, "capillary_rise_mm": 0.4}, {"kc_climate_adjust": False, "zr_max_m": 0.9},
    {"user_rain": {"2025-07-10": 12.0, TODAY: 4.0}, "irrigation_log": {TODAY: 10.0}}, {"stage_override": "development"}, {"stage_override": "late"},
])
def test_unvaried_inputs_give_the_planner_result(crop, planting, extra):
    req = request(crop, planting, **extra)
    res = planner.plan(req)
    assert res["status"] == "ok"
    case, rows = case_of(req, res)
    out = ranges.balance(case, neutral(case, req))
    for mine, theirs in (("start", "d_start"), ("end", "d_end"), ("raw", "raw")):
        np.testing.assert_allclose(out[mine][0], [r[theirs] for r in rows], atol=1e-9, err_msg=mine)


def test_varied_inputs_give_the_planner_result(monkeypatch):
    """Every quantity the planner can also be given is varied at once, and each run is repeated by the planner."""
    rng = np.random.default_rng(7)
    checked = 0
    for crop, planting in CASES:
        req = request(crop, planting)
        case, rows = case_of(req, planner.plan(req))
        n, days = 12, len(rows)
        d = ranges.draw(case, req, 0.0, SOIL_MAP, n, seed=int(rng.integers(1e9)))
        d.stage_scale, d.subsoil, d.p = np.ones(n), np.zeros(n), np.ones(n)  # checked on their own below
        d.start = rng.uniform(0, 5, n)
        out = ranges.balance(case, d)
        crossing = ranges.first_crossing(out["end"][:, case.n_past:], out["raw"][:, case.n_past:])
        for i in range(n):
            c = crops.CROPS[crop]
            base = planner.PlanRequest(
                crop=crop, planting_date=planting, today=TODAY, area_ha=2.0, initial_kind="depletion", initial_date=START,
                initial_depletion_mm=float(d.start[i]), zr_max_m=float(d.zr_max[i]),
                irrigation_log={k: v * float(d.irrigation[i]) for k, v in req.irrigation_log.items()},
                layers=[SoilLayer(l.top_m, l.bottom_m, float(f), float(w)) for l, f, w in zip(LAYERS, d.fc[i], d.wp[i])],
                weather=[dataclasses.replace(w, et0=w.et0 * d.et0[i, j], rain=float(d.rain[i, j])) for j, w in enumerate(req.weather)])
            with monkeypatch.context() as m:
                # the planner adds the climate term after the table value; the runs scale the adjusted value
                real = crops.adjust_kc_mid
                m.setattr(crops, "adjust_kc_mid", lambda tab, u, rh, h, _f=float(d.kc_mid[i]), _t=c.kc_mid: (
                    (real(tab, u, rh, h)[0] * (_f if tab == _t else 1.0)), []))
                m.setitem(crops.CROPS, crop, dataclasses.replace(c, kc_ini=float(d.kc_ini[i])))
                st = planner.plan(base)["initialStates"]["recorded"]
            br = st["branches"]["no_additional_irrigation"]
            np.testing.assert_allclose(out["end"][i], [r["d_end"] for r in st["replay"] + br["rows"]], atol=1e-9)
            first = br["firstRawCrossing"]
            assert crossing[i] == ([r["date"] for r in br["rows"]].index(first) if first else len(br["rows"]))
            checked += 1
    assert checked == 72


def test_stage_length_p_and_subsoil_against_hand_values():
    req = request("maize", "2025-06-28")
    case, _ = case_of(req, planner.plan(req))
    c = case.crop
    d = neutral(case, req, 1, stage_scale=np.array([0.8]))
    # initial stage 30 x 0.8 = 24 days, development 40 x 0.8 = 32 days (Table 11 lengths of the default maize)
    case.dap = np.array([23, 24, 40, 55, 56])
    case.kc_mid = np.full(5, 1.2)
    got = [float(ranges._kc(case, d, i)[0]) for i in range(5)]
    a, b = c.l_ini * 0.8, c.l_dev * 0.8
    ramp = lambda t: c.kc_ini + min(1.0, (t - a + 1) / b) * (1.2 - c.kc_ini)  # noqa: E731
    assert (c.l_ini, c.l_dev) == (30, 40)
    assert got == pytest.approx([c.kc_ini, ramp(24), ramp(40), ramp(55), 1.2])
    # one day, by hand: roots grow 0.1 m into soil holding 150 mm/m that is 40 % empty -> +6 mm
    one = ranges.Case(c, np.array([0.0]), np.array([2.0]), np.array([10, 17]), np.array([0.0, 0.0]), np.zeros(2), np.zeros(2, bool), np.zeros(2),
                      np.full(2, 1.2), np.full(2, 0.35), 0, 0.0, 1.0)
    dd = ranges.Draws(np.array([[0.30]]), np.array([[0.15]]), np.zeros(1), np.array([c.zr_min_m + 1.0]), np.array([0.4]), np.array([0.3]), np.ones(1),
                      np.ones(1), np.zeros(1), np.array([0.9]), np.ones((1, 2)), np.zeros((1, 2)), np.ones(1))
    out = ranges.balance(one, dd)
    assert out["end"][0, 1] == pytest.approx(1000 * 0.15 * (17 - 10) / 70 * 0.4)
    z = c.zr_min_m + 17 / 70
    assert out["raw"][0, 1] == pytest.approx(min(0.8, c.p_table * 0.9 + 0.2) * 1000 * 0.15 * z)


@pytest.mark.parametrize("et0", [1.0, 3.0, 5.0, 9.0])
def test_bare_soil_kc_matches_the_separate_reference(et0):
    tw = np.linspace(1, 20, 39)
    for deep, curve in ((False, "fig29"), (True, "fig30b")):
        assert ranges.kc_ini_bare(et0, tw, deep) == pytest.approx([reference.kc_ini_annex7(et0, float(t), curve) for t in tw], abs=1e-12)


# --------------------------------------------------------------- bounds, draws, verdicts

def test_depletion_stays_between_zero_and_capacity():
    for crop, planting in CASES:
        req = request(crop, planting, initial_depletion_mm=20.0)
        case, _ = case_of(req, planner.plan(req))
        d = ranges.draw(case, req, 20.0, SOIL_MAP, 2000, 1)
        out = ranges.balance(case, d)
        taw = ranges._capacity(d.fc - d.wp, case.top, case.bottom, np.zeros(2000), ranges._root_depth(case, d, len(case.et0) - 1))
        assert out["end"].min() >= 0 and (out["end"][:, -1] <= taw + 1e-9).all()
        assert (d.fc > d.wp).all() and (d.rain >= 0).all() and (d.et0 >= 0).all()


def test_a_stated_shortage_is_not_put_on_a_soil_that_cannot_hold_it():
    """Found in development: 60 mm short with soils holding 25 mm was clipped, and the refill range began at 24 mm."""
    req = request("potato", initial_depletion_mm=60.0, initial_date=TODAY, irrigation_log={})
    case, _ = case_of(req, planner.plan(req))
    d = ranges.draw(case, req, 60.0, SOIL_MAP, 4000, 2)
    held = ranges._capacity(d.fc - d.wp, case.top, case.bottom, np.zeros(4000), ranges._root_depth(case, d, 0))
    assert (d.start <= held).all()
    refill = ranges.irrigation_ranges(req, planner.plan(req), SOIL_MAP)["refill"]
    assert refill["date"] == TODAY and refill["netMm"]["best"] == 60.0
    # Reading error alone: 60 - 1.28 x 15 mm = 41 mm. Small soils are less likely to hold it, which lowers that somewhat.
    assert 30.0 < refill["netMm"]["low"] < 41.0


def test_too_few_possible_cases_gives_no_range():
    thin = [dataclasses.replace(l, fc=(l.wp[1] * 1.05, l.fc[1], l.fc[1] * 1.001), wp=(l.wp[1] * 0.99, l.wp[1], l.wp[1] * 1.01)) for l in SOIL_MAP]
    taw = planner.taw_mm(LAYERS, 0.15)
    req = request(planting="2025-07-05", initial_depletion_mm=taw, irrigation_log={})
    many = [ranges.draw(case_of(req, planner.plan(req))[0], req, taw + extra, thin, 1000, 0) is None for extra in (0.0, 60.0)]
    assert many == [False, True]


def test_only_unmeasured_future_rain_is_redrawn():
    gauge = (dt.date.fromisoformat(TODAY) + dt.timedelta(days=2)).isoformat()
    req = request(user_rain={gauge: 7.0, "2025-07-10": 3.0})
    case, rows = case_of(req, planner.plan(req))
    rain = ranges._rain_draws(case, np.random.default_rng(0), 500)
    same = (rain == rain[0]).all(axis=0)
    dates = [r["date"] for r in rows]
    assert same[: case.n_past + 1].all() and same[dates.index(gauge)]
    assert not same[case.n_past + 1] and not same[-1]
    d = ranges.draw(case, req, 0.0, SOIL_MAP, 500, 0)
    lost = 1 - d.rain[:, dates.index("2025-07-10")] / 3.0  # a gauge day carries runoff only
    assert 0 <= lost.min() and lost.max() <= 0.2 + 1e-12


def test_forecast_rain_table():
    edges, table = ranges._rain_misses()
    assert edges.tolist() == [0.0, 0.2, 1.0, 5.0, 10.0] and table.shape[:2] == (8, 5)
    assert (np.diff(table, axis=2) >= 0).all() and table.min() >= 0
    # lead 0 is the reference itself, so its values stay inside their own class (rounded to 0.01 mm)
    for k in range(4):
        assert table[0, k, 0] >= edges[k] - 0.005 and table[0, k, -1] <= edges[k + 1] + 0.005
    assert (table[0, 4] == 1).all() and 0.3 < np.median(table[1:, 4]) < 1.2  # the open class holds shares of the forecast


@pytest.mark.parametrize("lo,hi,days,verdict", [
    (8, 8, 8, "none_in_window"), (7, 8, 8, "open_ended"), (0, 6, 8, "between"), (0, 7, 8, "cannot_tell"), (0, 8, 8, "cannot_tell"),
    (1, 8, 8, "open_ended"), (1, 7, 8, "between"), (3, 3, 8, "one_day"), (0, 0, 8, "one_day"), (0, 0, 1, "one_day"), (0, 1, 1, "open_ended"),
    (0, 1, 2, "between"), (0, 2, 3, "between"), (0, 2, 2, "cannot_tell"), (0, 3, 3, "cannot_tell"), (0, 3, 4, "cannot_tell"), (0, 2, 4, "between"),
])
def test_verdict_boundaries(lo, hi, days, verdict):
    assert ranges.verdict_for(lo, hi, days) == verdict


def test_range_contains_the_best_estimate_and_repeats():
    seen = set()
    for crop, planting in CASES:
        for log in ({}, {"2025-07-12": 25.0}):
            req = request(crop, planting, irrigation_log=log)
            res = planner.plan(req)
            r = ranges.irrigation_ranges(req, res, SOIL_MAP)
            assert r == ranges.irrigation_ranges(req, res, SOIL_MAP)
            s = r["shortage"]
            seen.add(s["verdict"])
            assert s["best"] == res["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["firstRawCrossing"]
            far = "9999"
            assert (s["earliest"] or far) <= (s["best"] or far) <= (s["latest"] or far)
            if r["refill"]:
                for q in (r["refill"]["netMm"], r["refill"]["volumeM3"]):
                    assert 0 <= q["low"] <= q["best"] <= q["high"]
    assert seen == {"none_in_window", "open_ended", "cannot_tell", "between", "one_day"}  # every kind of answer occurs


def test_percentile_step_on_known_outcomes(monkeypatch):
    """100 runs with known crossing days 0..7 and known depletion: P10 and P90 by hand."""
    req = request()
    res = planner.plan(req)
    base = res["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]
    case, rows = case_of(req, res)
    days = len(base["rows"])
    cross = np.repeat([1, 2, 3, 4, 5], [9, 2, 78, 10, 1])  # the 10th value is 2; 9 + 2 + 78 = 89, so the 90th is 4
    end = np.zeros((100, len(rows)))
    for i, c in enumerate(cross):
        end[i, case.n_past + c] = 2.0
    monkeypatch.setattr(ranges, "balance", lambda *_: {"start": np.tile(np.arange(100.0)[:, None], (1, len(rows))), "end": end, "raw": np.ones_like(end)})
    base["firstRawCrossing"] = base["rows"][3]["date"]
    r = ranges.irrigation_ranges(req, res, SOIL_MAP, runs=100)
    assert (r["shortage"]["earliest"], r["shortage"]["latest"], days) == (base["rows"][2]["date"], base["rows"][4]["date"], 8)


def test_volume_uses_the_stated_area_and_never_more_than_full_efficiency():
    req = request(initial_depletion_mm=30.0, efficiency=0.95)
    res = planner.plan(req)
    r = ranges.irrigation_ranges(req, res, SOIL_MAP)["refill"]
    rule = res["initialStates"]["recorded"]["branches"]["refill_at_raw"]["events"]
    assert r["date"] == min(rule) and r["netMm"]["best"] == pytest.approx(rule[r["date"]])
    assert r["volumeM3"]["best"] == pytest.approx(r["netMm"]["best"] / 0.95 * 2.0 * 10)
    assert r["volumeM3"]["low"] >= r["netMm"]["low"] * 2.0 * 10 - 1e-9  # efficiency above 1 would need less water than the soil takes
    unknown = ranges.irrigation_ranges(dataclasses.replace(req, efficiency=None), planner.plan(dataclasses.replace(req, efficiency=None)), SOIL_MAP)
    assert unknown["refill"]["volumeM3"] is None and unknown["refill"]["netMm"]["high"] > 0


def test_seed_changes_the_shares_little():
    """The share of runs short by each day repeats within 0.04 between seeds. The late end of a range can still move
    by a few days where hardly any run crosses on the later days: a small change of the share is then several days."""
    for crop, planting in CASES:
        req = request(crop, planting, initial_depletion_mm=10.0)
        case, _ = case_of(req, planner.plan(req))
        shares = []
        for seed in range(10):
            out = ranges.balance(case, ranges.draw(case, req, 10.0, SOIL_MAP, ranges.RUNS, seed))
            crossing = ranges.first_crossing(out["end"][:, case.n_past:], out["raw"][:, case.n_past:])
            shares.append([(crossing <= k).mean() for k in range(8)])
        assert np.ptp(shares, axis=0).max() < 0.04, (crop, planting)


# --------------------------------------------------------------- when no range is given

def test_reasons_for_no_range():
    ask = lambda soil_map=SOIL_MAP, **k: ranges.irrigation_ranges(q := request(**k), planner.plan(q), soil_map).get("reason")  # noqa: E731
    assert ask(initial_kind="unknown", initial_depletion_mm=None) == "start_unknown"
    assert ask(weather=weather()[1:]) == "plan_incomplete_history"
    assert ask(weather=weather()[:-1]) == "plan_partial_projection"
    assert ask(planting="2024-05-01", initial_kind="unknown") == "plan_out_of_season"
    assert ask(None, layers=[SoilLayer(0, 2, 0.150, 0.149)]) == "soil_capacity_implausible"
    assert ask(SOIL_MAP[:-1]) == "soil_map_mismatch"
    moved = [dataclasses.replace(SOIL_MAP[0], fc=(0.1, 0.2, 0.3)), *SOIL_MAP[1:]]
    assert ask(moved) == "soil_map_mismatch"
    assert ask([dataclasses.replace(SOIL_MAP[0], fc=(0.9, 0.3, 0.1)), *SOIL_MAP[1:]]) == "soil_map_invalid"


def test_rain_fed_field_gets_a_date_but_no_amount():
    req = request(rain_fed=True, irrigation_log={}, efficiency=None)
    r = ranges.irrigation_ranges(req, planner.plan(req), SOIL_MAP)
    assert r["status"] == "ok" and r["refill"] is None


def test_no_amount_on_a_day_that_is_already_watered():
    req = request(initial_depletion_mm=60.0, irrigation_log={TODAY: 5.0})
    res = planner.plan(req)
    assert min(res["initialStates"]["recorded"]["branches"]["refill_at_raw"]["events"]) == TODAY
    assert ranges.irrigation_ranges(req, res, SOIL_MAP)["refill"]["date"] > TODAY  # the next day that is still short


def test_moisture_reading_and_own_soil():
    own = [SoilLayer(0.6, 1.5, 0.28, 0.12), SoilLayer(0.0, 0.6, 0.30, 0.14)]  # listed bottom first on purpose
    req = request(layers=own, initial_kind="theta", initial_theta=[0.25, 0.22], initial_depletion_mm=None)
    res = planner.plan(req)
    r = ranges.irrigation_ranges(req, res, None)
    assert r["status"] == "ok" and r["basis"]["soil"] == "own"
    case, _ = case_of(req, res)
    d = ranges.draw(case, req, 0.0, None, 4000, 3)
    # mean start: capacity factor averages 1, reading error averages 0, so it must sit at the planner's start
    z0 = ranges._root_depth(case, d, 0)
    assert np.median(d.start) == pytest.approx(res["initialStates"]["recorded"]["initialDepletionMm"], rel=0.1)
    assert z0.max() <= 1.5


# --------------------------------------------------------------- API

@pytest.fixture()
def client():
    from app.main import app
    return TestClient(app)


def body(**k):
    req = request()
    return {**dict(
        crop="maize", plantingDate="2025-05-01", today=TODAY, areaHa=2.0, initialKind="depletion", initialDate=START, initialDepletionMm=0,
        efficiency=0.6, irrigationLog={"2025-07-12": 25.0}, sensitivity=False,
        weather=[{"date": w.date, "kind": w.kind, "et0": w.et0, "rain": w.rain, "u2": w.u2, "rhMin": w.rh_min} for w in req.weather],
        layers=[{"topM": l.top_m, "bottomM": l.bottom_m, "thetaFc": l.theta_fc, "thetaWp": l.theta_wp} for l in LAYERS]), **k}


SOIL_JSON = [{"topM": l.top_m, "bottomM": l.bottom_m, "fc": l.fc, "wp": l.wp, "stones": l.stones} for l in SOIL_MAP]
URL = "/api/v1/fields/analysis/water-balance"


def test_api_adds_ranges_only_when_asked_and_changes_nothing_else(client):
    plain = client.post(URL, json=body()).json()
    asked = client.post(URL, json=body(ranges={"soilMap": SOIL_JSON})).json()
    assert "ranges" not in plain
    r = asked.pop("ranges")
    assert asked == plain and r["schema"] == "dala.ranges.v1" and r["status"] == "ok" and r["basis"]["calibrated"] is False
    assert client.post(URL, json=body(ranges={})).json()["ranges"]["basis"]["soil"] == "own"


def test_api_keeps_the_base_result_when_ranges_fail(client, monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError("2.0 ha on 2025-07-12")
    monkeypatch.setattr(ranges, "irrigation_ranges", boom)
    r = client.post(URL, json=body(ranges={"soilMap": SOIL_JSON}))
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.json()["ranges"] == {"schema": "dala.ranges.v1", "status": "unavailable", "reason": "internal_error"}
    assert "RuntimeError" in caplog.text and "2025-07-12" not in caplog.text


@pytest.mark.parametrize("bad", [{"soilMap": []}, {"soilMap": SOIL_JSON * 3}, {"extra": 1}, {"soilMap": [{**SOIL_JSON[0], "fc": [0.1, 0.2]}]},
                                 {"soilMap": [{**SOIL_JSON[0], "fc": [0.1, 0.2, 1.2]}]}])
def test_api_refuses_malformed_soil_ranges(client, bad):
    assert client.post(URL, json=body(ranges=bad)).status_code == 422


def test_soil_request_asks_for_the_low_and_high_map_values(monkeypatch):
    """The page builds ``soilMap`` from the rows of /soil. Without these values it shows no range for a mapped
    soil and nothing else fails, so a request that stops asking for them must fail here."""
    sent = {}
    monkeypatch.setattr(soil, "get_json", lambda _url, **kw: sent.update(kw) or {})
    soil.fetch(42.8, 74.6)
    asked = {(k, v) for k, v in sent["params"]}
    assert {("value", v) for v in ("mean", "Q0.05", "Q0.95")} | {("property", p) for p in ("wv0033", "wv1500", "cfvo")} <= asked


# --------------------------------------------------------------- findings of the pre-check of 4ba7104

def test_heavier_forecast_rain_gives_more_rain_to_the_runs():
    means = []
    for mm in (5.0, 9.0, 20.0, 60.0):
        req = request()
        tomorrow = (dt.date.fromisoformat(TODAY) + dt.timedelta(days=1)).isoformat()
        req.weather = [dataclasses.replace(w, rain=mm) if w.date == tomorrow else w for w in req.weather]
        case, rows = case_of(req, planner.plan(req))
        means.append(ranges._rain_draws(case, np.random.default_rng(0), 4000)[:, [r["date"] for r in rows].index(tomorrow)].mean())
    assert means[1] >= means[0] and means[2] > 1.3 * means[1] and means[3] == pytest.approx(3 * means[2])


@pytest.mark.parametrize("crop,planting,days", [("maize", "2025-06-28", (55, 80)), ("potato", "2025-06-28", (49.5, 75)), ("spring_wheat", "2025-06-28", (40, 70))])
def test_crop_draws_lie_around_the_crops_own_values(crop, planting, days):
    req = request(crop, planting)
    case, _ = case_of(req, planner.plan(req))
    d = ranges.draw(case, req, 0.0, SOIL_MAP, 4000, 1)
    c = crops.CROPS[crop]
    cover = (c.l_ini + c.l_dev) * d.stage_scale  # FAO-56 Table 11, planting to full cover
    assert days[0] - 1 <= cover.min() and cover.max() <= days[1] + 1
    assert 0.35 < (d.kc_ini > c.kc_ini).mean() < 0.65


def test_applied_water_never_exceeds_what_was_pumped():
    req = request(efficiency=0.95)
    case, _ = case_of(req, planner.plan(req))
    assert (0.95 * ranges.draw(case, req, 0.0, SOIL_MAP, 2000, 1).irrigation).max() <= 1 + 1e-12


def test_a_pump_that_needs_several_days_is_reported():
    stated = dict(initial_date=TODAY, initial_depletion_mm=40.0, irrigation_log={}, efficiency=0.6)
    for extra, several in (({}, "no"), ({"flow_l_s": 5.0}, "yes"), ({"max_net_per_event_mm": 15.0}, "yes"), ({"flow_l_s": 500.0}, "no")):
        req = request("potato", "2025-05-15", **stated, **extra)
        assert ranges.irrigation_ranges(req, planner.plan(req), SOIL_MAP)["refill"]["moreThanOneDay"] == several, extra


def test_lean_says_where_more_than_half_of_the_runs_fell(monkeypatch):
    req = request()
    res = planner.plan(req)
    best = [r["date"] for r in res["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["rows"]].index(
        res["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["firstRawCrossing"])
    assert best > 0
    for share_before, lean in ((0.6, "earlier"), (0.5, None), (0.4, None), (0.0, "later")):
        n = 1000
        days = np.where(np.arange(n) < share_before * n, best - 1, best if share_before else best + 1)
        monkeypatch.setattr(ranges, "first_crossing", lambda *_, _d=days: _d)
        assert ranges.irrigation_ranges(req, res, SOIL_MAP, runs=n)["shortage"]["lean"] == lean


def test_runs_counts_a_repeated_draw_once():
    req = request("potato", "2025-05-15", initial_date=TODAY, initial_depletion_mm=60.0, irrigation_log={})
    r = ranges.irrigation_ranges(req, planner.plan(req), SOIL_MAP)
    assert 200 <= r["runs"] < ranges.RUNS


def _burst(n):
    """n simultaneous requests against the app in one event loop, as on the server."""
    import asyncio

    import httpx
    from app.main import app

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", timeout=60) as c:
            return await asyncio.gather(*(c.post(URL, json=body(ranges={"soilMap": SOIL_JSON})) for _ in range(n)))
    return asyncio.run(go())


def test_api_runs_one_range_at_a_time_and_says_busy(monkeypatch):
    import time

    from app.api import fields
    from app.core.limits import Gate
    active, most = [], []

    def slow(*_):
        active.append(1)
        most.append(len(active))
        time.sleep(0.05)
        active.pop()
        return {"status": "ok"}
    monkeypatch.setattr(ranges, "irrigation_ranges", slow)
    monkeypatch.setattr(fields, "RANGES", Gate("ranges", running=1, waiting=2, wait_s=5))
    got = [r.json() for r in _burst(12)]
    assert max(most) == 1
    assert all(g["status"] == "ok" and g["initialStates"] for g in got)
    assert {g["ranges"].get("reason") for g in got if g["ranges"]["status"] != "ok"} == {"busy"}
    assert _burst(1)[0].json()["ranges"]["status"] == "ok"  # the place was given back


def test_a_queue_for_ranges_never_costs_anyone_the_balance(monkeypatch):
    """Found after merging the request limits: ranges computed inside the balance's place could use up the places of water balances (503)."""
    import time

    from app.api import fields
    from app.core.limits import Gate
    monkeypatch.setattr(ranges, "irrigation_ranges", lambda *_: time.sleep(0.3) or {"status": "ok"})
    monkeypatch.setattr(fields, "BALANCES", Gate("balances", running=1, waiting=12, wait_s=1.5))
    got = _burst(12)
    assert [r.status_code for r in got] == [200] * 12


def test_api_keeps_the_base_result_when_a_range_is_infinite(client):
    r = client.post(URL, json=body(efficiency=7e-306, ranges={"soilMap": SOIL_JSON}))
    assert r.status_code == 200 and r.json()["ranges"]["reason"] == "internal_error"


def test_table_script_refuses_bad_pairs_and_names_its_period(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts" / "fieldanalysis"))
    import forecast_misses
    rng = np.random.default_rng(0)
    pairs = [[np.repeat([0.1, 0.5, 2.0, 7.0, 20.0], 50).tolist(), rng.random(250).tolist()] for _ in range(8)]
    src, out = tmp_path / "pairs.json", tmp_path / "table.json"
    src.write_text(json.dumps({"rain": pairs, "from": "2024-01-01", "days": 30}))
    forecast_misses.table(src, out)
    assert json.loads(out.read_text())["period"] == "2024-01-01 to 2024-01-30"
    out.unlink()
    pairs[3][1][5] = float("nan")
    src.write_text(json.dumps({"rain": pairs, "from": "2024-01-01", "days": 30}))
    with pytest.raises(SystemExit):
        forecast_misses.table(src, out)
    assert not out.exists()


# --------------------------------------------------------------- findings of the second check, of 0d341a4

def test_no_amount_when_the_rain_of_that_day_is_enough():
    seen = 0
    for crop, planting, short, rain in (("maize", "2025-06-28", 50.0, 30.0), ("maize", "2025-06-28", 45.0, 20.0), ("potato", "2025-05-15", 20.0, 20.0)):
        req = request(crop, planting, initial_date=TODAY, initial_depletion_mm=short, irrigation_log={})
        req.weather = [dataclasses.replace(w, rain=rain) if w.date == TODAY else w for w in req.weather]
        res = planner.plan(req)
        branches = res["initialStates"]["recorded"]["branches"]
        assert min(branches["refill_at_raw"]["events"]) == TODAY and branches["no_additional_irrigation"]["firstRawCrossing"] != TODAY
        refill = ranges.irrigation_ranges(req, res, SOIL_MAP)["refill"]
        assert refill is None or refill["date"] > TODAY
        seen += 1
    assert seen == 3


def test_a_high_end_that_needs_several_days_is_reported():
    req = request("potato", "2025-05-15", initial_date=TODAY, initial_depletion_mm=40.0, irrigation_log={}, flow_l_s=20.0)
    r = ranges.irrigation_ranges(req, planner.plan(req), SOIL_MAP)["refill"]
    assert r["volumeM3"]["best"] < 20 * 86.4 < r["volumeM3"]["high"] and r["moreThanOneDay"] == "maybe"


def _potato(short, rain=None, irrigation=None):
    req = request("potato", "2025-05-15", initial_date=TODAY, initial_depletion_mm=short, irrigation_log=irrigation or {})
    req.weather = [dataclasses.replace(w, rain=(rain or {}).get(w.date, w.rain)) for w in req.weather]
    res = planner.plan(req)
    return ranges.irrigation_ranges(req, res, SOIL_MAP), res["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["rows"]


@pytest.mark.parametrize("short,rain,irrigation", [(16.0, {TODAY: 15.0}, None), (20.0, None, {TODAY: 30.0})])
def test_a_later_need_keeps_its_amount_when_today_is_covered(short, rain, irrigation):
    r, rows = _potato(short, rain, irrigation)
    assert r["shortage"]["verdict"] != "cannot_tell"
    assert r["refill"] is not None and r["refill"]["date"] > r["shortage"]["best"] > TODAY


def test_a_later_day_whose_rain_is_enough_gets_no_amount():
    r, rows = _potato(5.0, {"2025-07-22": 30.0})
    row = next(x for x in rows if x["date"] == "2025-07-22")
    assert row["d_start"] > row["raw"] > row["d_end"]  # starts short, and that day's rain ends the shortage
    assert r["shortage"]["best"] == "2025-07-21"
    assert r["refill"] is None or r["refill"]["date"] > "2025-07-22"


@pytest.mark.parametrize("extra,answer", [({"max_net_per_event_mm": 45.0}, "maybe"), ({"max_net_per_event_mm": 5.0}, "yes"),
                                          ({"max_net_per_event_mm": 200.0}, "no"), ({"flow_l_s": 1.0}, "yes"), ({"flow_l_s": 500.0}, "no")])
def test_more_than_one_day_has_three_answers(extra, answer):
    req = request("potato", "2025-05-15", initial_date=TODAY, initial_depletion_mm=40.0, irrigation_log={}, **extra)
    assert ranges.irrigation_ranges(req, planner.plan(req), SOIL_MAP)["refill"]["moreThanOneDay"] == answer


# --------------------------------------------------------------- findings of the separate review, of be6c637

def test_an_amount_for_a_later_shortage_says_so():
    r, rows = _potato(5.0, {"2025-07-22": 30.0})
    best = r["shortage"]["best"]
    between = [x for x in rows if best <= x["date"] < r["refill"]["date"]]
    assert any(x["d_end"] <= x["raw"] for x in between) and r["refill"]["afterRecovery"] is True
    plain, _ = _potato(5.0)
    assert plain["refill"]["afterRecovery"] is False


def test_a_likely_shortage_today_is_reported_even_when_the_range_is_wide(monkeypatch):
    req = request("potato", "2025-05-15", initial_date=TODAY, initial_depletion_mm=20.0, irrigation_log={})
    res = planner.plan(req)
    for share, likely in ((0.6, True), (0.5, False), (0.4, False)):
        n = ranges.RUNS
        crossing = np.where(np.arange(n) < share * n, 0, 8)
        monkeypatch.setattr(ranges, "first_crossing", lambda *_: crossing)
        shortage = ranges.irrigation_ranges(req, res, SOIL_MAP)["shortage"]
        assert shortage["verdict"] == "cannot_tell" and shortage["likelyToday"] is likely


def test_the_amount_is_never_more_than_a_day_after_the_shortage_unless_it_ended_between():
    """RAW moves from day to day (ET, root growth), so a day can start below it although the day before ended short."""
    rng = np.random.default_rng(20261222)
    moved = 0
    for _ in range(150):
        crop, planting = [("potato", "2025-05-15"), ("maize", "2025-06-15")][int(rng.integers(2))]
        req = request(crop, planting, initial_date=TODAY, initial_depletion_mm=float(rng.uniform(0, 40)), irrigation_log={})
        req.weather = [dataclasses.replace(w, et0=float(np.clip(5.5 * (1 + 0.3 * rng.normal()), 0.5, 11)), rain=0.0) for w in req.weather]
        res = planner.plan(req)
        r = ranges.irrigation_ranges(req, res, SOIL_MAP, runs=300)
        if r["status"] != "ok" or not r["refill"]:
            continue
        rows = {x["date"]: x for x in res["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["rows"]}
        dates = list(rows)
        gap = dates.index(r["refill"]["date"]) - dates.index(r["shortage"]["best"])
        assert gap <= 1 or r["refill"]["afterRecovery"], (crop, r)
        day = rows[r["refill"]["date"]]
        moved += day["d_start"] <= day["raw"]
    assert moved > 0  # the case the old rule passed over does occur
