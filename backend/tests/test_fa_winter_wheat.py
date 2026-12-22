"""Winter wheat stages (experimental, docs/MATHEMATICS.md section 15.7a).

Temperatures: Open-Meteo's default model mix at three public places (not ERA5; see "source" in the file), ERA5 at
Sary-Tash and Batken, or SYNTHETIC constant series where stated. Reference dates: Wageningen's PCSE code
(scripts/fieldanalysis/independent/pcse_phenology.py), not DALA. Soil, ET0 and rain are SYNTHETIC.
These tests show correct arithmetic, not correct dates in a real field.
"""

import copy
import datetime as dt
import json
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.fieldanalysis import planner
from app.fieldanalysis import winter_wheat as ww
from app.fieldanalysis.fao56 import InputError
from app.fieldanalysis.waterbalance import SoilLayer

FIX = Path(__file__).parent / "fixtures" / "fieldanalysis"
TEMPERATURE = json.loads((FIX / "winter_wheat_temperature.json").read_text())["cases"]
PCSE = json.loads((FIX / "winter_wheat_pcse.json").read_text())["cases"]
D = dt.date
DAY = dt.timedelta(days=1)


def series(case: dict) -> dict[str, float]:
    s = D.fromisoformat(case["sowing"])
    return {(s + i * DAY).isoformat(): t for i, t in enumerate(case["tMean"])}


def case(place: str, sowing: str) -> tuple[dict, dict]:
    i = next(i for i, c in enumerate(TEMPERATURE) if c["place"].startswith(place) and c["sowing"] == sowing)
    return TEMPERATURE[i], PCSE[i]


def constant(t: float, sowing: D, last: D) -> dict[str, float]:  # SYNTHETIC
    return {(sowing + i * DAY).isoformat(): t for i in range((last - sowing).days + 1)}


# ----------------------------------------------------------------- response functions, at and beside each limit

@pytest.mark.parametrize("t,expected", [(-5, 0), (1, 0), (1.5, 0.5), (32, 31), (36, 15.5), (40, 0), (41, 0)])
def test_heat_before_flowering(t, expected):
    assert ww.effective_temperature(t) == pytest.approx(expected)


@pytest.mark.parametrize("t,expected", [(-1, 0), (0, 0), (13, 13), (26, 26), (30, 13), (34, 0), (35, 0)])
def test_heat_before_emergence(t, expected):
    assert ww.emergence_temperature(t) == pytest.approx(expected)


@pytest.mark.parametrize("t,expected", [(-3, 0), (0, 0), (18, 18), (30, 30), (35, 30)])
def test_heat_after_flowering(t, expected):
    assert ww.ripening_temperature(t) == pytest.approx(expected)


@pytest.mark.parametrize("t,expected", [(-4.1, 0), (-4, 0), (0, 0.5), (3.9, 0.9875), (4, 1), (10, 1), (13.5, 0.5), (17, 0), (18, 0)])
def test_vernalisation_rate(t, expected):
    assert ww.vernalisation_rate(t) == pytest.approx(expected)


@pytest.mark.parametrize("h,expected", [(6, 0), (7, 0), (12, 0.5), (17, 1), (18, 1)])
def test_photoperiod_factor(h, expected):
    assert ww.photoperiod_factor(h) == pytest.approx(expected)


def test_vernalisation_factor_limits():
    late = ww.PARAMETER_SETS["late"]
    assert [ww.vernalisation_factor(v, late) for v in (0, 14, 42, 70, 80)] == pytest.approx([0, 0, 0.5, 1, 1])


def test_day_length_against_spherical_astronomy():
    # At an equinox (declination 0) the sun is up 12 h at every latitude, and cos(H) = sin(a) / cos(latitude).
    day = D(2025, 3, 21)  # FAO-56 eq. 24 gives a declination within 0.5 deg of 0 on this date
    assert ww.day_length_h(42.9, day, 0.0) == pytest.approx(12.0, abs=0.07)
    expected = 24 / math.pi * math.acos(math.sin(math.radians(-6)) / math.cos(math.radians(42.9)))
    assert ww.day_length_h(42.9, day, -6.0) == pytest.approx(expected, abs=0.07)


# ----------------------------------------------------------------- hand-calculated season

def test_hand_calculated_emergence_and_vernalisation():
    """SYNTHETIC constant 10 C. Emergence needs 1 + 40 + 1.5 x 50 = 116 degC d: 12 days, 1..12 October.
    Vernalisation then gains 1 day per day: 30 days end on 11 November. On 13 October the vernalisation
    factor is still 0; on 14 October it is 1/30."""
    s = D(2024, 10, 1)
    w = ww.WinterWheatInput(42.9, constant(10.0, s, D(2025, 9, 1)))
    dev = ww.develop(s, D(2025, 9, 1), w, ww.PARAMETER_SETS["central"], None)
    assert dev.emergence == D(2024, 10, 12)
    assert dev.vernalised == D(2024, 11, 11)
    assert dev.days[D(2024, 10, 13)].dvs_end == 0.0
    h = ww.day_length_h(42.9, D(2024, 10, 14), -6.0)
    assert dev.days[D(2024, 10, 14)].dvs_end == pytest.approx(9.0 * (h - 7) / 10 / 30 / 661)
    assert (dev.maturity - dev.flowering).days == 100  # 1000 degC d at 10 degC d per day


def test_no_flowering_without_vernalisation():  # SYNTHETIC constant 20 C: too warm to vernalise
    s = D(2024, 10, 1)
    dev = ww.develop(s, D(2025, 9, 1), ww.WinterWheatInput(42.9, constant(20.0, s, D(2025, 9, 1))), ww.PARAMETER_SETS["central"], None)
    assert dev.emergence is not None and dev.flowering is None and dev.days[D(2025, 9, 1)].dvs_end == 0.0


# ----------------------------------------------------------------- independent implementation

