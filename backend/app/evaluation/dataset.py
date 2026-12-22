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
- persistence uses the readings as they were KNOWN at issued_at: only entries and corrections recorded
  by then (PilotStore.observation_versions()), so a later correction or retraction cannot change a past
  baseline (morning review 19 Dec, finding 4);
- each pair keeps the outcome's version history; training uses the outcome as known at the training
  cut-off (Pair.as_known_at), scoring uses the latest corrected outcome, and both are recorded;
- synthetic and real inputs are never mixed: build_pairs refuses them (finding 3);
- the frozen forecast is the NO-ADDITIONAL-IRRIGATION branch, so it is only a forecast of what was
  measured while that scenario held: a reading taken after water was applied (an irrigation record with
  a positive depth that ends after issued_at and starts by the reading time) is not an outcome of it and
  is skipped as "irrigation_after_issue" (KNOWN_ISSUES P7-11). Irrigation before the issue time that the
  forecast could not have known (recorded, or re-dated, after issued_at) is skipped as
  "irrigation_not_in_forecast_inputs" when the snapshot's own irrigationLog lacks it; a store depth that
  differs from the log's by more than max(5 mm, 20 %) is skipped as
  "irrigation_depth_differs_from_forecast_inputs"; a request with no irrigationLog skips readings after
  any recorded water as "irrigation_log_missing_from_inputs"; a depth changed after issue beyond
  max(5 mm, 20 %) is skipped as "irrigation_corrected_after_issue". The latest effective version of the irrigation record decides whether
  and when water was applied; a re-dated event keeps its duration;
- `kind` is "forecast" for snapshots from the pilot store (frozen before outcomes, enforced by the
  store) and "hindcast" for anything replayed after the fact. They are never pooled.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.pilot.records import CoreSample

TZ = ZoneInfo("Asia/Bishkek")
MAX_LEAD = 7
PERSISTENCE_MAX_AGE_DAYS = 10
# Elapsed time, inclusive: a reading exactly 240 h old is used, one second older is not. (Comparing the
# whole-day part of the difference let readings up to 10 days 23 h 59 min through.)
PERSISTENCE_MAX_AGE = timedelta(days=PERSISTENCE_MAX_AGE_DAYS)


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
    outcome_version: int = 0
    # (available_at, obs_mm or None when retracted, observed_at) for every version of the outcome reading
    outcome_history: tuple = ()
    persistence_source: str | None = None  # "<observation_id>@v<version>" used for the baseline

    def row(self) -> dict:
        d = asdict(self)
        for k in ("issued_at", "outcome_at", "compare_date"):
            d[k] = d[k].isoformat()
        d["outcome_history"] = [[a.isoformat(), v, o.isoformat()] for a, v, o in self.outcome_history]
        return d

    def as_known_at(self, t: datetime) -> "Pair | None":
        """This pair with the outcome as it was known at ``t`` (None if not yet entered, retracted by
        then, or moved to another comparison date by a correction known by then)."""
        if not self.outcome_history:
            return self
        known = [h for h in self.outcome_history if h[0] <= t]
        if not known or known[-1][1] is None:
            return None
        _, mm, oat = known[-1]
        if compare_date_for(oat) != self.compare_date:
            return None
        return replace(self, obs_mm=mm, outcome_at=oat, outcome_version=len(known) - 1, corrected=len(known) > 1)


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


class EvidenceError(ValueError):
    """Inputs that must never be scored together (synthetic with real)."""


def _versions(o: dict) -> list[dict]:
    if o.get("versions"):
        return list(o["versions"])
    # a plain row without history: one version, available from its entry time
    return [{"version": 0, "source": o["observation_id"], "available_at": o["entered_at"] if isinstance(o["entered_at"], str) else o["entered_at"].isoformat(),
             "value": o["value"], "observed_at": o["observed_at"] if isinstance(o["observed_at"], str) else o["observed_at"].isoformat(), "retracted": False}]


