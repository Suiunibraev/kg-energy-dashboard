"""Phase 7 evaluation pipeline: target, leakage rules, splits, baselines, metrics, synthetic recovery."""
from __future__ import annotations

import math
import tempfile
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean

import pytest

from app.evaluation import synthetic
from app.evaluation.dataset import TZ, Pair, audit_dataset, build_pairs, compare_date_for, fractional_depletion, layer_at
from app.evaluation.metrics import evaluate_models, scores
from app.evaluation.models import Climatology, FaoSnapshot, Persistence, ResidualInterval, quantile
from app.evaluation.pipeline import evaluate
from app.evaluation.splits import check_integrity, location_splits, open_final_once, temporal_split

LAYERS = [{"topM": 0, "bottomM": 0.3, "thetaFc": 0.32, "thetaWp": 0.15}, {"topM": 0.3, "bottomM": 1.5, "thetaFc": 0.30, "thetaWp": 0.14}]


def t(d: int, h: int = 9) -> datetime:
    return datetime(2026, 6, 1, h, tzinfo=TZ) + timedelta(days=d)


def snap(sid="S-1", fid="F-1", issued=None, days=range(0, 8), d0=t(0)):
    issued = issued or d0
    pred = {(issued.date() + timedelta(days=k)).isoformat(): 30.0 + 5 * k for k in days}
    return {"snapshot_id": sid, "field_id": fid, "issued_at": issued, "inputs": {"layers": LAYERS}, "synthetic": False,
            "predicted_depletion_mm": pred, "predicted_taw_mm": {k: 160.0 for k in pred}}


def obs(oid, at, theta, fid="F-1", entered=None, cal="gravimetric_site", depth=40):
    return {"observation_id": oid, "field_id": fid, "obs_kind": "soil_moisture", "observed_at": at.isoformat(),
            "entered_at": (entered or at + timedelta(hours=1)).isoformat(), "value": theta, "depth_cm": depth,
            "calibration": {"method": cal}, "synthetic": False, "corrected": False}


def test_target_equals_theta_times_root_depth_for_uniform_profile():
    lay = {"topM": 0, "bottomM": 2, "thetaFc": 0.30, "thetaWp": 0.14}
    zr, theta = 0.8, 0.25
    taw = (0.30 - 0.14) * zr * 1000
    assert fractional_depletion(theta, lay) * taw == pytest.approx((0.30 - theta) * zr * 1000)
    assert layer_at(LAYERS, 0.4)["thetaFc"] == 0.30 and layer_at(LAYERS, 0.1)["thetaFc"] == 0.32
    with pytest.raises(ValueError):
        layer_at(LAYERS, 1.6)


def test_compare_date_morning_reading_is_previous_day():
    assert compare_date_for(datetime(2026, 6, 5, 11, 59, tzinfo=TZ)) == date(2026, 6, 4)
    assert compare_date_for(datetime(2026, 6, 5, 12, 0, tzinfo=TZ)) == date(2026, 6, 5)
    # an observation written in UTC is converted to Bishkek time first (05:00 UTC = 11:00 +06)
    assert compare_date_for(datetime.fromisoformat("2026-06-05T05:00:00+00:00")) == date(2026, 6, 4)


def test_pairs_only_after_issue_and_leads_1_to_7():
    s = snap()
    o = [obs("O-A", t(0, 8), 0.25), obs("O-B", t(0, 15), 0.25), obs("O-C", t(1, 8), 0.25), obs("O-D", t(3, 15), 0.24), obs("O-E", t(8, 8), 0.2), obs("O-F", t(9, 15), 0.2)]
    pairs, skipped = build_pairs([s], o)
    got = {p.observation_id: p.lead_days for p in pairs}
    assert got == {"O-D": 3, "O-E": 7}  # O-A before issue; O-B and O-C compare with today (lead 0); O-F lead 9
    assert skipped == {"lead_0_same_day": 2}
    d = next(p for p in pairs if p.observation_id == "O-D")
    assert d.obs_mm == pytest.approx((0.30 - 0.24) / 0.16 * 160) and d.fao_mm == 45.0


