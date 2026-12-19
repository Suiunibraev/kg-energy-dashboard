---
name: dala-data
description: Trace a DALA data value back to its provider, date, time zone, units, spatial resolution, missing-value handling and fallback, and test satellite masks, boundary weighting, Sentinel-2 band alignment, weather gaps and soil uncertainty. Use when a satellite, weather or soil value looks wrong, when adding or changing a provider or fixture, or when checking that unavailable data is never shown as a number.
---

# DALA data quality

Shared rules: [docs/SKILLS.md](../../../docs/SKILLS.md). Sources, licences and limits: [docs/DATA_SOURCES.md](../../../docs/DATA_SOURCES.md). Methods: `docs/MATHEMATICS.md` §15.

## Inputs

- The value or dataset in question, and the commit.
- The input kind of every source used in the check: synthetic, recorded or live. Keep them in separate tables.

## Steps

1. **Provenance** for each value: provider and collection, acquisition or valid date, the time zone of the date (days are Asia/Bishkek local dates; provider timestamps are UTC), unit, native resolution, and whether it is an observation, a reanalysis, a forecast or a model estimate.
2. **Missing values and fallback**: find what the code does when the provider is down, the value is null, or a day is absent. Unavailable must stay unavailable with a reason code. It must never become zero, an interpolation presented as measured, or a silent default. A weather gap stops the water balance at the gap.
3. **Satellite masks** (`backend/app/fieldanalysis/indices.py`, `satellite.py`): nodata (DN 0) masked before scaling; scale and offset applied exactly once; SCL cloud and shadow classes excluded and buffered; water and snow reported separately. Run `cd backend && python -m pytest -q tests/test_fa_indices.py tests/test_fa_service.py`.
4. **Zero valid pixels**: a fully cloudy or fully masked scene must return status `unavailable` with `no_valid_pixels` and no index value (`test_all_cloud_scene_returns_reason_not_value`). Confirm for any new path.
5. **Boundary weighting** (`zonal.py`): pixel weights are exact overlap areas; check valid-area fraction, interior pixels and shift spread against the gates in `docs/MATHEMATICS.md` §15.3. Small fields failing the gates is intended.
6. **Band alignment**: NDVI uses 10 m B04 and B08; NDMI uses 20 m B8A and B11 with no resampling; the 20 m mask is replicated to 10 m only on co-registered grids (`test_replicated_20m_mask_adds_no_evidence`). NDMI is a canopy index, never soil moisture.
7. **Weather and soil**: unit conversions happen once (`fao56.py`); snow is not liquid input; the soil prior carries its uncertainty and the near-zero capacity flag.
8. **Labels**: synthetic scene ids start with `SYN`; recorded fixtures live in `backend/tests/fixtures/fieldanalysis/`; live checks are named as live with the date. Never mix kinds in one result, and never count synthetic results as field evidence.
9. For pilot or evaluation code, **if present on the branch** (`backend/app/pilot/`, `backend/app/evaluation/`): later corrections must not change earlier baselines, excluded records must carry a reason, and synthetic samples must never count as field evidence. Do not import unmerged code to test it.

## Evidence required

Commit SHA, command and totals, the fixture or scene id used, input kind, and for any live read the host, date and what was sent (never a real field).

## Stop when

Each value in scope has its provenance row and its missing-data behaviour demonstrated, or a provider cannot be reached (record the host and the error; do not substitute a fixture and call it live).

## Result format

| Value | Provider | Date and zone | Unit | Resolution | Kind | Missing-data behaviour | Check run | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |

Then: mask and gate results, mixed-kind risks, anything shown as a number that should be unavailable.
