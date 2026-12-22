"""Pilot preparation gaps P8-11 (forecast file) and P8-12 (direct core readings). All data is fictional."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.pilot.records import CoreSample, Correction, FieldRecord, Observation, Participant, Retraction, parse_record
from app.pilot.snapshot import snapshot_from_export, snapshot_from_response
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
    # 1.35 g/cm³ leaves 1 - 1.35 / 2.65 = 0.49 pore space; 110 g of water in 200 cm³ is 0.55
    w = st.add(core_obs({"wet_mass_g": 430}, observation_id="SYN-O-CORE2", value=0.55), now=now).warnings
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
            "request": {"crop": "potato", "plantingDate": "2026-05-01", "today": "2026-06-10", "areaHa": 1.0, "irrigationLog": {}, "weather": [],
                        "layers": [{"topM": 0, "bottomM": 1, "thetaFc": 0.3, "thetaWp": 0.14}]},
            "response": {"schema": "dala.waterbalance.v2", "status": "ok", "engineVersion": "dala-fa-0.2.1", "crop": {"key": "potato"},
                         "initialStates": {"recorded": {"replay": [], "branches": {"no_additional_irrigation": {"rows": rows, "firstRawCrossing": None}}}}}}
    return {**base, **kw}


def edited(part, **kw):
    ex = export()
    ex[part] = {**ex[part], **kw}
    return ex


def with_rows(change):
    ex = export()
    b = ex["response"]["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]
    b["rows"] = change([dict(r) for r in b["rows"]])
    return ex


def freeze(tmp_path, ex, now=NOW, confirm=False, **field):
    st = make_store(tmp_path, **field)
    return snapshot_from_export(ex, snapshot_id="SYN-S-0001", field=st.get_field("SYN-F-TEST"), now=now, same_field_confirmed=confirm)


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
    (edited("request", crop="maize"), "another field"),
    (edited("request", today="2026-06-09"), "starts on 2026-06-09"),
    *[(edited("request", **{k: "x"}), "must not be stored") for k in ("boundary", "farmerName", "fieldName", "lat", "comment", "geometry")],
    (edited("request", areaHa=None), "areaHa"),
    (edited("request", areaHa="1.0"), "areaHa"),
    (edited("request", areaHa=True), "areaHa"),
    (edited("request", layers=[{"topM": 0, "bottomM": 1, "thetaFc": "0.3", "thetaWp": 0.14}]), "thetaFc"),
    (edited("request", layers=[{"topM": 0, "bottomM": 1, "thetaFc": 0.1, "thetaWp": 0.4}]), "impossible soil"),
    (edited("request", irrigationLog={"2026-06-09": -5.0}), "negative"),
    (edited("request", weather=[{"date": "2026-06-09", "kind": "farmer_x"}]), "free text"),
    (edited("response", engineVersion="0555123456"), "engine version"),
    *[(with_rows(lambda r, k=k: [{**r[0], k: 10**400}]), "damaged") for k in ("d_end", "taw", "raw")],
    (with_rows(lambda r: [{**r[0], "d_end": "1.0"}]), "damaged"),
    (with_rows(lambda r: [{**r[0], "date": (datetime(2026, 6, 10) + timedelta(days=i)).date().isoformat()} for i in range(17)]), "do not follow on"),
    (edited("request", areaHa=float("nan")), "not a number"),
    (edited("request", irrigationLog={"call 0555 123456": 3.0}), "unreadable date"),
    (edited("request", schedules={"Farmer X": {}}), "free text"),
    (edited("response", engineVersion=None), "engine version"),
    (edited("response", engineVersion="=HYPERLINK(1)"), "engine version"),
    (edited("response", schema="dala.waterbalance.v1"), "response version"),
    (edited("response", schema=None), "response version"),
    (edited("response", status="out_of_season"), "no usable forecast"),
    (edited("response", status="incomplete_history"), "no usable forecast"),
    (edited("response", crop={"key": "maize"}), "another crop than its request"),
    (edited("response", initialStates=[]), "damaged"),
    (edited("response", initialStates={"recorded": "x"}), "damaged"),
    (with_rows(lambda r: []), "do not follow on"),
    (with_rows(lambda r: r[5:]), "do not follow on"),
    (with_rows(lambda r: r[:2] + r[3:]), "do not follow on"),
    (with_rows(lambda r: [{**r[0], "d_end": None}]), "damaged"),
    (with_rows(lambda r: [{"d_end": 1, "taw": 2, "raw": 1}]), "damaged"),
    (with_rows(lambda r: [{**r[0], "d_end": -500}]), "not physical"),
    (with_rows(lambda r: [{**r[0], "d_end": 101}]), "not physical"),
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


def test_cleared_start_date_is_accepted(tmp_path):
    """Second review, D1: the page sent "" when the date input was cleared; the planner reads it as today."""
    for v in ("", None):
        assert freeze(tmp_path / str(v), edited("request", initialKind="depletion", initialDate=v, initialDepletionMm=5))[1] == []


def test_past_days_must_lead_up_to_the_issue_day(tmp_path):
    def past(*days):
        ex = export()
        ex["response"]["initialStates"]["recorded"]["replay"] = [{"date": f"2026-06-0{d}", "d_end": 5, "taw": 100, "raw": 50} for d in days]
        return ex

    assert freeze(tmp_path / "ok", past(8, 9))[1] == []
    for i, days in enumerate([(7, 9), (9, 9), (7, 8)]):
        with pytest.raises(ValueError, match="lead up"):
            freeze(tmp_path / str(i), past(*days))


def test_request_keys_of_the_page_are_all_accepted():
    """The page's request and the API model must agree, or every saved file would be refused."""
    import re

    from app.api.fields import WaterBalanceRequest

    src = (ROOT / "frontend" / "lib" / "land" / "analysis" / "payload.ts").read_text(encoding="utf-8")
    body = src[src.index("export function waterBalanceRequest"):]
    keys = re.findall(r"^    (\w+)[:,]", body[body.index("  return {"):body.index("\n  };")], re.M)
    assert len(keys) >= 19 and set(keys) <= set(WaterBalanceRequest.model_fields)


