"""
Phase 8 pilot data records (data dictionary: docs/pilot/DATA_DICTIONARY.md).

Design rules, from the pilot brief:
- Pseudonymous ids only (P-…, F-…, O-…, S-…). Names and phone numbers live in a separate contacts
  file (contacts.py) and never enter these records or any export.
- Location is minimised: a field is stored with its centre rounded to 0.01° (about 1 km) and its
  area, never the boundary. The grower keeps the boundary in their own browser.
- Every time is an ISO 8601 timestamp WITH an offset; the pilot zone is Asia/Bishkek (UTC+6).
- Observations are never edited. A mistake is fixed with a Correction that points at the original.
- A PredictionSnapshot records what the model said, when, with which version and inputs, BEFORE
  the outcome is known. Evaluation (Phase 7) only scores snapshots issued before the outcome time.
- `synthetic=True` marks fictional records (dry runs, tests). They are never evidence.

Units are canonical (mm, m³/m³, cm, ha). Input in other units must be converted explicitly with
units.py; unknown units are rejected, not guessed.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "dala.pilot.v1"
PILOT_TZ = "Asia/Bishkek"

ID_RE = {
    "participant": re.compile(r"^(SYN-)?P-[A-Z0-9]{4,12}$"),
    "field": re.compile(r"^(SYN-)?F-[A-Z0-9]{4,12}$"),
    "observation": re.compile(r"^(SYN-)?O-[A-Z0-9]{4,16}$"),
    "correction": re.compile(r"^(SYN-)?C-[A-Z0-9]{4,16}$"),
    "snapshot": re.compile(r"^(SYN-)?S-[A-Z0-9]{4,16}$"),
    "withdrawal": re.compile(r"^(SYN-)?W-[A-Z0-9]{4,16}$"),
}
CROPS = ("maize", "potato", "spring_wheat", "winter_wheat", "barley", "alfalfa", "vegetables", "other")
STAGES = ("pre_planting", "initial", "development", "mid", "late", "harvested", "unknown")
AREA_SOURCES = ("land_document", "farmer_estimate", "tape_or_wheel", "gnss_walk", "other")
OBS_KINDS = ("rain", "irrigation", "soil_moisture", "crop_stage", "area_drawing", "note")
# Text fields must not carry contact data; a cheap guard against pasting a phone number or e-mail.
_CONTACT_RE = re.compile(r"(\+?\d[\d\s\-()]{7,}\d)|([\w.+-]+@[\w-]+\.[\w.]+)")


def _aware(v: datetime) -> datetime:
    if v.tzinfo is None or v.utcoffset() is None:
        raise ValueError("timestamp needs a UTC offset, e.g. 2026-07-20T08:00:00+06:00")
    return v


def _no_contact(v: str | None) -> str | None:
    if v and _CONTACT_RE.search(v):
        raise ValueError("free text looks like it contains a phone number or e-mail; keep contacts in the contacts file")
    return v


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    synthetic: bool = False


class Participant(_Base):
    """A consenting grower. No name, phone, village or exact location here."""

    kind: Literal["participant"] = "participant"
    participant_id: str
    consent_version: str = Field(min_length=1, max_length=40)
    consent_given_at: datetime
    # What the grower agreed to; each is a separate tick on the consent form.
    consent_area_check: bool
    consent_moisture_readings: bool
    consent_prediction_followup: bool
    consent_anonymised_reuse: bool
    language: Literal["ky", "ru", "en"] = "ky"
    withdrawn_at: datetime | None = None

    _t = field_validator("consent_given_at", "withdrawn_at")(lambda v: v if v is None else _aware(v))

    @field_validator("participant_id")
    @classmethod
    def _pid(cls, v: str) -> str:
        if not ID_RE["participant"].match(v):
            raise ValueError("participant_id must look like P-XXXX (pseudonymous, uppercase letters/digits)")
        return v


class AreaReference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    reference_ha: float = Field(gt=0, le=500)
    source: Literal[AREA_SOURCES]  # type: ignore[valid-type]
    # Half-width of the plausible range, in ha, as judged at capture (e.g. a document with 2
    # decimals: 0.005; a farmer's "about one and a half hectares": 0.25). Required: an area
    # without uncertainty cannot be compared fairly.
    uncertainty_ha: float = Field(ge=0, le=500)
    note: str | None = Field(default=None, max_length=300)

    _n = field_validator("note")(lambda v: _no_contact(v))


class FieldRecord(_Base):
    kind: Literal["field"] = "field"
    field_id: str
    participant_id: str
    crop: Literal[CROPS]  # type: ignore[valid-type]
    planting_date: date | None = None
    irrigation_method: Literal["none", "furrow", "flood", "sprinkler", "drip", "unknown"] = "unknown"
    # Minimised location: 0.01° grid (about 1 km). Enough for weather, not enough to find the plot.
    centre_lat_2dp: float = Field(ge=39.0, le=43.5)
    centre_lon_2dp: float = Field(ge=69.0, le=81.0)
    dala_area_ha: float | None = Field(default=None, gt=0, le=500)
    area_reference: AreaReference | None = None
    soil_note: str | None = Field(default=None, max_length=300)
    timezone: Literal["Asia/Bishkek"] = PILOT_TZ

    _n = field_validator("soil_note")(lambda v: _no_contact(v))

    @field_validator("field_id")
    @classmethod
    def _fid(cls, v: str) -> str:
        if not ID_RE["field"].match(v):
            raise ValueError("field_id must look like F-XXXX")
        return v

    @field_validator("centre_lat_2dp", "centre_lon_2dp")
    @classmethod
    def _rounded(cls, v: float) -> float:
        if round(v, 2) != v:
            raise ValueError("store the centre rounded to 2 decimals (about 1 km); use units.round_location()")
        return v


class Calibration(BaseModel):
    """How a moisture sensor reading becomes volumetric water content."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    method: Literal["factory", "gravimetric_site", "none"]
    calibrated_on: date | None = None
    # theta = a + b * raw  (linear); None for factory curves applied inside the device.
    a: float | None = None
    b: float | None = None
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _consistent(self) -> Calibration:
        if self.method == "gravimetric_site" and (self.a is None or self.b is None or self.calibrated_on is None):
            raise ValueError("a site calibration needs coefficients a, b and the calibration date")
        return self


