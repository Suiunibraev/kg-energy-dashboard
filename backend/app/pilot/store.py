"""
Append-only local store for pilot records (Phase 8). Plain files on the field team's computer:

    <root>/records.jsonl    one JSON record per line, append-only (rewritten only by deletion)
    <root>/deletions.log    pseudonym, time and counts of each deletion (no content)

Contacts (names, phone numbers) are kept by ContactBook in a DIFFERENT file, which the export
never reads. Nothing here talks to a network.
"""
from __future__ import annotations

import csv
import json
import os
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .records import (
    PILOT_TZ, SCHEMA_VERSION, CoreSample, Correction, FieldRecord, Observation, Participant, PredictionSnapshot, Record, Retraction, Withdrawal, parse_record, record_id,
)


USUAL_BULK_DENSITY = (0.8, 1.9)  # g/cm³, mineral field soils; a judgement, only gives a warning


class PilotError(ValueError):
    """A record that cannot be stored; the message says why."""


@dataclass
class AddResult:
    status: str  # "added" | "repeat"
    warnings: list[str] = field(default_factory=list)


def _dump(r: Record) -> dict:
    return r.model_dump(mode="json")


def _local_day(t: datetime) -> date:
    """The pilot's calendar day: a time stored in UTC and one stored with +06:00 must compare on the same day."""
    return t.astimezone(ZoneInfo(PILOT_TZ)).date()


