# Pilot data dictionary — `dala.pilot.v1`

Code: `backend/app/pilot/records.py` (pydantic, `extra="forbid"`, frozen). Every rule below is enforced
in code and covered by `backend/tests/test_pilot.py` and `test_pilot_gaps.py` unless marked *(convention)*.

## Common rules

| Rule | Detail |
| --- | --- |
| Ids | Pseudonymous: `P-` participant, `F-` field, `O-` observation, `C-` correction, `S-` snapshot, `R-` retraction, `W-` withdrawal, then 4–16 uppercase letters/digits. Fictional records use the prefix `SYN-` and `synthetic: true`. |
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
| consent_version | str | exact text and language, e.g. `en-0.2` |
| consent_given_at | datetime | offset required |
| consent_area_check, consent_moisture_readings, consent_prediction_followup, consent_anonymised_reuse | bool | one tick each; the store refuses records the grower did not agree to. The last one is not applied to exports yet (KNOWN_ISSUES P8-15) |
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
| core | object? | soil moisture measured directly on a soil core, instead of `calibration` and `sensor_model`; see below |
| calibration | object? | required for soil moisture unless `core` is given: `method` factory / gravimetric_site / none; site calibration needs `a`, `b`, `calibrated_on` (θ = a + b·raw) |
| irrigation_end_at | datetime? | irrigation only; ≥ start |
| depth_basis | `gross`/`net` | **required for irrigation**: gross = delivered to the field (flow × time, meter); net = reaching the root zone. DALA's water balance takes net depth, so the basis must be known |
| stage | enum? | crop_stage only: pre_planting, initial, development, mid, late, harvested, unknown |
| method | str? | e.g. "rain gauge 1", "flow × time" |
| recorded_by | enum | grower, field_team, sensor_logger |
| note | str? | |

Plausibility limits: rain and irrigation 0–300 mm per event; θ in (0, 0.65] m³/m³ (a value like 27 is
refused as a probable percentage). Uncalibrated moisture is accepted with a warning: usable for timing
and trend, not absolute depletion.

### `core` (added 2026-12-22, P8-12)

| Field | Notes |
| --- | --- |
| top_cm, bottom_cm | ends of the core; `depth_cm` must be their middle (±0.5 cm) |
| wet_mass_g, dry_mass_g, tare_g | weights including the container, and the empty container (0 if the scale was zeroed with it) |
| volume_cm3 | inside volume of the core cylinder, or |
| bulk_density_g_cm3, bulk_density_source | for a disturbed sample: a dry bulk density measured earlier at the same place and depth, and which core it came from |
| oven_temp_c, dried_hours | the standard is 105 °C for at least 24 h |

`value` must agree with the weighings within 0.005 m³/m³ (MATHEMATICS §17), so a mass-based percentage typed by
mistake is refused with the right value in the message. The 0–0.65 limit applies to sensors only. `observed_at` is when the core was taken; `entered_at` is
when the dry weight was written down, and cannot be earlier than the end of drying. Refused: a dry core heavier
than the wet one, bulk density of 2.65 g/cm³ or more. Warned: bulk density outside 0.8–1.9 g/cm³, a container of 0 g with
a disturbed sample, drying outside 100–110 °C or under 24 h, more water than pore space by over 0.03 m³/m³ (a saturated core lies on
the limit, so a smaller excess is within the error of one core). The last two also keep the core
out of scoring (`core_not_reliable`), and the audit counts them (`moisture_cores_in_doubt`). A core's value cannot be
corrected on its own: retract the record and enter a new one. Its time can be corrected, but not to
later than the dry weight allows. Example:

