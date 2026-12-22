"""Freeze a DALA water-balance prediction before its outcome is known (Phase 8)."""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .records import PILOT_TZ, FieldRecord, PredictionSnapshot

# File saved by "Save forecast file" on the analysis page; must equal FORECAST_EXPORT_SCHEMA in
# frontend/lib/land/analysis/forecast-file.ts (backend/tests/test_schema_contract.py).
FORECAST_EXPORT_SCHEMA = "dala.forecast.export.v1"
MAX_FREEZE_DELAY = timedelta(hours=24)
AREA_MISMATCH_FRACTION = 0.05
# partial_projection: the days up to a gap in the weather forecast are complete. incomplete_history is left out,
# because the starting soil water is then not known. Must equal FREEZABLE_STATUS in forecast-file.ts.
FREEZABLE_STATUS = ("ok", "partial_projection")
DAY_KINDS = ("reanalysis", "model_past", "today_partial", "forecast")  # must equal DayKind in frontend/lib/land/analysis/types.ts
MAX_FORECAST_DAYS = 16
MAX_EXPORT_BYTES = 5_000_000  # a real file is about 0.15 MB

# Keys that must never be inside a stored request: the water-balance request carries no names or
# boundaries, but this is checked rather than assumed.
_FORBIDDEN = ("name", "notes", "boundary", "farm", "phone", "coordinates", "geometry", "lat", "lon")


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
    lat = (request.get("winterWheat") or {}).get("latitude")
    if lat is not None and round(lat, 1) != lat:  # day length needs no more (WinterWheatIn), and a finer one helps to find the field
        raise ValueError("the winter wheat latitude must have at most one decimal")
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


def _iso(v: object, what: str) -> date:
    try:
        if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            return date.fromisoformat(v)
    except ValueError:
        pass
    raise ValueError(f"the forecast file has an unreadable date in {what}")


def _num(v: object) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise TypeError("not a number")
    return float(v)


def _check_export_request(request: dict) -> None:
    """Only the fields and types of POST /water-balance, with readable dates and no free text, so that an edited
    file cannot carry a name or a place. The planner's own rules are not repeated in full."""
    from app.api.fields import WaterBalanceRequest  # the request contract itself; imported only when needed

    unknown = sorted(set(request) - set(WaterBalanceRequest.model_fields))
    if unknown:
        raise ValueError(f"the forecast request contains fields that must not be stored: {unknown}")
    r = WaterBalanceRequest.model_validate(request, strict=True)  # a number written as text is refused
    _iso(r.plantingDate, "plantingDate")
    if r.initialDate:  # "" is a cleared date; the planner reads it as "start of today"
        _iso(r.initialDate, "initialDate")
    for d in [*(w.date for w in r.weather), *r.userRain, *r.irrigationLog, *r.rotationDates, *(k for s in r.schedules.values() for k in s)]:
        _iso(d, "the request")
    if any(w.kind not in DAY_KINDS for w in r.weather) or any(not re.fullmatch(r"[a-z0-9_]{1,30}", k) for k in r.schedules):
        raise ValueError("the forecast request contains free text")
    if any(v < 0 for m in (r.userRain, r.irrigationLog, *r.schedules.values()) for v in m.values()):
        raise ValueError("the forecast request contains a negative amount of water")
    if any(x.thetaFc <= x.thetaWp or x.bottomM <= x.topM for x in r.layers):
        raise ValueError("the forecast request contains an impossible soil layer")
    _check_winter_wheat(r)


def _check_winter_wheat(r) -> None:
    """The experimental winter wheat inputs: daily temperatures and, if seen in the field, the flowering date."""
    from app.fieldanalysis.winter_wheat import CROP_KEY, EARLIEST_FLOWERING

    if (r.crop == CROP_KEY) != (r.winterWheat is not None):
        raise ValueError("a winter wheat forecast needs its winter wheat inputs, and no other crop has them")
    if r.winterWheat is None:
        return
    days = [_iso(t.date, "the temperatures") for t in r.winterWheat.temperature]
    if len(set(days)) != len(days):
        raise ValueError("the forecast request has two temperatures for one day")
    if r.winterWheat.floweringDate is not None:
        seen = _iso(r.winterWheat.floweringDate, "floweringDate")
        if not date(_iso(r.plantingDate, "plantingDate").year + 1, *EARLIEST_FLOWERING) <= seen <= _iso(r.today, "today"):
            raise ValueError(f"the flowering date {seen} is after the day of the forecast or too early for this sowing")


