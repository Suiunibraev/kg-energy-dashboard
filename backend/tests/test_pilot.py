"""Phase 8 pilot capture: records, units, consent, repeats, corrections, export, deletion, snapshots.
All data is fictional (synthetic=True, SYN- ids)."""
from __future__ import annotations

import json
import stat
from datetime import date, datetime, timedelta, timezone

import pytest

from app.pilot import dryrun
from app.pilot.records import Calibration, FieldRecord, Observation, Participant, PredictionSnapshot
from app.pilot.snapshot import canonical_sha256, snapshot_from_response
from app.pilot.store import ContactBook, PilotError, PilotStore
from app.pilot.units import UnitError, area_to_ha, depth_to_mm, flow_time_to_mm, moisture_to_m3m3, round_location, volume_to_mm

BISHKEK = timezone(timedelta(hours=6))
T = datetime(2025, 7, 1, 8, tzinfo=BISHKEK)


@pytest.fixture(scope="module")
def dry():
    return dryrun.run()


def outcome(d, prefix):
    hits = [s for s in d["steps"] if s["step"].startswith(prefix)]
    assert len(hits) == 1, prefix
    return hits[0]


def test_dry_run_is_labelled_synthetic(dry):
    assert dry["label"].startswith("SYNTHETIC")
    assert dry["audit"]["synthetic_records"] == dry["audit"]["counts"]["participant"] + dry["audit"]["counts"]["field"] + dry["audit"]["counts"]["observation"] + dry["audit"]["counts"].get("correction", 0) + dry["audit"]["counts"]["snapshot"]


@pytest.mark.parametrize("prefix", ["WRONG UNIT: moisture typed as 27", "WRONG UNIT: rain recorded in cm", "WRONG UNIT: gravimetric", "WRONG UNIT: unknown area unit",
                                    "MISSING: moisture without depth", "MISSING: rain with no value", "MISSING: naive timestamp",
                                    "REPEAT: same id, different value", "CONSENT:", "PRIVACY: phone", "PRIVACY: field with an unrounded",
                                    "LATE SNAPSHOT", "snapshot for participant B"])
def test_dry_run_refuses(dry, prefix):
    assert outcome(dry, prefix)["outcome"] == "refused"


def test_dry_run_repeats_and_warnings(dry):
    assert outcome(dry, "REPEAT: same record entered twice")["outcome"] == "repeat"
    w = outcome(dry, "REPEAT: new id, same reading")["warnings"]
    assert any("possible duplicate of SYN-O-0002" in x for x in w)
    assert any("5 days after" in x for x in outcome(dry, "LATE ENTRY")["warnings"])
    assert any("uncalibrated" in x for x in outcome(dry, "UNCALIBRATED")["warnings"])


def test_dry_run_corrections_export_deletion(dry):
    assert dry["effective_rain_SYN_O_0002"] == 6.0
    assert dry["duplicate_retracted"]
    assert dry["export"]["contacts_absent_from_export"]
    assert dry["export"]["real_only_export_records"] == 0  # synthetic never leaks into a real export
    assert dry["deletion"]["records_left_for_participant"] == 0 and not dry["deletion"]["contact_left"]
    f = dry["audit"]["fields"][0]
    assert f["moisture_gaps_over_days"]["gaps"] == [["2025-07-11", "2025-07-25"]]  # the missing readings are reported, not filled


def test_snapshot_freezes_version_and_inputs(dry):
    s = dry["snapshot"]
    assert s["model_version"] == "dala-fa-0.2.0" and s["response_schema"] == "dala.waterbalance.v2"
    assert len(s["inputs_sha256"]) == 64


# ── units ──