@pytest.mark.parametrize("field, message", [
    ({"dala_area_ha": None}, "no recorded area"),
    ({"dala_area_ha": 1.2}, "1.00 ha"),
    ({"planting_date": "2026-04-15"}, "planted"),
])
def test_doubt_about_the_field_must_be_confirmed(tmp_path, field, message):
    """Re-check of effc76a, R1: a warning after storing came too late; the wrong field was already scored."""
    with pytest.raises(ValueError, match=message):
        freeze(tmp_path / "a", export(), **field)
    s, w = freeze(tmp_path / "b", export(), confirm=True, **field)
    assert s.snapshot_id == "SYN-S-0001" and message in w[0]


def test_matching_field_needs_no_confirmation(tmp_path):
    assert freeze(tmp_path / "a", export(), planting_date="2026-05-01")[1] == []
    assert freeze(tmp_path / "b", export(), dala_area_ha=1.05)[1] == []  # 4.8 % apart


def two_fields(tmp_path):
    st = make_store(tmp_path)
    st.add(FieldRecord(field_id="SYN-F-OTHER", participant_id="SYN-P-TEST", crop="potato", centre_lat_2dp=42.81, centre_lon_2dp=74.64,
                       dala_area_ha=1.0, synthetic=True))
    return st


def frozen_as(st, sid, fid, now=NOW):
    return st.add(snapshot_from_export(export(), snapshot_id=sid, field=st.get_field(fid), now=now)[0], now=now)


def retraction(at=NOW, **kw):
    return Retraction(**{**dict(retraction_id="SYN-R-0001", snapshot_id="SYN-S-0001", retracted_at=at, reason="wrong field", synthetic=True), **kw})