@pytest.mark.parametrize("i", range(len(TEMPERATURE)))
@pytest.mark.parametrize("name", list(ww.PARAMETER_SETS))
def test_dates_match_wageningen_pcse(i, name):
    """Tolerance: one day. PCSE uses another declination formula, which moves day length by minutes."""
    c, ref = TEMPERATURE[i], PCSE[i]["sets"][name]
    s = D.fromisoformat(c["sowing"])
    dev = ww.develop(s, s + 400 * DAY, ww.WinterWheatInput(c["latitude"], series(c)), ww.PARAMETER_SETS[name], None)
    for event in ("emergence", "vernalised", "flowering", "maturity"):
        got, want = getattr(dev, event), ref[event]
        assert (got is None) == (want is None), event
        if want:
            assert abs((got - D.fromisoformat(want)).days) <= 1, event
    before = [(x.dvs_end, y) for x, y in zip(dev.days.values(), ref["dvs"]) if x.dvs_end < 1 and y < 1]
    assert len(before) > 150
    assert max(abs(a - b) for a, b in before) < 0.01


# ----------------------------------------------------------------- winter rest and spring growth

def test_span_needs_six_days_strictly_beyond_five_degrees():
    s = D(2025, 1, 1)
    def t(vals):
        return {(s + i * DAY).isoformat(): v for i, v in enumerate(vals)}
    end = s + 20 * DAY
    assert ww.first_span(t([0, 6, 6, 6, 6, 6]), s, end, above=True) is None  # five days
    assert ww.first_span(t([0, 6, 6, 6, 6, 6, 6]), s, end, above=True) == s + DAY  # six
    assert ww.first_span(t([6, 6, 6, 5, 6, 6, 6]), s, end, above=True) is None  # exactly 5 breaks the span
    assert ww.first_span(t([6, 6, 6, None, 6, 6, 6]), s, end, above=True) is None  # a gap does too
    assert ww.first_span(t([4, 4, 4, 4, 4, 4]), s, end, above=False) == s
    assert ww.first_span(t([0, 6, 6, 6, 6, 6, 6]), s, s + 5 * DAY, above=True) is None  # not finished yet


def test_forecast_cannot_start_spring_growth():
    c, _ = case("Chuy", "2022-10-01")
    s, today = D(2022, 10, 1), D(2023, 2, 20)
    temps = {k: v for k, v in series(c).items() if k < today.isoformat()}
    for i in range(8):
        temps[(today + i * DAY).isoformat()] = 15.0  # SYNTHETIC warm forecast
    season = ww.build_season(ww.WinterWheatInput(42.87, temps), s, today, today + 7 * DAY)
    assert season.is_dormant and season.regrowth is None


# ----------------------------------------------------------------- planner

LAYERS = [SoilLayer(0.0, 0.3, 0.30, 0.15), SoilLayer(0.3, 2.0, 0.28, 0.14)]


def request(today: str, *, first="2023-02-01", place="Chuy", sowing="2022-10-01", **kw) -> planner.PlanRequest:
    c, _ = case(place, sowing)
    t, horizon = D.fromisoformat(today), D.fromisoformat(today) + 7 * DAY
    temps = {k: v for k, v in series(c).items() if k <= horizon.isoformat()}
    a = D.fromisoformat(first)
    weather = [planner.WeatherInput((a + i * DAY).isoformat(), "model_past" if a + i * DAY < t else "forecast", 4.0, 0.0, 0.0, 2.0, 45.0)
               for i in range((horizon - a).days + 1)]
    w = ww.WinterWheatInput(c["latitude"], temps, **kw.pop("wheat", {}))
    base = dict(crop="winter_wheat", planting_date=sowing, today=today, weather=weather, layers=LAYERS, area_ha=2.0,
                initial_kind="depletion", initial_date="2023-04-20", initial_depletion_mm=10.0, efficiency=0.75, flow_l_s=15.0, winter_wheat=w)
    base.update(kw)
    return planner.PlanRequest(**base)


def rows(out, branch="no_additional_irrigation", state="recorded"):
    return out["initialStates"][state]["branches"][branch]["rows"]


def test_kc_follows_reference_development():
    """Kc between spring growth and flowering, by hand from PCSE's DVS: 0.4 + 0.75 (x - x0) / (1 - x0).
    With u2 = 2 m/s and RHmin = 45 % the climate adjustment is zero."""
    _, ref = case("Chuy", "2022-10-01")
    dvs, s = ref["sets"]["central"]["dvs"], D(2022, 10, 1)
    out = planner.plan(request("2023-05-05"))
    assert out["phenology"]["regrowthStart"] == "2023-03-02"
    x0 = dvs[(D(2023, 3, 1) - s).days]
    for r in rows(out):
        x = dvs[(D.fromisoformat(r["date"]) - s).days]
        assert r["kc"] == pytest.approx(0.4 + 0.75 * (x - x0) / (1 - x0), abs=0.005)
        assert abs(r["residual"]) < 1e-6 and 0 <= r["d_end"] <= r["taw"]


def test_kc_late_season_and_season_end():
    _, ref = case("Chuy", "2022-10-01")
    r = ref["sets"]["central"]
    out = planner.plan(request("2023-06-30", initial_date="2023-06-20"))
    assert out["window"]["seasonEnd"] == r["maturity"] == "2023-07-04"
    last = rows(out)[-1]
    assert last["date"] == "2023-07-04" and last["kc"] == pytest.approx(0.25)
    x = r["dvs"][(D(2023, 6, 30) - D(2022, 10, 1)).days] - 1
    assert rows(out)[0]["kc"] == pytest.approx(1.15 - 0.9 * (x - 0.75) / 0.25, abs=0.01)
    assert "season_ends_within_projection" in out["flags"]
    done = planner.plan(request("2023-07-20", initial_date="2023-06-20"))
    assert (done["status"], done["reasonCode"]) == ("out_of_season", "after_maturity")


def test_never_a_single_prescription_and_marked_experimental():
    out = planner.plan(request("2023-05-05", experimental_optimizer=True))
    assert out["status"] == "ok" and out["singlePrescriptionAllowed"] is False
    assert out["quality"]["recommendationWithheld"] is True and "experimental_crop_model" in out["quality"]["reasons"]
    assert "experimental_crop_model" in out["flags"] and out["phenology"]["experimental"] is True
    assert out["window"]["seasonEnd"] is None  # maturity lies beyond the last temperature
    assert out["initialStates"]["recorded"]["optimizer"] == {"status": "not_run", "reason": "experimental_crop_model"}
    sets = out["phenology"]["sets"]
    assert sets["early"]["kcTableToday"] > sets["central"]["kcTableToday"] > sets["late"]["kcTableToday"]
    json.dumps(out, allow_nan=False)


