# Pilot capture dry run — SYNTHETIC

**This is not field validation.** Every person, field, reading and prediction here is fictional
(`SYN-` ids, `synthetic: true`). It checks that the capture software accepts good records, refuses bad
ones and protects privacy. It says nothing about DALA's accuracy.

Reproduce: `python scripts/pilot/dry_run.py` → `docs/reports/pilot/dry_run.json` (deterministic; fixed
clock 2025-07-26 08:00 +06:00; no network: the snapshot is produced by the local FastAPI app via
`TestClient` with fictional flat weather).

## Result: 28 steps, 13 refused as intended, 1 repeat ignored, 14 added (4 with warnings)

| Check | Outcome |
| --- | --- |
| Participants A (all consents) and B (no moisture, no follow-up); fields A and B | added |
| Field with an unrounded location | refused (privacy) |
| Prediction snapshot before any outcome | added (`dala-fa-0.2.0`, `dala.waterbalance.v2`, 9 daily values, start "recorded") |
| Snapshot for B (no follow-up consent) | refused |
| 24 vol% → 0.24 m³/m³; 0.3 in → 7.62 mm; 25 L/s × 90 min on 1.512 ha → 8.93 mm | added after explicit conversion |
| Moisture 27 "m³/m³"; rain in cm; gravimetric % without bulk density; area in "tanap" | refused (wrong unit) |
| Moisture without depth; rain without value; naive timestamp | refused (missing) |
| Same record twice | repeat, not stored again |
| Same id, different value | refused; use a correction |
| New id, same reading | added with "possible duplicate" warning, then retracted by a correction |
| Gauge misread 7.62 → 6.0 mm | correction added; effective value 6.0; original kept |
| Moisture for B | refused (consent) |
| Phone number in a note | refused (privacy) |
| Reading entered 5 days late; uncalibrated sensor | added with warnings |
| Snapshot written after outcomes exist | refused |
| Audit | moisture gap 2025-07-11 → 2025-07-25 flagged (>10 days); 1 uncalibrated reading |
| Export | 6 files, 14 synthetic records, contacts absent; real-only export has 0 records |
| Delete participant B | participant and field removed, contact removed, nothing left |

Irrigation check by hand: 25 L/s × 5 400 s = 135 000 L = 135 m³; 1.512 ha × 10 m³/mm = 15.12 m³/mm;
135 / 15.12 = 8.93 mm.
