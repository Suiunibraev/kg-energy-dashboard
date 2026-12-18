"""Regression tests for the second independent review (Dec 2026, PR #11 head 44f045d / main aec9887).

Each test names the reviewer case it covers. Synthetic control: maize planted 2025-05-01, today
2025-07-20, 2 ha, one layer 0-2 m (FC 0.30, WP 0.15), 30 mm depletion at the start of 2025-07-18,
ET0 5 mm/day, no rain, 2025-07-18..27. Under the v2 time convention the current state is the start of
today (after 2 complete days: 30 + 2 x 6 = 42 mm with Kc_mid 1.20) and the projection is today + 7 days.
"""

import copy
import math

import pytest

from app.fieldanalysis import planner
from app.fieldanalysis.fao56 import InputError
from app.fieldanalysis.planner import PlanRequest, WeatherInput
from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, depletion_from_theta, simulate, taw_mm

DATES = [f"2025-07-{d:02d}" for d in range(18, 28)]


def control(**kw) -> PlanRequest:
    wx = [WeatherInput(d, "model_past" if d < "2025-07-20" else ("today_partial" if d == "2025-07-20" else "forecast"), 5.0, 0.0) for d in DATES]
    base = dict(crop="maize", planting_date="2025-05-01", today="2025-07-20", weather=wx, layers=[SoilLayer(0.0, 2.0, 0.30, 0.15)],
                area_ha=2.0, initial_kind="depletion", initial_date="2025-07-18", initial_depletion_mm=30.0, kc_climate_adjust=False)
    base.update(kw)
    return PlanRequest(**base)


def cur(out, name="recorded"):
    return out["initialStates"][name]["currentDepletionMm"]


def test_control_hand_value():
    out = planner.plan(control())
    assert out["status"] == "ok" and out["singlePrescriptionAllowed"] is True
    st = out["initialStates"]["recorded"]
    assert [r["date"] for r in st["replay"]] == ["2025-07-18", "2025-07-19"]
    assert cur(out) == pytest.approx(30 + 2 * 1.2 * 5)  # Kc_mid 1.20 (DAP 78 is mid-season for maize)
    rows = st["branches"]["no_additional_irrigation"]["rows"]
    assert [r["date"] for r in rows][0] == "2025-07-20" and len(rows) == 8 and rows[0]["kind"] == "today_partial"


@pytest.mark.parametrize("how", ["null_rain", "null_et0", "remove"])
@pytest.mark.parametrize("idx", [0, 1])
def test_history_gap_withholds_current_state(how, idx):
    """Reviewer A1/A2: a missing or null day before today must stop the replay, expose the gap and
    withhold the current state and every dependent recommendation."""
    r = control()
    if how == "remove":
        r.weather = [w for i, w in enumerate(r.weather) if i != idx]
    else:
        setattr(r.weather[idx], "rain" if how == "null_rain" else "et0", None)
    out = planner.plan(r)
    assert out["status"] == "incomplete_history"
    assert out["quality"]["firstMissingHistoryDate"] == DATES[idx]
    st = out["initialStates"]["recorded"]
    assert st["currentDepletionMm"] is None and st["branches"] == {}
    assert out["singlePrescriptionAllowed"] is False and out["quality"]["recommendationWithheld"] is True