def test_winter_gives_no_water_balance():
    out = planner.plan(request("2023-01-15", first="2022-12-01", initial_kind="unknown", initial_date=None, initial_depletion_mm=None))
    assert (out["status"], out["reasonCode"]) == ("out_of_season", "winter_dormancy")
    assert "initialStates" not in out


def test_balance_does_not_cross_the_winter():
    with pytest.raises(InputError) as e:
        planner.plan(request("2023-05-05", initial_date="2023-03-01"))
    assert e.value.code == "initial_before_spring_growth"
    assert planner.plan(request("2023-05-05", initial_date="2023-03-02"))["status"] == "ok"
    out = planner.plan(request("2023-05-05", initial_kind="unknown", initial_date=None, initial_depletion_mm=None,
                               irrigation_log={"2023-02-10": 30.0}))
    assert out["window"]["start"] == "2023-03-02"
    assert {"history_before_spring_growth_ignored", "irrigation_before_start_ignored"} <= set(out["flags"])


def test_autumn_after_sowing_uses_the_initial_stage():
    out = planner.plan(request("2022-10-20", first="2022-10-01", initial_date="2022-10-05"))
    assert out["status"] == "ok" and {r["kc"] for r in rows(out)} == {0.4}
    assert out["phenology"]["dormancyStart"] is None


def test_missing_temperature_is_refused_not_read_as_zero():
    r = request("2023-05-05")
    r.winter_wheat.temperature["2022-12-11"] = None
    with pytest.raises(InputError) as e:
        planner.plan(r)
    assert e.value.code == "temperature_history_incomplete" and "2022-12-11" in str(e.value)
    r = request("2023-05-05")
    del r.winter_wheat.temperature["2023-05-08"]  # a forecast day
    out = planner.plan(r)
    assert out["status"] == "partial_projection" and rows(out)[-1]["date"] == "2023-05-07"


def test_forecast_temperature_does_not_change_the_current_state():
    a, b = request("2023-05-05"), request("2023-05-05")
    for k in b.winter_wheat.temperature:
        if k >= "2023-05-05":
            b.winter_wheat.temperature[k] = 28.0
    oa, ob = planner.plan(a), planner.plan(b)
    assert oa["initialStates"]["recorded"]["replay"] == ob["initialStates"]["recorded"]["replay"]
    assert oa["initialStates"]["recorded"]["currentDepletionMm"] == ob["initialStates"]["recorded"]["currentDepletionMm"]
    assert rows(oa)[-1]["kc"] < rows(ob)[-1]["kc"]


def test_observed_flowering_replaces_the_prediction():
    out = planner.plan(request("2023-06-05", initial_date="2023-05-30", wheat={"flowering_date": "2023-05-28"}))
    assert out["phenology"]["observedFlowering"] == "2023-05-28"
    assert {s["flowering"] for s in out["phenology"]["sets"].values()} == {"2023-05-28"}
    assert rows(out)[0]["kc"] == pytest.approx(1.15)
    # only temperatures since flowering are needed
    r = request("2023-06-05", initial_date="2023-05-30", wheat={"flowering_date": "2023-05-28"})
    r.winter_wheat.temperature = {k: v for k, v in r.winter_wheat.temperature.items() if k > "2023-05-28"}
    assert planner.plan(r)["initialStates"] == out["initialStates"]
    for bad in ("2023-06-06", "2022-12-31", "x"):
        with pytest.raises(InputError):
            planner.plan(request("2023-06-05", initial_date="2023-05-30", wheat={"flowering_date": bad}))


def test_roots_never_shrink_and_stop_at_flowering():
    out = planner.plan(request("2023-05-18", initial_date="2023-03-02"))
    st = out["initialStates"]["recorded"]
    taw = [r["taw"] for r in st["replay"] + rows(out)]
    assert taw == sorted(taw)
    assert taw[-1] == pytest.approx(1000 * (0.15 * 0.3 + 0.14 * (1.65 - 0.3)))  # Zr_max 1.65 m, midpoint of Table 22


@pytest.mark.parametrize("change,code", [
    ({"planting_date": "2023-04-01"}, "winter_wheat_sowing_date"),
    ({"planting_date": "2021-10-01"}, "winter_wheat_sowing_date"),
    ({"stage_override": "mid"}, "stage_override_unsupported"),
    ({"crop": "maize"}, "winter_wheat_inputs"),
    ({"winter_wheat": None}, "unsupported_crop"),
    ({"wheat": {"parameter_set": "best"}}, "parameter_set"),
    ({"wheat": {"sowing_depth_mm": 5.0}}, "sowing_depth"),
])
def test_refusals(change, code):
    with pytest.raises(InputError) as e:
        planner.plan(request("2023-05-05", **change))
    assert e.value.code == code


def test_not_sown_yet():
    out = planner.plan(request("2022-10-01", first="2022-10-01", planting_date="2022-10-03", initial_kind="unknown"))
    assert (out["status"], out["reasonCode"]) == ("out_of_season", "not_sown_yet")


def test_sensitivity_includes_the_published_stage_range():
    r = request("2023-05-05")
    before = copy.deepcopy(r)
    s = planner.sensitivity(r, 10.0, "2023-04-20")
    assert s["status"] == "ok" and r == before
    stage = next(t for t in s["ranked"] if t["input"].startswith("growth stage"))
    # The metric is depletion / RAW. The early set uses more water by the same date, but its roots are also
    # deeper (roots follow DVS), so RAW grows more than depletion and the ratio is lower.
    e, late = (rows(planner.plan(request("2023-05-05", wheat={"parameter_set": k})))[-1] for k in ("early", "late"))
    assert e["d_end"] > late["d_end"] and e["raw"] / late["raw"] > e["d_end"] / late["d_end"]
    assert stage["lowRatio"] == pytest.approx(e["d_end"] / e["raw"]) and stage["highRatio"] == pytest.approx(late["d_end"] / late["raw"])
    assert stage["lowRatio"] < stage["highRatio"]


