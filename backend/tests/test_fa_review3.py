"""Morning review, 19 Dec 2026, findings 1 and 2 (PR #12).

1. Daily pumping limit per calendar date, shared with water already recorded that day.
2. Scheduled events outside the simulated days are reported, never silently dropped.

Synthetic, fictional field (same control as scripts/fieldanalysis/reviewer_cases.py). Each test failed on 520090b.
"""
import random

import pytest

from app.fieldanalysis import planner
from app.fieldanalysis.planner import PlanRequest, WeatherInput
from app.fieldanalysis.scheduler import SchedulerConfig, enumerate_all, optimise
from app.fieldanalysis.waterbalance import BalanceParams, DayInput, SoilLayer, simulate

DATES = [f"2025-07-{d:02d}" for d in range(18, 28)]


def control(**kw) -> PlanRequest:
    wx = [WeatherInput(d, "model_past" if d < "2025-07-21" else "forecast", 5.0, 0.0) for d in DATES]
    base = dict(crop="maize", planting_date="2025-05-01", today="2025-07-20", weather=wx, layers=[SoilLayer(0.0, 2.0, 0.30, 0.15)],
                area_ha=2.0, initial_kind="depletion", initial_date="2025-07-18", initial_depletion_mm=30.0, kc_climate_adjust=False)
    base.update(kw)
    return PlanRequest(**base)


def pump(**kw):
    return control(area_ha=2.0, efficiency=0.8, flow_l_s=10.0, irrigation_log={"2025-07-20": 25.0}, **kw)


def br(out, name="your_plan", state="recorded"):
    return out["initialStates"][state]["branches"][name]


# Independent capacity arithmetic, written out by hand (does not call day_cap or daily_net_capacity_mm):
# one supply at 10 L/s = 36 m3/h; 24 h = 864 m3 gross; x 0.8 = 691.2 m3 net; / (2 ha x 10 m3 per mm-ha) = 34.56 mm.
CAP_MM = 24 * 36 * 0.8 / (2 * 10)


def hours_by_hand(net_mm):
    return net_mm / 0.8 * 2 * 10 / 36.0


def test_hand_capacity_is_34_56_mm():
    assert CAP_MM == pytest.approx(34.56)
    assert hours_by_hand(34.56) == pytest.approx(24.0)


def test_reviewer_case_same_day_total_is_checked():
    out = planner.plan(pump(schedules={"your_plan": {"2025-07-20": 25.0}}))
    b = br(out)
    assert b["deliveryFeasible"] is False
    (issue,) = b["deliveryIssues"]
    assert issue["issue"] == "pump_hours_exceed_one_day" and issue["date"] == "2025-07-20"
    assert issue["hours"] == pytest.approx(hours_by_hand(50.0))
    assert issue["remainingNetMm"] == pytest.approx(9.56)
    assert "daily_pump_hours" in b["deliveryChecks"]
    assert b["deliveryAssumptions"] == ["recorded_water_same_supply"]


@pytest.mark.parametrize("extra,fits", [(9.55, True), (9.56, True), (9.57, False), (25.0, False)])
def test_boundary_after_25_mm_recorded(extra, fits):
    b = br(planner.plan(pump(schedules={"your_plan": {"2025-07-20": extra}})))
    assert b["deliveryFeasible"] is fits
    row = b["deliveryByDate"][0]
    assert row["recordedNetMm"] == 25.0 and row["additionalNetMm"] == extra
    assert row["pumpHours"] == pytest.approx(hours_by_hand(25.0 + extra))
    assert row["fits"] is fits


def test_separate_day_gets_a_fresh_allowance():
    b = br(planner.plan(pump(schedules={"your_plan": {"2025-07-21": 25.0}})))
    assert b["deliveryFeasible"] is True
    assert b["deliveryByDate"][0]["recordedNetMm"] == 0.0
    assert b["deliveryAssumptions"] == []


def test_multi_day_total_above_24_hours_is_feasible_per_day():
    b = br(planner.plan(pump(schedules={"your_plan": {"2025-07-21": 30.0, "2025-07-22": 30.0}})))
    assert b["totals"]["additional"]["pumpHours"] == pytest.approx(hours_by_hand(60.0))
    assert b["totals"]["additional"]["pumpHours"] > 24
    assert b["deliveryFeasible"] is True
    assert [r["fits"] for r in b["deliveryByDate"]] == [True, True]