def _known(o: dict, t: datetime | None) -> dict | None:
    """The version of observation row ``o`` known at ``t`` (latest when t is None); None if not known
    yet or retracted."""
    hist = [v for v in _versions(o) if t is None or _dt(v["available_at"]) <= t]
    if not hist or hist[-1]["retracted"]:
        return None
    return hist[-1]


@dataclass(frozen=True)
class IrrigationEvent:
    start: datetime
    end: datetime
    row: dict  # the observation row with its versions, to ask what was known at a given time


def irrigation_events(observations: list[dict]) -> dict[str, list[IrrigationEvent]]:
    """Every effective irrigation with a positive depth, by field. The latest version of each record is
    used; retracted records are left out. Without an end time the event is its start. A correction can
    move the start but not the end, so a re-dated event keeps its recorded duration: the end moves by the
    same amount as the start (fresh-thread review of eb1dff1, finding M2)."""
    out: dict[str, list[IrrigationEvent]] = {}
    for o in observations:
        if o.get("obs_kind") != "irrigation":
            continue
        cur = _known(o, None)
        if cur is None or cur.get("value") is None or float(cur["value"]) <= 0:
            continue
        start = _dt(cur["observed_at"])
        first_start = _dt(_versions(o)[0]["observed_at"])
        end = _dt(o["irrigation_end_at"]) + (start - first_start) if o.get("irrigation_end_at") else start
        out.setdefault(o["field_id"], []).append(IrrigationEvent(start, max(start, end), o))
    return out


DEPTH_CORRECTION_TOLERANCE_MM = 5.0
DEPTH_CORRECTION_TOLERANCE_FRACTION = 0.2


def _local_date(t: datetime) -> date:
    return t.astimezone(TZ).date()


def replay_start(inputs: dict) -> date | None:
    """First day the frozen forecast's water balance simulated, following the planner
    (``planner.py``, start of the replay). A recorded state (depletion or theta) is the state at the START
    of ``initialDate``, or of ``today`` when no date was given. Otherwise the replay begins at the earlier of
    the first weather day and ``today``, but not before ``plantingDate`` (only applied when no stage override
    shifts the season). Winter wheat starts no earlier than the planner's own season start (spring growth or
    recorded flowering). None when the request does not say (no lower bound is applied)."""
    today = date.fromisoformat(inputs["today"]) if inputs.get("today") else None
    if inputs.get("initialKind") in ("depletion", "theta"):
        return date.fromisoformat(inputs["initialDate"]) if inputs.get("initialDate") else today
    days = [date.fromisoformat(w["date"]) for w in inputs.get("weather") or [] if isinstance(w, dict) and w.get("date")]
    if not days:
        return None  # the request does not say which days were simulated
    start = min(days + ([today] if today else []))
    if inputs.get("plantingDate") and not inputs.get("stageOverride"):
        start = max(start, date.fromisoformat(inputs["plantingDate"]))
        if inputs.get("winterWheat") and today:
            start = max(start, _winter_wheat_start(inputs, today) or start)
    return start


def _winter_wheat_start(inputs: dict, today: date) -> date | None:
    from app.fieldanalysis import winter_wheat  # only these requests need the crop model

    w = inputs["winterWheat"]
    try:
        season = winter_wheat.build_season(
            winter_wheat.WinterWheatInput(w["latitude"], {t["date"]: t.get("tMean") for t in w["temperature"]}, w.get("floweringDate"),
                                          w.get("sowingDepthMm", winter_wheat.DEFAULT_SOWING_DEPTH_MM)),
            date.fromisoformat(inputs["plantingDate"]), today, today)
    except (KeyError, TypeError, ValueError):  # InputError is a ValueError; the earlier bound excludes more, never less
        return None
    return season.balance_start


def _log_dates(log: dict) -> dict[date, float]:
    """The request's irrigation log keyed by date; keys are parsed as the planner parses them."""
    out: dict[date, float] = {}
    for k, v in log.items():
        try:
            d = date.fromisoformat(str(k))
        except ValueError:
            continue
        out[d] = out.get(d, 0.0) + float(v or 0)
    return out