class PilotStore:
    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "records.jsonl"
        self.path.touch(exist_ok=True)

    # ── reading ──
    def records(self) -> list[Record]:
        out = []
        with self.path.open(encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if line.strip():
                    try:
                        out.append(parse_record(json.loads(line)))
                    except Exception as e:  # a hand-edited file: say where
                        raise PilotError(f"records.jsonl line {n}: {e}") from e
        return out

    def _index(self) -> dict[str, dict[str, Record]]:
        idx: dict[str, dict[str, Record]] = defaultdict(dict)
        for r in self.records():
            idx[r.kind][record_id(r)] = r
        return idx

    def get_field(self, field_id: str) -> FieldRecord:
        f = self._index()["field"].get(field_id)
        if f is None:
            raise PilotError(f"unknown field {field_id}")
        return f

    # ── writing ──
    def add(self, r: Record, *, now: datetime | None = None) -> AddResult:
        idx = self._index()
        rid = record_id(r)
        prev = idx[r.kind].get(rid)
        if prev is not None:
            for x in idx["retraction"].values():
                if isinstance(r, PredictionSnapshot) and x.snapshot_id == rid:
                    raise PilotError(f"{rid} was retracted by {x.retraction_id} and is not scored; for another field, store the file under a new id")
            # times that the store or the moment of storing sets are not part of what was typed
            own = {"frozen_at": None, "retracted_at": None} if isinstance(r, (PredictionSnapshot, Retraction)) else {}
            same = {**_dump(prev), **own} == {**_dump(r), **own}
            if same:
                return AddResult("repeat", [f"{rid} already stored with identical content; not added again"])
            raise PilotError(f"{rid} already exists with different content; " + ("use a new id" if isinstance(r, (PredictionSnapshot, Retraction)) else "record a Correction instead of re-entering"))
        now = now or datetime.now(timezone.utc)
        if isinstance(r, Retraction):  # the time of storing decides what was known, not the time typed
            self._check(r, idx, now)
            r = r.model_copy(update={"retracted_at": now})
        warnings = self._check(r, idx, now)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(_dump(r), ensure_ascii=False, sort_keys=True) + "\n")
        return AddResult("added", warnings)

    def _participant_for_field(self, field_id: str, idx) -> tuple[FieldRecord, Participant]:
        f = idx["field"].get(field_id)
        if f is None:
            raise PilotError(f"unknown field {field_id}")
        p = idx["participant"].get(f.participant_id)
        if p is None:
            raise PilotError(f"field {field_id} has no participant record")
        return f, p

    def _check(self, r: Record, idx, now: datetime) -> list[str]:
        w: list[str] = []
        if isinstance(r, Participant):
            return w
        if isinstance(r, FieldRecord):
            p = idx["participant"].get(r.participant_id)
            if p is None:
                raise PilotError(f"unknown participant {r.participant_id}; add the participant (with consent) first")
            self._active(p, idx)
            if r.area_reference is not None and not p.consent_area_check:
                raise PilotError("the participant did not agree to the area check; do not record an area reference")
            if p.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            return w
        if isinstance(r, Observation):
            f, p = self._participant_for_field(r.field_id, idx)
            self._active(p, idx)
            if f.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            if r.obs_kind == "soil_moisture" and not p.consent_moisture_readings:
                raise PilotError("the participant did not agree to moisture readings")
            if r.obs_kind == "area_drawing" and not p.consent_area_check:
                raise PilotError("the participant did not agree to the area check")
            if r.observed_at > now + timedelta(minutes=5):
                raise PilotError("observed_at is in the future")
            due = r.observed_at + timedelta(hours=r.core.dried_hours if r.core else 0)  # a core is known only once it is dry
            if r.entered_at - due > timedelta(days=3):
                w.append(f"{r.observation_id}: entered {(r.entered_at - due).days} days after it happened; recall may be poor")
            for o in idx["observation"].values():
                if (o.field_id, o.obs_kind, o.observed_at, o.value, o.depth_cm) == (r.field_id, r.obs_kind, r.observed_at, r.value, r.depth_cm):
                    w.append(f"{r.observation_id}: possible duplicate of {o.observation_id} (same field, kind, time and value)")
            if r.obs_kind == "soil_moisture" and r.calibration and r.calibration.method == "none":
                w.append(f"{r.observation_id}: uncalibrated sensor; use for timing and trend only, not absolute depletion")
            if r.core is not None:
                w += [f"{r.observation_id}: {d}" for d in r.core.doubts()]
                lo, hi = USUAL_BULK_DENSITY
                if not lo <= r.core.bulk_density() <= hi:
                    w.append(f"{r.observation_id}: bulk density {r.core.bulk_density():.2f} g/cm³ is unusual for a field soil ({lo}–{hi}); check the volume and the masses")
                if r.core.volume_cm3 is None and r.core.tare_g == 0:
                    w.append(f"{r.observation_id}: the empty container is 0 g; with a disturbed sample the value is too low unless the scale was zeroed with the container on it")
            return w
        if isinstance(r, Withdrawal):
            p = idx["participant"].get(r.participant_id)
            if p is None:
                raise PilotError(f"unknown participant {r.participant_id}")
            if p.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            if r.withdrawn_at > now + timedelta(minutes=5):
                raise PilotError("withdrawn_at is in the future")
            return w
        if isinstance(r, Correction):
            o = idx["observation"].get(r.observation_id)
            if o is None:
                raise PilotError(f"unknown observation {r.observation_id}")
            if r.corrected_at < o.entered_at:
                raise PilotError("a correction cannot predate the observation it corrects")
            # corrected_at is when the correction became known; it is used to rebuild what was known
            # at any past time, so it must be the time of recording, not backdated.
            if r.corrected_at > now + timedelta(minutes=5):
                raise PilotError("corrected_at is in the future")
            if now - r.corrected_at > timedelta(hours=1):
                raise PilotError("corrected_at is more than 1 hour before it is recorded; a correction takes effect when it is recorded, so use the recording time")
            for c in idx["correction"].values():
                if c.observation_id == r.observation_id and c.retract:
                    raise PilotError(f"{r.observation_id} was already retracted by {c.correction_id}")
            if o.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            if o.core is not None and r.new_observed_at is not None and r.new_observed_at + timedelta(hours=o.core.dried_hours) > o.entered_at:
                raise PilotError("a core cannot have been taken so late: its dry weight was already written down")
            if o.core is not None and r.new_value is not None:
                raise PilotError("a core value comes from its weighings; retract this observation and record a new one with the right masses")
            return w
        if isinstance(r, Retraction):
            s = idx["snapshot"].get(r.snapshot_id)
            if s is None:
                raise PilotError(f"unknown snapshot {r.snapshot_id}")
            if s.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            # Like a correction: the time says what was known, so it must be the time of recording.
            if r.retracted_at > now + timedelta(minutes=5):
                raise PilotError("retracted_at is in the future")
            if now - r.retracted_at > timedelta(hours=1):
                raise PilotError("retracted_at is more than 1 hour before it is recorded; use the recording time")
            if r.retracted_at < (s.frozen_at or s.issued_at):
                raise PilotError("a retraction cannot predate the snapshot")
            for x in idx["retraction"].values():
                if x.snapshot_id == r.snapshot_id:
                    raise PilotError(f"{r.snapshot_id} was already retracted by {x.retraction_id}")
            if r.retraction_id in _after_reading([*self.records(), r]):
                w.append(f"{r.snapshot_id}: retracted after a later reading; the audit counts this, because dropping a forecast then could hide a bad one")
            return w
        if isinstance(r, PredictionSnapshot):
            f, p = self._participant_for_field(r.field_id, idx)
            self._active(p, idx)
            if not p.consent_prediction_followup:
                raise PilotError("the participant did not agree to prediction follow-up")
            if f.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            if r.issued_at > now + timedelta(minutes=5):
                raise PilotError("issued_at is in the future")
            # A snapshot stored late is not a prediction: refuse if outcomes for its dates are
            # already recorded before the snapshot was written.
            issue_day = _local_day(r.issued_at)
            first = min(r.predicted_depletion_mm)
            late = [o.observation_id for o in idx["observation"].values()
                    if o.field_id == r.field_id and o.obs_kind == "soil_moisture" and o.entered_at <= now and _local_day(o.observed_at) > issue_day]
            if (now - r.issued_at) > timedelta(hours=1) and late:
                raise PilotError(f"snapshot recorded {now - r.issued_at} after issue and outcomes {late[:3]} already exist; it would not be a forecast")
            retracted = {x.snapshot_id for x in idx["retraction"].values()}
            for s in idx["snapshot"].values():
                if s.snapshot_id in retracted:
                    # Frozen by mistake: the file may go to the right field. Back to the same field it would get a
                    # later freezing time, and a reading taken in between would drop out of the scores.
                    if (s.field_id, s.issued_at, s.inputs_sha256) == (r.field_id, r.issued_at, r.inputs_sha256):
                        raise PilotError(f"this forecast was stored as {s.snapshot_id} and retracted for {s.field_id}; run a new analysis instead")
                    continue
                # A page file (it alone has frozen_at) comes from one field, so a second field means a mixed-up
                # file. Forecasts made in a batch may share the issue time and inputs across fields.
                one_file = r.frozen_at is not None and s.frozen_at is not None
                if (s.issued_at, s.inputs_sha256) == (r.issued_at, r.inputs_sha256) and (one_file or s.field_id == r.field_id):
                    raise PilotError(f"this forecast is already stored as {s.snapshot_id} for {s.field_id}; one forecast belongs to one field and counts once")
            if first > issue_day.isoformat():
                w.append("snapshot has no replay days; fine, but the starting state cannot be checked")
            return w
        raise PilotError(f"unsupported record {type(r).__name__}")

    def _active(self, p: Participant, idx=None) -> None:
        if p.withdrawn_at is not None:
            raise PilotError(f"participant {p.participant_id} withdrew on {p.withdrawn_at.date()}; record nothing new")
        for w in (idx or self._index())["withdrawal"].values():
            if w.participant_id == p.participant_id:
                raise PilotError(f"participant {p.participant_id} withdrew on {w.withdrawn_at.date()}; record nothing new")

    # ── derived views ──
    def retractions(self) -> list[dict]:
        """Every retraction of growers who have not withdrawn, with the field and ``after_reading``: a later reading
        of the field had already been taken or stored. The evaluation needs these, because the snapshots are gone from
        its input."""
        idx = self._index()
        late, skip = _after_reading(self.records()), self._excluded_fields(idx, True)
        rows = [{"retraction_id": x.retraction_id, "snapshot_id": x.snapshot_id, "field_id": idx["snapshot"][x.snapshot_id].field_id,
                 "retracted_at": x.retracted_at.isoformat(), "reason": x.reason, "after_reading": x.retraction_id in late}
                for x in idx["retraction"].values()]
        return [r for r in rows if r["field_id"] not in skip]

    def withdrawn_participants(self) -> set[str]:
        idx = self._index()
        out = {p.participant_id for p in idx["participant"].values() if p.withdrawn_at is not None}
        return out | {w.participant_id for w in idx["withdrawal"].values()}

    def _excluded_fields(self, idx, respect_consent: bool) -> set[str]:
        if not respect_consent:
            return set()
        gone = self.withdrawn_participants()
        return {f.field_id for f in idx["field"].values() if f.participant_id in gone}

    def observation_versions(self, *, respect_consent: bool = True) -> list[dict]:
        """Every observation with its full version history, oldest first, for audit and for
        rebuilding what was known at a past time. Version 0 is the original (available from
        ``entered_at``); each correction adds a version available from ``corrected_at``. A
        retraction is a version with ``retracted`` true. Observations of withdrawn participants are
        left out unless ``respect_consent`` is False."""
        idx = self._index()
        skip = self._excluded_fields(idx, respect_consent)
        by_obs: dict[str, list[Correction]] = defaultdict(list)
        for c in idx["correction"].values():
            by_obs[c.observation_id].append(c)
        out = []
        for o in idx["observation"].values():
            if o.field_id in skip:
                continue
            row = _dump(o)
            cur = {"version": 0, "source": o.observation_id, "available_at": o.entered_at.isoformat(), "value": o.value,
                   "observed_at": o.observed_at.isoformat(), "retracted": False}
            versions = [cur]
            for c in sorted(by_obs.get(o.observation_id, []), key=lambda c: (c.corrected_at, c.correction_id)):
                cur = {**cur, "version": cur["version"] + 1, "source": c.correction_id, "available_at": c.corrected_at.isoformat()}
                if c.new_value is not None:
                    cur["value"] = c.new_value
                if c.new_observed_at is not None:
                    cur["observed_at"] = c.new_observed_at.isoformat()
                if c.retract:
                    cur["retracted"] = True
                versions.append(cur)
            row["versions"] = versions
            out.append(row)
        return sorted(out, key=lambda x: (x["field_id"], x["observation_id"]))

    def effective_observations(self, as_of: datetime | None = None, *, respect_consent: bool = True) -> list[dict]:
        """Observations as known at ``as_of`` (default: now, i.e. every correction applied).

        Only observations entered by ``as_of`` and corrections recorded by ``as_of`` count; later
        corrections cannot change a view of the past. Retracted observations are dropped. Each row
        carries ``corrected`` (a correction is applied), ``version`` and ``available_at`` (when this
        version became known) and ``versions`` (the history up to ``as_of``)."""
        return effective_as_of(self.observation_versions(respect_consent=respect_consent), as_of)

    def audit(self, *, now: datetime | None = None, moisture_gap_days: int = 10) -> dict:
        """Data-quality summary: counts, gaps and pending outcomes. No values are invented."""
        now = now or datetime.now(timezone.utc)
        idx = self._index()
        eff = self.effective_observations()
        fields = list(idx["field"].values())
        retractions = self.retractions()
        rep: dict = {"schema": SCHEMA_VERSION, "generated_at": now.isoformat(), "synthetic_records": sum(r.synthetic for r in self.records()),
                     "counts": {k: len(v) for k, v in idx.items()}, "fields": []}
        for f in fields:
            obs = [o for o in eff if o["field_id"] == f.field_id]
            moist = sorted(datetime.fromisoformat(o["observed_at"]) for o in obs if o["obs_kind"] == "soil_moisture")
            gaps = [[a.date().isoformat(), b.date().isoformat()] for a, b in zip(moist, moist[1:]) if (b - a).days > moisture_gap_days]
            gone = {x.snapshot_id for x in idx["retraction"].values()}
            snaps = [s for s in idx["snapshot"].values() if s.field_id == f.field_id and s.snapshot_id not in gone]
            uncalibrated = sum(1 for o in obs if o["obs_kind"] == "soil_moisture" and (o.get("calibration") or {}).get("method") == "none")
            rep["fields"].append({
                "field_id": f.field_id,
                "synthetic": f.synthetic,
                "has_area_reference": f.area_reference is not None,
                "has_dala_area": f.dala_area_ha is not None,
                "rain_records": sum(o["obs_kind"] == "rain" for o in obs),
                "irrigation_records": sum(o["obs_kind"] == "irrigation" for o in obs),
                "irrigation_without_end_time": sum(o["obs_kind"] == "irrigation" and not o.get("irrigation_end_at") for o in obs),
                "moisture_readings": len(moist),
                "moisture_uncalibrated": uncalibrated,
                "moisture_cores_in_doubt": sum(bool(o.get("core")) and bool(CoreSample(**o["core"]).doubts()) for o in obs if o["obs_kind"] == "soil_moisture"),
                "moisture_from_cores": sum(o["obs_kind"] == "soil_moisture" and bool(o.get("core")) for o in obs),
                "moisture_depths_cm": sorted({o["depth_cm"] for o in obs if o["obs_kind"] == "soil_moisture"}),
                "moisture_gaps_over_days": {"days": moisture_gap_days, "gaps": gaps},
                "corrected_observations": sum(o["corrected"] for o in obs),
                "snapshots": len(snaps),
                "snapshots_retracted": sum(x["field_id"] == f.field_id for x in retractions),
                "snapshots_retracted_after_reading": sum(x["field_id"] == f.field_id and x["after_reading"] for x in retractions),
                "planting_date_known": f.planting_date is not None,
            })
        return rep

    # ── export and deletion ──
    def export(self, out_dir: str | os.PathLike, *, include_synthetic: bool = False) -> dict:
        """CSV per record kind plus a JSON bundle. Contacts are never read here. Real and synthetic
        records are never exported together."""
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        recs = [r for r in self.records() if r.synthetic == include_synthetic]
        groups: dict[str, list[dict]] = defaultdict(list)
        for r in recs:
            d = _dump(r)
            if isinstance(r, PredictionSnapshot):
                d = {**d, "inputs": json.dumps(d["inputs"], sort_keys=True), "predicted_depletion_mm": json.dumps(d["predicted_depletion_mm"], sort_keys=True),
                     "predicted_taw_mm": json.dumps(d["predicted_taw_mm"], sort_keys=True), "predicted_raw_mm": json.dumps(d["predicted_raw_mm"], sort_keys=True)}
            groups[r.kind].append(_flatten(d))
        files = []
        for kind, rows in groups.items():
            cols = sorted({k for row in rows for k in row})
            p = out / f"{kind}s.csv"
            with p.open("w", newline="", encoding="utf-8") as f:
                wr = csv.DictWriter(f, fieldnames=cols)
                wr.writeheader()
                wr.writerows(rows)
            files.append(p.name)
        bundle = {"schema": SCHEMA_VERSION, "synthetic": include_synthetic, "records": [_dump(r) for r in recs]}
        (out / "bundle.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=1), encoding="utf-8")
        files.append("bundle.json")
        return {"files": sorted(files), "records": len(recs)}

    def delete_participant(self, participant_id: str, *, contacts: "ContactBook | None" = None, now: datetime | None = None) -> dict:
        """Remove every record linked to a participant (and their contact entry). Atomic rewrite."""
        idx = self._index()
        if participant_id not in idx["participant"]:
            raise PilotError(f"unknown participant {participant_id}")
        fids = {f.field_id for f in idx["field"].values() if f.participant_id == participant_id}
        oids = {o.observation_id for o in idx["observation"].values() if o.field_id in fids}
        sids = {s.snapshot_id for s in idx["snapshot"].values() if s.field_id in fids}

        def linked(r: Record) -> bool:
            return ((isinstance(r, Participant) and r.participant_id == participant_id)
                    or (isinstance(r, FieldRecord) and r.field_id in fids)
                    or (isinstance(r, (Observation, PredictionSnapshot)) and r.field_id in fids)
                    or (isinstance(r, Correction) and r.observation_id in oids)
                    or (isinstance(r, Retraction) and r.snapshot_id in sids)
                    or (isinstance(r, Withdrawal) and r.participant_id == participant_id))

        keep, gone = [], defaultdict(int)
        for r in self.records():
            if linked(r):
                gone[r.kind] += 1
            else:
                keep.append(r)
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".records.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for r in keep:
                f.write(json.dumps(_dump(r), ensure_ascii=False, sort_keys=True) + "\n")
        os.replace(tmp, self.path)
        contact_removed = contacts.delete(participant_id) if contacts else False
        entry = {"participant_id": participant_id, "deleted_at": (now or datetime.now(timezone.utc)).isoformat(), "removed": dict(gone), "contact_removed": contact_removed}
        with (self.root / "deletions.log").open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        return entry


def _after_reading(records: list[Record]) -> set[str]:
    """Ids of retractions made when a soil-moisture reading of the field, from after the snapshot's issue day, already
    stood earlier in the append-only file or had already been taken (a core is entered days later). Typed entry times
    are not used: they can be wrong. Corrected reading times count as well."""
    snaps = {r.snapshot_id: r for r in records if isinstance(r, PredictionSnapshot)}
    moist = {r.observation_id: r.field_id for r in records if isinstance(r, Observation) and r.obs_kind == "soil_moisture"}
    readings = []  # (position in the file, field, time taken)
    for i, r in enumerate(records):
        if isinstance(r, Observation) and r.observation_id in moist:
            readings.append((i, r.field_id, r.observed_at))
        elif isinstance(r, Correction) and r.new_observed_at is not None and r.observation_id in moist:
            readings.append((i, moist[r.observation_id], r.new_observed_at))
    out = set()
    for i, r in enumerate(records):
        if isinstance(r, Retraction):
            s = snaps[r.snapshot_id]
            if any(f == s.field_id and _local_day(t) > _local_day(s.issued_at) and (n < i or t <= r.retracted_at) for n, f, t in readings):
                out.add(r.retraction_id)
    return out


def _flatten(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        elif isinstance(v, list):
            out[key] = json.dumps(v)
        else:
            out[key] = v
    return out


class ContactBook:
    """Names and phone numbers, kept apart from the data. File mode 0600; never exported."""

    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        if self.path.exists():
            self._data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self._data = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".contacts.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def set(self, participant_id: str, **contact: str) -> None:
        self._data[participant_id] = contact
        self._save()

    def get(self, participant_id: str) -> dict | None:
        return self._data.get(participant_id)

    def delete(self, participant_id: str) -> bool:
        existed = self._data.pop(participant_id, None) is not None
        self._save()
        return existed


def effective_as_of(rows: list[dict], as_of: datetime | None) -> list[dict]:
    """Apply the version rule to rows from PilotStore.observation_versions()."""
    out = []
    for r in rows:
        hist = [v for v in r["versions"] if as_of is None or datetime.fromisoformat(v["available_at"]) <= as_of]
        if not hist or hist[-1]["retracted"]:
            continue
        v = hist[-1]
        row = {k: x for k, x in r.items() if k != "versions"}
        row.update(value=v["value"], observed_at=v["observed_at"], corrected=v["version"] > 0, version=v["version"],
                   available_at=v["available_at"], versions=hist)
        out.append(row)
    return sorted(out, key=lambda x: (x["field_id"], x["observed_at"], x["observation_id"]))