def test_units():
    assert depth_to_mm(1, "in") == 25.4 and depth_to_mm(2, "cm") == 20
    assert area_to_ha(150, "sotka") == pytest.approx(1.5) and area_to_ha(5000, "m²") == pytest.approx(0.5)
    assert volume_to_mm(150, 1.5) == pytest.approx(10.0)  # 1 mm on 1 ha = 10 m³
    assert flow_time_to_mm(25, 90, 1.5) == pytest.approx(25 * 5400 / 1000 / 15)
    assert moisture_to_m3m3(24, "%") == 0.24 and moisture_to_m3m3(0.24, "m3/m3") == 0.24
    assert round_location(42.81234, 74.63456) == (42.81, 74.63)
    for bad in [lambda: depth_to_mm(1, "ft"), lambda: area_to_ha(1, "gektar"), lambda: moisture_to_m3m3(20, "grav%"), lambda: volume_to_mm(1, 0)]:
        with pytest.raises(UnitError):
            bad()


# ── store rules ──

def _p(pid="SYN-P-TEST", **kw):
    d = dict(participant_id=pid, consent_version="v1", consent_given_at=T, consent_area_check=True, consent_moisture_readings=True,
             consent_prediction_followup=True, consent_anonymised_reuse=False, synthetic=True)
    d.update(kw)
    return Participant(**d)


def _f(fid="SYN-F-TEST", pid="SYN-P-TEST", **kw):
    d = dict(field_id=fid, participant_id=pid, crop="maize", centre_lat_2dp=42.81, centre_lon_2dp=74.63, synthetic=True)
    d.update(kw)
    return FieldRecord(**d)


def _rain(oid="SYN-O-TEST", **kw):
    d = dict(observation_id=oid, field_id="SYN-F-TEST", obs_kind="rain", observed_at=T, entered_at=T, value=5.0, unit="mm", synthetic=True)
    d.update(kw)
    return Observation(**d)


def test_withdrawn_participant_gets_no_new_records(tmp_path):
    s = PilotStore(tmp_path)
    s.add(_p(withdrawn_at=T + timedelta(days=1)), now=T)
    with pytest.raises(PilotError, match="withdrew"):
        s.add(_f(), now=T)


def test_real_and_synthetic_are_never_mixed(tmp_path):
    s = PilotStore(tmp_path)
    s.add(_p(), now=T)
    with pytest.raises(PilotError, match="mixed"):
        s.add(_f(synthetic=False), now=T)


def test_future_observation_refused_and_order_of_times_checked(tmp_path):
    s = PilotStore(tmp_path)
    s.add(_p(), now=T)
    s.add(_f(), now=T)
    with pytest.raises(PilotError, match="future"):
        s.add(_rain(observed_at=T + timedelta(days=2), entered_at=T + timedelta(days=2)), now=T)
    with pytest.raises(ValueError, match="entered_at is before"):
        _rain(entered_at=T - timedelta(hours=1))


def test_reference_area_needs_uncertainty_and_consent(tmp_path):
    with pytest.raises(ValueError):
        _f(area_reference={"reference_ha": 1.0, "source": "farmer_estimate"})
    s = PilotStore(tmp_path)
    s.add(_p(consent_area_check=False), now=T)
    with pytest.raises(PilotError, match="area check"):
        s.add(_f(area_reference={"reference_ha": 1.0, "source": "farmer_estimate", "uncertainty_ha": 0.2}), now=T)


def test_site_calibration_needs_coefficients():
    with pytest.raises(ValueError, match="coefficients"):
        Calibration(method="gravimetric_site")


def test_hand_edited_file_reports_the_line(tmp_path):
    s = PilotStore(tmp_path)
    s.add(_p(), now=T)
    with s.path.open("a") as f:
        f.write('{"kind": "observation", "observation_id": "bad"}\n')
    with pytest.raises(PilotError, match="line 2"):
        s.records()


