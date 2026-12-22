# DALA pilot protocol (Phase 8) — draft v0.1

**Status:** PREPARED, NOT RUN. No grower has been contacted. No field data exists. Nothing in this
folder is validation evidence. The only data produced so far is a SYNTHETIC dry run with fictional
people and fields (`docs/reports/pilot/DRY_RUN.md`).

**Plan for the first season:** `PILOT_PLAN.md` (2026-12-20) gives the measurements, equipment list prices,
frequency, proposed success criteria and the gaps to close before a first visit.

**Owner decisions needed before use:** who runs the visits (Suiun or a field helper), whether a
soil-moisture sensor is bought (not provisioned by Claude), and a native-speaker review of the
Kyrgyz and Russian consent text (D-P8-05).

## 1. Purpose

Find out, with 2–3 consenting growers, whether

1. a grower can draw their own field on a phone and get an area close to a reference area (Phase 1);
2. the 7-day root-zone forecast (Phases 2–4) agrees with what is later measured in the field, and
   where it does not, why (Phase 7 scores this);
3. the explanations are understood and the advice would be acted on.

It is a small learning pilot, not a statistical trial. With 2–3 fields over one season the result is a
set of worked cases and data-quality lessons, not an accuracy figure for Kyrgyzstan.

## 2. Who

- 2–3 growers reached through people they already know (family contacts, per the project plan).
- Adults who farm the field themselves or manage its irrigation.
- Participation is voluntary, unpaid unless Suiun decides otherwise, and can stop at any time.
- A grower who agrees to the area check only is still welcome; each part has its own consent tick.

## 3. Before the first visit

1. Print or show `CONSENT.md` in the grower's language (Kyrgyz or Russian draft must be reviewed by a
   native speaker first; until then use it only with someone who can translate it in person).
2. Prepare a pseudonymous id per grower (`P-XXXX`) and per field (`F-XXXX`). Write the mapping from
   name/phone to id ONLY in the contacts file (`pilot.py` keeps it separate, mode 0600, in a different
   folder from the records).
3. Check the phone has the DALA web app and a working connection; note the phone model and browser.

## 4. Visit 1 — consent and area (about 45 minutes)

1. Read the consent text together and have the grower sign it; a spoken yes alone cannot be proved later
   ([CONSENT_LAW_REVIEW.md](CONSENT_LAW_REVIEW.md)). Record which of the four ticks the grower agreed to
   (`Participant.consent_*`) and the time with offset (`+06:00`).
2. **Phone drawing exercise.** Ask the grower to open My Land and draw their field without help.
   Record on `AREA_COMPARISON_SHEET.csv`:
   - minutes taken, number of attempts, where they got stuck (free text, no names);
   - DALA's area in ha (`dala_area_ha`);
   - whether satellite imagery was clear enough to see the field edge.
3. **Reference area.** Record the best available reference and its uncertainty half-width:
   - land document (certificate) → `land_document`, uncertainty from the document's precision;
   - measuring wheel or tape around a regular field → `tape_or_wheel`;
   - a GNSS walk of the boundary → `gnss_walk` (state the device);
   - the grower's own estimate → `farmer_estimate` (typically ±0.25 ha or wider).
   Never record a reference without an uncertainty; the comparison is unfair without it.
4. Record the field: crop, planting date if known, irrigation method, centre rounded to 0.01°
   (`units.round_location`). Do NOT write the boundary in the records. Running an analysis
   on the page sends it to DALA's server; tell the grower so.
5. Ask the feedback questions in `FEEDBACK_QUESTIONS.md` section A.

## 5. During the season (only with the moisture and follow-up ticks)

- **Prediction first.** Each time DALA is run for the field, freeze the response with
  `pilot.py snapshot` IMMEDIATELY (issue time, model version, request hash). A snapshot written after
  outcomes exist is refused by the store.
  On the web page, open "Keep this forecast for a field trial" under the water result, press "Save forecast file",
  then run `pilot.py snapshot --forecast FILE --field F-… --id S-… --shown` the same day (within 24 hours). Use
  `--shown` if the grower saw the forecast, for example because their phone made it, and `--not-shown` if only the team
  saw it: a grower who saw it may water differently. Save and freeze one field before the next, so files are not mixed up.
  If the area or planting date does not match the field, nothing is stored: check the field, and add `--same-field` only
  if it is right. A forecast stored under the wrong field is taken out with `pilot.py retract` and a reason, never
  because the forecast turned out badly.
  Carry the file by cable or memory card, not by a messenger, and delete it from the phone and the computer once it
  is in the store.
- **Soil cores.** Weigh the core wet, dry it at 105 °C for at least 24 hours, weigh it dry, and record both weights,
  the empty container, the core's volume and its top and bottom depth (`core` in the data dictionary).
- **Observations.** Rain (gauge, mm), irrigation (amount, whether it is gross delivered water or net
  water reaching the roots, AND start/end time; from flow × time when no meter: `units.flow_time_to_mm`,
  which gives gross depth), soil moisture (depth, sensor model, calibration method), crop stage.
  Write `observed_at` (when it happened) and `entered_at` (when written down) separately.
- **Mistakes are corrected, never overwritten** (`Correction`, with a reason).
- **Missing readings stay missing.** Do not fill gaps from memory days later; a late entry is accepted
  with a warning but flagged in the audit.
- Target cadence (if a sensor is available): moisture every 2–3 days at 20 cm and, if possible, 40 cm.

## 6. Visit 2 — end of season (about 30 minutes)

1. Feedback questions section B.
2. Ask whether the grower wants their records exported to them or deleted
   (`pilot.py export` / `pilot.py delete`).

## 7. Data handling

- Records: append-only JSONL, pseudonymous, location rounded to ~1 km, no boundary, no names.
- Contacts: separate file, separate folder, never exported, deleted with the participant.
- Export: CSV + `bundle.json` per kind; synthetic and real records are never mixed in one export.
- Deletion: atomic rewrite without the participant's records, logged in `deletions.log` (id and counts
  only). It covers the store and the contacts file. Delete earlier exports, forecast files on phones and
  computers, and paper copies by hand.
- Nothing is uploaded anywhere by these tools. Where the store lives (encrypted laptop, etc.) is an
  owner decision.

## 8. What counts as what

| Item | Counts as |
| --- | --- |
| This protocol, consent draft, sheets, scripts, tests | preparation |
| Synthetic dry run | software check of the capture workflow |
| Real area comparisons from 2–3 growers | small usability/area evidence, not a national accuracy figure |
| Real snapshots scored against real measurements (Phase 7) | first forecast evaluation for those fields |

## 9. Stop rules

Stop and review if a grower seems pressured, if a reading would require entering someone else's land,
if a sensor install could damage a crop the grower depends on, or if any advice would risk the crop.
DALA advice is never a reason to withhold water from a stressed crop during the pilot.
