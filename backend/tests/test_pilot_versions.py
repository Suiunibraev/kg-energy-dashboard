"""Morning review 19 Dec 2026, finding 4 (pilot store part): what was known at a past time.

A later correction must not change a view of the past. All data is fictional (synthetic=True, SYN- ids).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.pilot.records import Calibration, Correction, FieldRecord, Observation, Participant, Withdrawal
from app.pilot.store import PilotError, PilotStore

BISHKEK = timezone(timedelta(hours=6))
T0 = datetime(2025, 7, 1, 8, tzinfo=BISHKEK)
ISSUE = datetime(2025, 7, 2, 9, 30, tzinfo=BISHKEK)
CAL = Calibration(method="factory")


def h(n):
    return T0 + timedelta(hours=n)


@pytest.fixture()
def store(tmp_path):
    s = PilotStore(tmp_path)
    s.add(Participant(participant_id="SYN-P-TEST", consent_version="v1", consent_given_at=T0 - timedelta(days=1), consent_area_check=True,
                      consent_moisture_readings=True, consent_prediction_followup=True, consent_anonymised_reuse=False, synthetic=True), now=T0)
    s.add(FieldRecord(field_id="SYN-F-TEST", participant_id="SYN-P-TEST", crop="maize", centre_lat_2dp=42.81, centre_lon_2dp=74.63, synthetic=True), now=T0)
    s.add(Observation(observation_id="SYN-O-0001", field_id="SYN-F-TEST", obs_kind="soil_moisture", observed_at=T0, entered_at=h(1), value=0.25,
                      unit="m3/m3", depth_cm=20, calibration=CAL, synthetic=True), now=h(1))
    return s


def corr(cid, at, **kw):
    return Correction(correction_id=cid, observation_id="SYN-O-0001", corrected_at=at, reason="fictional fix", synthetic=True, **kw)


def val(s, as_of=None):
    rows = s.effective_observations(as_of)
    return [(r["observation_id"], r["value"], r["observed_at"]) for r in rows]


def test_correction_after_issue_does_not_change_the_view_at_issue(store):
    later = datetime(2026, 10, 1, tzinfo=BISHKEK)
    store.add(corr("SYN-C-0001", later, new_value=0.198), now=later)
    assert val(store, ISSUE) == [("SYN-O-0001", 0.25, T0.isoformat())]
    assert val(store) == [("SYN-O-0001", 0.198, T0.isoformat())]
    row = store.effective_observations()[0]
    assert row["corrected"] and row["version"] == 1 and [v["value"] for v in row["versions"]] == [0.25, 0.198]
    past = store.effective_observations(ISSUE)[0]
    assert not past["corrected"] and past["version"] == 0 and len(past["versions"]) == 1


def test_correction_before_issue_is_used_at_issue(store):
    store.add(corr("SYN-C-0001", h(5), new_value=0.21), now=h(5))
    assert val(store, ISSUE)[0][1] == 0.21
    assert val(store, h(4))[0][1] == 0.25


def test_delayed_entry_is_not_known_before_it_was_entered(store):
    store.add(Observation(observation_id="SYN-O-0002", field_id="SYN-F-TEST", obs_kind="soil_moisture", observed_at=h(20), entered_at=h(40),
                          value=0.22, unit="m3/m3", depth_cm=20, calibration=CAL, synthetic=True), now=h(40))
    assert [r[0] for r in val(store, h(30))] == ["SYN-O-0001"]
    assert [r[0] for r in val(store, h(41))] == ["SYN-O-0001", "SYN-O-0002"]


def test_altered_observation_time_applies_only_from_the_correction(store):
    store.add(corr("SYN-C-0001", h(48), new_observed_at=h(-24)), now=h(48))
    assert val(store, ISSUE)[0][2] == T0.isoformat()
    assert val(store)[0][2] == h(-24).isoformat()


def test_retraction_after_issue_keeps_the_past_view(store):
    store.add(corr("SYN-C-0001", h(48), retract=True), now=h(48))
    assert val(store, ISSUE) == [("SYN-O-0001", 0.25, T0.isoformat())]
    assert val(store) == []
    with pytest.raises(PilotError, match="already retracted"):
        store.add(corr("SYN-C-0002", h(49), new_value=0.2), now=h(49))


def test_multiple_corrections_in_order(store):
    store.add(corr("SYN-C-0001", h(10), new_value=0.24), now=h(10))
    store.add(corr("SYN-C-0002", h(30), new_value=0.23), now=h(30))
    store.add(corr("SYN-C-0003", h(50), new_value=0.22), now=h(50))
    assert [val(store, h(x))[0][1] for x in (2, 11, 31, 51)] == [0.25, 0.24, 0.23, 0.22]
    assert [v["source"] for v in store.effective_observations()[0]["versions"]] == ["SYN-O-0001", "SYN-C-0001", "SYN-C-0002", "SYN-C-0003"]


def test_backdated_or_future_corrections_are_refused(store):
    with pytest.raises(PilotError, match="more than 1 hour before"):
        store.add(corr("SYN-C-0001", h(2), new_value=0.2), now=h(30))
    with pytest.raises(PilotError, match="future"):
        store.add(corr("SYN-C-0002", h(40), new_value=0.2), now=h(30))


def test_withdrawal_blocks_new_records_and_leaves_every_view(store, tmp_path):
    store.add(Withdrawal(withdrawal_id="SYN-W-0001", participant_id="SYN-P-TEST", withdrawn_at=h(60), synthetic=True), now=h(60))
    assert store.withdrawn_participants() == {"SYN-P-TEST"}
    assert store.effective_observations() == [] and store.effective_observations(ISSUE) == []
    assert len(store.effective_observations(respect_consent=False)) == 1
    with pytest.raises(PilotError, match="withdrew"):
        store.add(Observation(observation_id="SYN-O-0009", field_id="SYN-F-TEST", obs_kind="rain", observed_at=h(61), entered_at=h(61), value=1.0,
                              unit="mm", synthetic=True), now=h(61))
    gone = store.delete_participant("SYN-P-TEST", now=h(70))
    assert gone["removed"]["withdrawal"] == 1
    assert store.records() == []