def test_persistence_uses_only_readings_known_at_issue():
    s = snap()
    late_entered = obs("O-X", t(-1, 8), 0.20, entered=t(0, 10))  # observed before issue, written after
    known = obs("O-K", t(-2, 8), 0.28)
    out = obs("O-Z", t(2, 15), 0.26)
    pairs, _ = build_pairs([s], [late_entered, known, out])
    (p,) = [p for p in pairs if p.observation_id == "O-Z"]
    assert p.persistence_mm == pytest.approx((0.30 - 0.28) / 0.16 * 160)  # O-K, not the late-entered O-X


def test_uncalibrated_excluded_unless_asked():
    s = snap()
    o = [obs("O-U", t(2, 15), 0.26, cal="none")]
    assert build_pairs([s], o)[0] == []
    assert len(build_pairs([s], o, include_uncalibrated=True)[0]) == 1


def _pairs(n_days=40, fields=("F-1", "F-2", "F-3")):
    snaps, observations = [], []
    for f in fields:
        for d in range(0, n_days, 3):
            snaps.append(snap(sid=f"S-{f}-{d}", fid=f, d0=t(d)))
        for d in range(0, n_days + 8, 2):
            observations.append(obs(f"O-{f}-{d}", t(d, 15), 0.30 - 0.002 * (d % 10), fid=f))
    return build_pairs(snaps, observations)[0]


def test_temporal_split_purges_straddlers_and_seals_final():
    pairs = _pairs()
    te, fs = t(15, 0), t(30, 0)
    s = temporal_split(pairs, te, fs)
    assert s.final is None and "sealed" in s.notes[0]
    assert s.purged > 0
    assert check_integrity(s) == []
    assert all(p.outcome_at < te for p in s.train)
    assert all(te <= p.issued_at and p.outcome_at < fs for p in s.test)
    opened = temporal_split(pairs, te, fs, open_final=True)
    assert opened.final and all(p.issued_at >= fs for p in opened.final)
    assert len(opened.train) + len(opened.test) + len(opened.final) + opened.purged == len(pairs)


def test_location_splits_hold_out_whole_field():
    pairs = _pairs()
    for s in location_splits(pairs, t(15, 0), t(30, 0)):
        assert check_integrity(s) == []
        assert s.test and {p.field_id for p in s.test} == {s.held_out_field}
        assert s.held_out_field not in {p.field_id for p in s.train}


def test_integrity_check_catches_leaks():
    pairs = _pairs()
    s = temporal_split(pairs, t(15, 0), t(30, 0))
    leak = replace(s, train=s.train + [s.test[0]])
    assert any("both train and test" in m or "not before" in m for m in check_integrity(leak))
    mixed = replace(s, test=[replace(s.test[0], kind="hindcast")] + s.test[1:])
    assert "forecasts and hindcasts mixed" in check_integrity(mixed)
    syn = replace(s, test=[replace(s.test[0], synthetic=True)] + s.test[1:])
    assert "synthetic and real pairs mixed" in check_integrity(syn)
    loc = location_splits(pairs, t(15, 0), t(30, 0))[0]
    bad = replace(loc, train=loc.train + [replace(loc.test[0], outcome_at=t(1), snapshot_id="S-new", observation_id="O-new")])
    assert "held-out field appears in training" in check_integrity(bad)


def test_climatology_is_fitted_on_training_only():
    pairs = _pairs()
    s = temporal_split(pairs, t(15, 0), t(30, 0))
    c1 = Climatology().fit(s.train)
    before = [c1.predict(p) for p in s.test]
    s.test[:] = [replace(p, obs_mm=p.obs_mm + 50) for p in s.test]  # change test outcomes
    c2 = Climatology().fit(s.train)
    assert [c2.predict(p) for p in s.test] == before
    assert Climatology().fit([]).predict(s.test[0]) is None


def test_quantile_matches_type7():
    xs = [3.0, 1.0, 4.0, 1.0, 5.0, 9.0, 2.0, 6.0]
    assert quantile(xs, 0.0) == 1.0 and quantile(xs, 1.0) == 9.0
    assert quantile(xs, 0.5) == pytest.approx(3.5)
    assert quantile(xs, 0.1) == pytest.approx(1.0 + 0.7 * 0.0)  # h = 0.7 between 1 and 1
    assert quantile(xs, 0.9) == pytest.approx(6.0 + 0.3 * 3.0)  # h = 6.3 between 6 and 9