# ----------------------------------------------------------------- API

def body(**kw) -> dict:
    r = request("2023-05-05")
    out = {
        "crop": "winter_wheat", "plantingDate": r.planting_date, "today": r.today, "areaHa": 2.0,
        "weather": [{"date": w.date, "kind": w.kind, "et0": w.et0, "rain": w.rain, "u2": w.u2, "rhMin": w.rh_min} for w in r.weather],
        "layers": [{"topM": x.top_m, "bottomM": x.bottom_m, "thetaFc": x.theta_fc, "thetaWp": x.theta_wp} for x in LAYERS],
        "initialKind": "depletion", "initialDate": "2023-04-20", "initialDepletionMm": 10,
        "winterWheat": {"latitude": 42.9, "temperature": [{"date": k, "tMean": v} for k, v in r.winter_wheat.temperature.items()]},
    }
    out.update(kw)
    return out


def test_api_is_off_by_default(monkeypatch):
    from app.main import app
    c, url = TestClient(app), "/api/v1/fields/analysis"
    monkeypatch.delenv("DALA_EXPERIMENTAL_WINTER_WHEAT", raising=False)
    assert c.get(f"{url}/status").json()["experimentalWinterWheat"] is False
    r = c.post(f"{url}/water-balance", json=body())
    assert r.status_code == 422 and r.json()["detail"]["code"] == "feature_disabled"
    r = c.post(f"{url}/water-balance", json=body(winterWheat=None))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unsupported_crop"
    monkeypatch.setenv("DALA_EXPERIMENTAL_WINTER_WHEAT", "1")
    assert c.get(f"{url}/status").json()["experimentalWinterWheat"] is True
    r = c.post(f"{url}/water-balance", json=body())
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["singlePrescriptionAllowed"] is False and j["sensitivity"]["status"] == "ok" and j["crop"]["stages"] is None
    b = body()
    b["winterWheat"]["temperature"].append(dict(b["winterWheat"]["temperature"][0]))
    assert c.post(f"{url}/water-balance", json=b).json()["detail"]["code"] == "duplicate_date"


# ----------------------------------------------------------------- pre-check findings on bbbffa4 (REVIEW_HANDOFF WW1)

OSH = dict(place="Osh", sowing="2020-10-01")


def test_missing_temperature_today_does_not_shrink_the_roots():
    """A: without today's temperature the roots fell back to 0.15 m and the measured depletion with them."""
    kw = dict(initial_kind="theta", initial_date="2023-05-05", initial_depletion_mm=None, initial_theta=[0.2, 0.2])
    a, b = request("2023-05-05", **kw), request("2023-05-05", **kw)
    b.winter_wheat.temperature["2023-05-05"] = None
    oa, ob = (planner.plan(x)["initialStates"]["recorded"] for x in (a, b))
    assert ob["currentDepletionMm"] == oa["currentDepletionMm"] and ob["currentTawMm"] == oa["currentTawMm"] > 100


def test_events_are_listed_when_no_balance_is_given():
    """B: no recorded or planned event disappears without a reason."""
    ev = dict(irrigation_log={"2023-01-10": 30.0}, schedules={"my": {"2023-01-17": 40.0}}, user_rain={"2023-01-11": 5.0})
    out = planner.plan(request("2023-01-15", first="2022-12-01", initial_kind="unknown", **ev))
    assert out["reasonCode"] == "winter_dormancy" and "supplied_events_not_used" in out["flags"]
    assert {(e["kind"], e["date"], e["amountMm"], e["reason"]) for e in out["eventsNotUsed"]} == {
        ("irrigation", "2023-01-10", 30.0, "winter_dormancy"), ("rain", "2023-01-11", 5.0, "winter_dormancy"),
        ("schedule", "2023-01-17", 40.0, "winter_dormancy")}
    out = planner.plan(request("2023-05-05", initial_kind="unknown", irrigation_log={"2023-02-10": 30.0}, user_rain={"2023-02-11": 5.0}))
    assert {(e["kind"], e["date"], e["reason"]) for e in out["eventsNotUsed"]} == {
        ("irrigation", "2023-02-10", "before_balance_start"), ("rain", "2023-02-11", "before_balance_start")}


def test_cold_spell_after_early_warmth_returns_to_the_winter_rest():
    """C: Osh 2021 had six warm days from 7 February, then six days below 5 C from 21 February (min -6.1 C)."""
    kw = dict(first="2021-02-01", initial_kind="unknown", **OSH)
    early = planner.plan(request("2021-02-20", **kw))
    assert early["phenology"]["regrowthStart"] == "2021-02-07"
    c, _ = case("Osh", "2020-10-01")
    temps = series(c)
    cold = [D(2021, 2, 21) + i * DAY for i in range(6)]
    assert all(temps[d.isoformat()] < 5 for d in cold) and min(temps[d.isoformat()] for d in cold) < -6
    out = planner.plan(request("2021-02-27", **kw))
    assert out["reasonCode"] == "winter_dormancy" and out["phenology"]["regrowthStart"] is None
    later = planner.plan(request("2021-04-20", **kw))
    start = D.fromisoformat(later["phenology"]["regrowthStart"])
    assert start > D(2021, 2, 26) and all(temps[(start + i * DAY).isoformat()] > 5 for i in range(6))
    # a freeze shorter than six days is flagged
    r = request("2023-05-05")
    r.winter_wheat.temperature["2023-04-22"] = -1.0
    assert "freezing_days_after_spring_growth" in planner.plan(r)["flags"]
    assert "freezing_days_after_spring_growth" not in planner.plan(request("2023-05-05"))["flags"]