@pytest.mark.parametrize("pos", range(2, 10))
def test_projection_gap_at_every_position(pos):
    """Reviewer A3: a null forecast day reports coverage, the missing date and no feasibility."""
    r = control()
    r.weather[pos].et0 = None
    out = planner.plan(r)
    q = out["quality"]
    assert out["status"] == "partial_projection"
    assert q["missingProjectionDates"] == [DATES[pos]] and q["projectionDaysCovered"] == pos - 2 and q["projectionDaysExpected"] == 8
    br = out["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]
    assert br["feasibleWithoutStress"] is None and out["singlePrescriptionAllowed"] is False


def test_projection_too_short_is_partial():
    r = control()
    r.weather = r.weather[:-1]  # ends July 26: only 6 future days after today
    out = planner.plan(r)
    assert out["status"] == "partial_projection" and out["quality"]["missingProjectionDates"] == ["2025-07-27"]


@pytest.mark.parametrize("attr,past,future", [("u2", 1.2, 5.0), ("rh_min", 35.0, 80.0)])
def test_future_weather_cannot_rewrite_current_state(attr, past, future):
    """Reviewer A4: forecast wind/humidity must not change the replay or the current state."""
    def mk(fut):
        r = control(kc_climate_adjust=True)
        for w in r.weather:
            w.u2, w.rh_min = 1.2, 35.0
            setattr(w, attr, fut if w.date >= r.today else past)
        return planner.plan(r)
    a, b = mk(past), mk(future)
    assert cur(a) == cur(b)
    ra, rb = a["initialStates"]["recorded"]["replay"], b["initialStates"]["recorded"]["replay"]
    assert [x["kc"] for x in ra] == [x["kc"] for x in rb]
    fa = a["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["rows"]
    fb = b["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["rows"]
    assert fa[-1]["kc"] != fb[-1]["kc"]  # the forecast days themselves do use forecast climate


def test_adding_future_rows_never_changes_history():
    a = planner.plan(control())
    r = control()
    r.weather.append(WeatherInput("2025-07-28", "forecast", 9.0, 0.0, 0.0, 6.0, 20.0))
    b = planner.plan(r)
    assert cur(a) == cur(b) and a["initialStates"]["recorded"]["replay"] == b["initialStates"]["recorded"]["replay"]


@pytest.mark.parametrize("init_date", ["2025-07-18", "2025-07-19", "2025-07-20"])
def test_earlier_irrelevant_rows_do_not_matter(init_date):
    """Rows before the observation date are discarded before any calculation (incl. Kc climate)."""
    r1 = control(initial_date=init_date, kc_climate_adjust=True)
    for w in r1.weather:
        w.u2, w.rh_min = 2.0, 40.0
    r2 = copy.deepcopy(r1)
    r2.weather = [WeatherInput(f"2025-07-{d:02d}", "model_past", 9.0, 30.0, 0.0, 6.0, 15.0) for d in range(1, 18)] + r2.weather
    a, b = planner.plan(r1), planner.plan(r2)
    assert cur(a) == cur(b)


def test_future_initial_date_rejected_and_today_allowed():
    with pytest.raises(InputError) as e:
        planner.plan(control(initial_date="2025-07-22"))
    assert e.value.code == "initial_date_in_future"
    out = planner.plan(control(initial_date="2025-07-20"))
    assert out["initialStates"]["recorded"]["replay"] == [] and cur(out) == pytest.approx(30.0)


def test_initial_depletion_checked_against_taw_on_its_own_date():
    # TAW on July 18 (maize roots at their default maximum 1.35 m): 0.15 * 1.35 * 1000 = 202.5 mm
    out = planner.plan(control(initial_depletion_mm=202.5))
    assert out["initialStates"]["recorded"]["initialTawMm"] == pytest.approx(202.5)
    with pytest.raises(InputError):
        planner.plan(control(initial_depletion_mm=202.6))


def test_old_observation_without_weather_is_incomplete_not_silent():
    """Reviewer B6: an observation from May 1 with weather starting July 18 must not be bridged."""
    out = planner.plan(control(initial_date="2025-05-01", initial_depletion_mm=10.0))
    assert out["status"] == "incomplete_history" and out["quality"]["firstMissingHistoryDate"] == "2025-05-01"
    assert out["singlePrescriptionAllowed"] is False


def test_rotation_branch_events_reconcile_with_rows():
    """Reviewer A6: dated events, daily applied water and totals must agree."""
    out = planner.plan(control(initial_depletion_mm=140.0, rotation_dates=["2025-07-21"], efficiency=0.75, flow_l_s=15.0))
    for name, br in out["initialStates"]["recorded"]["branches"].items():
        rows_sum = sum(r["irrigation_net"] for r in br["rows"])
        assert sum(br["events"].values()) == pytest.approx(br["totals"]["additionalNetMm"])
        assert rows_sum == pytest.approx(br["totals"]["netIrrigationMm"]), name
    rot = out["initialStates"]["recorded"]["branches"]["refill_on_rotation_days"]
    assert set(rot["events"]) == {"2025-07-21"} and rot["totals"]["additionalNetMm"] > 0


@pytest.mark.parametrize("name", sorted(planner.RESERVED_BRANCHES))
def test_reserved_names_rejected(name):
    """Reviewer A7: the no-irrigation baseline must stay zero; built-in names are reserved."""
    with pytest.raises(InputError) as e:
        planner.plan(control(schedules={name: {"2025-07-21": 20.0}}))
    assert e.value.code == "reserved_schedule_name"
    base = planner.plan(control(schedules={"mine": {"2025-07-21": 20.0}}))
    assert base["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["totals"]["netIrrigationMm"] == 0.0


def test_rain_fed_contradictions_rejected():
    """Reviewer A8."""
    for kw in ({"schedules": {"mine": {"2025-07-21": 20.0}}}, {"irrigation_log": {"2025-07-19": 10.0}}):
        with pytest.raises(InputError) as e:
            planner.plan(control(rain_fed=True, **kw))
        assert e.value.code == "rain_fed_conflict"
    out = planner.plan(control(rain_fed=True))
    assert set(out["initialStates"]["recorded"]["branches"]) == {"no_additional_irrigation"}
    assert out["singlePrescriptionAllowed"] is False


def test_sensitivity_never_breaks_and_respects_variant_capacity():
    """Reviewer B1: optional sensitivity must not fail a valid base result; impossible variants are skipped."""
    out = planner.plan(control(initial_depletion_mm=165.0))
    s = planner.sensitivity(control(initial_depletion_mm=165.0), 165.0, out["window"]["start"])
    assert s["status"] in ("ok", "partial") and s["ranked"]
    assert any(x["input"].startswith("maximum root depth") and x["side"] == "low" for x in s["skipped"])


def test_layer_overlap_gap_and_duplicate_rejected():
    """Reviewer B2."""
    cases = {
        "soil_profile_overlap": [SoilLayer(0, 0.5, 0.3, 0.15), SoilLayer(0.3, 2.0, 0.3, 0.15)],
        "soil_profile_gap": [SoilLayer(0, 0.5, 0.3, 0.15), SoilLayer(1.0, 2.0, 0.3, 0.15)],
    }
    for code, layers in cases.items():
        with pytest.raises(InputError) as e:
            taw_mm(layers, 1.5)
        assert e.value.code == code
    with pytest.raises(InputError):
        taw_mm([SoilLayer(0, 0.5, 0.3, 0.15), SoilLayer(0, 0.5, 0.3, 0.15), SoilLayer(0.5, 2, 0.3, 0.15)], 1.5)
    with pytest.raises(InputError):
        taw_mm([SoilLayer(0.1, 2.0, 0.3, 0.15)], 1.5)


def test_layer_splitting_is_invariant():
    one = taw_mm([SoilLayer(0, 2.0, 0.3, 0.15)], 1.37)
    split = taw_mm([SoilLayer(0, 0.37, 0.3, 0.15), SoilLayer(0.37, 1.1, 0.3, 0.15), SoilLayer(1.1, 2.0, 0.3, 0.15)], 1.37)
    assert one == pytest.approx(split, abs=1e-9)


A = SoilLayer(0.0, 0.5, 0.30, 0.15)
B = SoilLayer(0.5, 2.0, 0.35, 0.10)


def test_theta_pairs_follow_their_layers():
    """Reviewer B3: hand calculation at 1.35 m: (0.30-0.25)*0.5 + (0.35-0.20)*0.85 = 0.1525 m = 152.5 mm."""
    a, _ = depletion_from_theta([A, B], 1.35, [0.25, 0.20])
    b, _ = depletion_from_theta([B, A], 1.35, [0.20, 0.25])
    assert a == pytest.approx(152.5) and b == pytest.approx(152.5)


def test_root_growth_across_layer_boundary():
    """Reviewer B4: 0.4 -> 0.6 m with dry subsoil: 0.1 m of A (0.15) + 0.1 m of B (0.25) = 40 mm."""
    rows = simulate([DayInput("d", 0.0, 0.0, kc=1.0, zr_m=0.6, p=0.5)], BalanceParams([A, B], subsoil_depletion_fraction=1.0), 0.0, 0.4)
    assert rows[0].root_growth_term == pytest.approx(40.0) and abs(rows[0].residual) < 1e-9


def test_theta_below_wilting_point_rejected_not_clipped():
    """Reviewer B5."""
    with pytest.raises(InputError) as e:
        planner.plan(control(initial_kind="theta", initial_theta=[0.05], initial_depletion_mm=None))
    assert e.value.code == "theta_below_wilting_point"
    with pytest.raises(InputError):
        simulate([DayInput("d", 1.0, 0.0, kc=1.0, zr_m=0.5, p=0.5)], BalanceParams([SoilLayer(0, 1, 0.3, 0.15)]), 80.0, 0.5)


def test_root_decrease_and_too_small_max_rejected():
    with pytest.raises(InputError) as e:
        simulate([DayInput("a", 1, 0, kc=1, zr_m=0.6, p=0.5), DayInput("b", 1, 0, kc=1, zr_m=0.5, p=0.5)],
                 BalanceParams([SoilLayer(0, 1, 0.3, 0.15)]), 0.0)
    assert e.value.code == "root_depth_decreased"
    with pytest.raises(InputError) as e:
        planner.plan(control(zr_max_m=0.1))
    assert e.value.code == "root_depth_max_too_small"


def test_schedule_domain_amounts_and_delivery_limits():
    """Reviewer B7."""
    with pytest.raises(InputError) as e:
        planner.plan(control(schedules={"late": {"2025-07-31": 20.0}}))
    assert e.value.code == "schedule_outside_horizon"
    for bad in (math.nan, -5.0, 0.0, 1e6):
        with pytest.raises(InputError):
            planner.plan(control(schedules={"x": {"2025-07-21": bad}}))
    out = planner.plan(control(schedules={"big": {"2025-07-21": 100.0}}, max_net_per_event_mm=10.0, rotation_dates=["2025-07-22"]))
    big = out["initialStates"]["recorded"]["branches"]["big"]
    assert big["deliveryFeasible"] is False
    assert {i["issue"] for i in big["deliveryIssues"]} == {"exceeds_max_net_per_event", "not_a_rotation_day"}
    slow = planner.plan(control(schedules={"slow": {"2025-07-21": 25.0}}, efficiency=0.8, flow_l_s=0.1))
    s = slow["initialStates"]["recorded"]["branches"]["slow"]
    assert s["deliveryFeasible"] is False and s["deliveryIssues"][0]["hours"] == pytest.approx(25 / 0.8 * 2 * 10 / 0.36, rel=1e-9)


def test_refill_benchmark_and_rain_aware_variant():
    """Reviewer B8: keep the greedy rule as a named benchmark; the rain-aware rule uses same-day rain
    and reports what happens if that rain does not come."""
    r = control(initial_depletion_mm=140.0)
    r.weather[2].rain = 40.0  # today
    br = planner.plan(r)["initialStates"]["recorded"]["branches"]
    g, a = br["refill_at_raw"], br["refill_at_raw_rain_aware"]
    assert g["kind"] == a["kind"] == "benchmark_rule"
    assert a["totals"]["additionalNetMm"] == pytest.approx(g["totals"]["additionalNetMm"] - 40.0)
    assert a["totals"]["endDepletionMm"] == pytest.approx(g["totals"]["endDepletionMm"])
    assert a["totals"]["deepPercolationMm"] < g["totals"]["deepPercolationMm"]
    assert a["ifForecastRainFails"]["endDepletionMm"] > a["totals"]["endDepletionMm"]


def test_area_scales_volume_not_depth():
    a = planner.plan(control(initial_depletion_mm=140.0, efficiency=0.75))
    b = planner.plan(control(initial_depletion_mm=140.0, efficiency=0.75, area_ha=4.0))
    ga = a["initialStates"]["recorded"]["branches"]["refill_at_raw"]["totals"]
    gb = b["initialStates"]["recorded"]["branches"]["refill_at_raw"]["totals"]
    assert ga["netIrrigationMm"] == gb["netIrrigationMm"] and gb["grossVolumeM3"] == pytest.approx(2 * ga["grossVolumeM3"])


def test_invalid_dates_and_duplicates():
    with pytest.raises(InputError) as e:
        planner.plan(control(today="2025-02-30"))
    assert e.value.code == "invalid_date"
    r = control()
    r.weather.append(WeatherInput("2025-07-19", "model_past", 5.0, 0.0))
    with pytest.raises(InputError) as e:
        planner.plan(r)
    assert e.value.code == "duplicate_date"
    r = control()
    r.weather[4].et0 = math.inf
    with pytest.raises(InputError):
        planner.plan(r)


def test_out_of_order_rows_give_same_result():
    a = planner.plan(control())
    r = control()
    r.weather = list(reversed(r.weather))
    assert planner.plan(r)["initialStates"] == a["initialStates"]


# --------------------------------------------------------------------------- through FastAPI

def body(**kw):
    b = {"crop": "maize", "plantingDate": "2025-05-01", "today": "2025-07-20", "areaHa": 2.0,
         "weather": [{"date": d, "kind": "forecast" if d > "2025-07-20" else "model_past", "et0": 5.0, "rain": 0.0} for d in DATES],
         "layers": [{"topM": 0, "bottomM": 2.0, "thetaFc": 0.30, "thetaWp": 0.15}],
         "initialKind": "depletion", "initialDate": "2025-07-18", "initialDepletionMm": 165.0, "kcClimateAdjust": False}
    b.update(kw)
    return b


@pytest.mark.parametrize("sens", [True, False])
def test_api_sensitivity_on_and_off_keeps_base(client, sens):
    r = client.post("/api/v1/fields/analysis/water-balance", json=body(sensitivity=sens))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "ok" and j["initialStates"]["recorded"]["currentDepletionMm"] is not None
    assert ("sensitivity" in j) is sens
    if sens:
        assert j["sensitivity"]["skipped"]


@pytest.mark.parametrize("override,code", [
    ({"layers": [{"topM": 0, "bottomM": 0.5, "thetaFc": 0.3, "thetaWp": 0.15}, {"topM": 0.3, "bottomM": 2, "thetaFc": 0.3, "thetaWp": 0.15}]}, "soil_profile_overlap"),
    ({"rainFed": True, "schedules": {"mine": {"2025-07-21": 20}}}, "rain_fed_conflict"),
    ({"schedules": {"no_additional_irrigation": {"2025-07-21": 20}}}, "reserved_schedule_name"),
    ({"initialDate": "2025-07-22"}, "initial_date_in_future"),
    ({"today": "2025-13-01"}, "invalid_date"),
])
def test_api_rejections(client, override, code):
    r = client.post("/api/v1/fields/analysis/water-balance", json=body(**override))
    assert r.status_code == 422 and r.json()["detail"]["code"] == code


def test_api_gap_is_reported_not_bridged(client):
    b = body()
    b["weather"] = [w for w in b["weather"] if w["date"] != "2025-07-19"]
    j = client.post("/api/v1/fields/analysis/water-balance", json=b).json()
    assert j["status"] == "incomplete_history" and j["singlePrescriptionAllowed"] is False
    assert j["sensitivity"]["status"] == "unavailable"


def test_implausible_soil_capacity_is_flagged_and_withholds_the_single_amount():
    """Boundary matrix finding (2026-12-18): θFC 0.150 / θWP 0.149 (a typing error) gave status ok,
    TAW ≈ 1–2 mm and daily refill amounts with no warning."""
    ok = planner.plan(control())
    assert ok["singlePrescriptionAllowed"] and "implausibly_low_water_holding_capacity" not in ok["flags"]
    bad = planner.plan(control(layers=[SoilLayer(0.0, 2.0, 0.150, 0.149)], initial_depletion_mm=0.5))
    assert "implausibly_low_water_holding_capacity" in bad["flags"]
    assert bad["singlePrescriptionAllowed"] is False
    assert "soil_capacity_implausible" in bad["quality"]["reasons"] and bad["quality"]["recommendationWithheld"]
    # A stony but real layer (0.03 m³/m³ after the gravel reduction) is not flagged.
    stony = planner.plan(control(layers=[SoilLayer(0.0, 2.0, 0.13, 0.10)], initial_depletion_mm=5.0))
    assert "implausibly_low_water_holding_capacity" not in stony["flags"]
    # A low-capacity layer below the maximum root depth does not matter.
    deep = planner.plan(control(layers=[SoilLayer(0.0, 1.8, 0.30, 0.15), SoilLayer(1.8, 2.0, 0.150, 0.149)]))
    assert "implausibly_low_water_holding_capacity" not in deep["flags"]
