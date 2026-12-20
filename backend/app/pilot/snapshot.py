"""Freeze a DALA water-balance prediction before its outcome is known (Phase 8)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from .records import PredictionSnapshot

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
                           model_version: str | None = None, shown_to_grower: bool = False, synthetic: bool = False) -> PredictionSnapshot:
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
        synthetic=synthetic,
    )