def _too_different(was: float, now: float) -> bool:
    return abs(now - was) > max(DEPTH_CORRECTION_TOLERANCE_MM, DEPTH_CORRECTION_TOLERANCE_FRACTION * was)


def _net_mm(row: dict, inputs: dict) -> float | None:
    """Net depth (mm reaching the root zone) of a record's current version, as the planner's
    ``irrigationLog`` holds it. Gross depths are converted with the request's ``efficiency``; a gross record
    without one, or a record with no ``depth_basis``, cannot be compared and gives None."""
    cur = _known(row, None)
    if cur is None or cur.get("value") is None:
        return 0.0
    basis = cur.get("depth_basis", row.get("depth_basis"))
    v = float(cur["value"])
    if basis == "net":
        return v
    eff = inputs.get("efficiency")
    if basis == "gross" and isinstance(eff, (int, float)) and 0 < eff <= 1:
        return v * float(eff)
    return None


def irrigation_skip_reason(events: list[IrrigationEvent], issued: datetime, outcome_at: datetime, inputs: dict | None = None,
                           rows: list[dict] | None = None) -> str | None:
    """Why a reading at ``outcome_at`` cannot be scored against a forecast issued at ``issued``, or None.

    - ``irrigation_after_issue``: water applied after the issue time and by the reading. The frozen
      forecast is the no-additional-irrigation branch, so this is outside its scenario (P7-11).
    - ``irrigation_not_in_forecast_inputs``: water applied before the issue time, inside the forecast's
      simulated period (``replay_start``), on a local date with no positive entry in the forecast's own
      request (``inputs.irrigationLog``) (second review of a973889, finding M1).
    - ``irrigation_depth_differs_from_forecast_inputs``: the store's net depth on a logged date (current
      versions, summed) differs from the request's ``irrigationLog`` entry by more than max(5 mm, 20 %) of
      the logged value, so the forecast ran with different water (fresh-thread review of #31, M1).
      ``irrigation_depth_unverifiable``: a gross record on such a date and no ``efficiency`` in the request.
    - ``irrigation_log_missing_from_inputs``: the frozen request carries no ``irrigationLog``, so what
      the forecast knew is unknown; any recorded water before the reading (inside the simulated period when
      it can be told) excludes it. Replaces the store-time rule ``irrigation_unknown_at_issue`` of #26
      (fresh-thread review of #31, L1; CLAUDE.md known mistake 14).
    - ``irrigation_corrected_after_issue``: the depth of a record changed after issue by more than
      max(5 mm, 20 %) of the depth it had at issue, including a change to 0 mm or a retraction. With a
      log, a record first written after issue is compared with its first version. ``rows`` are all
      irrigation rows of the field, retracted ones included. The tolerance is a judgement, not a measured
      value (D-P7-08)."""
    # Without an irrigationLog in the frozen request, what the forecast knew about water is unknown, so a
    # reading after recorded water is not scored (fresh-thread review of #31, L1). Storage times are not
    # used to guess it (CLAUDE.md known mistake 14).
    log = inputs.get("irrigationLog") if isinstance(inputs, dict) else None
    has_log = isinstance(log, dict)
    logged = _log_dates(log) if has_log else {}
    lower = replay_start(inputs) if isinstance(inputs, dict) else None
    reason = None
    store_net: dict[date, float | None] = {}
    for ev in events:
        if ev.end > issued and ev.start <= outcome_at:
            return "irrigation_after_issue"
        if ev.start > outcome_at:
            continue
        d = _local_date(ev.start)
        if lower is not None and d < lower:
            continue
        if not has_log:
            reason = "irrigation_log_missing_from_inputs"
        else:
            if logged.get(d, 0.0) <= 0:
                reason = "irrigation_not_in_forecast_inputs"
            elif d in store_net and store_net[d] is None:
                pass
            else:
                net = _net_mm(ev.row, inputs)
                store_net[d] = None if net is None else store_net.get(d, 0.0) + net
    if reason:
        return reason
    for d, net in store_net.items():
        if net is None:
            return "irrigation_depth_unverifiable"
        if _too_different(logged[d], net):
            return "irrigation_depth_differs_from_forecast_inputs"
    for row in rows or []:
        ref = _known(row, issued)
        if ref is None and has_log:
            first = _versions(row)[0]
            ref = None if first.get("retracted") else first
        if ref is None or ref.get("value") is None:
            continue
        ref_start = _dt(ref["observed_at"])
        if ref_start > outcome_at or (has_log and lower is not None and _local_date(ref_start) < lower):
            continue
        cur = _known(row, None)
        now = 0.0 if cur is None or cur.get("value") is None else float(cur["value"])
        if _too_different(float(ref["value"]), now):
            return "irrigation_corrected_after_issue"
    return None


