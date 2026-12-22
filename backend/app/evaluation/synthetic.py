"""SYNTHETIC pipeline test — NOT EVIDENCE about DALA.

Generates fictional fields with a known "true" root-zone depletion, fictional sensor readings with
known noise, and a fictional forecaster with a KNOWN error (bias = 3 + 0.5·lead mm, noise σ = 4 mm).
Everything goes through the real pilot store (consent, ordering and snapshot rules apply) and the real
evaluation pipeline. The test passes only if the pipeline recovers the error that was put in.
"""
from __future__ import annotations

import random
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from app.pilot.records import Calibration, FieldRecord, Observation, Participant, PredictionSnapshot
from app.pilot.snapshot import canonical_sha256
from app.pilot.store import PilotStore

from .dataset import TZ

LAYERS = [{"topM": 0.0, "bottomM": 1.5, "thetaFc": 0.30, "thetaWp": 0.14}]
ZR_M = 1.0
TAW = (0.30 - 0.14) * ZR_M * 1000  # 160 mm
MODEL_BIAS_MM = 3.0
MODEL_BIAS_PER_LEAD_MM = 0.5
MODEL_SIGMA_MM = 4.0
SENSOR_SIGMA_M3M3 = 0.004  # → 4 mm at Z_r = 1 m
SEASONS = ((date(2025, 5, 1), date(2025, 9, 30)), (date(2026, 5, 1), date(2026, 9, 30)))
SNAPSHOT_EVERY = 4
OBS_EVERY = 3


def _local(d: date, h: int) -> datetime:
    return datetime(d.year, d.month, d.day, h, tzinfo=TZ)


def _truth(rng: random.Random, start: date, end: date) -> dict[date, float]:
    """End-of-day depletion (mm) from a fictional bucket: ETc 4–6 mm, random rain, irrigation at 55 % TAW."""
    d, out, day = 20.0, {}, start
    while day <= end:
        rain = rng.uniform(3, 20) if rng.random() < 0.15 else 0.0
        irr = 60.0 if d > 0.55 * TAW else 0.0
        d = min(max(d + rng.uniform(4, 6) - rain - irr, 0.0), TAW)
        out[day] = d
        day += timedelta(days=1)
    return out


def generate(root: Path, *, n_fields: int = 3, seed: int = 7) -> PilotStore:
    rng = random.Random(seed)
    store = PilotStore(root)
    cal = Calibration(method="gravimetric_site", calibrated_on=date(2025, 4, 20), a=0.01, b=0.9)
    t0 = _local(date(2025, 4, 25), 10)
    events: list[tuple[datetime, object]] = []
    for i in range(n_fields):
        pid, fid = f"SYN-P-EV{i:02d}", f"SYN-F-EV{i:02d}"
        store.add(Participant(participant_id=pid, consent_version="synthetic", consent_given_at=t0, consent_area_check=True,
                              consent_moisture_readings=True, consent_prediction_followup=True, consent_anonymised_reuse=True,
                              synthetic=True), now=t0)
        store.add(FieldRecord(field_id=fid, participant_id=pid, crop="maize", centre_lat_2dp=42.5 + i / 100, centre_lon_2dp=74.5,
                              synthetic=True), now=t0)
        for s_start, s_end in SEASONS:
            truth = _truth(rng, s_start - timedelta(days=1), s_end + timedelta(days=8))
            k = 0
            day = s_start
            while day <= s_end:
                if (day - s_start).days % OBS_EVERY == 0:
                    theta = 0.30 - truth[day - timedelta(days=1)] / (ZR_M * 1000) + rng.gauss(0, SENSOR_SIGMA_M3M3)
                    at = _local(day, 8)
                    events.append((at + timedelta(hours=1), Observation(
                        observation_id=f"SYN-O-{i:02d}{day:%y%m%d}", field_id=fid, obs_kind="soil_moisture", observed_at=at,
                        entered_at=at + timedelta(hours=1), value=round(theta, 4), unit="m3/m3", depth_cm=30, sensor_model="fictional",
                        calibration=cal, synthetic=True)))
                if (day - s_start).days % SNAPSHOT_EVERY == 0:
                    issued = _local(day, 9, ) + timedelta(minutes=30)
                    pred = {}
                    for lead in range(0, 8):
                        dd = day + timedelta(days=lead)
                        pred[dd.isoformat()] = round(truth[dd] + MODEL_BIAS_MM + MODEL_BIAS_PER_LEAD_MM * lead + rng.gauss(0, MODEL_SIGMA_MM), 3)
                    inputs = {"generator": "synthetic-v1", "layers": LAYERS, "today": day.isoformat()}
                    events.append((issued, PredictionSnapshot(
                        snapshot_id=f"SYN-S-{i:02d}{day:%y%m%d}{k:02d}", field_id=fid, issued_at=issued, model_version="synthetic-forecaster",
                        response_schema="synthetic", inputs_sha256=canonical_sha256(inputs), inputs=inputs, predicted_depletion_mm=pred,
                        predicted_taw_mm={k2: TAW for k2 in pred}, predicted_raw_mm={k2: 0.55 * TAW for k2 in pred},
                        initial_state="recorded", status="synthetic", synthetic=True)))
                    k += 1
                day += timedelta(days=1)
    for when, rec in sorted(events, key=lambda e: e[0]):
        store.add(rec, now=when)
    return store


def expected_fao_bias(leads: list[int]) -> float:
    return MODEL_BIAS_MM + MODEL_BIAS_PER_LEAD_MM * (sum(leads) / len(leads))


def run(root: Path | None = None) -> dict:
    from .pipeline import evaluate

    store = generate(root or Path(tempfile.mkdtemp(prefix="dala-eval-syn-")))
    from .dataset import load_from_store

    snaps, obs = load_from_store(store)
    rep = evaluate(snaps, obs, train_end=datetime(2026, 1, 1, tzinfo=TZ), final_start=datetime(2026, 8, 1, tzinfo=TZ),
                   label="SYNTHETIC — NOT EVIDENCE", retractions=store.retractions())
    rep["synthetic_truth"] = {"model_bias_mm": MODEL_BIAS_MM, "model_bias_per_lead_mm": MODEL_BIAS_PER_LEAD_MM,
                              "model_sigma_mm": MODEL_SIGMA_MM, "sensor_sigma_mm": SENSOR_SIGMA_M3M3 * ZR_M * 1000,
                              "expected_rmse_fao_by_lead_mm": {L: round((( MODEL_BIAS_MM + MODEL_BIAS_PER_LEAD_MM * L) ** 2 + MODEL_SIGMA_MM ** 2 + (SENSOR_SIGMA_M3M3 * 1000) ** 2) ** 0.5, 3) for L in range(1, 8)}}
    return rep