def test_scores_by_hand():
    s = scores([1.0, -3.0, 2.0], min_n=1)
    assert s["bias_mm"] == pytest.approx(0.0) and s["mae_mm"] == pytest.approx(2.0)
    assert s["rmse_mm"] == pytest.approx(math.sqrt(14 / 3))
    assert scores([])["n"] == 0
    assert scores([1.0, -3.0, 2.0])["mae_mm"] is None and scores([1.0] * 9)["insufficient"]  # fewer than 10 pairs: no value


def test_models_scored_on_common_pairs():
    pairs = _pairs()
    s = temporal_split(pairs, t(15, 0), t(30, 0))
    test = [replace(p, persistence_mm=None) if i % 2 else p for i, p in enumerate(s.test)]
    models = {m.name: m.fit(s.train) for m in (Persistence(), Climatology(), FaoSnapshot())}
    res = evaluate_models(models, {}, test)
    assert res["pairs_scored_common"] == sum(p.persistence_mm is not None for p in test) < len(test)
    assert all(m["overall"]["n"] == res["pairs_scored_common"] for m in res["models"].values())
    assert res["models"]["persistence"]["mae_skill_vs_persistence"] == pytest.approx(0.0)


def test_interval_coverage_reported():
    pairs = _pairs()
    s = temporal_split(pairs, t(15, 0), t(30, 0))
    m = FaoSnapshot()
    iv = ResidualInterval(0.8, min_n=5).fit(m, s.train)
    res = evaluate_models({"dala_fao56": m}, {"dala_fao56": iv}, s.test)
    cov = res["models"]["dala_fao56"]["coverage"]
    assert cov["nominal"] == 0.8 and cov["n"] > 0 and 0 <= cov["observed"] <= 1


def test_final_period_opens_once_per_configuration(tmp_path):
    seal = tmp_path / "seal.json"
    open_final_once(seal, {"a": 1})
    open_final_once(seal, {"a": 1})  # same configuration may be re-run
    with pytest.raises(PermissionError):
        open_final_once(seal, {"a": 2})


def test_audit_without_data_says_not_ready():
    a = audit_dataset([], [], [], {})
    assert not a["evidence_ready"] and not a["ground_truth_available"]
    assert "no prediction snapshots" in a["not_ready_because"] and "no soil-moisture observations" in a["not_ready_because"]
    rep = evaluate([], [], train_end=t(10), final_start=t(20))
    assert rep["result"].startswith("no matched pairs")


def test_hindcast_is_labelled_and_never_called_forecast():
    pairs = _pairs()
    rep = evaluate([snap(sid=f"S-{d}", d0=t(d)) for d in range(0, 30, 3)], [obs(f"O-{d}", t(d, 15), 0.27) for d in range(0, 36, 2)],
                   train_end=t(12, 0), final_start=t(24, 0), kind="hindcast")
    assert rep["label"] == "HINDCAST — NOT EVIDENCE" and rep["kind"] == "hindcast"  # too few pairs to be evidence
    with pytest.raises(ValueError):
        build_pairs([], [], kind="replay")
    assert pairs  # sanity


@pytest.mark.parametrize("seed", [7, 8])
def test_synthetic_pipeline_recovers_known_error(seed):
    store = synthetic.generate(Path(tempfile.mkdtemp()), seed=seed)
    snaps = [r for r in store.records() if r.kind == "snapshot"]
    pairs, _ = build_pairs(snaps, store.effective_observations())
    assert len(pairs) > 400
    excess = mean(p.fao_mm - p.obs_mm - (synthetic.MODEL_BIAS_MM + synthetic.MODEL_BIAS_PER_LEAD_MM * p.lead_days) for p in pairs)
    assert abs(excess) < 1.0  # se ≈ 0.25 mm for ~520 pairs with σ ≈ 5.7 mm
    rep = evaluate(snaps, store.effective_observations(), train_end=datetime(2026, 1, 1, tzinfo=TZ), final_start=datetime(2026, 8, 1, tzinfo=TZ))
    assert rep["label"] == "SYNTHETIC — NOT EVIDENCE" and not rep["audit"]["evidence_ready"]
    tmp = rep["splits"][0]
    fao = tmp["test"]["models"]["dala_fao56"]
    assert 0.65 <= fao["coverage"]["observed"] <= 0.95
    assert fao["overall"]["mae_mm"] < tmp["test"]["models"]["persistence"]["overall"]["mae_mm"]