def test_retracted_snapshot_is_kept_not_scored_and_frees_the_file(tmp_path):
    from app.evaluation.dataset import build_pairs, load_from_store

    st = two_fields(tmp_path)
    frozen_as(st, "SYN-S-0001", "SYN-F-OTHER")
    assert st.add(retraction(), now=NOW).status == "added"
    assert frozen_as(st, "SYN-S-0002", "SYN-F-TEST").status == "added"  # now under the right field
    at = NOW + timedelta(days=2)
    for i, fid in (("SYN-O-WRONG", "SYN-F-OTHER"), ("SYN-O-RIGHT", "SYN-F-TEST")):
        o = core_obs(observation_id=i, field_id=fid, observed_at=at, entered_at=at + timedelta(hours=26), value=0.25, core={"wet_mass_g": 370})
        st.add(o, now=o.entered_at)
    snaps, obs = load_from_store(st)
    assert [p.observation_id for p in build_pairs(snaps, obs)[0]] == ["SYN-O-RIGHT"]
    assert [r.snapshot_id for r in st.records() if r.kind == "snapshot"] == ["SYN-S-0001", "SYN-S-0002"]  # history stays
    a = {f["field_id"]: f for f in st.audit()["fields"]}
    assert (a["SYN-F-OTHER"]["snapshots"], a["SYN-F-OTHER"]["snapshots_retracted"], a["SYN-F-OTHER"]["snapshots_retracted_after_reading"]) == (0, 1, 0)
    assert (a["SYN-F-TEST"]["snapshots"], a["SYN-F-TEST"]["snapshots_retracted"]) == (1, 0)
    st.export(tmp_path / "out", include_synthetic=True)
    assert "wrong field" in (tmp_path / "out" / "retractions.csv").read_text()
    gone = st.delete_participant("SYN-P-TEST")["removed"]
    assert gone["retraction"] == 1 and st.records() == []