def test_implausible_flowering_date_is_refused():
    """D: a January flowering date switched off the winter refusal."""
    for today, seen in (("2023-01-15", "2023-01-05"), ("2023-04-10", "2023-03-31")):
        with pytest.raises(InputError) as e:
            planner.plan(request(today, first="2023-01-01", initial_kind="unknown", wheat={"flowering_date": seen}))
        assert e.value.code == "flowering_date"
    r = request("2021-04-20", first="2021-02-01", initial_kind="unknown", wheat={"flowering_date": "2021-04-05"}, **OSH)
    for k in r.winter_wheat.temperature:
        if k >= "2021-01-01":
            r.winter_wheat.temperature[k] = 0.0  # SYNTHETIC: spring growth never started
    with pytest.raises(InputError) as e:
        planner.plan(r)
    assert e.value.code == "flowering_date"


def test_same_date_written_two_ways_is_a_duplicate():
    r = request("2023-05-05")
    r.winter_wheat.temperature["20230401"] = -50.0
    with pytest.raises(InputError) as e:
        planner.plan(r)
    assert e.value.code == "duplicate_date"


@pytest.mark.parametrize("crop", ["maize", "winter_wheat"])
def test_absurd_year_is_refused(crop):
    r = request("2023-05-05")
    r.crop, r.today, r.planting_date = crop, "9999-12-20", "9999-10-01"
    if crop == "maize":
        r.winter_wheat = None
    with pytest.raises(InputError) as e:
        planner.plan(r)
    assert e.value.code == "invalid_date"


def test_recorded_flowering_has_its_own_reasons():
    wheat = {"flowering_date": "2023-05-28"}
    with pytest.raises(InputError) as e:
        planner.plan(request("2023-06-05", initial_date="2023-05-20", wheat=wheat))
    assert e.value.code == "initial_before_flowering"
    out = planner.plan(request("2023-06-05", initial_kind="unknown", wheat=wheat))
    assert "history_before_flowering_ignored" in out["flags"]


def test_event_after_missing_temperature_names_the_temperature():
    r = request("2023-05-05", schedules={"my": {"2023-05-09": 20.0}})
    del r.winter_wheat.temperature["2023-05-08"]
    ex = planner.plan(r)["initialStates"]["recorded"]["branches"]["my"]["excludedEvents"]
    assert [(x["date"], x["reason"]) for x in ex] == [("2023-05-09", "no_temperature_for_date")]


def test_unknown_start_applies_to_the_soil_below_the_roots():
    """Roots deepen by about 1 m in spring. With a full subsoil in every scenario the three starts converged to
    within 1 mm by mid May (maths pre-check, F2); a dry start now means a dry subsoil too."""
    out = planner.plan(request("2023-05-15", initial_kind="unknown"))
    d = {k: v["currentDepletionMm"] for k, v in out["initialStates"].items()}
    assert d["dry"] - d["intermediate"] > 10 and d["intermediate"] - d["wet"] > 10
    for st in out["initialStates"].values():
        for x in st["replay"]:
            assert abs(x["residual"]) < 1e-6 and -1e-9 <= x["d_end"] <= x["taw"] + 1e-9
    assert "subsoil_assumed_at_field_capacity" in planner.plan(request("2023-05-15"))["flags"]


def test_flowering_without_a_winter_is_refused():  # F4; SYNTHETIC mild series
    s = D(2022, 8, 10)
    r = request("2023-02-20", first="2023-02-01", planting_date=s.isoformat(), initial_kind="unknown")
    r.winter_wheat.temperature = {(s + i * DAY).isoformat(): 16.0 if s + i * DAY > D(2022, 9, 25) else 9.0 for i in range(210)}
    r.winter_wheat.temperature.update({f"2023-01-{i:02d}": 5.0 for i in range(1, 32)})
    r.winter_wheat.parameter_set = "early"
    with pytest.raises(InputError) as e:
        planner.plan(r)
    assert e.value.code == "winter_wheat_no_winter"


# ----------------------------------------------------------------- pre-check findings on d6d27db (REVIEW_HANDOFF WW1)

EVENTS = dict(irrigation_log={"2023-05-03": 30.0, "2023-05-05": 12.0}, schedules={"my": {"2023-05-08": 40.0}},
              user_rain={"2023-05-04": 5.0, "2023-05-10": 9.0, "2023-05-20": 8.0})


def unused(out) -> set[tuple]:
    assert ("supplied_events_not_used" in out["flags"]) == bool(out["eventsNotUsed"])
    return {(e["kind"], e["date"], e["amountMm"], e["reason"]) for e in out["eventsNotUsed"]}


def test_every_unused_event_is_listed_in_every_answer():
    """P1: each supplied amount is either in a calculated day or in eventsNotUsed, never in neither."""
    late = ("rain", "2023-05-20", 8.0, "after_projection")
    assert unused(planner.plan(request("2023-05-05", **EVENTS))) == {late}
    r = request("2023-05-05", **EVENTS)  # history gap: nothing after it is calculated
    r.weather = [w for w in r.weather if w.date != "2023-05-01"]
    out = planner.plan(r)
    assert out["status"] == "incomplete_history" and unused(out) == {
        ("irrigation", "2023-05-03", 30.0, "missing_history"), ("rain", "2023-05-04", 5.0, "missing_history"),
        ("irrigation", "2023-05-05", 12.0, "missing_history"), ("schedule", "2023-05-08", 40.0, "missing_history"),
        ("rain", "2023-05-10", 9.0, "missing_history"), late}
    r = request("2023-05-05", **EVENTS)  # today's temperature missing: no projection
    r.winter_wheat.temperature["2023-05-05"] = None
    assert unused(planner.plan(r)) == {("irrigation", "2023-05-05", 12.0, "incomplete_projection"),
                                       ("schedule", "2023-05-08", 40.0, "incomplete_projection"), ("rain", "2023-05-10", 9.0, "incomplete_projection"), late}
    r = request("2023-05-05", **EVENTS)
    r.weather = [w for w in r.weather if w.date != "2023-05-09"]
    assert unused(planner.plan(r)) == {("rain", "2023-05-10", 9.0, "incomplete_projection"), late}
    out = planner.plan(request("2023-06-30", initial_date="2023-06-20", user_rain={"2023-07-04": 3.0, "2023-07-06": 9.0}))
    assert unused(out) == {("rain", "2023-07-06", 9.0, "after_season_end")}