class Observation(_Base):
    """One field measurement or event. Never edited; see Correction."""

    kind: Literal["observation"] = "observation"
    observation_id: str
    field_id: str
    obs_kind: Literal[OBS_KINDS]  # type: ignore[valid-type]
    observed_at: datetime  # when it happened / was measured
    entered_at: datetime  # when it was written down
    value: float | None = None
    unit: Literal["mm", "m3/m3", "stage", "ha", "none"] = "none"
    # soil moisture only
    depth_cm: float | None = Field(default=None, gt=0, le=200)
    sensor_model: str | None = Field(default=None, max_length=80)
    calibration: Calibration | None = None
    # irrigation only: start/end when known (timing matters for the water balance)
    irrigation_end_at: datetime | None = None
    # irrigation only, required: "gross" = water delivered to the field (flow × time, meter), "net" =
    # water reaching the root zone. DALA's water balance takes net depth (gross × application efficiency),
    # so mixing them up would bias any comparison by the efficiency factor (often 0.4–0.7 for furrows).
    depth_basis: Literal["gross", "net"] | None = None
    stage: Literal[STAGES] | None = None  # type: ignore[valid-type]
    method: str | None = Field(default=None, max_length=120)  # e.g. "rain gauge 1", "flow × time"
    recorded_by: Literal["grower", "field_team", "sensor_logger"] = "field_team"
    note: str | None = Field(default=None, max_length=500)

    _t = field_validator("observed_at", "entered_at", "irrigation_end_at")(lambda v: v if v is None else _aware(v))
    _n = field_validator("note")(lambda v: _no_contact(v))

    @field_validator("observation_id")
    @classmethod
    def _oid(cls, v: str) -> str:
        if not ID_RE["observation"].match(v):
            raise ValueError("observation_id must look like O-XXXX")
        return v

    @model_validator(mode="after")
    def _units_match_kind(self) -> Observation:
        k, u, v = self.obs_kind, self.unit, self.value
        want = {"rain": "mm", "irrigation": "mm", "soil_moisture": "m3/m3", "area_drawing": "ha", "crop_stage": "stage", "note": "none"}[k]
        if u != want:
            raise ValueError(f"{k} must be recorded in {want} (got {u}); convert with units.py first")
        if k in ("rain", "irrigation", "soil_moisture", "area_drawing") and v is None:
            raise ValueError(f"{k} needs a value; record a missing reading as a note instead of a blank value")
        if k in ("rain", "irrigation") and not (0 <= v <= 300):
            raise ValueError(f"{k} {v} mm is outside 0–300 mm for one event")
        if k == "soil_moisture":
            if not (0 < v <= 0.65):
                raise ValueError(f"volumetric water content {v} m³/m³ is outside 0–0.65; was it a percentage?")
            if self.depth_cm is None:
                raise ValueError("soil moisture needs the sensor depth (depth_cm)")
            if self.calibration is None:
                raise ValueError("soil moisture needs calibration information (use method 'none' if uncalibrated)")
        if k == "crop_stage" and self.stage is None:
            raise ValueError("crop_stage needs a stage")
        if self.entered_at < self.observed_at:
            raise ValueError("entered_at is before observed_at")
        if k == "irrigation" and self.depth_basis is None:
            raise ValueError("irrigation needs depth_basis: 'gross' (delivered, e.g. flow × time) or 'net' (reaching the root zone)")
        if k != "irrigation" and self.depth_basis is not None:
            raise ValueError("depth_basis is only for irrigation")
        if self.irrigation_end_at is not None and (k != "irrigation" or self.irrigation_end_at < self.observed_at):
            raise ValueError("irrigation_end_at is only for irrigation and must not be before its start")
        return self