`{"kind": "observation", "observation_id": "SYN-O-CORE1", "field_id": "SYN-F-TEST", "obs_kind": "soil_moisture",
"observed_at": "2026-06-10T09:00:00+06:00", "entered_at": "2026-06-11T11:00:00+06:00", "value": 0.30, "unit": "m3/m3",
"depth_cm": 20, "core": {"top_cm": 15, "bottom_cm": 25, "wet_mass_g": 380, "dry_mass_g": 320, "tare_g": 50,
"volume_cm3": 200, "oven_temp_c": 105, "dried_hours": 24}, "synthetic": true}`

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
| frozen_at | when a forecast file saved on the web page was put in the store; empty if frozen at issue |
| model_version | engine version, e.g. `dala-fa-0.2.0` |
| response_schema | e.g. `dala.waterbalance.v2` |
| inputs | the exact water-balance request body; keys that could identify a person or plot (name, notes, boundary, farm, phone, coordinates) are refused |
| inputs_sha256 | sha256 of the canonical JSON of `inputs` (sorted keys, no spaces) |
| predicted_depletion_mm / predicted_taw_mm / predicted_raw_mm | end-of-day values by date for the no-additional-irrigation branch, from the recorded start (else intermediate) |
| first_raw_crossing | first date depletion exceeds RAW, if any |
| initial_state | recorded / wet / intermediate / dry |
| status | the forecast status shown |
| shown_to_grower | whether the grower saw it before the outcome; with `--forecast` the operator must say `--shown` or `--not-shown` |

The store refuses a snapshot that is recorded more than 1 hour after `issued_at` when soil-moisture
observations for that field dated after the issue day are already stored (the prediction must exist
before the outcome is known). A snapshot issued more than 5 minutes in the future is refused. The same
forecast (issue time and inputs) cannot be stored under two ids for one field, and one forecast file cannot be stored for two fields.

**Forecast file (`dala.forecast.export.v1`, added 2026-12-22, P8-11).** The page's "Save forecast file" writes
`schema`, `issuedAt` (the phone's clock, UTC), `request` and `response`, exactly as sent and received. It has no
field name, id, note, outline or point. `pilot.py snapshot --forecast FILE --field F-… --id S-… --shown` (or `--not-shown`) refuses it when it is
older than 24 hours, dated in the future, starts on another Bishkek day than its issue time, or is for another crop
than the field's. If the area is not recorded or differs by more than 5 %, or the planting date differs, nothing is
stored until the operator checks and adds `--same-field`. Winter wheat inputs (experimental) need readable, single dates, a flowering date between 1 April after sowing and the
issue day, and a latitude of at most one decimal (about 11 km). The request may hold only the fields of the
water-balance API, and the answer must be `dala.waterbalance.v2`, usable (`ok` or `partial_projection`), for the same
crop, start on the issue day without gaps and be physical. The file is plain text: a careful edit within these limits is
not detected. A reading taken before `frozen_at` is not scored against the forecast (`measured_before_freeze`), also
when it is entered later, as a soil core always is.

## `retraction` (added 2026-12-22)

`retraction_id` (`R-…`), `snapshot_id`, `retracted_at` (the store writes its own time), `reason` (3–300
chars). `pilot.py retract --snapshot S-… --id R-… --reason TEXT` writes one. Use it only for a mistake, such as a
forecast frozen under the wrong field. The snapshot stays in the store and in exports but is never scored, and its file
can be stored again for another field within the 24 hours, not for the same one. The audit and the evaluation report count
`snapshots_retracted` and `snapshots_retracted_after_reading` (a moisture reading from after the issue day already stood
in the store, or had been taken by `retracted_at` even if entered later), because dropping a forecast at that point could
hide a bad one. One such late retraction keeps every comparison from counting as evidence (`docs/evaluation/METHOD.md`
§4.1), and the evaluation report lists each id and reason. A retraction cannot be undone.

## Exports

`pilot.py export` writes `participants.csv`, `fields.csv`, `observations.csv`, `corrections.csv`,
`snapshots.csv`, `retractions.csv` and `bundle.json`. Contacts are never exported. `--synthetic` exports only synthetic
records; the default exports only real ones.
