"""Freeze a DALA water-balance prediction before its outcome is known (Phase 8)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .records import PILOT_TZ, FieldRecord, PredictionSnapshot

# File saved by "Save forecast file" on the analysis page; must equal FORECAST_EXPORT_SCHEMA in
# frontend/lib/land/analysis/forecast-file.ts (backend/tests/test_schema_contract.py).
FORECAST_EXPORT_SCHEMA = "dala.forecast.export.v1"
MAX_FREEZE_DELAY = timedelta(hours=24)
AREA_MISMATCH_FRACTION = 0.05

# Keys that must never be inside a stored request: the water-balance request carries no names or
# boundaries, but this is checked rather than assumed.
_FORBIDDEN = ("name", "notes", "boundary", "farm", "phone", "coordinates")


def _engine_version() -> str:
    from app.fieldanalysis import ENGINE_VERSION  # the engine that produced the response

    return ENGINE_VERSION


def canonical_sha256(obj: object) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _walk_keys(o: object):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk_keys(v)


def snapshot_from_response(*, snapshot_id: str, field_id: str, request: dict, response: dict, issued_at: datetime,
                           model_version: str | None = None, shown_to_grower: bool = False, synthetic: bool = False,
                           frozen_at: datetime | None = None) -> PredictionSnapshot:
    """Build a snapshot from the exact request body and the server's v2 response.

    Uses the "recorded" initial state when the starting soil water was known; otherwise the
    intermediate scenario, and says so in ``initial_state``. Includes replay days (past, already
    modelled) and projected days; evaluation decides which dates count (only those after issue).
    """
    bad = [k for k in _walk_keys(request) if str(k).lower() in _FORBIDDEN]
    if bad:
        raise ValueError(f"request contains fields that must not be stored: {sorted(set(bad))}")
    states = response.get("initialStates") or {}
    key = "recorded" if "recorded" in states else "intermediate" if "intermediate" in states else None
    if key is None:
        raise ValueError(f"response has no usable initial state (status {response.get('status')!r})")
    st = states[key]
    rows = list(st.get("replay") or []) + list(((st.get("branches") or {}).get("no_additional_irrigation") or {}).get("rows") or [])
    if not rows:
        raise ValueError("response has no rows to freeze")
    nb = (st.get("branches") or {}).get("no_additional_irrigation") or {}
    return PredictionSnapshot(
        snapshot_id=snapshot_id,
        field_id=field_id,
        issued_at=issued_at,
        model_version=model_version or str(response.get("engineVersion") or _engine_version()),
        response_schema=str(response.get("schema") or "unknown"),
        inputs_sha256=canonical_sha256(request),
        inputs=request,
        predicted_depletion_mm={r["date"]: float(r["d_end"]) for r in rows},
        predicted_taw_mm={r["date"]: float(r["taw"]) for r in rows if "taw" in r},
        predicted_raw_mm={r["date"]: float(r["raw"]) for r in rows if "raw" in r},
        first_raw_crossing=nb.get("firstRawCrossing"),
        initial_state=key,
        status=str(response.get("status") or "unknown"),
        shown_to_grower=shown_to_grower,
        frozen_at=frozen_at,
        synthetic=synthetic,
    )


def snapshot_from_export(export: object, *, snapshot_id: str, field: FieldRecord, now: datetime, shown_to_grower: bool = False) -> tuple[PredictionSnapshot, list[str]]:
    """Build a snapshot from a file saved on the web page. Returns it with warnings.

    ``issued_at`` is the time in the file, because that is when the forecast was made. It comes from the
    phone's clock and the file can be edited, so it is checked against the forecast's own "today" and the
    file must be frozen within 24 hours; ``frozen_at`` keeps the time of freezing. The file names no field,
    so the crop must match the field record, and a different area gives a warning.
    """
    if not isinstance(export, dict) or export.get("schema") != FORECAST_EXPORT_SCHEMA:
        raise ValueError(f"not a DALA forecast file ({FORECAST_EXPORT_SCHEMA})")
    request, response = export.get("request"), export.get("response")
    if not isinstance(request, dict) or not isinstance(response, dict):
        raise ValueError("the forecast file has no request or no response")
    if not response.get("engineVersion"):
        raise ValueError("the forecast file does not say which engine version made it")
    try:
        issued = datetime.fromisoformat(str(export.get("issuedAt")))
    except ValueError as e:
        raise ValueError("the forecast file has no valid issue time") from e
    if issued.tzinfo is None:
        raise ValueError("the forecast file's issue time has no UTC offset")
    if issued > now + timedelta(minutes=5):
        raise ValueError("the forecast file's issue time is in the future; check the clock of the phone and of this computer")
    if now - issued > MAX_FREEZE_DELAY:
        raise ValueError(f"the forecast was made {now - issued} ago; freeze it within 24 hours, or run the analysis again")
    day = issued.astimezone(ZoneInfo(PILOT_TZ)).date().isoformat()
    if request.get("today") != day:
        raise ValueError(f"the file says it was made on {day} but the forecast starts on {request.get('today')}; check the phone's clock and run the analysis again")
    if request.get("crop") != field.crop:
        raise ValueError(f"the forecast is for {request.get('crop')} but {field.field_id} grows {field.crop}; is this the file of another field?")
    warnings = []
    area = request.get("areaHa")
    if field.dala_area_ha and isinstance(area, (int, float)) and abs(area - field.dala_area_ha) > AREA_MISMATCH_FRACTION * field.dala_area_ha:
        warnings.append(f"{snapshot_id}: the forecast is for {area:.2f} ha but {field.field_id} is recorded with {field.dala_area_ha:.2f} ha; check that it is the same field")
    snap = snapshot_from_response(snapshot_id=snapshot_id, field_id=field.field_id, request=request, response=response, issued_at=issued,
                                  shown_to_grower=shown_to_grower, synthetic=field.synthetic, frozen_at=now)
    return snap, warnings