def _check_export_response(request: dict, response: dict) -> None:
    """The response must be a usable forecast that belongs to this request, with physical values."""
    from app.fieldanalysis.planner import PLAN_SCHEMA

    if response.get("schema") != PLAN_SCHEMA:
        raise ValueError(f"the forecast's response version is {str(response.get('schema'))[:40]!r}; these tools read {PLAN_SCHEMA}")
    if response.get("status") not in FREEZABLE_STATUS:
        raise ValueError(f"the forecast file holds no usable forecast (status {str(response.get('status'))[:40]!r})")
    if not re.fullmatch(r"dala-[a-z0-9.\-]{1,35}", str(response.get("engineVersion") or "")):
        raise ValueError("the forecast file does not say which engine version made it")
    try:
        crop = response["crop"]["key"]
        states = response["initialStates"]
        st = states["recorded"] if "recorded" in states else states["intermediate"]
        branch = st["branches"]["no_additional_irrigation"]
        replay, rows = list(st.get("replay") or []), list(branch["rows"])
        values = [(_iso(r["date"], "the forecast rows"), _num(r["d_end"]), _num(r["taw"]), _num(r["raw"])) for r in [*replay, *rows]]
        crossing = branch.get("firstRawCrossing")
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as e:
        raise ValueError(f"the forecast file is damaged or incomplete ({type(e).__name__})") from e
    if crop != request["crop"]:
        raise ValueError("the forecast's answer is for another crop than its request")
    if crossing is not None:
        _iso(crossing, "firstRawCrossing")
    today = _iso(request["today"], "today")
    if not 1 <= len(rows) <= MAX_FORECAST_DAYS or [v[0] for v in values[len(replay):]] != [today + timedelta(days=i) for i in range(len(rows))]:
        raise ValueError("the forecast's days do not follow on from the day it was made")
    if [v[0] for v in values[:len(replay)]] != [today - timedelta(days=len(replay) - i) for i in range(len(replay))]:
        raise ValueError("the forecast's past days do not lead up to the day it was made")
    for d, dep, taw, raw in values:
        if not all(math.isfinite(x) for x in (dep, taw, raw)) or not (-1e-6 <= dep <= taw + 1e-6) or not (0 <= raw <= taw + 1e-6):
            raise ValueError(f"the forecast for {d} is not physical (depletion {dep}, storage {taw})")


def read_export(path: Path) -> object:
    if path.stat().st_size > MAX_EXPORT_BYTES:
        raise ValueError("the forecast file is too large to be one saved by DALA")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (RecursionError, ValueError) as e:
        raise ValueError(f"the forecast file cannot be read ({type(e).__name__})") from e


def snapshot_from_export(export: object, *, snapshot_id: str, field: FieldRecord, now: datetime, shown_to_grower: bool = False,
                         same_field_confirmed: bool = False) -> tuple[PredictionSnapshot, list[str]]:
    """Build a snapshot from a file saved on the web page. Returns it with warnings.

    ``issued_at`` is the time in the file, because that is when the forecast was made. It comes from the
    phone's clock and the file can be edited, so it is checked against the forecast's own "today" and the
    file must be frozen within 24 hours; ``frozen_at`` keeps the time of freezing. The file names no field,
    so the crop must match the field record. An unknown or different area, or a different planting date, is
    refused unless ``same_field_confirmed``: a warning after storing would come too late.
    """
    if not isinstance(export, dict) or export.get("schema") != FORECAST_EXPORT_SCHEMA:
        raise ValueError(f"not a DALA forecast file ({FORECAST_EXPORT_SCHEMA})")
    try:
        json.dumps(export, allow_nan=False)
    except ValueError as e:
        raise ValueError("the forecast file contains a value that is not a number") from e
    request, response = export.get("request"), export.get("response")
    if not isinstance(request, dict) or not isinstance(response, dict):
        raise ValueError("the forecast file has no request or no response")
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
        raise ValueError(f"the file says it was made on {day} but the forecast starts on {request.get('today')}. The analysis may have run across midnight, or the phone's clock is wrong; run it again")
    if request.get("crop") != field.crop:
        raise ValueError(f"the forecast is for {request.get('crop')} but {field.field_id} grows {field.crop}; is this the file of another field?")
    _check_export_request(request)
    _check_export_response(request, response)
    warnings = []
    area = request["areaHa"]
    if field.dala_area_ha is None:
        warnings.append(f"{snapshot_id}: {field.field_id} has no recorded area, so only the crop shows that this is its file")
    elif abs(area - field.dala_area_ha) > AREA_MISMATCH_FRACTION * field.dala_area_ha:
        warnings.append(f"{snapshot_id}: the forecast is for {area:.2f} ha but {field.field_id} is recorded with {field.dala_area_ha:.2f} ha; check that it is the same field")
    if field.planting_date is not None and request["plantingDate"] != field.planting_date.isoformat():
        warnings.append(f"{snapshot_id}: the forecast is for a crop planted {request['plantingDate']} but {field.field_id} is recorded as planted {field.planting_date}; check that it is the same field")
    if warnings and not same_field_confirmed:
        raise ValueError("; ".join(warnings) + ". Nothing was stored. If it is the right field, confirm it (--same-field)")
    snap = snapshot_from_response(snapshot_id=snapshot_id, field_id=field.field_id, request=request, response=response, issued_at=issued,
                                  shown_to_grower=shown_to_grower, synthetic=field.synthetic, frozen_at=now)
    return snap, warnings