def logged_dates_without_record(snapshots: list, observations: list[dict]) -> int:
    """(snapshot, date) pairs where the forecast's request logged water but the store has no effective
    irrigation starting on that local date for the field. Counted for the audit, not skipped."""
    by_field: dict[str, set[date]] = {}
    for fid, evs in irrigation_events(observations).items():
        by_field[fid] = {_local_date(e.start) for e in evs}
    n = 0
    for s in snapshots:
        log = _log_dates((_snap_get(s, "inputs") or {}).get("irrigationLog") or {})
        have = by_field.get(_snap_get(s, "field_id"), set())
        n += sum(1 for d, v in log.items() if v > 0 and d not in have)
    return n


def evidence_kind(snapshots: list, observations: list[dict]) -> str:
    """'synthetic', 'real' or 'none'. Raises EvidenceError for a mix (finding 3)."""
    flags = {bool(_snap_get(s, "synthetic")) for s in snapshots} | {bool(o.get("synthetic")) for o in observations if o.get("obs_kind") in ("soil_moisture", "irrigation")}
    if flags == {True, False}:
        raise EvidenceError("synthetic and real records were passed together; evaluate them separately")
    return "none" if not flags else ("synthetic" if flags == {True} else "real")


def _uncalibrated(o: dict) -> bool:
    return (o.get("calibration") or {}).get("method") == "none"


def _core_doubted(o: dict) -> bool:
    """A core dried outside the standard, or with more water than pore space, is no reference value."""
    return bool(o.get("core")) and bool(CoreSample(**o["core"]).doubts())