def test_bias_is_prediction_minus_observation():
    """Positive bias = the model predicts a drier root zone (more depletion) than measured."""
    pairs = _pairs()
    s = temporal_split(pairs, t(15, 0), t(30, 0))
    drier = [replace(p, fao_mm=p.obs_mm + 7.0) for p in s.test]
    res = evaluate_models({"dala_fao56": FaoSnapshot()}, {}, drier)
    o = res["models"]["dala_fao56"]["overall"]
    assert o["bias_mm"] == pytest.approx(7.0) and o["mae_mm"] == pytest.approx(7.0) and o["rmse_mm"] == pytest.approx(7.0)


# --- P7-11 (2026-12-20): the frozen forecast is the no-additional-irrigation branch ---------------------

def irr(oid, at, mm=40.0, fid="F-1", entered=None, end=None):
    return {"observation_id": oid, "field_id": fid, "obs_kind": "irrigation", "observed_at": at.isoformat(),
            "entered_at": (entered or at + timedelta(hours=1)).isoformat(), "value": mm, "depth_basis": "net",
            "irrigation_end_at": end.isoformat() if end else None, "synthetic": False, "corrected": False}


def test_irrigation_after_issue_is_not_scored_as_forecast_error():
    """Fictional field. Forecast issued day 0 09:00 predicts drying 30 → 65 mm with no further irrigation.
    The grower applies 40 mm on day 2 at 18:00. Readings on days 1 and 2 (before the water) test the
    forecast; readings on days 3 and 5 measure a field the forecast's scenario no longer describes."""
    s = snap()
    o = [obs("O-D1", t(1, 15), 0.26), obs("O-D2", t(2, 15), 0.255), obs("O-D3", t(3, 15), 0.29), obs("O-D5", t(5, 15), 0.28),
         irr("O-IRR", t(2, 18))]
    pairs, skipped = build_pairs([s], o)
    assert {p.observation_id: p.lead_days for p in pairs} == {"O-D1": 1, "O-D2": 2}
    assert skipped == {"irrigation_after_issue": 2}
    # without the irrigation record the same readings are all outcomes of the forecast
    pairs0, skipped0 = build_pairs([s], o[:4])
    assert len(pairs0) == 4 and skipped0 == {}


def test_irrigation_window_boundaries():
    s = snap()
    s["inputs"]["irrigationLog"] = {t(0).date().isoformat(): 40.0}  # what the day-0 forecast was given (#31)
    reading = obs("O-D3", t(3, 15), 0.27)

    def kept(*events):
        return [p.observation_id for p in build_pairs([s], [reading, *events])[0]]

    assert kept(irr("O-I", t(0, 8))) == ["O-D3"]            # before the forecast was issued
    assert kept(irr("O-I", t(3, 16))) == ["O-D3"]           # after the reading was taken
    assert kept(irr("O-I", t(3, 14))) == []                 # one hour before the reading
    assert kept(irr("O-I", t(0, 8), end=t(0, 11))) == []    # started before issue, still running after it
    assert kept(irr("O-I", t(1, 9), fid="F-2")) == ["O-D3"]  # another field
    assert kept(irr("O-I", t(1, 9), mm=0.0)) == ["O-D3"]    # a recorded zero is not water
    # a morning reading is compared with the previous day's value but has already seen that morning's water
    early = obs("O-E4", t(4, 10), 0.29)
    assert [p.observation_id for p in build_pairs([s], [early, irr("O-I", t(4, 7))])[0]] == []


