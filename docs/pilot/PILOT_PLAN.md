# First pilot: plan for one season (draft v0.1, 2026-12-20)

**Status:** PLANNED. No grower has been contacted, nothing has been bought and nothing has been measured.
Nothing in this file is a result. It turns `PROTOCOL.md` into a concrete plan for one season and lists what
is still missing. Prices are list prices read on 2026-12-20; every figure names its source.

## 1. Scope

Three fields from two or three growers, one irrigated season, to answer the three questions of
`PROTOCOL.md` §1. The scoring code needs matched pairs from at least 2 fields
(`backend/app/evaluation/dataset.py`, `MIN_FIELDS`), so one field is not enough. `PROTOCOL.md` says 2–3
growers and `ROADMAP.md` says 3–5 fields; this plan uses 3 fields.

Prefer potato. DALA models maize, potato and spring wheat (`crops.py`); winter wheat has only
an experimental stage model that is off by default (KNOWN_ISSUES FA-02).
Sensors at 20 and 40 cm cover most of a potato root zone (0.4–0.6 m, FAO-56 Table 22 as used in
`crops.py`) but only the top of a maize (1.0–1.7 m) or spring wheat (1.0–1.5 m) root zone, and the
evaluation treats one sensor depth as the whole root zone (KNOWN_ISSUES P7-02).

## 2. Measurements

| Measurement | Method | Unit in the store | Frequency |
| --- | --- | --- | --- |
| Soil moisture at 20 and 40 cm | buried sensor read at the visit, site-calibrated with cores (recommended), or cores alone | m³/m³ | twice a week |
| Bulk density per depth | core of known volume, dried at 105 °C for 24–48 h and weighed [S1] | g/cm³ (used for θ = w × ρb / ρw, MATHEMATICS §17) | once, at installation |
| Calibration cores beside each sensor | as above | pairs of (raw, θ) | installation, one wet date, one dry date |
| Irrigation | start and end time; flow by meter, bucket and stopwatch, or float method [S2] | mm, `depth_basis: gross` | every event |
| Rain | manual gauge at the field | mm | after each rain |
| Crop stage | observation | stage | weekly |
| DALA forecast | `pilot.py snapshot`, frozen from a phone or laptop; no visit needed | snapshot | daily per field, same hour |
| Area | phone drawing against a reference with an uncertainty | ha | visit 1 |
| Feedback | `FEEDBACK_QUESTIONS.md` | text | visit 1 and after harvest |

The float method needs a straight uniform reach and a velocity coefficient of 0.66 at 1 ft depth rising to
0.80 above 20 ft; its source says to use it only when other methods are impractical [S2]. Record the method
of every event. A satellite index is never used as observed soil water.

Meter, bucket and float methods give a volume. Depth in mm is volume divided by the field area
(`units.flow_time_to_mm`), and that area is itself a phone drawing or document value with its own
uncertainty, so every irrigation depth carries the area's relative uncertainty as well as the flow's.

## 3. Equipment and list prices (estimates only, nothing bought)

| Item | Qty | Each (USD) | Sensors + cores (USD) | Cores only (USD) | Source |
| --- | --- | --- | --- | --- | --- |
| METER TEROS 12 sensor | 6 | 271.00 | 1,626.00 | | [S3] |
| METER ZSC Bluetooth reader (spot readings, does not log) | 1 | 94.00 | 94.00 | | [S4] |
| AMS 2 in × 4 in soil core sampler with slide hammer | 1 | 450.99 | 450.99 | 450.99 | [S5] |
| Stratus manual rain gauge, 0.01 in marks | 3 | 89.99 | 269.97 | 269.97 | [S6] |
| **Total of priced items** | | | **2,440.96** | **720.96** | |

Not priced (no sourced local price found): a scale reading 0.1 g or better, use of an oven that holds
105 °C, bags, spade or auger, tape, a bucket of known volume, shipping and customs, travel, a helper's time.

Sensor accuracy stated by the maker: ±0.03 m³/m³ with the generic mineral-soil calibration and
±0.01–0.02 m³/m³ with a medium-specific calibration [S3]. Over a 0.5 m root zone that is
0.03 × 0.5 × 1000 = ±15 mm against ±5–10 mm (same arithmetic as MATHEMATICS §17). Core volume of the
2 in × 4 in sampler: π × 2.54² × 10.16 ≈ 206 cm³.

## 4. Expected number of pairs (arithmetic, not data)

Potato season in the FAO-56 stage lengths used by `crops.py`: 25 + 30 + 45 + 30 = 130 days, about 18 weeks.
18 weeks × 2 visits × 2 depths × 3 fields = 216 readings.

**Why forecasts are frozen daily, not at visits.** A reading is compared only with forecasts issued 1–7
days before it; a reading at the visit where the forecast was frozen is lead 0 and skipped
(METHOD §3 rule 1). Frozen only at twice-weekly visits, forecasts would meet readings at leads of about
3–4 and 7 days only; frozen weekly, at 6–7 only. Most leads would then have fewer than 10 pairs, and the
per-lead comparison with persistence (§6) could not be reported. Freezing one forecast per field every day
needs no visit, and each reading then meets one forecast at every lead 1–7: about 216 pairs per lead
before losses, 7 × 216 = 1,512 in total.

Those pairs are not independent: one reading is compared with up to seven forecasts, and readings on one
field are correlated in time. The effective sample is closer to the 216 readings, or to the 3 fields when
asking how DALA does on a new field (KNOWN_ISSUES P7-03). Pairs lost to §7 item 1 reduce the counts on
frequently irrigated fields, mostly at longer leads. One visit a week halves the readings.

