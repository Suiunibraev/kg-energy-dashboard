# Pilot data dictionary — `dala.pilot.v1`

Code: `backend/app/pilot/records.py` (pydantic, `extra="forbid"`, frozen). Every rule below is enforced
in code and covered by `backend/tests/test_pilot.py` unless marked *(convention)*.

## Common rules

| Rule | Detail |
| --- | --- |
| Ids | Pseudonymous: `P-` participant, `F-` field, `O-` observation, `C-` correction, `S-` snapshot, `W-` withdrawal, then 4–16 uppercase letters/digits. Fictional records use the prefix `SYN-` and `synthetic: true`. |
| Time | ISO 8601 with an offset (`2026-07-20T08:00:00+06:00`). Naive timestamps are refused. Pilot zone `Asia/Bishkek` (UTC+6, no DST). |
| Units | Canonical only: mm, m³/m³, cm, ha. Convert first with `units.py`; unknown units raise. |
| Free text | Max length per field; text that looks like a phone number or e-mail is refused. |
| Unknown | Leave optional fields empty. A missing reading is a `note`, not a blank value. |
| Edits | None. Same id + same content = repeat (ignored with a warning). Same id + different content = refused; use a `Correction`. |
| Synthetic | Real and synthetic records cannot share a store's export, and a synthetic record cannot reference a real one or vice versa. |

## `participant`

| Field | Type | Notes |
| --- | --- | --- |
| participant_id | str | `P-XXXX` |
| consent_version | str | exact text and language, e.g. `en-0.1` |
| consent_given_at | datetime | offset required |
| consent_area_check, consent_moisture_readings, consent_prediction_followup, consent_anonymised_reuse | bool | one tick each; the store refuses records the grower did not agree to |
| language | `ky`/`ru`/`en` | language used for consent |
| withdrawn_at | datetime? | after this, new records for the participant are refused |

No name, phone, village or address. Those go in the contacts file (`ContactBook`, separate folder).

## `field`

| Field | Type | Notes |
| --- | --- | --- |
| field_id, participant_id | str | |
| crop | enum | maize, potato, spring_wheat, winter_wheat, barley, alfalfa, vegetables, other (winter wheat is not modelled by DALA; record it anyway) |
| planting_date | date? | |
| irrigation_method | enum | none, furrow, flood, sprinkler, drip, unknown |
| centre_lat_2dp, centre_lon_2dp | float | rounded to 0.01° (≈1.1 km N–S); unrounded values are refused; bounded to Kyrgyzstan's box |
| dala_area_ha | float? | area from the phone drawing |
| area_reference | object? | `reference_ha` (>0), `source` (land_document, farmer_estimate, tape_or_wheel, gnss_walk, other), `uncertainty_ha` (**required**, half-width), `note` |
| soil_note | str? | e.g. "stony at 30 cm" |
| timezone | `Asia/Bishkek` | fixed |

The boundary polygon is never stored.

## `observation`

| Field | Type | Notes |
| --- | --- | --- |
| observation_id, field_id | str | |
| obs_kind | enum | rain, irrigation, soil_moisture, crop_stage, area_drawing, note |
| observed_at | datetime | when it happened or was measured (irrigation: start) |
| entered_at | datetime | when it was written down; must be ≥ observed_at; > 3 days later gives a warning |
| value | float? | required for rain, irrigation, soil_moisture, area_drawing |
| unit | enum | must match the kind: rain/irrigation `mm`, soil_moisture `m3/m3`, area_drawing `ha`, crop_stage `stage`, note `none` |
| depth_cm | float? | required for soil moisture (centre of the sensor) |
| sensor_model | str? | |
| calibration | object? | required for soil moisture: `method` factory / gravimetric_site / none; site calibration needs `a`, `b`, `calibrated_on` (θ = a + b·raw) |
| irrigation_end_at | datetime? | irrigation only; ≥ start |
| depth_basis | `gross`/`net` | **required for irrigation**: gross = delivered to the field (flow × time, meter); net = reaching the root zone. DALA's water balance takes net depth, so the basis must be known |
| stage | enum? | crop_stage only: pre_planting, initial, development, mid, late, harvested, unknown |
| method | str? | e.g. "rain gauge 1", "flow × time" |
| recorded_by | enum | grower, field_team, sensor_logger |
| note | str? | |

Plausibility limits: rain and irrigation 0–300 mm per event; θ in (0, 0.65] m³/m³ (a value like 27 is
refused as a probable percentage). Uncalibrated moisture is accepted with a warning: usable for timing
and trend, not absolute depletion.

## `correction`

`correction_id`, `observation_id`, `corrected_at`, `reason` (3–300 chars), and at least one of
`new_value`, `new_observed_at`, `retract: true`. The original stays; `PilotStore.effective_observations()`
applies corrections in time order and drops retracted rows.


**Time rule (2026-12-19).** `corrected_at` is when the correction became known. The store refuses a correction
dated in the future or more than 1 hour before it is recorded, and any correction after a retraction.
`PilotStore.observation_versions()` returns each observation with its versions (original from `entered_at`,
then one per correction from its `corrected_at`); `effective_observations(as_of=t)` applies only what was
recorded by `t`, so a later correction cannot change a view of the past.

## `withdrawal`

`withdrawal_id` (`W-…`), `participant_id`, `withdrawn_at`, optional `note`. After it, nothing new is recorded
for the participant and their records leave every evaluation and audit view. Removing the data is a separate,
explicit `delete_participant`, which also removes the withdrawal record (the deletion log keeps the date).

## `snapshot` (prediction captured before the outcome)

| Field | Notes |
| --- | --- |
| snapshot_id, field_id | |
| issued_at | when DALA produced the forecast |
| model_version | engine version, e.g. `dala-fa-0.2.0` |
| response_schema | e.g. `dala.waterbalance.v2` |
| inputs | the exact water-balance request body; keys that could identify a person or plot (name, notes, boundary, farm, phone, coordinates) are refused |
| inputs_sha256 | sha256 of the canonical JSON of `inputs` (sorted keys, no spaces) |
| predicted_depletion_mm / predicted_taw_mm / predicted_raw_mm | end-of-day values by date for the no-additional-irrigation branch, from the recorded start (else intermediate) |
| first_raw_crossing | first date depletion exceeds RAW, if any |
| initial_state | recorded / wet / intermediate / dry |
| status | the forecast status shown |
| shown_to_grower | whether the grower saw it before the outcome |

The store refuses a snapshot that is recorded more than 1 hour after `issued_at` when soil-moisture
observations for that field dated after the issue day are already stored (the prediction must exist
before the outcome is known). A snapshot issued more than 5 minutes in the future is refused.

## Exports

`pilot.py export` writes `participants.csv`, `fields.csv`, `observations.csv`, `corrections.csv`,
`snapshots.csv` and `bundle.json`. Contacts are never exported. `--synthetic` exports only synthetic
records; the default exports only real ones.
