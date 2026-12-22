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
from datetime import date, datetime, timedelta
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
    "retraction": re.compile(r"^(SYN-)?R-[A-Z0-9]{4,16}$"),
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


# Density of quartz-dominated soil minerals, g/cm³. A dry core cannot be denser than its solids.
PARTICLE_DENSITY_G_CM3 = 2.65
# A saturated core lies on the pore-space limit, and one core's theta is uncertain by about 0.013 (MATHEMATICS
# section 17), so it is doubted only beyond twice that, rounded up. A judgement.
PORE_SPACE_TOLERANCE = 0.03
CORE_VALUE_TOLERANCE = 0.005  # m³/m³; allows a value written with 2 decimals


class CoreSample(BaseModel):
    """Weighings behind a soil-moisture value measured directly on a soil core (oven-dry method).

    With a core of known volume V: theta = (wet - dry) / V. With a disturbed sample and a bulk density
    measured earlier at the same place and depth: theta = w * rho_b / rho_w, w = (wet - dry) / (dry - tare).
    Masses include the container; ``tare_g`` is the empty container (0 if the scale was zeroed with it).
    Water is taken as 1 g/cm³. See docs/MATHEMATICS.md section 17."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    top_cm: float = Field(ge=0, le=200)
    bottom_cm: float = Field(gt=0, le=210)
    wet_mass_g: float = Field(gt=0, le=20000)
    dry_mass_g: float = Field(gt=0, le=20000)
    tare_g: float = Field(ge=0, le=5000)
    volume_cm3: float | None = Field(default=None, gt=0, le=5000)
    bulk_density_g_cm3: float | None = Field(default=None, gt=0)
    bulk_density_source: str | None = Field(default=None, min_length=3, max_length=200)  # which earlier core
    oven_temp_c: float = Field(ge=40, le=130)
    dried_hours: float = Field(gt=0, le=240)

    _n = field_validator("bulk_density_source")(lambda v: _no_contact(v))

    @property
    def dry_soil_g(self) -> float:
        return self.dry_mass_g - self.tare_g

    def bulk_density(self) -> float:
        return self.dry_soil_g / self.volume_cm3 if self.volume_cm3 else float(self.bulk_density_g_cm3 or 0)

    def theta(self) -> float:
        """Volumetric water content, m³/m³, at full precision."""
        return (self.wet_mass_g - self.dry_mass_g) / self.dry_soil_g * self.bulk_density()

    def porosity(self) -> float:
        return 1 - self.bulk_density() / PARTICLE_DENSITY_G_CM3

    def doubts(self) -> list[str]:
        """Why this core should not be scored as a reference measurement (empty: no reason found)."""
        out = []
        if self.oven_temp_c < 100 or self.dried_hours < 24:
            out.append(f"dried {self.dried_hours:g} h at {self.oven_temp_c:g} °C; the standard is 105 °C for at least 24 h, so some water may remain")
        if self.oven_temp_c > 110:
            out.append(f"dried at {self.oven_temp_c:g} °C; above 110 °C organic matter and bound water are lost too, so the value may be too high")
        if self.theta() > self.porosity() + PORE_SPACE_TOLERANCE:
            out.append(f"more water ({self.theta():.2f}) than pore space ({self.porosity():.2f} m³/m³); check the masses and the volume")
        return out

    @model_validator(mode="after")
    def _physical(self) -> CoreSample:
        if self.bottom_cm <= self.top_cm:
            raise ValueError("the core's bottom_cm must be below its top_cm")
        if self.dry_mass_g <= self.tare_g:
            raise ValueError("dry_mass_g must be larger than the empty container (tare_g)")
        if self.wet_mass_g < self.dry_mass_g:
            raise ValueError("the wet core weighs less than the dry core; were the two weighings swapped?")
        if (self.volume_cm3 is None) == (self.bulk_density_g_cm3 is None):
            raise ValueError("give either volume_cm3 (core of known volume) or bulk_density_g_cm3 (measured earlier), not both")
        if (self.bulk_density_g_cm3 is None) != (self.bulk_density_source is None):
            raise ValueError("bulk_density_source goes with bulk_density_g_cm3: say which core it was measured on")
        if self.bulk_density() >= PARTICLE_DENSITY_G_CM3:
            raise ValueError(f"bulk density {self.bulk_density():.2f} g/cm³ is not below the density of soil minerals (2.65); check the masses and the volume")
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
    core: CoreSample | None = None  # instead of sensor_model/calibration: measured directly on a core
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
            if self.core is not None and not (0 <= v < 1):  # the weighings prove it, so loose or organic soil may exceed 0.65
                raise ValueError(f"volumetric water content {v} m³/m³ is outside 0–1; was it a percentage?")
            if self.core is None and not (0 < v <= 0.65):
                raise ValueError(f"volumetric water content {v} m³/m³ is outside 0–0.65; was it a percentage?")
            if self.depth_cm is None:
                raise ValueError("soil moisture needs the sensor depth (depth_cm)")
            if self.core is not None:
                self._core_matches(v)
            elif self.calibration is None:
                raise ValueError("soil moisture needs calibration information (use method 'none' if uncalibrated), or the core weighings (core)")
        elif self.core is not None:
            raise ValueError("core is only for soil moisture")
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


    def _core_matches(self, v: float) -> None:
        c = self.core
        if self.calibration is not None or self.sensor_model is not None:
            raise ValueError("a core is measured directly: leave calibration and sensor_model empty, and record a sensor reading separately")
        if abs(v - c.theta()) > CORE_VALUE_TOLERANCE + 1e-9:
            raise ValueError(f"value {v} does not match the core weighings, which give {c.theta():.4f} m³/m³")
        if abs(self.depth_cm - (c.top_cm + c.bottom_cm) / 2) > 0.5 + 1e-9:
            raise ValueError(f"depth_cm must be the middle of the core, {(c.top_cm + c.bottom_cm) / 2:g} cm")
        if self.entered_at - self.observed_at < timedelta(hours=c.dried_hours):
            raise ValueError("entered_at is earlier than the end of drying; observed_at is when the core was taken, entered_at when the dry weight was written down")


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
    # When it was written to the store, if it came from a file saved on the web page (issued_at is then the
    # time in that file, from the phone's clock). None: frozen at issue.
    frozen_at: datetime | None = None

    _t = field_validator("issued_at", "frozen_at")(lambda v: v if v is None else _aware(v))

    @field_validator("predicted_depletion_mm")
    @classmethod
    def _dates(cls, v: dict[str, float]) -> dict[str, float]:
        for k in v:
            date.fromisoformat(k)
        return v


class Retraction(_Base):
    """Takes a stored snapshot out of scoring, for example one frozen under the wrong field. The snapshot stays in
    the store, and the audit counts retractions, separately those made after an outcome was known."""

    kind: Literal["retraction"] = "retraction"
    retraction_id: str
    snapshot_id: str
    retracted_at: datetime
    reason: str = Field(min_length=3, max_length=300)

    _t = field_validator("retracted_at")(lambda v: _aware(v))
    _n = field_validator("reason")(lambda v: _no_contact(v))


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


Record = Participant | FieldRecord | Observation | Correction | PredictionSnapshot | Retraction | Withdrawal
KINDS: dict[str, type[_Base]] = {
    "withdrawal": Withdrawal,
    "participant": Participant,
    "field": FieldRecord,
    "observation": Observation,
    "correction": Correction,
    "snapshot": PredictionSnapshot,
    "retraction": Retraction,
}


def record_id(r: _Base) -> str:
    return getattr(r, f"{r.kind}_id")  # type: ignore[attr-defined]


def parse_record(d: dict) -> Record:
    k = d.get("kind")
    if k not in KINDS:
        raise ValueError(f"unknown record kind {k!r}")
    return KINDS[k].model_validate(d)  # type: ignore[return-value]