## 5. Calendar

1. January–February 2027: setup and budget decision, consent text and its legal basis, native-speaker
   Kyrgyz and Russian consent, growers found, §7 closed.
2. Before sowing: equipment tested; one practice week on a garden plot with records marked synthetic.
3. Sowing: visit 1. Spring sowing was under way in the Chuy Valley by 12 March in 2026 [S9]; each field's
   planting date comes from the grower.
4. Within two weeks of emergence: sensors, gauge, bulk density and first calibration cores.
5. Season: twice-weekly visits to harvest; one forecast frozen per field every day.
6. After harvest: visit 2, `pilot.py audit`, `evaluate.py audit`, one sealed `evaluate.py run`.

## 6. Success criteria

Data thresholds are those in the code. Forecast thresholds are PROPOSED and not accepted by the owner; once
accepted they are recorded in `DECISIONS.md` before the first reading and not changed afterwards.

| Criterion | Threshold | Status |
| --- | --- | --- |
| Fields with matched calibrated real pairs | ≥ 2 | in code |
| Matched calibrated real pairs | ≥ 30 | in code |
| Issue dates among them | ≥ 5 | in code |
| Test-period comparison | `comparison.status == "eligible"` (METHOD §4.1) | in code |
| Longest moisture gap per field | ≤ 10 days | audit flag, proposed as target |
| Irrigation events with times and basis | all reported events | proposed |
| DALA MAE vs climatology, test period | lower | proposed |
| DALA MAE vs persistence | reported by lead, no pass line | proposed |
| DALA bias | within the sensor uncertainty of §3 | proposed |
| Phone area vs reference | inside the reference's uncertainty | proposed |

A result that fails a threshold is reported as it comes. A pass supports a statement about these fields,
this crop and this season only. `reports/fieldanalysis/VALIDATION.md` §8 gives "MAE < 25 mm" as an example
that was never agreed.

## 7. Gaps found while planning (updated 2026-12-22)

1. **Irrigation inside a forecast window (P7-11).** The snapshot stores the no-additional-irrigation
   branch and `build_pairs` did not read irrigation observations, so water applied after the issue time
   would have been scored as forecast error. Fixed in pull request #26 (KNOWN_ISSUES P7-11): such readings,
   and readings after irrigation that was written down only after the forecast, are skipped and counted. Every irrigation event must therefore be
   recorded with its start and end time, or the reading after it is scored wrongly.
2. **Saving a forecast from the web page (P8-11).** Added: "Save forecast file" under the water result, read by
   `pilot.py snapshot --forecast FILE` within 24 hours.
3. **A record for a direct core measurement (P8-12).** Added: the weighings are stored in `core` and must give the
   recorded value.
4. **Consent form and current law (P8-13), open.** The Digital Code replaced the 2008 law [S7] in February 2026
   [S8]. Read from an unofficial copy, it asks for consent that can be proved, not for a written form as such.
   Draft v0.2 of the consent text and the open questions for a lawyer are in
   [CONSENT_LAW_REVIEW.md](CONSENT_LAW_REVIEW.md). This is not legal advice.
5. **Which forecast is frozen.** Proposed: the one a grower without a sensor would see (weather provider
   plus the grower's irrigation and rain entries), not one started from the sensor reading. Persistence then
   has an information advantage at short leads, to be stated in the report.

## 8. Owner's steps

Choose setup and budget; settle the consent form (legal rule, contact line, payment); native-speaker Kyrgyz
and Russian consent; find the growers; decide who visits; decide where the store lives (KNOWN_ISSUES P8-03);
accept or change §6; approve the work on §7; practice week; visit 1; install and calibrate; twice-weekly
routine; visit 2.

## Sources (all read 2026-12-20)

- [S1] FAO Global Soil Partnership, gravimetric soil water field exercise P06b:
  https://www.fao.org/fileadmin/user_upload/GSP/GSDP/Field_exercises/NEW_Field_exercises/P06b-gravimetric-soil-water-EN-1-2.pdf
- [S2] US Bureau of Reclamation, Water Measurement Manual, ch. 13 §10, Table 13-1:
  https://www.usbr.gov/tsc/techreferences/mands/wmm/chap13_10.html
- [S3] METER Group, TEROS 12 specifications and base price: https://metergroup.com/products/teros-12/teros-12-tech-specs/
- [S4] METER Group, ZSC: https://metergroup.com/products/zsc/
- [S5] Zoro, AMS soil core sampler 2 in × 4 in: https://zoro.com/ams-soil-core-sampler-2-in-x-4-in-58-in-40404/i/G1551426
- [S6] Tractor Supply, Stratus rain gauge:
  https://www.tractorsupply.com/tsc/product/stratus-precision-14in-rain-gauge-accurate-to-1-100th-in-durable-easy-to-read-all-weather-with-mounting-bracket
- [S7] Law of the Kyrgyz Republic No. 58 of 14 April 2008, English text: https://dpa.gov.kg/en/npa/4
- [S8] ICNL, Kyrgyzstan's Digital Code and personal data:
  https://www.icnl.org/post/news/kyrgyzstans-digital-code-understanding-and-complying-with-personal-data-provisions
- [S9] The Times of Central Asia, 13 March 2026:
  https://timesca.com/spring-sowing-begins-in-kyrgyzstan-as-officials-stress-food-security/

The pages were read through a fetch tool that summarises; quoted figures should be re-read on the page
before money is spent.