def test_contacts_file_is_private_and_separate(tmp_path):
    c = ContactBook(tmp_path / "private" / "contacts.json")
    c.set("SYN-P-TEST", name="Fictional", phone="+000")
    assert stat.S_IMODE((tmp_path / "private" / "contacts.json").stat().st_mode) == 0o600
    s = PilotStore(tmp_path / "data")
    s.add(_p(), now=T)
    out = s.export(tmp_path / "exp", include_synthetic=True)
    blob = "".join((tmp_path / "exp" / f).read_text() for f in out["files"])
    assert "Fictional" not in blob and "+000" not in blob
    assert s.delete_participant("SYN-P-TEST", contacts=c, now=T)["contact_removed"]
    assert json.loads((tmp_path / "data" / "deletions.log").read_text().splitlines()[0])["participant_id"] == "SYN-P-TEST"


def test_deletion_is_atomic_rewrite_and_keeps_others(tmp_path):
    s = PilotStore(tmp_path)
    for i in ("AAAA", "BBBB"):
        s.add(_p(f"SYN-P-{i}"), now=T)
        s.add(_f(f"SYN-F-{i}", f"SYN-P-{i}"), now=T)
        s.add(_rain(f"SYN-O-{i}", field_id=f"SYN-F-{i}"), now=T)
    s.delete_participant("SYN-P-AAAA", now=T)
    ids = {getattr(r, f"{r.kind}_id") for r in s.records()}
    assert ids == {"SYN-P-BBBB", "SYN-F-BBBB", "SYN-O-BBBB"}
    assert not list(tmp_path.glob(".records.*.tmp"))


# ── snapshots ──

def test_snapshot_refuses_identifying_keys():
    with pytest.raises(ValueError, match="must not be stored"):
        snapshot_from_response(snapshot_id="SYN-S-TEST", field_id="SYN-F-TEST", request={"name": "x"}, response={}, issued_at=T)


def test_snapshot_hash_is_order_independent():
    assert canonical_sha256({"a": 1, "b": [1, 2]}) == canonical_sha256({"b": [1, 2], "a": 1})


def test_snapshot_from_unknown_start_uses_intermediate_and_says_so():
    rows = [{"date": "2025-07-04", "d_end": 10.0, "taw": 100.0, "raw": 50.0}]
    resp = {"schema": "dala.waterbalance.v2", "status": "ok", "initialStates": {"wet": {}, "intermediate": {"replay": [], "branches": {"no_additional_irrigation": {"rows": rows, "firstRawCrossing": None}}}, "dry": {}}}
    s = snapshot_from_response(snapshot_id="SYN-S-TEST", field_id="SYN-F-TEST", request={"crop": "maize"}, response=resp, issued_at=T, synthetic=True)
    assert s.initial_state == "intermediate" and s.predicted_depletion_mm == {"2025-07-04": 10.0}
    assert isinstance(s, PredictionSnapshot)


def test_snapshot_needs_aware_issue_time():
    with pytest.raises(ValueError):
        snapshot_from_response(snapshot_id="SYN-S-TEST", field_id="SYN-F-TEST", request={}, issued_at=datetime(2025, 7, 1),
                               response={"initialStates": {"recorded": {"replay": [{"date": "2025-07-01", "d_end": 1.0}]}}})


def test_planting_date_is_a_date():
    assert _f(planting_date="2025-05-01").planting_date == date(2025, 5, 1)


def test_irrigation_needs_gross_or_net_basis():
    base = dict(observation_id="SYN-O-IRR1", field_id="SYN-F-TEST", obs_kind="irrigation", observed_at=datetime(2025, 7, 6, 6, tzinfo=BISHKEK),
                entered_at=datetime(2025, 7, 6, 9, tzinfo=BISHKEK), value=8.9, unit="mm", synthetic=True)
    with pytest.raises(ValueError, match="depth_basis"):
        Observation(**base)
    assert Observation(**base, depth_basis="gross").depth_basis == "gross"
    with pytest.raises(ValueError, match="only for irrigation"):
        Observation(**{**base, "obs_kind": "rain"}, depth_basis="net")
