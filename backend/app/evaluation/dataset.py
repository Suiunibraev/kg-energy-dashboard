"""Turn pilot records into (prediction, outcome) pairs. Docs: docs/evaluation/METHOD.md.

Target: observed root-zone depletion, in mm, on the comparison date,
    f_obs = (θ_FC − θ_obs) / (θ_FC − θ_WP)       (fractional depletion at the sensor's layer)
    D_obs = f_obs × TAW(date)                      (TAW from the snapshot for that date)
This equals (θ_FC − θ_obs)·Z_r·1000 for a uniform profile and treats the sensor as representative of
the whole root zone (an assumption; KNOWN_ISSUES P7-02).

Comparison date: a reading taken before 12:00 local time is compared with the previous day's end-of-day
depletion, a later reading with the same day's. Lead = comparison date − issue date (local), 1…7.

Leakage rules enforced here:
- a pair needs observed_at > issued_at (the outcome is after the forecast);
- persistence uses only readings observed AND entered at or before issued_at;
- `kind` is "forecast" for snapshots from the pilot store (frozen before outcomes, enforced by the
  store) and "hindcast" for anything replayed after the fact. They are never pooled.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Bishkek")
MAX_LEAD = 7
PERSISTENCE_MAX_AGE_DAYS = 10


@dataclass(frozen=True)
class Pair:
    field_id: str
    snapshot_id: str
    observation_id: str
    kind: str  # "forecast" | "hindcast"
    synthetic: bool
    issued_at: datetime
    outcome_at: datetime
    compare_date: date
    lead_days: int
    taw_mm: float
    obs_mm: float
    fao_mm: float
    persistence_mm: float | None
    calibrated: bool
    corrected: bool
    depth_cm: float

    def row(self) -> dict:
        d = asdict(self)
        for k in ("issued_at", "outcome_at", "compare_date"):
            d[k] = d[k].isoformat()
        return d


def _dt(v) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(v)


def layer_at(layers: list[dict], depth_m: float) -> dict:
    for lay in layers:
        if float(lay["topM"]) <= depth_m < float(lay["bottomM"]):
            return lay
    raise ValueError(f"no soil layer contains depth {depth_m} m")


def fractional_depletion(theta_obs: float, layer: dict) -> float:
    fc, wp = float(layer["thetaFc"]), float(layer["thetaWp"])
    if fc <= wp:
        raise ValueError("θ_FC must exceed θ_WP")
    return (fc - theta_obs) / (fc - wp)


def compare_date_for(observed_at: datetime) -> date:
    local = observed_at.astimezone(TZ)
    return local.date() - timedelta(days=1) if local.hour < 12 else local.date()


def _snap_get(s, k):
    return s[k] if isinstance(s, dict) else getattr(s, k)


def build_pairs(snapshots: list, observations: list[dict], *, kind: str = "forecast", include_uncalibrated: bool = False) -> tuple[list[Pair], dict]:
    """snapshots: PredictionSnapshot records (or their JSON dicts); observations: effective rows
    from PilotStore.effective_observations(). Returns pairs and a count of why rows were skipped."""
    if kind not in ("forecast", "hindcast"):
        raise ValueError("kind must be 'forecast' or 'hindcast'")
    skipped: dict[str, int] = {}

    def skip(why: str) -> None:
        skipped[why] = skipped.get(why, 0) + 1

    moist = [o for o in observations if o["obs_kind"] == "soil_moisture"]
    by_field: dict[str, list[dict]] = {}
    for o in moist:
        by_field.setdefault(o["field_id"], []).append(o)
    pairs: list[Pair] = []
    for s in snapshots:
        fid = _snap_get(s, "field_id")
        issued = _dt(_snap_get(s, "issued_at"))
        layers = (_snap_get(s, "inputs") or {}).get("layers") or []
        pred = {date.fromisoformat(k): float(v) for k, v in _snap_get(s, "predicted_depletion_mm").items()}
        taw = {date.fromisoformat(k): float(v) for k, v in (_snap_get(s, "predicted_taw_mm") or {}).items()}
        synthetic = bool(_snap_get(s, "synthetic"))
        issue_day = issued.astimezone(TZ).date()
        obs_f = by_field.get(fid, [])
        # Persistence: the latest reading known at issue time (observed and entered by then).
        known = [o for o in obs_f if _dt(o["observed_at"]) <= issued and _dt(o["entered_at"]) <= issued
                 and (include_uncalibrated or (o.get("calibration") or {}).get("method") != "none")]
        last = max(known, key=lambda o: _dt(o["observed_at"]), default=None)
        f_last = None
        if last is not None and (issued - _dt(last["observed_at"])).days <= PERSISTENCE_MAX_AGE_DAYS:
            try:
                f_last = fractional_depletion(float(last["value"]), layer_at(layers, float(last["depth_cm"]) / 100))
            except ValueError:
                f_last = None
        for o in obs_f:
            if bool(o.get("synthetic")) != synthetic:
                skip("synthetic_mismatch"); continue
            oat = _dt(o["observed_at"])
            if oat <= issued or oat.astimezone(TZ).date() > issue_day + timedelta(days=MAX_LEAD + 1):
                continue  # not an outcome of this forecast
            uncal = (o.get("calibration") or {}).get("method") == "none"
            if uncal and not include_uncalibrated:
                skip("uncalibrated"); continue
            cd = compare_date_for(oat)
            lead = (cd - issue_day).days
            if lead < 1 or lead > MAX_LEAD:
                if lead > MAX_LEAD:
                    skip("beyond_lead_7")
                else:
                    skip("lead_0_same_day")
                continue
            if cd not in pred or cd not in taw:
                skip("no_prediction_for_date"); continue
            try:
                f_obs = fractional_depletion(float(o["value"]), layer_at(layers, float(o["depth_cm"]) / 100))
            except ValueError:
                skip("no_layer_for_depth"); continue
            pairs.append(Pair(
                field_id=fid, snapshot_id=_snap_get(s, "snapshot_id"), observation_id=o["observation_id"], kind=kind,
                synthetic=synthetic, issued_at=issued, outcome_at=oat, compare_date=cd, lead_days=lead,
                taw_mm=taw[cd], obs_mm=f_obs * taw[cd], fao_mm=pred[cd],
                persistence_mm=None if f_last is None else f_last * taw[cd],
                calibrated=not uncal, corrected=bool(o.get("corrected")), depth_cm=float(o["depth_cm"]),
            ))
    pairs.sort(key=lambda p: (p.issued_at, p.field_id, p.lead_days, p.observation_id))
    return pairs, skipped


MIN_TEST_PAIRS = 30
MIN_FIELDS = 2


def audit_dataset(snapshots: list, observations: list[dict], pairs: list[Pair], skipped: dict) -> dict:
    """What exists, what is missing, and whether any metric may be reported as evidence."""
    moist = [o for o in observations if o["obs_kind"] == "soil_moisture"]
    fields = sorted({_snap_get(s, "field_id") for s in snapshots} | {o["field_id"] for o in moist})
    per_lead = {L: sum(p.lead_days == L for p in pairs) for L in range(1, MAX_LEAD + 1)}
    synthetic = sorted({bool(_snap_get(s, "synthetic")) for s in snapshots} | {bool(o.get("synthetic")) for o in moist})
    reasons = []
    if not snapshots:
        reasons.append("no prediction snapshots")
    if not moist:
        reasons.append("no soil-moisture observations")
    if len({p.field_id for p in pairs}) < MIN_FIELDS:
        reasons.append(f"fewer than {MIN_FIELDS} fields with matched pairs")
    if len(pairs) < MIN_TEST_PAIRS:
        reasons.append(f"fewer than {MIN_TEST_PAIRS} matched pairs in total")
    if synthetic == [True]:
        reasons.append("all data is synthetic")
    return {
        "fields": fields,
        "snapshots": len(snapshots),
        "moisture_observations": len(moist),
        "uncalibrated_moisture": sum((o.get("calibration") or {}).get("method") == "none" for o in moist),
        "corrected_moisture": sum(bool(o.get("corrected")) for o in moist),
        "pairs": len(pairs),
        "pairs_per_lead": per_lead,
        "pairs_with_persistence": sum(p.persistence_mm is not None for p in pairs),
        "skipped": skipped,
        "synthetic_values_present": synthetic,
        "ground_truth_available": bool(pairs) and synthetic != [True],
        "evidence_ready": not reasons,
        "not_ready_because": reasons,
    }