def build_pairs(snapshots: list, observations: list[dict], *, kind: str = "forecast", include_uncalibrated: bool = False) -> tuple[list[Pair], dict]:
    """snapshots: PredictionSnapshot records (or their JSON dicts); observations: rows from
    PilotStore.observation_versions() (full history, retracted included), or plain rows (treated as one
    version each). Returns pairs and a count of why rows were skipped."""
    if kind not in ("forecast", "hindcast"):
        raise ValueError("kind must be 'forecast' or 'hindcast'")
    evidence_kind(snapshots, observations)
    skipped: dict[str, int] = {}

    def skip(why: str) -> None:
        skipped[why] = skipped.get(why, 0) + 1

    moist = [o for o in observations if o["obs_kind"] == "soil_moisture"]
    by_field: dict[str, list[dict]] = {}
    for o in moist:
        by_field.setdefault(o["field_id"], []).append(o)
    irrigations = irrigation_events(observations)
    irrigation_rows: dict[str, list[dict]] = {}
    for o in observations:
        if o.get("obs_kind") == "irrigation":
            irrigation_rows.setdefault(o["field_id"], []).append(o)
    pairs: list[Pair] = []
    for s in snapshots:
        fid = _snap_get(s, "field_id")
        issued = _dt(_snap_get(s, "issued_at"))
        frozen = _dt(f) if (f := s.get("frozen_at") if isinstance(s, dict) else getattr(s, "frozen_at", None)) else None
        layers = (_snap_get(s, "inputs") or {}).get("layers") or []
        pred = {date.fromisoformat(k): float(v) for k, v in _snap_get(s, "predicted_depletion_mm").items()}
        taw = {date.fromisoformat(k): float(v) for k, v in (_snap_get(s, "predicted_taw_mm") or {}).items()}
        synthetic = bool(_snap_get(s, "synthetic"))
        issue_day = issued.astimezone(TZ).date()
        obs_f = by_field.get(fid, [])
        # Persistence: the latest reading KNOWN at issue time: version available by then, observed by then.
        known = []
        for o in obs_f:
            v = _known(o, issued)
            if v is None or _dt(v["observed_at"]) > issued:
                continue
            if not include_uncalibrated and (_uncalibrated(o) or _core_doubted(o)):
                continue
            known.append((o, v))
        last = max(known, key=lambda x: _dt(x[1]["observed_at"]), default=None)
        f_last, src = None, None
        if last is not None and issued - _dt(last[1]["observed_at"]) <= PERSISTENCE_MAX_AGE:
            try:
                f_last = fractional_depletion(float(last[1]["value"]), layer_at(layers, float(last[0]["depth_cm"]) / 100))
                src = f"{last[0]['observation_id']}@v{last[1]['version']}"
            except ValueError:
                f_last = None
        for o in obs_f:
            cur = _known(o, None)
            if cur is None:
                continue  # retracted: never an outcome
            oat = _dt(cur["observed_at"])
            if oat <= issued or oat.astimezone(TZ).date() > issue_day + timedelta(days=MAX_LEAD + 1):
                continue  # not an outcome of this forecast
            if frozen is not None and oat <= frozen:
                skip("measured_before_freeze"); continue  # the forecast was put in the store after this measurement
            uncal = _uncalibrated(o) or _core_doubted(o)
            if uncal and not include_uncalibrated:
                skip("uncalibrated" if _uncalibrated(o) else "core_not_reliable"); continue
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
            why = irrigation_skip_reason(irrigations.get(fid, []), issued, oat, _snap_get(s, "inputs") or {}, irrigation_rows.get(fid, []))
            if why:
                skip(why); continue
            try:
                lay = layer_at(layers, float(o["depth_cm"]) / 100)
                f_obs = fractional_depletion(float(cur["value"]), lay)
                hist = tuple((_dt(v["available_at"]), None if v["retracted"] else fractional_depletion(float(v["value"]), lay) * taw[cd], _dt(v["observed_at"]))
                             for v in _versions(o))
            except ValueError:
                skip("no_layer_for_depth"); continue
            pairs.append(Pair(
                field_id=fid, snapshot_id=_snap_get(s, "snapshot_id"), observation_id=o["observation_id"], kind=kind,
                synthetic=synthetic, issued_at=issued, outcome_at=oat, compare_date=cd, lead_days=lead,
                taw_mm=taw[cd], obs_mm=f_obs * taw[cd], fao_mm=pred[cd],
                persistence_mm=None if f_last is None else f_last * taw[cd],
                calibrated=not uncal, corrected=cur["version"] > 0, depth_cm=float(o["depth_cm"]),
                outcome_version=cur["version"], outcome_history=hist, persistence_source=src,
            ))
    pairs.sort(key=lambda p: (p.issued_at, p.field_id, p.lead_days, p.observation_id))
    return pairs, skipped


MIN_TEST_PAIRS = 30
MIN_FIELDS = 2


MIN_TEST_DATES = 5


def late_retraction_reason(retractions: list[dict] | None) -> str | None:
    """Why no score may count as evidence: a forecast dropped once a reading existed may have been dropped for being bad."""
    n = sum(bool(r["after_reading"]) for r in retractions or [])
    return f"{n} forecast(s) retracted after a later reading" if n else None