def test_retraction_after_the_outcome_is_counted_and_warned(tmp_path, capsys):
    """Dropping a forecast once its outcome is known could hide a bad one, so it must be visible."""
    st = two_fields(tmp_path)
    frozen_as(st, "SYN-S-0001", "SYN-F-TEST")
    o = core_obs(observed_at=NOW + timedelta(days=1), entered_at=NOW + timedelta(days=2, hours=3))
    st.add(o, now=o.entered_at)
    w = st.add(retraction(at=o.entered_at), now=o.entered_at).warnings
    assert "after a later reading" in w[0]
    assert [x["after_reading"] for x in st.retractions()] == [True]
    f = st.audit()["fields"][0]
    assert (f["snapshots_retracted"], f["snapshots_retracted_after_reading"]) == (1, 1)
    assert _cli("evaluation/evaluate.py").main(["audit", "--store", str(tmp_path / "store")]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["snapshots"] == 0 and rep["retractions"]["snapshots_retracted_after_reading"] == 1
    assert not rep["evidence_ready"] and any("retracted after a later reading" in x for x in rep["not_ready_because"])


@pytest.mark.parametrize("case", ["backdated", "backdated_not_entered_yet", "not_entered_yet", "future_entry", "re_dated", "before_any_reading"])
def test_retraction_after_a_reading_is_counted_whatever_the_typed_times_say(tmp_path, case):
    """Pre-check of 46252e4, M1: typed entry times decided the count, so it could read 0."""
    st = two_fields(tmp_path)
    frozen_as(st, "SYN-S-0001", "SYN-F-TEST")
    taken = NOW + timedelta(days=1)
    def reading(at, entered):  # noqa: E306
        return Observation(observation_id="SYN-O-0001", field_id="SYN-F-TEST", obs_kind="soil_moisture", observed_at=at, entered_at=entered, value=0.25,
                           unit="m3/m3", depth_cm=20, calibration={"method": "factory"}, synthetic=True)
    if case == "backdated":
        st.add(reading(taken, taken), now=taken)
        st.add(retraction(at=taken - timedelta(minutes=1)), now=taken + timedelta(minutes=30))
    elif case == "backdated_not_entered_yet":  # re-check of 9ee585a, R3
        st.add(retraction(at=taken - timedelta(minutes=5)), now=taken + timedelta(minutes=50))
        st.add(reading(taken, taken + timedelta(minutes=55)), now=taken + timedelta(minutes=55))
    elif case == "not_entered_yet":
        st.add(retraction(at=taken + timedelta(hours=1)), now=taken + timedelta(hours=1))
        st.add(reading(taken, taken + timedelta(days=1)), now=taken + timedelta(days=1))
    elif case == "future_entry":
        st.add(reading(taken, taken + timedelta(days=30)), now=taken)
        st.add(retraction(at=taken), now=taken)
    elif case == "re_dated":
        st.add(reading(NOW, NOW), now=NOW)
        st.add(Correction(correction_id="SYN-C-0001", observation_id="SYN-O-0001", corrected_at=taken, reason="wrong day", new_observed_at=taken, synthetic=True), now=taken)
        st.add(retraction(at=taken), now=taken)
    else:
        st.add(retraction(), now=NOW)
        st.add(reading(taken, taken), now=taken)
    n = 0 if case == "before_any_reading" else 1
    assert [x["after_reading"] for x in st.retractions()] == [n == 1]


def test_late_retraction_lowers_the_verdict(tmp_path):
    """Re-check of 9ee585a, R2: dropping the worst forecasts improved the score and the verdict stayed eligible.
    The rows are marked real only to exercise that path; they are generated."""
    from test_evaluation_review4 import START, sample

    from app.evaluation.pipeline import evaluate

    snaps, obs = sample(4, n=60)
    kw = dict(train_end=START + timedelta(days=20 * 4), final_start=START + timedelta(days=40 * 4), open_final=True)
    before = evaluate(snaps, obs, retractions=[], **kw)
    row = dict(retraction_id="R-0001", snapshot_id="A59", field_id="A", retracted_at="2025-09-01T10:00:00+06:00", reason="wrong field")
    assert before["result"] == "scored" and before["comparison"]["status"] == before["splits"][0]["final_comparison"]["status"] == "eligible"
    early = evaluate(snaps[:-2], obs, retractions=[{**row, "after_reading": False}], **kw)
    assert early["result"] == "scored" and early["retractions"]["snapshots_retracted"] == 1
    late = evaluate(snaps[:-2], obs, retractions=[{**row, "after_reading": True}], **kw)
    sp = late["splits"][0]
    for c in (late["comparison"], sp["comparison"], sp["final_comparison"]):
        assert c["status"] == "descriptive_only" and any("retracted after a later reading" in w for w in c["because"])
    assert "NOT evidence" in late["result"] and "retracted after a later reading" in late["result"] and "NOT EVIDENCE" in late["label"]
    assert not late["audit"]["evidence_ready"]
    assert late["retractions"]["rows"] == [{**row, "after_reading": True}]  # ids and reasons, for the reader


def test_evaluate_command_reports_a_late_retraction(tmp_path, capsys):
    """R2 end to end on the labelled synthetic store, with --out, where only one line is printed."""
    from app.evaluation import synthetic

    st = synthetic.generate(tmp_path / "store", n_fields=2, seed=7)
    s = [r for r in st.records() if r.kind == "snapshot"][-10]  # the very last one has no later reading
    now = datetime(2026, 12, 1, tzinfo=BISHKEK)
    st.add(retraction(at=now, snapshot_id=s.snapshot_id), now=now)
    out = tmp_path / "rep.json"
    assert _cli("evaluation/evaluate.py").main(["run", "--store", str(tmp_path / "store"), "--train-end", "2026-01-01", "--final-start", "2026-08-01", "--out", str(out)]) == 0
    assert "1 forecast(s) retracted after a later reading" in capsys.readouterr().out
    assert json.loads(out.read_text())["retractions"]["rows"][0]["reason"] == "wrong field"


def test_retracted_file_cannot_return_to_the_same_field(tmp_path):
    """Pre-check M2: a new freezing time would drop a reading taken in between."""
    st = two_fields(tmp_path)
    frozen_as(st, "SYN-S-0001", "SYN-F-TEST")
    st.add(retraction(), now=NOW)
    with pytest.raises(PilotError, match="retracted for SYN-F-TEST"):
        frozen_as(st, "SYN-S-0002", "SYN-F-TEST")
    with pytest.raises(PilotError, match="retracted by SYN-R-0001"):  # L1: not "repeat, delete the file"
        frozen_as(st, "SYN-S-0001", "SYN-F-TEST")
    assert frozen_as(st, "SYN-S-0003", "SYN-F-OTHER").status == "added"


def test_retraction_rules(tmp_path):
    st = two_fields(tmp_path)
    with pytest.raises(PilotError, match="unknown snapshot"):
        st.add(retraction(), now=NOW)
    frozen_as(st, "SYN-S-0001", "SYN-F-TEST")
    for kw, at, message in [
        ({}, NOW - timedelta(hours=1, minutes=1), "more than 1 hour"),
        ({}, NOW + timedelta(minutes=6), "in the future"),
        ({"retraction_id": "R-0001", "synthetic": False}, NOW, "mixed"),
    ]:
        with pytest.raises(PilotError, match=message):
            st.add(retraction(at=at, **kw), now=NOW)
    with pytest.raises(PilotError, match="cannot predate"):
        st.add(retraction(at=NOW - timedelta(minutes=30)), now=NOW)
    assert st.add(retraction(), now=NOW).status == "added"
    with pytest.raises(PilotError, match="already retracted by SYN-R-0001"):
        st.add(retraction(retraction_id="SYN-R-0002"), now=NOW)
    with pytest.raises(ValueError, match="phone"):
        retraction(reason="call +996 555 123 456")


@pytest.fixture()
def winter_export(monkeypatch):
    """A file as the page would save it once winter wheat is offered: the real planner's answer to a request with
    the test temperatures of test_fa_winter_wheat.py (soil and rain are synthetic)."""
    from fastapi.testclient import TestClient
    from test_fa_winter_wheat import body

    from app.main import app

    monkeypatch.setenv("DALA_EXPERIMENTAL_WINTER_WHEAT", "1")

    def make(**kw):
        req = body()
        req["winterWheat"] = {**req["winterWheat"], **kw}
        r = TestClient(app).post("/api/v1/fields/analysis/water-balance", json=req)
        assert r.status_code == 200, r.text
        day = datetime.fromisoformat(req["today"]).replace(hour=9, tzinfo=BISHKEK)
        return {"schema": "dala.forecast.export.v1", "issuedAt": day.isoformat(), "request": req, "response": r.json()}
    return make


def freeze_winter(tmp_path, ex):
    now = datetime.fromisoformat(ex["issuedAt"]) + timedelta(hours=1)
    return freeze(tmp_path, ex, now=now, crop="winter_wheat", dala_area_ha=ex["request"]["areaHa"], planting_date=ex["request"]["plantingDate"])


def test_winter_wheat_file_is_accepted(tmp_path, winter_export):
    ex = winter_export()
    s, w = freeze_winter(tmp_path, ex)
    assert w == [] and s.inputs["winterWheat"] == ex["request"]["winterWheat"] and s.predicted_depletion_mm


def _winter(ex, **kw):
    ex["request"]["winterWheat"].update(kw)


@pytest.mark.parametrize("change, message", [
    (lambda ex: ex["request"]["winterWheat"]["temperature"][0].update(date="grower Aibek"), "unreadable date"),
    (lambda ex: ex["request"]["winterWheat"]["temperature"][0].update(date="2022-02-30"), "unreadable date"),
    (lambda ex: ex["request"]["winterWheat"]["temperature"].append(dict(ex["request"]["winterWheat"]["temperature"][0])), "two temperatures"),
    (lambda ex: _winter(ex, floweringDate="call me"), "unreadable date"),
    (lambda ex: _winter(ex, floweringDate=""), "unreadable date"),
    (lambda ex: _winter(ex, floweringDate=(datetime.fromisoformat(ex["request"]["today"]) + timedelta(days=1)).date().isoformat()), "flowering"),
    (lambda ex: _winter(ex, floweringDate=ex["request"]["plantingDate"]), "flowering"),
    (lambda ex: _winter(ex, latitude=42.87), "one decimal"),
    (lambda ex: _winter(ex, latitude=42.874621), "one decimal"),
    (lambda ex: ex["request"].update(winterWheat=None), "winter wheat"),
])
def test_edited_winter_wheat_inputs_are_refused(tmp_path, winter_export, change, message):
    ex = winter_export()
    change(ex)
    with pytest.raises(ValueError, match=message):
        freeze_winter(tmp_path, ex)


def test_winter_wheat_inputs_with_another_crop_are_refused(tmp_path, winter_export):
    ex = export()
    ex["request"]["winterWheat"] = winter_export()["request"]["winterWheat"]
    with pytest.raises(ValueError, match="winter wheat"):
        freeze(tmp_path, ex)


def test_precise_latitude_is_refused_from_request_and_response_too(winter_export):
    ex = winter_export(latitude=42.8746)
    with pytest.raises(ValueError, match="one decimal"):
        snapshot_from_response(snapshot_id="SYN-S-0001", field_id="SYN-F-TEST", request=ex["request"], response=ex["response"], issued_at=NOW, synthetic=True)


def test_same_forecast_cannot_be_stored_twice(tmp_path):
    st = make_store(tmp_path)
    f = st.get_field("SYN-F-TEST")
    st.add(snapshot_from_export(export(), snapshot_id="SYN-S-0001", field=f, now=NOW)[0], now=NOW)
    with pytest.raises(PilotError, match="counts once"):
        st.add(snapshot_from_export(export(), snapshot_id="SYN-S-0002", field=f, now=NOW)[0], now=NOW)


def test_one_file_cannot_be_frozen_under_two_fields(tmp_path):
    """Fresh-thread review of a9ee47d, M1: two potato fields of the same size, one file."""
    st = make_store(tmp_path)
    st.add(FieldRecord(field_id="SYN-F-OTHER", participant_id="SYN-P-TEST", crop="potato", centre_lat_2dp=42.81, centre_lon_2dp=74.64,
                       dala_area_ha=1.0, synthetic=True))
    for i, fid in enumerate(("SYN-F-TEST", "SYN-F-OTHER")):
        s, _ = snapshot_from_export(export(), snapshot_id=f"SYN-S-000{i}", field=st.get_field(fid), now=NOW)
        if i == 0:
            assert st.add(s, now=NOW).status == "added"
        else:
            with pytest.raises(PilotError, match="SYN-S-0000 for SYN-F-TEST"):
                st.add(s, now=NOW)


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


def test_reading_taken_before_the_file_was_stored_is_not_scored(tmp_path):
    """Review F1: a core is entered days after it was taken, so the store cannot see it when the file is frozen."""
    from app.evaluation.dataset import build_pairs

    st = make_store(tmp_path)
    f = st.get_field("SYN-F-TEST")
    frozen = datetime(2026, 6, 11, 17, 30, tzinfo=BISHKEK)
    s, _ = snapshot_from_export(export(issuedAt="2026-06-10T18:00:00+06:00"), snapshot_id="SYN-S-0001", field=f, now=frozen)
    assert st.add(s, now=frozen).status == "added"
    for i, at in (("SYN-O-BEFORE", frozen), ("SYN-O-AFTER", frozen + timedelta(minutes=1))):
        o = core_obs(observation_id=i, observed_at=at, entered_at=at + timedelta(hours=26), value=0.25, core={"wet_mass_g": 370})
        st.add(o, now=o.entered_at)
    pairs, skipped = build_pairs([s], st.observation_versions())
    assert [p.observation_id for p in pairs] == ["SYN-O-AFTER"] and skipped == {"measured_before_freeze": 1}
    old = {k: v for k, v in s.model_dump(mode="json").items() if k != "frozen_at"}  # written before the field existed
    assert len(build_pairs([old], st.observation_versions())[0]) == 2


def test_core_in_doubt_is_not_scored():
    from test_evaluation import build_pairs, obs, snap, t

    row = {**obs("O-D1", t(1, 15), 0.26), "calibration": None}
    for bad in ({"dried_hours": 1}, {"oven_temp_c": 130}, {"wet_mass_g": 430}):
        pairs, skipped = build_pairs([snap()], [{**row, "core": {**CORE, **bad}}])
        assert pairs == [] and skipped == {"core_not_reliable": 1}


@pytest.mark.parametrize("core, value, message", [
    ({"volume_cm3": 2000}, 0.03, "bulk density 0.14"),
    ({"wet_mass_g": 700, "dry_mass_g": 510}, 0.95, "bulk density 2.30"),
    ({"volume_cm3": None, "bulk_density_g_cm3": 1.35, "bulk_density_source": "core SYN-O-CORE0", "tare_g": 0}, 0.253, "empty container is 0 g"),
    ({"oven_temp_c": 130}, 0.30, "may be too high"),
])
def test_doubtful_cores_warn(tmp_path, core, value, message):
    r = core_obs(core, value=value)
    assert any(message in w for w in make_store(tmp_path).add(r, now=T + timedelta(hours=27)).warnings)


def test_core_limits_follow_the_weighings():
    # loose wet soil: 132 g of water in 200 cm³ is 0.66, above the 0.65 limit for sensors
    assert core_obs({"wet_mass_g": 342, "dry_mass_g": 210}, value=0.66).value == 0.66
    assert core_obs({"wet_mass_g": 320}, value=0).value == 0
    assert core_obs({"top_cm": 0.1, "bottom_cm": 10.2}, depth_cm=5.65).depth_cm == 5.65
    with pytest.raises(ValueError, match="percentage"):
        core_obs(value=30)


def test_saturated_core_is_scored_and_a_time_correction_keeps_the_drying_rule(tmp_path):
    # dry 265 g in 200 cm³: bulk density 1.325, pore space 0.500
    c = {"tare_g": 0, "dry_mass_g": 265}
    assert CoreSample(**{**CORE, **c, "wet_mass_g": 365.4}).doubts() == []  # 0.502
    assert CoreSample(**{**CORE, **c, "wet_mass_g": 370.8}).doubts() == []  # 0.529
    assert CoreSample(**{**CORE, **c, "wet_mass_g": 371.2}).doubts() != []  # 0.531
    st = make_store(tmp_path)
    st.add(core_obs(), now=T + timedelta(hours=26))  # dried 24 h, entered after 26 h
    now = T + timedelta(hours=30)
    fix = dict(observation_id="SYN-O-CORE1", corrected_at=now, reason="wrong time", synthetic=True)
    with pytest.raises(PilotError, match="already written down"):
        st.add(Correction(correction_id="SYN-C-0001", new_observed_at=T + timedelta(hours=2, minutes=1), **fix), now=now)
    assert st.add(Correction(correction_id="SYN-C-0002", new_observed_at=T + timedelta(hours=2), **fix), now=now).status == "added"


def test_long_drying_is_not_called_late(tmp_path):
    r = core_obs({"dried_hours": 73}, entered_at=T + timedelta(hours=74))
    assert make_store(tmp_path).add(r, now=T + timedelta(hours=75)).warnings == []


def _cli(path="pilot/pilot.py"):
    spec = importlib.util.spec_from_file_location("pilot_cli", ROOT / "scripts" / path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_command_line_reads_the_forecast_file(tmp_path, capsys):
    make_store(tmp_path)
    now = datetime.now(timezone.utc)
    ex = export(issuedAt=now.isoformat())
    today = now.astimezone(BISHKEK).date()
    ex["request"]["today"] = today.isoformat()
    for i, r in enumerate(ex["response"]["initialStates"]["recorded"]["branches"]["no_additional_irrigation"]["rows"]):
        r["date"] = (today + timedelta(days=i)).isoformat()
    f = tmp_path / "forecast.json"
    f.write_text(json.dumps(ex), encoding="utf-8")
    common = ["snapshot", "--store", str(tmp_path / "store"), "--field", "SYN-F-TEST"]
    cli = _cli()
    assert cli.main([*common, "--id", "SYN-S-0001", "--forecast", str(f)]) == 2  # did the grower see it?
    assert "--not-shown" in capsys.readouterr().err
    common.append("--shown")
    assert cli.main([*common, "--id", "SYN-S-0001", "--forecast", str(f)]) == 0
    assert next(r for r in PilotStore(tmp_path / "store").records() if r.kind == "snapshot").shown_to_grower
    assert "SYN-S-0001: added" in capsys.readouterr().out
    assert cli.main([*common, "--id", "SYN-S-0002", "--forecast", str(f)]) == 1  # the same forecast again
    assert cli.main([*common, "--id", "SYN-S-0001", "--forecast", str(f)]) == 0  # the same command again
    assert "repeat" in capsys.readouterr().out
    # the wrong field first: refused before anything is stored, then confirmed, then retracted
    PilotStore(tmp_path / "store").add(FieldRecord(field_id="SYN-F-OTHER", participant_id="SYN-P-TEST", crop="potato", centre_lat_2dp=42.81,
                                                   centre_lon_2dp=74.64, dala_area_ha=2.0, synthetic=True))
    ex["issuedAt"] = (now + timedelta(milliseconds=1)).isoformat()
    second = tmp_path / "second.json"
    second.write_text(json.dumps(ex), encoding="utf-8")
    other = ["snapshot", "--store", str(tmp_path / "store"), "--field", "SYN-F-OTHER", "--id", "SYN-S-0009", "--not-shown", "--forecast", str(second)]
    capsys.readouterr()
    assert cli.main(other) == 1
    assert "--same-field" in capsys.readouterr().err
    assert not [r for r in PilotStore(tmp_path / "store").records() if r.kind == "snapshot" and r.snapshot_id == "SYN-S-0009"]
    assert cli.main([*other, "--same-field"]) == 0
    assert "2.00 ha" in capsys.readouterr().out
    retract = ["retract", "--store", str(tmp_path / "store"), "--snapshot", "SYN-S-0009", "--id", "SYN-R-0009", "--reason", "wrong field"]
    assert cli.main(retract) == 0 and "SYN-R-0009: added" in capsys.readouterr().out
    assert cli.main([*retract[:-3], "SYN-R-0010", "--reason", "again"]) == 1
    assert cli.main([*common, "--id", "SYN-S-0003", "--forecast", str(tmp_path / "missing.json")]) == 1
    deep = tmp_path / "deep.json"
    deep.write_text("[" * 200_000, encoding="utf-8")
    assert cli.main([*common, "--id", "SYN-S-0003", "--forecast", str(deep)]) == 1
    deep.write_text(" " * 5_000_001, encoding="utf-8")
    assert cli.main([*common, "--id", "SYN-S-0003", "--forecast", str(deep)]) == 1
    assert "too large" in capsys.readouterr().err
    assert cli.main(["delete", "--store", str(tmp_path / "store"), "--contacts", str(tmp_path / "typo.json"), "--participant", "SYN-P-TEST"]) == 1
    assert PilotStore(tmp_path / "store").get_field("SYN-F-TEST")  # nothing was deleted
    assert cli.main([*common, "--id", "SYN-S-0003"]) == 2
    assert cli.main([*common, "--id", "SYN-S-0003", "--forecast", str(f), "--request", str(f)]) == 2
    assert cli.main([*common[:-2], "SYN-F-NONE", "--not-shown", "--id", "SYN-S-0003", "--forecast", str(f)]) == 1


def _asked_with_ranges(soil_map):
    """A real answer of the API to a request that asks for ranges, as the page saves it (synthetic field)."""
    from fastapi.testclient import TestClient

    from app.main import app
    weather = [{"date": f"2026-06-{d:02d}", "kind": "model_past" if d < 10 else "forecast", "et0": 5.0, "rain": 0.0, "u2": 2.0, "rhMin": 40.0} for d in range(1, 18)]
    request = {**export()["request"], "weather": weather, "initialKind": "depletion", "initialDate": "2026-06-10", "initialDepletionMm": 20.0,
               "ranges": {"soilMap": soil_map}}
    r = TestClient(app).post("/api/v1/fields/analysis/water-balance", json=request)
    assert r.status_code == 200 and r.json()["ranges"]["status"] == "ok", r.text[:300]
    return export(request=request, response=r.json())


@pytest.mark.parametrize("soil_map", [None, [{"topM": 0, "bottomM": 1, "fc": [0.24, 0.3, 0.36], "wp": [0.1, 0.14, 0.18], "stones": [0, 0, 0]}]])
def test_a_forecast_asked_with_ranges_is_accepted_and_keeps_the_request(tmp_path, soil_map):
    """Merge of PRs 37 and 43: strict checking refused the three map values, so no file of a mapped soil could be stored."""
    ex = json.loads(json.dumps(_asked_with_ranges(soil_map)))
    snap, warnings = freeze(tmp_path, ex)
    assert warnings == [] and snap.inputs["ranges"] == {"soilMap": soil_map}


def test_a_ranges_option_cannot_carry_a_place(tmp_path):
    for ranges in ({"soilMap": None, "lat": 42.8}, {"soilMap": [{"topM": 0, "bottomM": 1, "fc": ["0.2", 0.3, 0.4], "wp": [0.1, 0.1, 0.1], "stones": [0, 0, 0]}]},
                   {"soilMap": [{"topM": 0, "bottomM": 1, "fc": [0.2, 0.3], "wp": [0.1, 0.1, 0.1], "stones": [0, 0, 0]}]}):
        with pytest.raises(ValueError):
            freeze(tmp_path, edited("request", ranges=ranges))