class Correction(_Base):
    """Fixes a recorded observation without overwriting it."""

    kind: Literal["correction"] = "correction"
    correction_id: str
    observation_id: str
    corrected_at: datetime
    reason: str = Field(min_length=3, max_length=300)
    new_value: float | None = None
    new_observed_at: datetime | None = None
    retract: bool = False  # the observation should not be used at all

    _t = field_validator("corrected_at", "new_observed_at")(lambda v: v if v is None else _aware(v))
    _n = field_validator("reason")(lambda v: _no_contact(v))

    @model_validator(mode="after")
    def _something(self) -> Correction:
        if not self.retract and self.new_value is None and self.new_observed_at is None:
            raise ValueError("a correction must retract the observation or give a new value or time")
        return self


class PredictionSnapshot(_Base):
    """What DALA predicted, frozen at issue time, before outcomes are known."""

    kind: Literal["snapshot"] = "snapshot"
    snapshot_id: str
    field_id: str
    issued_at: datetime
    model_version: str = Field(min_length=1, max_length=40)  # e.g. dala-fa-0.2.0
    response_schema: str = Field(min_length=1, max_length=40)  # e.g. dala.waterbalance.v2
    inputs_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    inputs: dict  # the exact water-balance request body (no names, no boundary)
    # Daily predicted end-of-day root-zone depletion (mm) for the no-more-water branch, per
    # initial state actually used ("recorded" when the start was known).
    predicted_depletion_mm: dict[str, float]
    predicted_taw_mm: dict[str, float] = {}
    predicted_raw_mm: dict[str, float] = {}
    first_raw_crossing: str | None = None
    initial_state: Literal["recorded", "wet", "intermediate", "dry"]
    status: str
    shown_to_grower: bool = False  # was the prediction displayed before the outcome?

    _t = field_validator("issued_at")(lambda v: _aware(v))

    @field_validator("predicted_depletion_mm")
    @classmethod
    def _dates(cls, v: dict[str, float]) -> dict[str, float]:
        for k in v:
            date.fromisoformat(k)
        return v


class Withdrawal(_Base):
    """A participant withdrew consent. Nothing new is recorded for them afterwards, and their records
    leave every evaluation view (dataset building, baselines, scores). Removing their data is a
    separate, explicit step (PilotStore.delete_participant)."""

    kind: Literal["withdrawal"] = "withdrawal"
    withdrawal_id: str
    participant_id: str
    withdrawn_at: datetime
    note: str | None = Field(default=None, max_length=300)

    _t = field_validator("withdrawn_at")(lambda v: _aware(v))
    _n = field_validator("note")(lambda v: _no_contact(v))


Record = Participant | FieldRecord | Observation | Correction | PredictionSnapshot | Withdrawal
KINDS: dict[str, type[_Base]] = {
    "withdrawal": Withdrawal,
    "participant": Participant,
    "field": FieldRecord,
    "observation": Observation,
    "correction": Correction,
    "snapshot": PredictionSnapshot,
}


def record_id(r: _Base) -> str:
    return getattr(r, f"{r.kind}_id")  # type: ignore[attr-defined]


def parse_record(d: dict) -> Record:
    k = d.get("kind")
    if k not in KINDS:
        raise ValueError(f"unknown record kind {k!r}")
    return KINDS[k].model_validate(d)  # type: ignore[return-value]