def retraction_summary(retractions: list[dict] | None) -> dict | None:
    if retractions is None:
        return None
    return {"snapshots_retracted": len(retractions), "snapshots_retracted_after_reading": sum(bool(r["after_reading"]) for r in retractions),
            "rows": retractions}


def audit_dataset(snapshots: list, observations: list[dict], pairs: list[Pair], skipped: dict, retractions: list[dict] | None = None) -> dict:
    """What exists, what is missing, and whether any metric may be reported as evidence.

    Eligibility is computed ONLY from matched, qualified (calibrated) REAL pairs. Records that match
    nothing never count, so an unmatched real snapshot cannot promote synthetic pairs (finding 3)."""
    kind = evidence_kind(snapshots, observations)
    moist = [o for o in observations if o["obs_kind"] == "soil_moisture"]
    fields = sorted({_snap_get(s, "field_id") for s in snapshots} | {o["field_id"] for o in moist})
    per_lead = {L: sum(p.lead_days == L for p in pairs) for L in range(1, MAX_LEAD + 1)}
    real = [p for p in pairs if not p.synthetic and p.calibrated]
    real_fields = {p.field_id for p in real}
    real_dates = {p.issued_at.astimezone(TZ).date() for p in real}
    reasons = []
    if not snapshots:
        reasons.append("no prediction snapshots")
    if not moist:
        reasons.append("no soil-moisture observations")
    if kind == "synthetic" or any(p.synthetic for p in pairs):
        reasons.append("all data is synthetic")
    if any(not p.calibrated for p in pairs):
        reasons.append("uncalibrated readings are included")
    if len(real_fields) < MIN_FIELDS:
        reasons.append(f"fewer than {MIN_FIELDS} fields with matched real pairs")
    if len(real) < MIN_TEST_PAIRS:
        reasons.append(f"fewer than {MIN_TEST_PAIRS} matched real calibrated pairs")
    if len(real_dates) < MIN_TEST_DATES:
        reasons.append(f"fewer than {MIN_TEST_DATES} forecast issue dates with matched real pairs")
    if late := late_retraction_reason(retractions):
        reasons.append(late)
    return {
        "fields": fields,
        "snapshots": len(snapshots),
        "moisture_observations": len(moist),
        "irrigation_observations": sum(len(v) for v in irrigation_events(observations).values()),
        "irrigation_log_dates_without_record": logged_dates_without_record(snapshots, observations),
        "uncalibrated_moisture": sum((o.get("calibration") or {}).get("method") == "none" for o in moist),
        "corrected_moisture": sum(bool(o.get("corrected")) or len(o.get("versions") or []) > 1 for o in moist),
        "pairs": len(pairs),
        "pairs_real_calibrated": len(real),
        "pairs_per_lead": per_lead,
        "pairs_with_persistence": sum(p.persistence_mm is not None for p in pairs),
        "pairs_with_corrected_outcome": sum(p.outcome_version > 0 for p in pairs),
        "skipped": skipped,
        "evidence_kind": kind,
        "synthetic_values_present": sorted({p.synthetic for p in pairs}) or sorted({kind == "synthetic"} if kind != "none" else []),
        "ground_truth_available": bool(real),
        "evidence_ready": not reasons,
        "not_ready_because": reasons,
    }


def load_from_store(store) -> tuple[list, list[dict]]:
    """Snapshots and observation histories for evaluation, without withdrawn participants' records and without
    retracted snapshots (pass PilotStore.retractions() to evaluate() and audit_dataset(), so the verdict knows)."""
    gone = store.withdrawn_participants()
    fields_gone = {r.field_id for r in store.records() if r.kind == "field" and r.participant_id in gone}
    retracted = {r.snapshot_id for r in store.records() if r.kind == "retraction"}
    snaps = [r for r in store.records() if r.kind == "snapshot" and r.field_id not in fields_gone and r.snapshot_id not in retracted]
    return snaps, store.observation_versions()
