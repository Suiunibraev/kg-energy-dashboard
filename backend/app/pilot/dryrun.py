"""
SYNTHETIC pilot dry run (Phase 8). Every person, field, reading and number here is fictional and
marked synthetic=True with SYN- ids. It exercises the capture workflow end to end, including the
mistakes a field team will make, and is NOT validation evidence of any kind.

Run: python scripts/pilot/dry_run.py  (writes docs/reports/pilot/dry_run.json)
"""
from __future__ import annotations

import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .records import AreaReference, Calibration, Correction, FieldRecord, Observation, Participant
from .snapshot import snapshot_from_response
from .store import ContactBook, PilotError, PilotStore
from .units import UnitError, area_to_ha, depth_to_mm, flow_time_to_mm, moisture_to_m3m3, round_location

BISHKEK = timezone(timedelta(hours=6))
T0 = datetime(2025, 7, 1, 8, 0, tzinfo=BISHKEK)


def _t(day: int, hour: int = 8) -> datetime:
    return T0 + timedelta(days=day, hours=hour - 8)


def _weather(today: str) -> list[dict]:
    """Fictional flat weather: ET0 5 mm/day, rain 0 except two fictional showers."""
    start = date(2025, 5, 1)
    out = []
    for i in range(0, 120):
        d = (start + timedelta(days=i)).isoformat()
        rain = 8.0 if d in ("2025-07-05", "2025-07-19") else 0.0
        out.append({"date": d, "kind": "forecast" if d > today else ("today_partial" if d == today else "model_past"), "et0": 5.0, "rain": rain})
        if d >= "2025-07-31":
            break
    return out


def _wb_request(today: str, init_date: str, init_mm: float) -> dict:
    return {"crop": "maize", "plantingDate": "2025-05-01", "today": today, "areaHa": 1.5,
            "weather": [w for w in _weather(today) if w["date"] <= (date.fromisoformat(today) + timedelta(days=7)).isoformat()],
            "layers": [{"topM": 0, "bottomM": 1.5, "thetaFc": 0.30, "thetaWp": 0.14}],
            "initialKind": "depletion", "initialDate": init_date, "initialDepletionMm": init_mm, "kcClimateAdjust": False, "sensitivity": False}