def test_already_exhausted_day():
    out = planner.plan(control(efficiency=0.8, flow_l_s=10.0, irrigation_log={"2025-07-20": CAP_MM},
                               schedules={"your_plan": {"2025-07-20": 0.01}}))
    b = br(out)
    assert b["deliveryFeasible"] is False
    assert b["deliveryIssues"][0]["remainingNetMm"] == pytest.approx(0.0, abs=1e-9)
    # generated schedules never add water on an exhausted day
    for name in ("refill_at_raw", "refill_at_raw_rain_aware"):
        assert "2025-07-20" not in br(out, name)["events"]


def test_per_event_limit_is_separate_from_daily_limit():
    # 20 mm event under a 20 mm per-event cap fits the event rule; 25 + 20 = 45 mm exceeds the day.
    b = br(planner.plan(pump(max_net_per_event_mm=20.0, schedules={"your_plan": {"2025-07-20": 20.0}})))
    kinds = {i["issue"] for i in b["deliveryIssues"]}
    assert kinds == {"pump_hours_exceed_one_day"}
    # the recorded 25 mm does not count against the per-event cap of the new event
    b = br(planner.plan(pump(max_net_per_event_mm=20.0, schedules={"your_plan": {"2025-07-20": 5.0}})))
    assert b["deliveryFeasible"] is True


def test_missing_flow_means_daily_check_not_done():
    b = br(planner.plan(control(efficiency=0.8, irrigation_log={"2025-07-20": 25.0}, schedules={"your_plan": {"2025-07-20": 200.0}})))
    assert b["deliveryFeasible"] is None and b["deliveryChecks"] == [] and b["deliveryByDate"] == []
    b = br(planner.plan(control(efficiency=0.8, max_net_per_event_mm=300.0, schedules={"your_plan": {"2025-07-20": 200.0}})))
    assert b["deliveryFeasible"] is True and b["deliveryChecks"] == ["per_event_limit"]


def test_applied_additional_and_total_are_distinct():
    out = planner.plan(pump(schedules={"your_plan": {"2025-07-21": 5.0}}))
    base = br(out, "no_additional_irrigation")["totals"]
    assert base["additional"] == {"netMm": 0.0, "grossMm": 0.0, "volumeM3": 0.0, "pumpHours": 0.0}
    assert base["recordedToday"]["volumeM3"] == pytest.approx(625.0)
    assert base["total"]["volumeM3"] == pytest.approx(625.0)
    t = br(out)["totals"]
    assert t["additional"]["volumeM3"] == pytest.approx(5 / 0.8 * 2 * 10)
    assert t["total"]["netMm"] == pytest.approx(t["additional"]["netMm"] + t["recordedToday"]["netMm"])


def test_generated_schedules_respect_the_daily_limit():
    # dry start and a small pump: the refill rule wants more than the pump can give
    out = planner.plan(control(efficiency=0.8, flow_l_s=2.0, initial_depletion_mm=120.0, irrigation_log={"2025-07-20": 3.0}))
    cap = 24 * 3.6 * 2.0 * 0.8 / 20
    for name in ("refill_at_raw", "refill_at_raw_rain_aware"):
        b = br(out, name)
        for d, v in b["events"].items():
            rec = 3.0 if d == "2025-07-20" else 0.0
            assert rec + v <= cap + 1e-9
        assert b["deliveryFeasible"] is True


def _days(n, et0, rec_today, zr=0.6):
    return [DayInput(date=f"2025-07-{20 + i:02d}", et0=et0, rain=0.0, irrigation_net=rec_today if i == 0 else 0.0, kc=1.1, zr_m=zr, p=0.5,
                     kind="forecast") for i in range(n)]


