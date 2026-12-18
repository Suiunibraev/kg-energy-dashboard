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
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .records import (
    SCHEMA_VERSION, Correction, FieldRecord, Observation, Participant, PredictionSnapshot, Record, parse_record, record_id,
)


class PilotError(ValueError):
    """A record that cannot be stored; the message says why."""


@dataclass
class AddResult:
    status: str  # "added" | "repeat"
    warnings: list[str] = field(default_factory=list)


def _dump(r: Record) -> dict:
    return r.model_dump(mode="json")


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

    # ── writing ──
    def add(self, r: Record, *, now: datetime | None = None) -> AddResult:
        idx = self._index()
        rid = record_id(r)
        prev = idx[r.kind].get(rid)
        if prev is not None:
            if _dump(prev) == _dump(r):
                return AddResult("repeat", [f"{rid} already stored with identical content; not added again"])
            raise PilotError(f"{rid} already exists with different content; record a Correction instead of re-entering")
        warnings = self._check(r, idx, now or datetime.now(timezone.utc))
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
            self._active(p)
            if r.area_reference is not None and not p.consent_area_check:
                raise PilotError("the participant did not agree to the area check; do not record an area reference")
            if p.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            return w
        if isinstance(r, Observation):
            f, p = self._participant_for_field(r.field_id, idx)
            self._active(p)
            if f.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            if r.obs_kind == "soil_moisture" and not p.consent_moisture_readings:
                raise PilotError("the participant did not agree to moisture readings")
            if r.obs_kind == "area_drawing" and not p.consent_area_check:
                raise PilotError("the participant did not agree to the area check")
            if r.observed_at > now + timedelta(minutes=5):
                raise PilotError("observed_at is in the future")
            if r.entered_at - r.observed_at > timedelta(days=3):
                w.append(f"{r.observation_id}: entered {(r.entered_at - r.observed_at).days} days after it happened; recall may be poor")
            for o in idx["observation"].values():
                if (o.field_id, o.obs_kind, o.observed_at, o.value, o.depth_cm) == (r.field_id, r.obs_kind, r.observed_at, r.value, r.depth_cm):
                    w.append(f"{r.observation_id}: possible duplicate of {o.observation_id} (same field, kind, time and value)")
            if r.obs_kind == "soil_moisture" and r.calibration and r.calibration.method == "none":
                w.append(f"{r.observation_id}: uncalibrated sensor; use for timing and trend only, not absolute depletion")
            return w
        if isinstance(r, Correction):
            o = idx["observation"].get(r.observation_id)
            if o is None:
                raise PilotError(f"unknown observation {r.observation_id}")
            if r.corrected_at < o.entered_at:
                raise PilotError("a correction cannot predate the observation it corrects")
            if o.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            return w
        if isinstance(r, PredictionSnapshot):
            f, p = self._participant_for_field(r.field_id, idx)
            self._active(p)
            if not p.consent_prediction_followup:
                raise PilotError("the participant did not agree to prediction follow-up")
            if f.synthetic != r.synthetic:
                raise PilotError("synthetic and real records must not be mixed")
            if r.issued_at > now + timedelta(minutes=5):
                raise PilotError("issued_at is in the future")
            # A snapshot stored late is not a prediction: refuse if outcomes for its dates are
            # already recorded before the snapshot was written.
            first = min(r.predicted_depletion_mm)
            late = [o.observation_id for o in idx["observation"].values()
                    if o.field_id == r.field_id and o.obs_kind == "soil_moisture" and o.entered_at <= now and o.observed_at.date().isoformat() > r.issued_at.date().isoformat()]
            if (now - r.issued_at) > timedelta(hours=1) and late:
                raise PilotError(f"snapshot recorded {now - r.issued_at} after issue and outcomes {late[:3]} already exist; it would not be a forecast")
            if first > r.issued_at.date().isoformat():
                w.append("snapshot has no replay days; fine, but the starting state cannot be checked")
            return w
        raise PilotError(f"unsupported record {type(r).__name__}")

    @staticmethod
    def _active(p: Participant) -> None:
        if p.withdrawn_at is not None:
            raise PilotError(f"participant {p.participant_id} withdrew on {p.withdrawn_at.date()}; record nothing new")

    # ── derived views ──
    def effective_observations(self) -> list[dict]:
        """Observations with corrections applied (latest correction wins); retracted ones dropped.
        Each row says whether it was corrected, so analyses can check sensitivity to corrections."""
        idx = self._index()
        by_obs: dict[str, list[Correction]] = defaultdict(list)
        for c in idx["correction"].values():
            by_obs[c.observation_id].append(c)
        out = []
        for o in idx["observation"].values():
            cs = sorted(by_obs.get(o.observation_id, []), key=lambda c: c.corrected_at)
            row = _dump(o)
            row["corrected"] = bool(cs)
            if any(c.retract for c in cs):
                continue
            for c in cs:
                if c.new_value is not None:
                    row["value"] = c.new_value
                if c.new_observed_at is not None:
                    row["observed_at"] = c.new_observed_at.isoformat()
            out.append(row)
        return sorted(out, key=lambda x: (x["field_id"], x["observed_at"], x["observation_id"]))

    def audit(self, *, now: datetime | None = None, moisture_gap_days: int = 10) -> dict:
        """Data-quality summary: counts, gaps and pending outcomes. No values are invented."""
        now = now or datetime.now(timezone.utc)
        idx = self._index()
        eff = self.effective_observations()
        fields = list(idx["field"].values())
        rep: dict = {"schema": SCHEMA_VERSION, "generated_at": now.isoformat(), "synthetic_records": sum(r.synthetic for r in self.records()),
                     "counts": {k: len(v) for k, v in idx.items()}, "fields": []}
        for f in fields:
            obs = [o for o in eff if o["field_id"] == f.field_id]
            moist = sorted(datetime.fromisoformat(o["observed_at"]) for o in obs if o["obs_kind"] == "soil_moisture")
            gaps = [[a.date().isoformat(), b.date().isoformat()] for a, b in zip(moist, moist[1:]) if (b - a).days > moisture_gap_days]
            snaps = [s for s in idx["snapshot"].values() if s.field_id == f.field_id]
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
                "moisture_depths_cm": sorted({o["depth_cm"] for o in obs if o["obs_kind"] == "soil_moisture"}),
                "moisture_gaps_over_days": {"days": moisture_gap_days, "gaps": gaps},
                "corrected_observations": sum(o["corrected"] for o in obs),
                "snapshots": len(snaps),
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

        def linked(r: Record) -> bool:
            return ((isinstance(r, Participant) and r.participant_id == participant_id)
                    or (isinstance(r, FieldRecord) and r.field_id in fids)
                    or (isinstance(r, (Observation, PredictionSnapshot)) and r.field_id in fids)
                    or (isinstance(r, Correction) and r.observation_id in oids))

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