def test_unused_soil_water_observation_is_listed():  # P2
    out = planner.plan(request("2023-01-15", first="2022-12-01", initial_date="2023-01-10", initial_depletion_mm=33.0))
    assert unused(out) == {("observation", "2023-01-10", 33.0, "winter_dormancy")}
    out = planner.plan(request("2023-07-20", initial_date="2023-06-20"))
    assert unused(out) == {("observation", "2023-06-20", 10.0, "after_maturity")}


def cold(request_: planner.PlanRequest, first: D, days: int, t: float = 4.5) -> planner.PlanRequest:  # SYNTHETIC change
    for i in range(days):
        request_.winter_wheat.temperature[(first + i * DAY).isoformat()] = t
    return request_


@pytest.mark.parametrize("days", [5, 6, 7, 12])
def test_cold_week_before_flowering_is_not_a_new_winter(days):
    """P3, P4 (Chuy valley, DVS above 0.5): six cold days in May put a nearly flowering crop back to Kc 0.4 or refused the rest of the season."""
    kw = dict(initial_date="2023-04-20")
    out = planner.plan(cold(request("2023-05-16", **kw), D(2023, 5, 2), days))
    assert out["status"] == "ok" and out["phenology"]["regrowthStart"] == "2023-03-02"
    replay = [x["kc"] for x in out["initialStates"]["recorded"]["replay"]]
    assert all(b >= a - 1e-12 for a, b in zip(replay, replay[1:])) and replay[-1] > 0.9
    wheat = {"flowering_date": "2023-05-25"}
    r = cold(request("2023-06-10", initial_kind="unknown", wheat=wheat), D(2023, 5, 12), days)
    assert planner.plan(r)["window"]["start"] == "2023-05-25"
    assert planner.plan(cold(request("2023-06-10", initial_kind="unknown"), D(2023, 5, 12), days))["status"] == "ok"


def test_kc_does_not_drop_after_a_return_to_winter():
    """Osh 2021 returns to its winter rest in February. Kc then counts from the first spring growth (7 February)."""
    out = planner.plan(request("2021-04-20", first="2021-02-01", initial_kind="unknown", **OSH))
    dev = ww.build_season(request("2021-04-20", **OSH).winter_wheat, D(2020, 10, 1), D(2021, 4, 20), D(2021, 4, 27))
    x0, x = dev.development.days[D(2021, 2, 7)].dvs_start, dev.development.days[D(2021, 4, 20)].dvs_end
    assert dev.regrowth > D(2021, 2, 26) and dev.first_regrowth == D(2021, 2, 7)
    assert rows(out, state="wet")[0]["kc"] == pytest.approx(0.4 + 0.75 * (x - x0) / (1 - x0), abs=1e-9)


def test_return_to_winter_depends_on_the_stage():
    """The limit is DVS 0.5 on the first cold day; it is DALA's choice (MATHEMATICS 15.7a)."""
    s, dev = D(2022, 10, 1), ww.Development()
    temps = constant(4.0, s, D(2023, 4, 30))
    for i in range(20):
        temps[(D(2023, 3, 1) + i * DAY).isoformat()] = 10.0
    first_cold = D(2023, 3, 21)
    for dvs, expected in ((0.4999, None), (0.5, D(2023, 3, 1))):
        dev.days = {first_cold: ww.DayStage(dvs, dvs, 0.0)}
        assert ww._winter(temps, s, D(2023, 1, 1), D(2023, 4, 20), dev)[1:] == (D(2023, 3, 1), expected)


def test_frost_flag_does_not_depend_on_how_dates_are_written():  # P5
    r = request("2023-05-05")
    r.winter_wheat.temperature["2023-04-22"] = -3.0
    r.winter_wheat.temperature = {k.replace("-", ""): v for k, v in r.winter_wheat.temperature.items()}
    assert "freezing_days_after_spring_growth" in planner.plan(r)["flags"]


@pytest.mark.parametrize("crop", ["maize", "winter_wheat"])
@pytest.mark.parametrize("field", [dict(irrigation_log={"2023-05-03": 30.0, "20230503": 10.0}), dict(user_rain={"2023-05-03": 30.0, "20230503": 10.0}),
                                   dict(schedules={"my": {"2023-05-08": 30.0, "20230508": 10.0}})])
def test_same_event_date_written_two_ways_is_refused(crop, field):
    """P6: the second spelling silently replaced the first, for every crop."""
    r = request("2023-05-05", **field)
    if crop == "maize":
        r.crop, r.winter_wheat, r.planting_date = crop, None, "2023-04-15"
    with pytest.raises(InputError) as e:
        planner.plan(r)
    assert e.value.code == "duplicate_date"


# ----------------------------------------------------------------- pre-check findings on b05035e (REVIEW_HANDOFF WW1)

def test_naryn_known_limit_cold_week_in_early_may_returns_to_winter():
    """Q1: DVS 0.5 comes only at the end of May in Naryn, so a cold week in early May still needs a new observation.
    A stated limit of the rule (MATHEMATICS 15.7a), kept here so that a change to it is noticed. SYNTHETIC cold days."""
    kw = dict(place="Naryn", sowing="2016-10-01", first="2017-04-01")
    old = dict(initial_date="2017-04-25", initial_depletion_mm=10.0)
    assert planner.plan(request("2017-05-20", **kw, **old))["status"] == "ok"
    out = planner.plan(cold(request("2017-05-10", **kw, **old), D(2017, 5, 4), 6))
    assert out["reasonCode"] == "winter_dormancy" and [e["kind"] for e in out["eventsNotUsed"]] == ["observation"]
    with pytest.raises(InputError) as e:
        planner.plan(cold(request("2017-05-20", **kw, **old), D(2017, 5, 4), 6))
    assert e.value.code == "initial_before_spring_growth"
    new = dict(initial_date="2017-05-18", initial_depletion_mm=10.0)
    assert planner.plan(cold(request("2017-05-20", **kw, **new), D(2017, 5, 4), 6))["status"] == "ok"


