"""Pilot preparation gaps P8-11 (forecast file) and P8-12 (direct core readings). All data is fictional."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.pilot.records import CoreSample, Correction, FieldRecord, Observation, Participant, parse_record
from app.pilot.snapshot import snapshot_from_export
from app.pilot.store import PilotError, PilotStore

BISHKEK = timezone(timedelta(hours=6))
T = datetime(2026, 6, 10, 9, tzinfo=BISHKEK)
ROOT = Path(__file__).resolve().parents[2]

# Hand-worked core: container 50 g, wet 380 g, dry 320 g, volume 200 cm³.
# Water 60 g = 60 cm³, so theta = 60 / 200 = 0.30; bulk density = 270 / 200 = 1.35 g/cm³; w = 60 / 270 = 0.2222.
CORE = dict(top_cm=15, bottom_cm=25, wet_mass_g=380, dry_mass_g=320, tare_g=50, volume_cm3=200, oven_temp_c=105, dried_hours=24)


def core_obs(core=None, **kw):
    base = dict(observation_id="SYN-O-CORE1", field_id="SYN-F-TEST", obs_kind="soil_moisture", observed_at=T, entered_at=T + timedelta(hours=26),
                value=0.30, unit="m3/m3", depth_cm=20, core={**CORE, **(core or {})}, synthetic=True)
    return Observation(**{**base, **kw})


def make_store(tmp_path, **field):
    st = PilotStore(tmp_path / "store")
    st.add(Participant(participant_id="SYN-P-TEST", consent_version="en-0.1", consent_given_at=T, consent_area_check=True, consent_moisture_readings=True,
                       consent_prediction_followup=True, consent_anonymised_reuse=True, synthetic=True))
    st.add(FieldRecord(**{**dict(field_id="SYN-F-TEST", participant_id="SYN-P-TEST", crop="potato", centre_lat_2dp=42.81, centre_lon_2dp=74.64,
                                 dala_area_ha=1.0, synthetic=True), **field}))
    return st


# ── P8-12: direct core readings ──

def test_core_of_known_volume_matches_the_hand_calculation():
    c = CoreSample(**CORE)
    assert c.theta() == pytest.approx(0.30, abs=1e-12) and c.bulk_density() == pytest.approx(1.35, abs=1e-12)
    # the water mass over the volume, without going through bulk density
    assert c.theta() == pytest.approx((380 - 320) / 200, abs=1e-12)


def test_disturbed_sample_uses_an_earlier_bulk_density():
    c = CoreSample(**{**CORE, "volume_cm3": None, "bulk_density_g_cm3": 1.35, "bulk_density_source": "core SYN-O-CORE1"})
    assert c.theta() == pytest.approx(60 / 270 * 1.35, abs=1e-12)


@pytest.mark.parametrize("change, message", [
    ({"wet_mass_g": 310}, "swapped"),
    ({"tare_g": 320}, "empty container"),
    ({"volume_cm3": None}, "either volume_cm3"),
    ({"bulk_density_g_cm3": 1.3, "bulk_density_source": "core 1"}, "not both"),
    ({"volume_cm3": None, "bulk_density_g_cm3": 1.3}, "which core"),
    ({"volume_cm3": 100}, "2.65"),
    ({"bottom_cm": 15}, "below its top"),
])
def test_impossible_cores_are_refused(change, message):
    with pytest.raises(ValueError, match=message):
        CoreSample(**{**CORE, **change})


def test_core_value_must_match_its_weighings():
    for v in (0.295, 0.305):
        assert core_obs(value=v).value == v
    for v in (0.294, 0.306, 0.222):  # 0.222 is the mass-based ratio typed by mistake
        with pytest.raises(ValueError, match="does not match the core weighings"):
            core_obs(value=v)


def test_core_observation_rules():
    with pytest.raises(ValueError, match="middle of the core"):
        core_obs(depth_cm=25)
    with pytest.raises(ValueError, match="end of drying"):
        core_obs(entered_at=T + timedelta(hours=23))
    with pytest.raises(ValueError, match="measured directly"):
        core_obs(calibration={"method": "none"})
    with pytest.raises(ValueError, match="measured directly"):
        core_obs(sensor_model="fictional TDR")
    with pytest.raises(ValueError, match="only for soil moisture"):
        Observation(observation_id="SYN-O-RAIN", field_id="SYN-F-TEST", obs_kind="rain", observed_at=T, entered_at=T, value=3, unit="mm", core=CORE)
    with pytest.raises(ValueError, match="or the core weighings"):
        Observation(**{**core_obs().model_dump(), "core": None})


def test_core_in_the_store_export_audit_and_correction(tmp_path):
    st = make_store(tmp_path)
    now = T + timedelta(hours=27)
    assert st.add(core_obs(), now=now).warnings == []
    assert st.audit(now=now)["fields"][0]["moisture_from_cores"] == 1 and st.audit(now=now)["fields"][0]["moisture_uncalibrated"] == 0
    st.export(tmp_path / "out", include_synthetic=True)
    assert "core.volume_cm3" in (tmp_path / "out" / "observations.csv").read_text().splitlines()[0]
    fix = dict(correction_id="SYN-C-0001", observation_id="SYN-O-CORE1", corrected_at=now, reason="wrong dry weight", synthetic=True)
    with pytest.raises(PilotError, match="weighings"):
        st.add(Correction(**fix, new_value=0.25), now=now)
    st.add(Correction(**fix, retract=True), now=now)
    assert st.effective_observations() == []


def test_core_warnings_for_drying_and_pore_space(tmp_path):
    st = make_store(tmp_path)
    now = T + timedelta(hours=60)
    w = st.add(core_obs({"oven_temp_c": 60}), now=now).warnings
    assert any("105 °C for at least 24 h" in x for x in w)
    # 1.35 g/cm³ leaves 1 - 1.35 / 2.65 = 0.49 pore space; 100 g of water in 200 cm³ is 0.50
    w = st.add(core_obs({"wet_mass_g": 420}, observation_id="SYN-O-CORE2", value=0.50), now=now).warnings
    assert any("more water" in x for x in w)


def test_core_reading_is_scored_like_a_calibrated_one():
    from test_evaluation import build_pairs, obs, snap, t

    row = obs("O-D1", t(1, 15), 0.26)
    direct = {**row, "calibration": None, "core": CORE}
    assert [p.obs_mm for p in build_pairs([snap()], [direct])[0]] == [p.obs_mm for p in build_pairs([snap()], [row])[0]] != []


def test_records_written_before_these_fields_still_load():
    d = json.loads(core_obs().model_dump_json())
    d.pop("core")
    d["calibration"] = {"method": "factory", "calibrated_on": None, "a": None, "b": None, "note": None}
    assert parse_record(d).core is None


# ── P8-11: forecast file saved on the web page ──

NOW = datetime(2026, 6, 10, 4, tzinfo=timezone.utc)  # 10:00 in Bishkek


def export(**kw):
    rows = [{"date": f"2026-06-{d}", "d_end": 10.0 + d, "taw": 100.0, "raw": 50.0} for d in range(10, 18)]
    base = {"schema": "dala.forecast.export.v1", "issuedAt": "2026-06-10T03:00:00.000Z",
            "request": {"crop": "potato", "today": "2026-06-10", "areaHa": 1.0, "irrigationLog": {}},
            "response": {"schema": "dala.waterbalance.v2", "status": "ok", "engineVersion": "dala-fa-0.2.1",
                         "initialStates": {"recorded": {"replay": [], "branches": {"no_additional_irrigation": {"rows": rows, "firstRawCrossing": None}}}}}}
    return {**base, **kw}


def freeze(tmp_path, ex, now=NOW, **field):
    st = make_store(tmp_path, **field)
    return snapshot_from_export(ex, snapshot_id="SYN-S-0001", field=st.get_field("SYN-F-TEST"), now=now)


def test_forecast_file_becomes_a_snapshot(tmp_path):
    s, w = freeze(tmp_path, export())
    assert w == [] and s.synthetic
    assert s.issued_at == datetime(2026, 6, 10, 3, tzinfo=timezone.utc) and s.frozen_at == NOW
    assert s.inputs == export()["request"] and s.model_version == "dala-fa-0.2.1" and s.initial_state == "recorded"
    assert s.predicted_depletion_mm["2026-06-17"] == 27.0


@pytest.mark.parametrize("change, message", [
    ({"schema": "other"}, "not a DALA forecast file"),
    ({"request": None}, "no request"),
    ({"issuedAt": "yesterday"}, "no valid issue time"),
    ({"issuedAt": "2026-06-10T03:00:00"}, "no UTC offset"),
    ({"issuedAt": "2026-06-10T04:06:00Z"}, "in the future"),
    ({"request": {"crop": "maize", "today": "2026-06-10"}}, "another field"),
    ({"request": {"crop": "potato", "today": "2026-06-09"}}, "starts on 2026-06-09"),
    ({"request": {"crop": "potato", "today": "2026-06-10", "boundary": []}}, "must not be stored"),
    ({"response": {"status": "ok"}}, "engine version"),
])
def test_unusable_forecast_files_are_refused(tmp_path, change, message):
    with pytest.raises(ValueError, match=message):
        freeze(tmp_path, export(**change))


def test_forecast_file_must_be_frozen_within_24_hours(tmp_path):
    issued = datetime(2026, 6, 10, 3, tzinfo=timezone.utc)
    assert freeze(tmp_path / "a", export(), now=issued + timedelta(hours=24))[0].issued_at == issued
    with pytest.raises(ValueError, match="within 24 hours"):
        freeze(tmp_path / "b", export(), now=issued + timedelta(hours=24, seconds=1))


def test_issue_day_is_the_bishkek_day(tmp_path):
    # 19:00 UTC on 9 June is 01:00 on 10 June in Bishkek
    assert freeze(tmp_path, export(issuedAt="2026-06-09T19:00:00Z"))[0].issued_at.day == 9


def test_other_area_warns(tmp_path):
    assert "same field" in freeze(tmp_path, export(), dala_area_ha=1.2)[1][0]


def test_same_forecast_cannot_be_stored_twice(tmp_path):
    st = make_store(tmp_path)
    f = st.get_field("SYN-F-TEST")
    st.add(snapshot_from_export(export(), snapshot_id="SYN-S-0001", field=f, now=NOW)[0], now=NOW)
    with pytest.raises(PilotError, match="count it twice"):
        st.add(snapshot_from_export(export(), snapshot_id="SYN-S-0002", field=f, now=NOW)[0], now=NOW)


def test_late_file_is_refused_once_a_later_reading_is_known(tmp_path):
    """The outcome rule uses Bishkek days: 19:00 UTC on the 9th and 01:00 +06:00 on the 10th are the same day."""
    st = make_store(tmp_path)
    f = st.get_field("SYN-F-TEST")
    issued = "2026-06-09T19:00:00Z"
    def reading(i, at):
        return Observation(observation_id=i, field_id="SYN-F-TEST", obs_kind="soil_moisture", observed_at=at, entered_at=at, value=0.25,
                           unit="m3/m3", depth_cm=20, calibration={"method": "factory"}, synthetic=True)
    same_day = datetime(2026, 6, 10, 8, tzinfo=BISHKEK)
    now = datetime(2026, 6, 10, 9, tzinfo=BISHKEK)
    st.add(reading("SYN-O-SAME", same_day), now=now)
    snap = lambda i, n: snapshot_from_export(export(issuedAt=issued), snapshot_id=i, field=f, now=n)[0]  # noqa: E731
    assert st.add(snap("SYN-S-0001", now), now=now).status == "added"
    # the same day in Bishkek, but the next UTC day for a reading written with +06:00
    late = datetime(2026, 6, 11, 0, 30, tzinfo=BISHKEK)
    st.add(reading("SYN-O-NEXT", late), now=late)
    with pytest.raises(PilotError, match="would not be a forecast"):
        st.add(snap("SYN-S-0002", late), now=late)


def _cli():
    spec = importlib.util.spec_from_file_location("pilot_cli", ROOT / "scripts" / "pilot" / "pilot.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_command_line_reads_the_forecast_file(tmp_path, capsys):
    make_store(tmp_path)
    now = datetime.now(timezone.utc)
    ex = export(issuedAt=now.isoformat())
    ex["request"]["today"] = now.astimezone(BISHKEK).date().isoformat()
    f = tmp_path / "forecast.json"
    f.write_text(json.dumps(ex), encoding="utf-8")
    common = ["snapshot", "--store", str(tmp_path / "store"), "--field", "SYN-F-TEST"]
    cli = _cli()
    assert cli.main([*common, "--id", "SYN-S-0001", "--forecast", str(f)]) == 0
    assert "SYN-S-0001: added" in capsys.readouterr().out
    assert cli.main([*common, "--id", "SYN-S-0002", "--forecast", str(f)]) == 1  # the same forecast again
    assert cli.main([*common, "--id", "SYN-S-0003"]) == 2
    assert cli.main([*common, "--id", "SYN-S-0003", "--forecast", str(f), "--request", str(f)]) == 2
    assert cli.main([*common[:-1], "SYN-F-NONE", "--id", "SYN-S-0003", "--forecast", str(f)]) == 1