@pytest.mark.parametrize("seed", range(40))
def test_optimizer_matches_brute_force_with_recorded_water_today(seed):
    rng = random.Random(1000 + seed)
    flow = rng.choice([1.0, 2.0, 3.0])
    rec = rng.choice([0.0, 5.0, 10.0, 20.0])
    ds = _days(rng.choice([3, 4]), rng.uniform(4, 8), rec)
    params = BalanceParams([SoilLayer(0.0, 2.0, 0.30, 0.15)])
    d0 = rng.uniform(20, 50)
    cfg = SchedulerConfig(step_mm=5.0, efficiency=0.8, flow_l_s=flow, area_ha=1.0, max_net_per_event_mm=40.0)
    res = optimise(ds, params, d0, 0.6, cfg)
    brute = enumerate_all(ds, params, d0, 0.6, cfg)
    if brute is None:
        assert res["status"] == "infeasible"
        return
    assert res["status"] == "optimal_on_grid" and res["netMm"] == pytest.approx(brute, abs=1e-9)
    for d in ds:  # independent per-date hours: (recorded + additional) / eff * area * 10 / (3.6 * flow)
        add = res["events"].get(d.date, 0.0)
        if add > 0:  # a recorded watering alone may exceed one pump-day (another supply); nothing is added then
            assert (d.irrigation_net + add) / 0.8 * 1.0 * 10 / (3.6 * flow) <= 24 + 1e-9


def test_planner_optimizer_uses_what_is_left_today():
    out = planner.plan(control(efficiency=0.8, flow_l_s=10.0, irrigation_log={"2025-07-20": CAP_MM}, initial_depletion_mm=60.0,
                               experimental_optimizer=True))
    st = out["initialStates"]["recorded"]
    if st["optimizer"]["status"] == "optimal_on_grid":
        assert "2025-07-20" not in st["branches"]["optimized"]["events"]
        assert st["branches"]["optimized"]["deliveryFeasible"] is True


# ------------------------------------------------------------------ finding 2: events outside the simulated days

def season(**kw):  # season ends 2025-07-22 (planting 2025-02-23, maize 150 days)
    return control(planting_date="2025-02-23", **kw)


def test_reviewer_case_event_after_season_is_reported():
    out = planner.plan(season(schedules={"your_plan": {"2025-07-26": 20.0}}))
    assert out["window"]["seasonEnd"] == "2025-07-22"
    b = br(out)
    assert b["events"] == {}
    assert b["excludedEvents"] == [{"date": "2025-07-26", "netMm": 20.0, "reason": "after_season_end", "seasonEnd": "2025-07-22"}]
    assert b["comparisonComplete"] is False
    assert out["singlePrescriptionAllowed"] is False
    assert "scheduled_events_not_simulated" in out["quality"]["reasons"]
    assert b["rows"][-1]["date"] == "2025-07-22"  # never simulated beyond the season


def test_last_valid_day_and_next_day():
    b = br(planner.plan(season(schedules={"your_plan": {"2025-07-22": 10.0}})))
    assert b["events"] == {"2025-07-22": 10.0} and b["excludedEvents"] == [] and b["comparisonComplete"] is True
    out = planner.plan(season(schedules={"your_plan": {"2025-07-23": 10.0}}))
    assert [e["date"] for e in br(out)["excludedEvents"]] == ["2025-07-23"]


def test_mixed_valid_and_excluded():
    out = planner.plan(season(schedules={"your_plan": {"2025-07-21": 10.0, "2025-07-24": 15.0}}))
    b = br(out)
    assert b["events"] == {"2025-07-21": 10.0}
    assert [(e["date"], e["netMm"]) for e in b["excludedEvents"]] == [("2025-07-24", 15.0)]
    assert b["totals"]["additionalNetMm"] == 10.0
    # every submitted event is accounted for
    assert set(b["events"]) | {e["date"] for e in b["excludedEvents"]} == {"2025-07-21", "2025-07-24"}


def test_missing_weather_excludes_with_its_own_reason():
    r = control(schedules={"your_plan": {"2025-07-21": 10.0, "2025-07-25": 10.0}})
    r.weather = [w for w in r.weather if w.date != "2025-07-23"]
    out = planner.plan(r)
    b = br(out)
    assert b["events"] == {"2025-07-21": 10.0}
    assert b["excludedEvents"] == [{"date": "2025-07-25", "netMm": 10.0, "reason": "no_weather_for_date"}]
    assert out["singlePrescriptionAllowed"] is False


def test_genuinely_empty_schedule():
    out = planner.plan(control(schedules={"your_plan": {}}))
    b = br(out)
    assert b["events"] == {} and b["excludedEvents"] == [] and b["comparisonComplete"] is True
    assert out["singlePrescriptionAllowed"] is True
    assert "scheduled_events_not_simulated" not in out["quality"]["reasons"]
