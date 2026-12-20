"""Morning review 19 Dec 2026, findings 3 and 4 (evaluation part).

3. Evidence status: mixed inputs are refused; eligibility counts only matched, calibrated real pairs;
   a custom label never hides "SYNTHETIC"; splits and metrics without enough support are flagged.
4. A correction or retraction recorded later cannot change a past persistence baseline or a training
   outcome; scoring uses the latest corrected outcome and records its version.

Everything here is fictional and lives in pytest temporary directories. The "real" records below are
in-memory relabelled copies of synthetic ones, made only to exercise the refusal paths.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.evaluation import synthetic
from app.evaluation.dataset import EvidenceError, audit_dataset, build_pairs, load_from_store
from app.evaluation.pipeline import evaluate
from app.evaluation.splits import temporal_split
from app.pilot.records import Correction, Withdrawal

TZ = ZoneInfo("Asia/Bishkek")
TRAIN_END = datetime(2026, 1, 1, tzinfo=TZ)
FINAL = datetime(2026, 8, 1, tzinfo=TZ)


@pytest.fixture()
def store(tmp_path):
    return synthetic.generate(tmp_path / "store", n_fields=2, seed=7)


def ev(snaps, obs, **kw):
    return evaluate(snaps, obs, train_end=TRAIN_END, final_start=FINAL, **kw)


# ------------------------------------------------------------------ finding 3

def test_control_is_synthetic_and_not_evidence(store):
    snaps, obs = load_from_store(store)
    rep = ev(snaps, obs)
    a = rep["audit"]
    assert a["pairs"] == 348 and a["ground_truth_available"] is False and a["evidence_ready"] is False
    assert rep["label"] == "SYNTHETIC — NOT EVIDENCE" and rep["result"].startswith("scored, but NOT evidence")


def test_unmatched_real_snapshot_cannot_promote_synthetic_pairs(store):
    """Reviewed version: the 348 synthetic pairs were labelled FORECAST and 'scored'."""
    snaps, obs = load_from_store(store)
    fake = snaps[0].model_copy(update={"snapshot_id": "SYN-S-ZZ9999999", "field_id": "SYN-F-ZZ99", "synthetic": False})
    with pytest.raises(EvidenceError):
        ev(snaps + [fake], obs)
    with pytest.raises(EvidenceError):
        build_pairs(snaps + [fake], obs)
    real_obs = [{**obs[0], "observation_id": "O-ZZZZ", "field_id": "F-ZZZZ", "synthetic": False}]
    with pytest.raises(EvidenceError):
        ev(snaps, obs + real_obs)


def test_custom_label_never_hides_synthetic(store):
    snaps, obs = load_from_store(store)
    rep = ev(snaps, obs, label="Season 2026 forecast")
    assert rep["label"] == "SYNTHETIC — NOT EVIDENCE · Season 2026 forecast"


def _relabel(snaps, obs, fields=None):
    """In-memory copies marked real, for refusal tests only (never written anywhere)."""
    keep = (lambda f: True) if fields is None else (lambda f: f in fields)
    s2 = [s.model_copy(update={"synthetic": False}) for s in snaps if keep(s.field_id)]
    o2 = [{**o, "synthetic": False} for o in obs if keep(o["field_id"])]
    return s2, o2


def test_unmatched_real_records_give_no_ground_truth(store):
    snaps, obs = _relabel(*load_from_store(store))
    late = [{**o, "field_id": "F-NONE"} for o in obs]  # observations for a field with no snapshot
    rep = ev(snaps, late)
    assert rep["audit"]["pairs"] == 0 and not rep["audit"]["ground_truth_available"] and not rep["audit"]["evidence_ready"]
    assert rep["result"] == "no matched pairs; nothing to score"


def test_insufficient_real_pairs(store):
    snaps, obs = _relabel(*load_from_store(store))
    few = snaps[:2]
    rep = ev(few, obs)
    a = rep["audit"]
    assert 0 < a["pairs_real_calibrated"] < 30 and not a["evidence_ready"]
    assert rep["label"] == "FORECAST — NOT EVIDENCE"
    assert any("fewer than 30 matched real" in r for r in a["not_ready_because"])


def test_one_field_cannot_be_evidence_and_location_splits_need_three(store):
    snaps, obs = _relabel(*load_from_store(store), fields={"SYN-F-EV00"})
    rep = ev(snaps, obs)
    assert any("fewer than 2 fields" in r for r in rep["audit"]["not_ready_because"])
    assert "not run" in rep["location_splits"]
    snaps2, obs2 = _relabel(*load_from_store(store))
    rep2 = ev(snaps2, obs2)
    assert "not run" in rep2["location_splits"]  # 2 fields: leave-one-out would train on one field


def test_each_split_reports_its_adequacy(tmp_path):
    st = synthetic.generate(tmp_path / "s3", n_fields=3, seed=11)
    snaps, obs = load_from_store(st)
    rep = ev(snaps, obs)
    assert len(rep["splits"]) == 4
    for sp in rep["splits"]:
        assert "adequate" in sp and isinstance(sp["inadequate_because"], list)
        for m in sp["test"]["models"].values():
            for lead in m["by_lead"].values():
                assert (lead["mae_mm"] is None) == lead["insufficient"] == (lead["n"] < 10)


def test_withdrawn_participant_leaves_the_evaluation(store):
    store.add(Withdrawal(withdrawal_id="SYN-W-0001", participant_id="SYN-P-EV01", withdrawn_at=datetime(2026, 10, 2, tzinfo=TZ), synthetic=True),
              now=datetime(2026, 10, 2, tzinfo=TZ))
    snaps, obs = load_from_store(store)
    assert {s.field_id for s in snaps} == {"SYN-F-EV00"} and {o["field_id"] for o in obs} == {"SYN-F-EV00"}


# ------------------------------------------------------------------ finding 4

def _persistence(store):
    snaps, obs = load_from_store(store)
    pairs, _ = build_pairs(snaps, obs)
    return {(p.snapshot_id, p.observation_id): p.persistence_mm for p in pairs}, pairs


def test_late_correction_does_not_change_past_baselines(store):
    """Reviewed version: the 1 May 2025 09:30 baseline went from 23.4 to 102.0 mm."""
    before, _ = _persistence(store)
    first = load_from_store(store)[1][0]
    t = datetime(2026, 10, 1, tzinfo=TZ)
    store.add(Correction(correction_id="SYN-C-0001", observation_id=first["observation_id"], corrected_at=t, reason="fictional fix",
                         new_value=0.198, synthetic=True), now=t)
    after, pairs = _persistence(store)
    assert after == before
    assert before[("SYN-S-0025050100", "SYN-O-00250504")] == pytest.approx(23.4)


def test_late_retraction_does_not_change_past_baselines(store):
    before, _ = _persistence(store)
    first = load_from_store(store)[1][0]
    t = datetime(2026, 10, 1, tzinfo=TZ)
    store.add(Correction(correction_id="SYN-C-0001", observation_id=first["observation_id"], corrected_at=t, reason="fictional", retract=True,
                         synthetic=True), now=t)
    after, pairs = _persistence(store)
    assert after == before
    assert all(p.observation_id != first["observation_id"] for p in pairs)  # a retracted reading is never an outcome


def test_correction_known_before_issue_is_used(store):
    snaps, obs = load_from_store(store)
    first = obs[0]
    t = datetime.fromisoformat(first["entered_at"]) + timedelta(minutes=10)
    before, _ = _persistence(store)
    store.add(Correction(correction_id="SYN-C-0001", observation_id=first["observation_id"], corrected_at=t, reason="fictional fix",
                         new_value=0.198, synthetic=True), now=t)
    after, _ = _persistence(store)
    changed = {k for k in before if before[k] != after[k]}
    assert changed and all(k[0] == "SYN-S-0025050100" for k in changed)


def test_scoring_uses_the_corrected_outcome_and_training_the_known_one(store):
    snaps, obs = load_from_store(store)
    pairs0, _ = build_pairs(snaps, obs)
    target = next(p for p in pairs0 if p.outcome_at < TRAIN_END)
    t = datetime(2026, 3, 1, tzinfo=TZ)  # after the training cut-off
    store.add(Correction(correction_id="SYN-C-0001", observation_id=target.observation_id, corrected_at=t, reason="fictional fix",
                         new_value=0.15, synthetic=True), now=t)
    snaps, obs = load_from_store(store)
    pairs1, _ = build_pairs(snaps, obs)
    p1 = next(p for p in pairs1 if (p.snapshot_id, p.observation_id) == (target.snapshot_id, target.observation_id))
    assert p1.outcome_version == 1 and p1.obs_mm != target.obs_mm and len(p1.outcome_history) == 2
    s = temporal_split(pairs1, TRAIN_END, FINAL)
    trained = next(p for p in s.train if (p.snapshot_id, p.observation_id) == (target.snapshot_id, target.observation_id))
    assert trained.obs_mm == pytest.approx(target.obs_mm) and trained.outcome_version == 0


@pytest.mark.parametrize("seed", range(5))
def test_random_future_edits_cannot_move_any_baseline_or_training_value(store, seed):
    rng = random.Random(seed)
    before, pairs0 = _persistence(store)
    split0 = temporal_split(pairs0, TRAIN_END, FINAL)
    train0 = {(p.snapshot_id, p.observation_id): p.obs_mm for p in split0.train}
    obs = load_from_store(store)[1]
    t = datetime(2026, 12, 1, tzinfo=TZ)  # after every issue time and after the training cut-off
    for i, o in enumerate(rng.sample(obs, 25)):
        kw = {"retract": True} if rng.random() < 0.3 else {"new_value": round(rng.uniform(0.12, 0.30), 4)}
        store.add(Correction(correction_id=f"SYN-C-{seed}{i:04d}", observation_id=o["observation_id"], corrected_at=t + timedelta(minutes=i),
                             reason="fictional random edit", synthetic=True, **kw), now=t + timedelta(minutes=i))
    after, pairs1 = _persistence(store)
    assert {k: v for k, v in after.items() if k in before} == {k: before[k] for k in after if k in before}
    split1 = temporal_split(pairs1, TRAIN_END, FINAL)
    train1 = {(p.snapshot_id, p.observation_id): p.obs_mm for p in split1.train}
    assert train1 == {k: v for k, v in train0.items() if k in train1}
    assert set(train1) <= set(train0)
    assert audit_dataset(*load_from_store(store), pairs1, {})["pairs_with_corrected_outcome"] > 0