def test_observation_on_a_missing_day_is_listed():  # Q2
    r = request("2023-05-05")
    r.weather = [w for w in r.weather if w.date != "2023-04-20"]
    out = planner.plan(r)
    assert out["status"] == "incomplete_history" and unused(out) == {("observation", "2023-04-20", 10.0, "missing_history")}
    r = request("2023-05-05")
    r.weather = [w for w in r.weather if w.date != "2023-04-21"]
    assert unused(planner.plan(r)) == set()


def test_future_observation_is_refused_in_the_winter_rest():  # Q3
    with pytest.raises(InputError) as e:
        planner.plan(request("2023-01-15", first="2022-12-01", initial_date="2023-03-10"))
    assert e.value.code == "initial_date_in_future"


# ----------------------------------------------------------------- fresh-thread review of f6356aa (REVIEW_HANDOFF WW1)

EXTREMES = json.loads((FIX / "winter_wheat_extremes.json").read_text())["cases"]  # ERA5, Sary-Tash 2020/21 and Batken 2023/24


def extreme(place: str, today: str, first: str, **kw) -> planner.PlanRequest:
    c = next(c for c in EXTREMES if c["place"] == place)
    r = request("2023-05-05", **kw)
    end = D.fromisoformat(today) + 7 * DAY
    r.planting_date, r.today = c["sowing"], today
    r.winter_wheat = ww.WinterWheatInput(c["latitude"], {k: v for k, v in series(c).items() if k <= end.isoformat()})
    a = D.fromisoformat(first)
    r.weather = [planner.WeatherInput((a + i * DAY).isoformat(), "model_past", 1.0, 0.0, 0.0, 2.0, 45.0) for i in range((end - a).days + 1)]
    return r


def test_no_balance_in_a_second_winter():
    """R1: at 3,180 m the crop never ripens; the balance ran on through the next winter with Kc 1.08."""
    temps = series(next(c for c in EXTREMES if c["place"] == "Sary-Tash"))
    cold_run = ww.first_span(temps, D(2021, 8, 1), D(2021, 12, 1), above=False)
    known = cold_run + 6 * DAY  # the day after the sixth cold day
    seen = []
    for i in range((D(2021, 11, 18) - known).days):
        today = known + i * DAY
        kw = dict(initial_kind="unknown", irrigation_log={(today - DAY).isoformat(): 20.0})
        out = planner.plan(extreme("Sary-Tash", today.isoformat(), (today - 20 * DAY).isoformat(), **kw))
        seen.append(out.get("reasonCode"))
        assert unused(out) == {("irrigation", (today - DAY).isoformat(), 20.0, "did_not_ripen")}
        assert out["phenology"]["secondWinterStart"] == cold_run.isoformat()
    assert len(seen) > 40 and set(seen) == {"did_not_ripen"}
    before = known - DAY
    assert planner.plan(extreme("Sary-Tash", before.isoformat(), (before - 20 * DAY).isoformat(), initial_kind="unknown"))["status"] == "ok"
    late = planner.plan(extreme("Sary-Tash", "2021-11-15", "2021-10-20", initial_date="2021-11-01"))
    assert unused(late) == {("observation", "2021-11-01", 10.0, "did_not_ripen")}


def test_second_winter_cut_off_and_ripe_crops():
    """The cut-off is 1 August of the harvest year. A crop that ripened before the cold run is mature, not unripe."""
    s = D(2022, 10, 1)
    for first, expected in ((D(2023, 7, 31), D(2023, 8, 1)), (D(2023, 8, 1), D(2023, 8, 1)), (D(2023, 7, 20), None)):
        temps = constant(10.0, s, D(2023, 9, 30))
        for i in range(7 if first == D(2023, 7, 31) else 6):
            temps[(first + i * DAY).isoformat()] = 4.0
        assert ww._second_winter(temps, s, D(2023, 9, 1), None) == expected
        assert ww._second_winter(temps, s, D(2023, 8, 5), None) is None  # five days known
        # ripe on the sixth cold day: 'after_maturity' was already the answer, so it stays; one day later is unripe
        assert expected is None or ww._second_winter(temps, s, D(2023, 9, 1), expected + 5 * DAY) is None
        assert ww._second_winter(temps, s, D(2023, 9, 1), D(2023, 8, 8)) == expected
    r = cold(request("2023-08-20", first="2023-08-01", initial_kind="unknown"), D(2023, 8, 2), 10, 2.0)
    assert planner.plan(r)["reasonCode"] == "after_maturity"
    # with a recorded flowering date the same rule holds
    r = request("2023-08-20", first="2023-08-01", initial_kind="unknown", wheat={"flowering_date": "2023-07-25"})
    assert planner.plan(cold(r, D(2023, 8, 2), 10, 2.0))["reasonCode"] == "did_not_ripen"


def test_winter_without_a_rest_keeps_the_history():
    """R3: Batken 2023/24 has no six cold days in a row before February; the balance restarted on 1 January anyway."""
    for today in ("2024-01-03", "2024-01-12"):
        out = planner.plan(extreme("Batken", today, "2023-12-15", initial_date="2023-12-15"))
        assert out["status"] == "ok" and out["window"]["start"] == "2023-12-15"
        assert out["phenology"]["dormancyStart"] is None and "autumn_kc_assumes_frozen_soil" in out["flags"]
    # a normal winter still restarts at spring growth
    assert planner.plan(request("2023-05-05", initial_kind="unknown"))["window"]["start"] == "2023-03-02"
    assert "autumn_kc_assumes_frozen_soil" not in planner.plan(request("2023-05-05"))["flags"]


def test_cold_week_late_in_spring_is_not_reported_as_dormancy():
    s, dev = D(2023, 10, 1), ww.Development()
    temps = constant(8.0, s, D(2024, 5, 31))
    for i in range(6):
        temps[(D(2024, 5, 1) + i * DAY).isoformat()] = 4.0
    dev.days = {D(2024, 5, 1): ww.DayStage(0.8, 0.8, 0.0)}
    assert ww._winter(temps, s, D(2024, 1, 1), D(2024, 5, 20), dev) == (None, D(2024, 1, 1), D(2024, 1, 1))