def test_retracted_irrigation_does_not_exclude_and_corrected_time_is_used():
    s = snap()
    reading = obs("O-D3", t(3, 15), 0.27)
    base = irr("O-I", t(1, 9))
    v0 = {"version": 0, "source": "O-I", "available_at": base["entered_at"], "value": 40.0, "observed_at": base["observed_at"], "retracted": False}
    retracted = {**base, "versions": [v0, {**v0, "version": 1, "source": "C-1", "available_at": t(6).isoformat(), "retracted": True}]}
    assert len(build_pairs([s], [reading, retracted])[0]) == 1
    moved = {**base, "versions": [v0, {**v0, "version": 1, "source": "C-2", "available_at": t(6).isoformat(), "observed_at": t(4, 9).isoformat()}]}
    assert len(build_pairs([s], [reading, moved])[0]) == 1  # corrected to day 4, after the day-3 reading


def test_audit_reports_pairs_lost_to_irrigation():
    s = snap()
    o = [obs("O-D1", t(1, 15), 0.26), obs("O-D3", t(3, 15), 0.29), irr("O-IRR", t(2, 18))]
    pairs, skipped = build_pairs([s], o)
    a = audit_dataset([s], o, pairs, skipped)
    assert a["skipped"]["irrigation_after_issue"] == 1 and a["irrigation_observations"] == 1


