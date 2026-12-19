"""PR #16 review, 19 Dec 2026 (second round).

1. The readiness verdict must come from the rows that were actually compared (the common set, where every
   model has a prediction), not from the raw test split. Nothing scored must never read as a success.
2. The persistence baseline may use a reading at most 240 hours old at issue time, inclusive.

All inputs are generated in memory. Where ``synthetic=False`` is set, it is only to exercise the code path
used for real observations; nothing here is farm data or accuracy evidence.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.evaluation.dataset import TZ, build_pairs
from app.evaluation.pipeline import evaluate

START = datetime(2025, 1, 1, 15, tzinfo=TZ)
EXPECTED_MAE = 55.0 - (0.30 - 0.20) / (0.30 - 0.10) * 100.0  # 5 mm, by hand


def sample(gap: int, synthetic: bool = False, fields=("A", "B"), n: int = 32):
    """One next-day outcome per field and issue date; prediction 55 mm, observed 50 mm."""
    snaps, obs = [], []
    for i in range(n):
        for f in fields:
            t = START + timedelta(days=i * gap)
            o = t + timedelta(days=1)
            d = o.date().isoformat()
            snaps.append(dict(field_id=f, snapshot_id=f"{f}{i}", issued_at=t, synthetic=synthetic,
                              inputs=dict(layers=[dict(topM=0.0, bottomM=1.0, thetaFc=0.30, thetaWp=0.10)]),
                              predicted_depletion_mm={d: 55.0}, predicted_taw_mm={d: 100.0}))
            obs.append(dict(field_id=f, obs_kind="soil_moisture", observation_id=f"obs{f}{i}", observed_at=o,
                            entered_at=o + timedelta(minutes=10), value=0.20, depth_cm=10.0, unit="m3/m3",
                            calibration=dict(method="factory"), synthetic=synthetic))
    return snaps, obs


def run(snaps, obs, gap=12, n=32, **kw):
    return evaluate(snaps, obs, train_end=START + timedelta(days=(n // 2) * gap), final_start=START + timedelta(days=n * gap), **kw)


def with_baselines(keep: int, gap: int = 12):
    """Gap 12 leaves every baseline 11 days old (unusable). Give `keep` test snapshots a fresh reading."""
    snaps, obs = sample(gap)
    for j, s in enumerate(snaps[32:32 + keep]):
        t = s["issued_at"] - timedelta(hours=2)
        obs.append(dict(obs[j + 32], field_id=s["field_id"], observed_at=t, entered_at=t, observation_id=f"base{j}"))
    return snaps, obs


@pytest.mark.parametrize("keep,status,mae", [
    (0, "insufficient_data", None), (9, "insufficient_data", None),
    (10, "descriptive_only", EXPECTED_MAE), (29, "descriptive_only", EXPECTED_MAE),
    (30, "eligible", EXPECTED_MAE), (32, "eligible", EXPECTED_MAE),
])
def test_verdict_follows_the_rows_actually_compared(keep, status, mae):
    rep = run(*with_baselines(keep))
    sp = rep["splits"][0]
    c = sp["comparison"]
    assert sp["test_pairs"] == 32 and sp["test"]["pairs_in_test"] == 32      # raw counts kept for diagnostics
    assert sp["test"]["pairs_scored_common"] == keep == c["pairs_compared"]
    assert c["pairs_dropped"] == 32 - keep
    assert c["status"] == status
    got = sp["test"]["models"]["dala_fao56"]["overall"]["mae_mm"]
    assert (got is None) if mae is None else got == pytest.approx(mae)
    assert sp["adequate"] is (status == "eligible")
    assert rep["comparison"]["status"] == status
    if status == "eligible":
        assert rep["result"] == "scored" and rep["label"] == "FORECAST"
    else:
        assert rep["label"] == "FORECAST — NOT EVIDENCE"
        assert rep["result"] != "scored" and any("compared" in w for w in sp["inadequate_because"])
    if status == "insufficient_data":
        assert rep["result"].startswith("not scored: insufficient data")
        assert c["dropped_because"]["persistence"] == 32 - keep
    if status == "descriptive_only":
        assert rep["result"].startswith("scored, but NOT evidence")


def test_nothing_compared_is_never_a_success():
    """Reviewed head 5377419: result 'scored', adequate True, 0 common rows, MAE None."""
    rep = run(*sample(12))
    sp = rep["splits"][0]
    assert sp["test"]["pairs_scored_common"] == 0 and sp["adequate"] is False
    assert rep["result"].startswith("not scored: insufficient data") and "persistence" in rep["result"]
    assert rep["audit"]["evidence_ready"] is True            # the INPUT audit alone would have passed
    assert rep["comparison"]["status"] == "insufficient_data"  # the comparison verdict does not


def test_full_coverage_control_is_unchanged():
    rep = run(*sample(4), gap=4)
    sp = rep["splits"][0]
    assert sp["test"]["pairs_scored_common"] == 32 and sp["adequate"] and rep["result"] == "scored"
    assert sp["test"]["models"]["dala_fao56"]["overall"]["mae_mm"] == pytest.approx(EXPECTED_MAE)
    assert sp["comparison"]["pairs_dropped"] == 0 and sp["comparison"]["issue_dates_compared"] == 16


def test_synthetic_flag_keeps_its_warning_and_also_reports_nothing_scored():
    rep = run(*sample(12, synthetic=True))
    assert rep["label"] == "SYNTHETIC — NOT EVIDENCE"
    assert rep["result"].startswith("not scored: insufficient data") and "all data is synthetic" in rep["result"]


def test_many_raw_pairs_but_fewer_than_five_issue_dates_survive():
    """64 raw test pairs (4 fields × 16 dates); only 4 issue dates keep a baseline → 16 compared rows."""
    snaps, obs = sample(12, fields=("A", "B", "C", "D"))
    test_snaps = [s for s in snaps if s["issued_at"] >= START + timedelta(days=16 * 12)]
    dates = sorted({s["issued_at"] for s in test_snaps})[:4]
    for j, s in enumerate(x for x in test_snaps if x["issued_at"] in dates):
        t = s["issued_at"] - timedelta(hours=2)
        obs.append(dict(obs[0], field_id=s["field_id"], observed_at=t, entered_at=t, observation_id=f"base{j}"))
    sp = run(snaps, obs)["splits"][0]
    c = sp["comparison"]
    assert sp["test_pairs"] == 64 and c["pairs_compared"] == 16 and c["issue_dates_compared"] == 4
    assert c["status"] == "descriptive_only" and not sp["adequate"]
    assert any("issue dates" in w for w in sp["inadequate_because"])


def test_held_out_field_without_a_baseline_is_insufficient():
    """Three fields with fresh baselines for A and B only: the split that holds out C compares nothing."""
    snaps, obs = sample(12, fields=("A", "B", "C"))
    for j, s in enumerate(x for x in snaps if x["field_id"] != "C"):
        t = s["issued_at"] - timedelta(hours=2)
        obs.append(dict(obs[0], field_id=s["field_id"], observed_at=t, entered_at=t, observation_id=f"base{j}"))
    rep = run(snaps, obs)
    held_c = next(s for s in rep["splits"] if s["split"].endswith("C"))
    assert held_c["test_pairs"] > 0 and held_c["comparison"]["pairs_compared"] == 0
    assert held_c["comparison"]["status"] == "insufficient_data" and not held_c["adequate"]
    assert rep["result"] != "scored"


def test_final_period_gets_its_own_verdict_on_fixtures():
    snaps, obs = sample(4, n=48)   # 16 train dates, 16 test dates, 16 final dates
    rep = evaluate(snaps, obs, train_end=START + timedelta(days=16 * 4), final_start=START + timedelta(days=32 * 4), open_final=True)
    sp = rep["splits"][0]
    assert sp["final"]["pairs_scored_common"] == sp["final_comparison"]["pairs_compared"] > 0
    assert sp["final_comparison"]["status"] in {"eligible", "descriptive_only"}
    snaps2, obs2 = sample(12, n=48)  # final period with no usable baseline
    rep2 = evaluate(snaps2, obs2, train_end=START + timedelta(days=16 * 12), final_start=START + timedelta(days=32 * 12), open_final=True)
    assert rep2["splits"][0]["final_comparison"]["status"] == "insufficient_data"


# ---------------- 2. ten-day limit ----------------

def _aged(hours: float, tz=TZ):
    snaps, obs = sample(12, synthetic=True)
    dt = (START - timedelta(hours=hours)).astimezone(tz)
    row = dict(obs[0], observed_at=dt, entered_at=dt, observation_id="aged")
    return build_pairs(snaps[:1], [obs[0], row])[0][0]


@pytest.mark.parametrize("hours,used", [(239, True), (240, True), (240 + 1 / 3600, False), (241, False), (263, False), (264, False)])
def test_baseline_reading_is_at_most_240_hours_old(hours, used):
    assert (_aged(hours).persistence_mm is not None) is used


def test_age_limit_is_the_same_instant_in_any_offset():
    for tz in (timezone.utc, timezone(timedelta(hours=-11)), timezone(timedelta(hours=14))):
        assert _aged(240, tz).persistence_mm is not None
        assert _aged(240 + 1 / 3600, tz).persistence_mm is None


def test_reading_entered_after_issue_is_still_not_used():
    snaps, obs = sample(12, synthetic=True)
    dt = START - timedelta(hours=5)
    late = dict(obs[0], observed_at=dt, entered_at=START + timedelta(hours=1), observation_id="late")
    assert build_pairs(snaps[:1], [obs[0], late])[0][0].persistence_mm is None