def run(root: Path | None = None, contacts_path: Path | None = None) -> dict:
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    tmp = Path(tempfile.mkdtemp(prefix="dala-pilot-dryrun-"))
    store = PilotStore(root or tmp / "data")
    contacts = ContactBook(contacts_path or tmp / "private" / "contacts.json")
    log: list[dict] = []

    def step(name: str, fn):
        try:
            res = fn()
            status = getattr(res, "status", "ok")
            warnings = getattr(res, "warnings", [])
            log.append({"step": name, "outcome": status, "warnings": warnings})
        except (PilotError, UnitError, ValueError) as e:
            log.append({"step": name, "outcome": "refused", "reason": str(e).splitlines()[0] if "\n" not in str(e) else " ".join(str(e).split())[:240]})

    # 1. Participants (consent captured as separate ticks). B refuses moisture readings.
    pa = Participant(participant_id="SYN-P-AAAA", consent_version="pilot-consent-v1-draft", consent_given_at=_t(0), consent_area_check=True,
                     consent_moisture_readings=True, consent_prediction_followup=True, consent_anonymised_reuse=False, synthetic=True)
    pb = Participant(participant_id="SYN-P-BBBB", consent_version="pilot-consent-v1-draft", consent_given_at=_t(0), consent_area_check=True,
                     consent_moisture_readings=False, consent_prediction_followup=False, consent_anonymised_reuse=False, language="ru", synthetic=True)
    step("add participant A", lambda: store.add(pa, now=_t(0, 9)))
    step("add participant B", lambda: store.add(pb, now=_t(0, 9)))
    contacts.set("SYN-P-AAAA", name="Fictional Grower A", phone="+000 000 0001")
    contacts.set("SYN-P-BBBB", name="Fictional Grower B", phone="+000 000 0002")

    # 2. Fields with minimised location and an area reference with uncertainty (6 sotka = 0.06 ha).
    lat, lon = round_location(42.81234, 74.63456)
    fa = FieldRecord(field_id="SYN-F-AAA1", participant_id="SYN-P-AAAA", crop="maize", planting_date=date(2025, 5, 1), irrigation_method="furrow",
                     centre_lat_2dp=lat, centre_lon_2dp=lon, dala_area_ha=1.512,
                     area_reference=AreaReference(reference_ha=area_to_ha(150, "sotka"), source="land_document", uncertainty_ha=0.005), synthetic=True)
    fb = FieldRecord(field_id="SYN-F-BBB1", participant_id="SYN-P-BBBB", crop="potato", planting_date=date(2025, 4, 20), centre_lat_2dp=42.85,
                     centre_lon_2dp=74.7, dala_area_ha=0.63, area_reference=AreaReference(reference_ha=0.6, source="farmer_estimate", uncertainty_ha=0.1), synthetic=True)
    step("add field A", lambda: store.add(fa, now=_t(0, 9)))
    step("add field B", lambda: store.add(fb, now=_t(0, 9)))
    step("PRIVACY: field with an unrounded (exact) location refused",
         lambda: FieldRecord.model_validate({**fa.model_dump(), "field_id": "SYN-F-AAA2", "centre_lat_2dp": 42.81234}))

    cal = Calibration(method="gravimetric_site", calibrated_on=date(2025, 6, 28), a=0.02, b=0.0011, note="fictional coefficients")

    def obs(i, **kw):
        base = dict(observation_id=f"SYN-O-{i:04d}", field_id="SYN-F-AAA1", recorded_by="field_team", synthetic=True)
        base.update(kw)
        return Observation(**base)

    # 3. A prediction snapshot issued on day 3 BEFORE any later moisture reading.
    req = _wb_request("2025-07-04", "2025-07-03", 40.0)
    resp = client.post("/api/v1/fields/analysis/water-balance", json=req).json()
    snap = snapshot_from_response(snapshot_id="SYN-S-0001", field_id="SYN-F-AAA1", request=req, response=resp, issued_at=_t(3, 9), shown_to_grower=True, synthetic=True)
    step("freeze prediction snapshot before outcomes", lambda: store.add(snap, now=_t(3, 9)))
    step("snapshot for participant B (no follow-up consent) refused",
         lambda: store.add(snap.model_copy(update={"snapshot_id": "SYN-S-0002", "field_id": "SYN-F-BBB1"}), now=_t(3, 9)))

    # 4. Observations, with conversions done explicitly at capture.
    step("moisture day 3, 20 cm, entered as 24 vol% → 0.24", lambda: store.add(obs(1, obs_kind="soil_moisture", observed_at=_t(3), entered_at=_t(3, 10),
                                                                                  value=moisture_to_m3m3(24, "vol%"), unit="m3/m3", depth_cm=20, sensor_model="fictional TDR", calibration=cal), now=_t(3, 10)))
    step("rain day 4 written as 0.3 in → 7.62 mm", lambda: store.add(obs(2, obs_kind="rain", observed_at=_t(4, 18), entered_at=_t(4, 19), value=depth_to_mm(0.3, "in"), unit="mm", method="fictional gauge"), now=_t(4, 19)))
    step("irrigation day 6 from flow 25 L/s × 90 min on 1.512 ha", lambda: store.add(obs(3, obs_kind="irrigation", observed_at=_t(6, 6), irrigation_end_at=_t(6, 7, ) + timedelta(minutes=30),
                                                                                         entered_at=_t(6, 9), value=round(flow_time_to_mm(25, 90, 1.512), 1), unit="mm", depth_basis="gross", method="flow × time"), now=_t(6, 9)))
    step("moisture day 7", lambda: store.add(obs(4, obs_kind="soil_moisture", observed_at=_t(7), entered_at=_t(7, 10), value=0.27, unit="m3/m3", depth_cm=20, sensor_model="fictional TDR", calibration=cal), now=_t(7, 10)))

    # 5. Mistakes the field team will make.
    step("WRONG UNIT: moisture typed as 27 with unit m3/m3", lambda: store.add(obs(5, obs_kind="soil_moisture", observed_at=_t(8), entered_at=_t(8, 10), value=27, unit="m3/m3", depth_cm=20, calibration=cal), now=_t(8, 10)))
    step("WRONG UNIT: rain recorded in cm field", lambda: Observation.model_validate({"observation_id": "SYN-O-0006", "field_id": "SYN-F-AAA1", "obs_kind": "rain", "observed_at": _t(8).isoformat(), "entered_at": _t(8).isoformat(), "value": 1.2, "unit": "cm", "synthetic": True}))
    step("WRONG UNIT: gravimetric moisture refused without bulk density", lambda: moisture_to_m3m3(18, "grav%"))
    step("WRONG UNIT: unknown area unit 'tanap'", lambda: area_to_ha(1, "tanap"))
    step("MISSING: moisture without depth", lambda: store.add(obs(7, obs_kind="soil_moisture", observed_at=_t(8), entered_at=_t(8, 10), value=0.25, unit="m3/m3", calibration=cal), now=_t(8, 10)))
    step("MISSING: rain with no value", lambda: store.add(obs(8, obs_kind="rain", observed_at=_t(8), entered_at=_t(8, 10), unit="mm"), now=_t(8, 10)))
    step("MISSING: naive timestamp", lambda: Observation.model_validate({"observation_id": "SYN-O-0009", "field_id": "SYN-F-AAA1", "obs_kind": "note", "observed_at": "2025-07-09T08:00:00", "entered_at": "2025-07-09T08:00:00", "synthetic": True}))
    step("REPEAT: same record entered twice", lambda: store.add(obs(2, obs_kind="rain", observed_at=_t(4, 18), entered_at=_t(4, 19), value=depth_to_mm(0.3, "in"), unit="mm", method="fictional gauge"), now=_t(9)))
    step("REPEAT: same id, different value", lambda: store.add(obs(2, obs_kind="rain", observed_at=_t(4, 18), entered_at=_t(4, 19), value=9.0, unit="mm"), now=_t(9)))
    step("REPEAT: new id, same reading (warning)", lambda: store.add(obs(10, obs_kind="rain", observed_at=_t(4, 18), entered_at=_t(9), value=depth_to_mm(0.3, "in"), unit="mm"), now=_t(9)))
    step("CORRECTION: retract the duplicate", lambda: store.add(Correction(correction_id="SYN-C-0001", observation_id="SYN-O-0010", corrected_at=_t(9, 10), reason="duplicate of SYN-O-0002", retract=True, synthetic=True), now=_t(9, 10)))
    step("CORRECTION: gauge misread, 7.62 → 6.0 mm", lambda: store.add(Correction(correction_id="SYN-C-0002", observation_id="SYN-O-0002", corrected_at=_t(9, 11), reason="re-read gauge photo", new_value=6.0, synthetic=True), now=_t(9, 11)))
    step("CONSENT: moisture reading for participant B refused", lambda: store.add(obs(11, field_id="SYN-F-BBB1", obs_kind="soil_moisture", observed_at=_t(8), entered_at=_t(8, 10), value=0.2, unit="m3/m3", depth_cm=20, calibration=cal), now=_t(8, 10)))
    step("PRIVACY: phone number in a note refused", lambda: obs(12, obs_kind="note", observed_at=_t(8), entered_at=_t(8), note="call +996 555 123 456"))
    step("LATE ENTRY: reading entered 5 days later (warning)", lambda: store.add(obs(13, obs_kind="soil_moisture", observed_at=_t(10), entered_at=_t(15), value=0.22, unit="m3/m3", depth_cm=20, sensor_model="fictional TDR", calibration=cal), now=_t(15)))
    step("UNCALIBRATED sensor (warning)", lambda: store.add(obs(14, obs_kind="soil_moisture", observed_at=_t(24), entered_at=_t(24, 9), value=0.2, unit="m3/m3", depth_cm=20, calibration=Calibration(method="none")), now=_t(24, 9)))
    step("LATE SNAPSHOT: prediction written after outcomes exist refused",
         lambda: store.add(snap.model_copy(update={"snapshot_id": "SYN-S-0003"}), now=_t(16)))

    # 6. Audit, export, deletion.
    audit = store.audit(now=_t(25))
    exp_dir = tmp / "export"
    exported = store.export(exp_dir, include_synthetic=True)
    exported_text = "".join(p.read_text(encoding="utf-8") for p in exp_dir.iterdir())
    no_contacts_in_export = "Fictional Grower" not in exported_text and "+000" not in exported_text
    real_export = store.export(tmp / "export-real", include_synthetic=False)
    deletion = store.delete_participant("SYN-P-BBBB", contacts=contacts, now=_t(25))
    left_b = [r for r in store.records() if getattr(r, "participant_id", None) == "SYN-P-BBBB" or getattr(r, "field_id", None) == "SYN-F-BBB1"]
    effective = store.effective_observations()
    return {
        "label": "SYNTHETIC DRY RUN — fictional people, fields and readings. Not validation evidence.",
        "steps": log,
        "audit": audit,
        "export": {**exported, "contacts_absent_from_export": no_contacts_in_export, "real_only_export_records": real_export["records"]},
        "deletion": {**deletion, "records_left_for_participant": len(left_b), "contact_left": contacts.get("SYN-P-BBBB") is not None},
        "effective_rain_SYN_O_0002": next(o["value"] for o in effective if o["observation_id"] == "SYN-O-0002"),
        "duplicate_retracted": all(o["observation_id"] != "SYN-O-0010" for o in effective),
        "snapshot": {"model_version": snap.model_version, "response_schema": snap.response_schema, "issued_at": snap.issued_at.isoformat(),
                     "initial_state": snap.initial_state, "days": len(snap.predicted_depletion_mm), "first_raw_crossing": snap.first_raw_crossing,
                     "inputs_sha256": snap.inputs_sha256},
    }