def test_irrigation_recorded_in_the_store_reaches_the_evaluation(tmp_path):
    """End to end through the real record types (all fictional, SYN- ids): one irrigation record added to a
    synthetic store removes exactly the pairs whose forecast window contains it, and no others."""
    from app.evaluation.dataset import load_from_store
    from app.pilot.records import Observation

    store = synthetic.generate(tmp_path / "store", n_fields=2, seed=7)
    snaps, o = load_from_store(store)
    before, skipped_before = build_pairs(snaps, o)
    assert "irrigation_after_issue" not in skipped_before
    fid = "SYN-F-EV00"
    mid = sorted(p.outcome_at for p in before if p.field_id == fid)[len(before) // 4]
    start = mid - timedelta(hours=30)
    store.add(Observation(observation_id="SYN-O-IRR01", field_id=fid, obs_kind="irrigation", observed_at=start,
                          entered_at=start + timedelta(hours=3), irrigation_end_at=start + timedelta(hours=2), value=35.0, unit="mm",
                          depth_basis="gross", method="fictional", synthetic=True), now=start + timedelta(hours=3))
    snaps2, o2 = load_from_store(store)
    after, skipped = build_pairs(snaps2, o2)
    end = start + timedelta(hours=2)
    lost = {(p.snapshot_id, p.observation_id) for p in before if p.field_id == fid and p.issued_at < end and start <= p.outcome_at}
    assert lost and skipped["irrigation_after_issue"] == len(lost)
    # synthetic requests carry no irrigationLog, so later forecasts' readings after the water are unknown (#31 L1)
    unknown = {(p.snapshot_id, p.observation_id) for p in before if p.field_id == fid and p.issued_at >= end and p.outcome_at >= start}
    assert skipped.get("irrigation_log_missing_from_inputs", 0) == len(unknown)
    assert {(p.snapshot_id, p.observation_id) for p in after} == {(p.snapshot_id, p.observation_id) for p in before} - lost - unknown
    assert audit_dataset(snaps2, o2, after, skipped)["irrigation_observations"] == 1


# --- Fresh-thread review of eb1dff1 (2026-12-20) ------------------------------------------------------

def _versioned(row, *later):
    v0 = {"version": 0, "source": row["observation_id"], "available_at": row["entered_at"], "value": row["value"],
          "observed_at": row["observed_at"], "retracted": False}
    vs, cur = [v0], v0
    for i, (avail, changes) in enumerate(later, 1):
        cur = {**cur, **changes, "version": i, "source": f"C-{i}", "available_at": avail.isoformat()}
        vs.append(cur)
    return {**row, "versions": vs}


def test_review_m1_irrigation_entered_after_issue_is_not_scored():
    """Water applied before the forecast but written down after it: the frozen forecast never saw it."""
    # Since the review of #31 (L1) a request without an irrigationLog is unknown, whatever the entry time;
    # the store-time rule (irrigation_unknown_at_issue) is gone (CLAUDE.md known mistake 14).
    s = snap(issued=t(2))
    reading = obs("O-D3", t(3, 15), 0.27)
    late = irr("O-I", t(1, 18), end=t(1, 20), entered=t(3, 10))
    pairs, skipped = build_pairs([s], [reading, late])
    assert pairs == [] and skipped == {"irrigation_log_missing_from_inputs": 1}
    known = irr("O-I", t(1, 18), end=t(1, 20), entered=t(1, 21))
    assert build_pairs([s], [reading, known])[1] == {"irrigation_log_missing_from_inputs": 1}
    logged = _snap_with_log({t(1).date().isoformat(): 40.0})
    assert len(build_pairs([logged], [reading, known])[0]) == 1
    # corrected after issue to a depth the forecast was not given (review of #31, M1)
    corrected = _versioned(known, (t(4), {"value": 30.0}))
    assert build_pairs([logged], [reading, corrected])[1] == {"irrigation_depth_differs_from_forecast_inputs": 1}


def test_review_m2_redated_irrigation_keeps_its_duration():
    s = _snap_with_log({t(1).date().isoformat(): 40.0})  # issued day 2; the forecast was given day 1's water
    reading = obs("O-D3", t(3, 15), 0.27)
    moved_earlier = _versioned(irr("O-I", t(5, 9), end=t(5, 11), entered=t(1, 12)), (t(1, 13), {"observed_at": t(1, 9).isoformat()}))
    assert len(build_pairs([s], [reading, moved_earlier])[0]) == 1      # real event: day 1 09:00-11:00
    span = _versioned(irr("O-I", t(0, 9), end=t(0, 11), entered=t(0, 12)), (t(0, 13), {"observed_at": t(1, 23).isoformat()}))
    pairs, skipped = build_pairs([s], [reading, span])                   # moved to day 1 23:00-day 2 01:00, known at 00:13 day 0
    assert len(pairs) == 1
    crossing = _versioned(irr("O-I", t(0, 9), end=t(0, 11), entered=t(0, 12)), (t(0, 13), {"observed_at": t(2, 8).isoformat()}))
    pairs, skipped = build_pairs([s], [reading, crossing])               # now 08:00-10:00 on issue day: runs past issue
    assert pairs == [] and skipped == {"irrigation_after_issue": 1}


def test_review_low1_synthetic_irrigation_cannot_remove_real_pairs():
    from app.evaluation.dataset import EvidenceError
    s = snap()
    syn = {**irr("SYN-O-I", t(1, 9)), "synthetic": True}
    with pytest.raises(EvidenceError):
        build_pairs([s], [obs("O-D3", t(3, 15), 0.27), syn])


# --- Second fresh-thread review, of a973889 (2026-12-20) ----------------------------------------------

def _snap_with_log(log, issued=None, initial_kind="unknown", initial_date=None):
    s = snap(issued=issued or t(2))
    s["inputs"] = {"layers": LAYERS, "irrigationLog": log, "initialKind": initial_kind, "today": (issued or t(2)).date().isoformat(),
                   **({"initialDate": initial_date} if initial_date else {})}
    return s


def test_review2_m1a_water_missing_from_the_forecast_inputs_is_not_scored():
    """Recorded in the store before issue, but not in the request the forecast was run with."""
    s = _snap_with_log({})
    reading = obs("O-D3", t(3, 15), 0.27)
    ev = irr("O-I", t(1, 18), end=t(1, 20), entered=t(1, 21))
    pairs, skipped = build_pairs([s], [reading, ev])
    assert pairs == [] and skipped == {"irrigation_not_in_forecast_inputs": 1}
    # the same event in the forecast's log on its local date, with a depth within tolerance, is fine
    assert len(build_pairs([_snap_with_log({t(1).date().isoformat(): 40.0})], [reading, ev])[0]) == 1


def test_review2_m1b_water_in_the_forecast_inputs_but_entered_late_is_scored():
    s = _snap_with_log({t(1).date().isoformat(): 40.0})
    reading = obs("O-D3", t(3, 15), 0.27)
    late = irr("O-I", t(1, 18), end=t(1, 20), entered=t(3, 10))
    pairs, skipped = build_pairs([s], [reading, late])
    assert len(pairs) == 1 and skipped == {}


def test_review2_events_before_the_recorded_initial_state_do_not_count():
    """A forecast started from a measured state on day 1 already contains earlier water."""
    s = _snap_with_log({}, initial_kind="theta", initial_date=t(1).date().isoformat())
    reading = obs("O-D3", t(3, 15), 0.27)
    before = irr("O-I", t(0, 8), end=t(0, 9), entered=t(0, 10))
    assert len(build_pairs([s], [reading, before])[0]) == 1
    on_day = irr("O-I", t(1, 8), end=t(1, 9), entered=t(1, 10))   # the state is at the start of day 1
    assert build_pairs([s], [reading, on_day])[1] == {"irrigation_not_in_forecast_inputs": 1}


def test_review2_low1_depth_corrected_after_issue_is_not_scored():
    # since the review of #31 (M1) the depth is compared with the forecast's own log first
    d1 = t(1).date().isoformat()
    reading = obs("O-D3", t(3, 15), 0.27)
    base = irr("O-I", t(1, 9), mm=5.0, end=t(1, 10), entered=t(1, 11))
    big = _versioned(base, (t(4), {"value": 50.0}))
    pairs, skipped = build_pairs([_snap_with_log({d1: 5.0})], [reading, big])
    assert pairs == [] and skipped == {"irrigation_depth_differs_from_forecast_inputs": 1}
    small = _versioned(irr("O-I", t(1, 9), mm=40.0, end=t(1, 10), entered=t(1, 11)), (t(4), {"value": 44.0}))
    assert len(build_pairs([_snap_with_log({d1: 40.0})], [reading, small])[0]) == 1   # within max(5 mm, 20 %)
    known_before = _versioned(base, (t(1, 12), {"value": 50.0}))
    assert len(build_pairs([_snap_with_log({d1: 50.0})], [reading, known_before])[0]) == 1   # corrected before issue


def test_review2_audit_counts_logged_water_without_a_record():
    s = _snap_with_log({t(1).date().isoformat(): 30.0, t(0).date().isoformat(): 20.0})
    o = [obs("O-D3", t(3, 15), 0.27), irr("O-I", t(1, 18), end=t(1, 20), entered=t(1, 21))]
    pairs, skipped = build_pairs([s], o)
    assert audit_dataset([s], o, pairs, skipped)["irrigation_log_dates_without_record"] == 1


# --- Pre-check review of e6339dc (self-review loop step 4, 2026-12-20) --------------------------------

def test_precheck_m1_depth_corrected_to_zero_or_retracted_after_issue_is_flagged():
    s = _snap_with_log({t(1).date().isoformat(): 25.0})
    reading = obs("O-D3", t(3, 15), 0.27)
    base = irr("O-I", t(1, 18), mm=30.0, end=t(1, 19), entered=t(1, 19))
    for change in ({"value": 0.0}, {"retracted": True}):
        pairs, skipped = build_pairs([s], [reading, _versioned(base, (t(2, 12), change))])
        assert pairs == [] and skipped == {"irrigation_corrected_after_issue": 1}, change


def test_precheck_m2_recorded_state_without_date_starts_today():
    s = snap(issued=t(2))
    s["inputs"] = {"layers": LAYERS, "irrigationLog": {}, "initialKind": "theta", "today": t(2).date().isoformat(),
                   "weather": [{"date": (t(0).date() - timedelta(days=5)).isoformat()}]}
    reading = obs("O-D3", t(3, 15), 0.27)
    assert len(build_pairs([s], [reading, irr("O-I", t(1, 18), entered=t(1, 19))])[0]) == 1


def test_precheck_l1_unknown_state_starts_at_planting_and_not_after_today():
    s = snap(issued=t(2))
    s["inputs"] = {"layers": LAYERS, "irrigationLog": {}, "initialKind": "unknown", "today": t(2).date().isoformat(),
                   "plantingDate": t(1).date().isoformat(), "weather": [{"date": (t(0).date() - timedelta(days=20)).isoformat()}]}
    reading = obs("O-D3", t(3, 15), 0.27)
    assert len(build_pairs([s], [reading, irr("O-I", t(0, 8), entered=t(0, 9))])[0]) == 1          # before planting
    assert build_pairs([s], [reading, irr("O-I", t(1, 8), entered=t(1, 9))])[1] == {"irrigation_not_in_forecast_inputs": 1}


def test_precheck_l2_log_dates_in_basic_iso_form_are_matched():
    s = _snap_with_log({t(1).date().strftime("%Y%m%d"): 40.0})
    assert len(build_pairs([s], [obs("O-D3", t(3, 15), 0.27), irr("O-I", t(1, 18), entered=t(1, 19))])[0]) == 1


def test_precheck_l3_record_first_written_after_issue_then_corrected_is_flagged():
    s = _snap_with_log({t(1).date().isoformat(): 30.0})
    late = _versioned(irr("O-I", t(1, 18), mm=30.0, entered=t(2, 10)), (t(2, 12), {"value": 60.0}))
    pairs, skipped = build_pairs([s], [obs("O-D3", t(3, 15), 0.27), late])
    # since the review of #31 (M1) the log-vs-store depth check catches this first
    assert pairs == [] and skipped == {"irrigation_depth_differs_from_forecast_inputs": 1}


# Fresh-thread review of #31 at 4211255 (fictional field). M1: the depth the forecast was given must match
# the store's depth; L1: a request without an irrigationLog says nothing about what the forecast knew.
def _r31(log, drop_key=False, **extra):
    s = snap(issued=t(2))
    s["inputs"] = {"layers": LAYERS, "irrigationLog": log, "initialKind": "unknown", "today": t(2).date().isoformat(), **extra}
    if drop_key:
        del s["inputs"]["irrigationLog"]
    return s


_R31 = obs("O-D3", t(3, 15), 0.27)
_D1 = t(1).date().isoformat()


def test_review31_m1_net_depth_differs_from_log_known_before_issue():
    pairs, skipped = build_pairs([_r31({_D1: 5.0})], [_R31, irr("O-I", t(1, 18), mm=50.0, entered=t(1, 19))])
    assert pairs == [] and skipped == {"irrigation_depth_differs_from_forecast_inputs": 1}


def test_review31_m1_net_depth_differs_from_log_written_after_issue():
    pairs, skipped = build_pairs([_r31({_D1: 5.0})], [_R31, irr("O-I", t(1, 18), mm=50.0, entered=t(2, 12))])
    assert pairs == [] and skipped == {"irrigation_depth_differs_from_forecast_inputs": 1}


def test_review31_m1_tolerance_boundary_and_gross_conversion():
    # 40 mm logged: tolerance max(5, 0.2 x 40) = 8 mm, inclusive, so 48 and 32 are scored, 48.5 and 31.5 not
    for mm, scored in ((48.0, True), (48.5, False), (32.0, True), (31.5, False)):
        pairs, _ = build_pairs([_r31({_D1: 40.0})], [_R31, irr("O-I", t(1, 18), mm=mm)])
        assert bool(pairs) is scored, mm
    gross = irr("O-I", t(1, 18), mm=80.0)
    gross["depth_basis"] = "gross"
    pairs, _ = build_pairs([_r31({_D1: 40.0}, efficiency=0.5)], [_R31, gross])
    assert [p.observation_id for p in pairs] == ["O-D3"]  # 80 mm gross x 0.5 = 40 mm net
    pairs, skipped = build_pairs([_r31({_D1: 40.0})], [_R31, gross])
    assert pairs == [] and skipped == {"irrigation_depth_unverifiable": 1}


def test_review31_m1_same_day_records_are_summed():
    o = [_R31, irr("O-I1", t(1, 8), mm=20.0), irr("O-I2", t(1, 18), mm=20.0)]
    pairs, _ = build_pairs([_r31({_D1: 40.0})], o)
    assert [p.observation_id for p in pairs] == ["O-D3"]


def test_review31_l1_missing_log_key_is_unknown_and_not_scored():
    pairs, skipped = build_pairs([_r31(None, drop_key=True)], [_R31, irr("O-I", t(1, 18), entered=t(1, 19))])
    assert pairs == [] and skipped == {"irrigation_log_missing_from_inputs": 1}
    pairs, _ = build_pairs([_r31(None, drop_key=True)], [_R31])  # no recorded water: still scored
    assert [p.observation_id for p in pairs] == ["O-D3"]