def test_frost_in_the_forecast_is_flagged():  # R4
    r = request("2023-05-05")
    assert "freezing_days_in_projection" not in planner.plan(r)["flags"]
    r.winter_wheat.temperature["2023-05-09"] = -2.0
    assert "freezing_days_in_projection" in planner.plan(r)["flags"]
    assert "freezing_days_after_spring_growth" not in planner.plan(r)["flags"]


@pytest.mark.parametrize("value", ["0", "true", "yes", "2", " 1", ""])
def test_only_the_value_1_switches_the_feature_on(monkeypatch, value):  # R5
    from app.main import app
    c, url = TestClient(app), "/api/v1/fields/analysis"
    monkeypatch.setenv("DALA_EXPERIMENTAL_WINTER_WHEAT", value)
    assert c.get(f"{url}/status").json()["experimentalWinterWheat"] is False
    assert c.post(f"{url}/water-balance", json=body()).json()["detail"]["code"] == "feature_disabled"


def test_sowing_depth_reaches_the_model(monkeypatch):  # R5
    from app.main import app
    monkeypatch.setenv("DALA_EXPERIMENTAL_WINTER_WHEAT", "1")
    em = []
    for depth in (10, 120):
        b = body()
        b["winterWheat"]["sowingDepthMm"] = depth
        em.append(TestClient(app).post("/api/v1/fields/analysis/water-balance", json=b).json()["phenology"]["sets"]["central"]["emergence"])
    assert em[0] < em[1]


def test_crop_constants_used_by_the_balance():
    """R5. By hand: p 0.55 (FAO-56 Table 22; eq. on p. 162: p + 0.04 (5 - ETc)), height 1 m (Table 12) in eq. 62."""
    r = request("2023-06-05", initial_date="2023-06-01", kc_climate_adjust=True)
    r.weather = [planner.WeatherInput(w.date, w.kind, w.et0, w.rain, w.snow_we, 4.0, 25.0) for w in r.weather]
    x = rows(planner.plan(r))[0]
    kc = 1.15 + (0.04 * 2 + 0.004 * 20) * (1 / 3) ** 0.3
    assert x["kc"] == pytest.approx(kc, abs=1e-9)
    assert x["raw"] / x["taw"] == pytest.approx(0.55 + 0.04 * (5 - kc * 4.0), abs=1e-9)


def test_late_sowing_counts_kc_from_emergence():
    """R5: emergence after spring growth: Kc = 0.4 + 0.75 DVS."""
    c, _ = case("Chuy", "2022-10-01")
    r = request("2023-05-20", first="2023-04-01", initial_kind="unknown")
    r.planting_date = "2022-12-20"
    r.winter_wheat.temperature = {k: v for k, v in r.winter_wheat.temperature.items() if k >= "2022-12-20"}
    out = planner.plan(r)
    ph = out["phenology"]["sets"]["central"]
    assert ph["emergence"] > out["phenology"]["regrowthStart"] and 0 < ph["dvsToday"] < 1
    assert rows(out, state="wet")[0]["kc"] == pytest.approx(0.4 + 0.75 * ph["dvsToday"], abs=1e-9)


def test_flowering_without_a_new_warm_run_dates_spring_growth_on_flowering():
    """R5, SYNTHETIC: a cold week returns the crop to its rest, then every sixth day is exactly 5 C."""
    r = request("2023-06-20", first="2023-04-01", initial_kind="unknown")
    for i in range((D(2023, 6, 27) - D(2023, 4, 5)).days + 1):
        r.winter_wheat.temperature[(D(2023, 4, 5) + i * DAY).isoformat()] = 4.0 if i < 6 else (5.0 if i % 6 == 5 else 22.0)
    out = planner.plan(r)
    ph = out["phenology"]
    assert ph["regrowthStart"] == ph["sets"]["central"]["flowering"] == out["window"]["start"] < "2023-06-20"


def test_sensitivity_and_text_use_the_same_subsoil_as_the_scenario():  # R5
    r = request("2023-05-15", initial_kind="unknown")
    out = planner.plan(r)
    st = out["initialStates"]["intermediate"]
    last = st["branches"]["no_additional_irrigation"]["rows"][-1]
    s = planner.sensitivity(r, st["initialDepletionMm"], st["initialDate"])
    assert s["ranked"][0]["baseRatio"] == pytest.approx(last["d_end"] / last["raw"], abs=1e-12)
    assert out["assumptions"]["subsoilAtFieldCapacityWhenRootsGrow"] is False
    assert planner.plan(request("2023-05-15"))["assumptions"]["subsoilAtFieldCapacityWhenRootsGrow"] is True


def test_pilot_evaluation_uses_the_same_start_as_the_planner():
    """R6: an unlogged watering between the two starts excluded a reading for no reason."""
    from app.evaluation.dataset import replay_start
    b = body(initialKind="unknown", initialDate=None, initialDepletionMm=None)
    b["weather"] = [w for w in b["weather"] if w["date"] >= "2023-02-19"]
    assert replay_start(b) == D(2023, 3, 2) == D.fromisoformat(planner.plan(request("2023-05-05", initial_kind="unknown"))["window"]["start"])
    del b["winterWheat"]["temperature"][5]  # cannot be told: the earlier bound excludes more readings, never fewer
    assert replay_start(b) == D(2023, 2, 19)
    del b["winterWheat"]
    assert replay_start(b) == D(2023, 2, 19)


def test_autumn_flag_until_emergence():
    """Pre-check of ba69cf3, L2. SYNTHETIC 6 C: spring growth is dated 1 January, emergence comes later, Kc is still 0.4."""
    r = request("2023-05-05", initial_kind="unknown")
    r.planting_date, r.today = "2022-12-26", "2023-01-10"
    r.winter_wheat.temperature = constant(6.0, D(2022, 12, 26), D(2023, 1, 17))
    r.weather = [planner.WeatherInput((D(2023, 1, 5) + i * DAY).isoformat(), "model_past", 1.0, 0.0, 0.0, 2.0, 45.0) for i in range(13)]
    out = planner.plan(r)
    assert out["phenology"]["regrowthStart"] == "2023-01-01" and out["initialStates"]["wet"]["replay"][0]["kc"] == 0.4
    assert "autumn_kc_assumes_frozen_soil" in out["flags"]
