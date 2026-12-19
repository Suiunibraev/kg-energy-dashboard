"""Leakage-safe splits. Docs: docs/evaluation/METHOD.md §3.

- Temporal: train = pairs whose OUTCOME is before `train_end`; test = pairs ISSUED at or after
  `train_end` and with outcome before `final_start`; final = issued at or after `final_start`.
  A pair that straddles a boundary (issued before, outcome after) is purged, not reassigned.
- Grouped: all pairs from one snapshot, and all pairs sharing an observation, end up in at most one
  partition; the integrity check enforces it.
- Locations: leave-one-field-out on top of the temporal split; the held-out field contributes nothing
  to training.
- Availability: a training pair uses its outcome as it was KNOWN at `train_end` (Pair.as_known_at): an
  outcome entered, corrected or retracted after the cut-off cannot reach the fitted models. Test and
  final pairs are scored against the latest corrected outcome; each pair records which version.
- The final period is sealed: it is returned only with open_final=True, and `open_final_once` refuses a
  second opening with a different configuration.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .dataset import Pair


@dataclass
class Split:
    name: str
    train: list[Pair]
    test: list[Pair]
    final: list[Pair] | None = None
    purged: int = 0
    held_out_field: str | None = None
    notes: list[str] = field(default_factory=list)


def temporal_split(pairs: list[Pair], train_end: datetime, final_start: datetime, *, open_final: bool = False) -> Split:
    if not train_end < final_start:
        raise ValueError("train_end must be before final_start")
    train, test, final, purged = [], [], [], 0
    unknown_at_cutoff = 0
    for p in pairs:
        if p.outcome_at < train_end:
            q = p.as_known_at(train_end)
            if q is None:
                unknown_at_cutoff += 1
            else:
                train.append(q)
        elif p.issued_at >= train_end and p.outcome_at < final_start:
            test.append(p)
        elif p.issued_at >= final_start:
            final.append(p)
        else:
            purged += 1
    notes = [] if open_final else [f"final period sealed ({len(final)} pairs not looked at)"]
    if unknown_at_cutoff:
        notes.append(f"{unknown_at_cutoff} training pair(s) left out: outcome not known at the training cut-off")
    return Split("temporal", train, test, final if open_final else None, purged, notes=notes)


def location_splits(pairs: list[Pair], train_end: datetime, final_start: datetime) -> list[Split]:
    base = temporal_split(pairs, train_end, final_start)
    out = []
    for fid in sorted({p.field_id for p in pairs}):
        tr = [p for p in base.train if p.field_id != fid]
        te = [p for p in base.test if p.field_id == fid]
        out.append(Split(f"leave-out {fid}", tr, te, None, base.purged, held_out_field=fid, notes=list(base.notes)))
    return out


def check_integrity(s: Split) -> list[str]:
    """Empty list = no leakage found."""
    problems = []
    parts = {"train": s.train, "test": s.test, "final": s.final or []}
    for a in parts:
        for b in parts:
            if a < b:
                sa = {p.snapshot_id for p in parts[a]} & {p.snapshot_id for p in parts[b]}
                oa = {p.observation_id for p in parts[a]} & {p.observation_id for p in parts[b]}
                if sa:
                    problems.append(f"snapshots in both {a} and {b}: {sorted(sa)[:3]}")
                if oa:
                    problems.append(f"observations in both {a} and {b}: {sorted(oa)[:3]}")
    if s.train and s.test and max(p.outcome_at for p in s.train) >= min(p.issued_at for p in s.test):
        problems.append("a training outcome is not before every test issue time")
    if s.held_out_field and any(p.field_id == s.held_out_field for p in s.train):
        problems.append("held-out field appears in training")
    if s.held_out_field and any(p.field_id != s.held_out_field for p in s.test):
        problems.append("test contains other fields")
    if len({p.kind for p in s.train + s.test + (s.final or [])}) > 1:
        problems.append("forecasts and hindcasts mixed")
    if len({p.synthetic for p in s.train + s.test + (s.final or [])}) > 1:
        problems.append("synthetic and real pairs mixed")
    return problems


def config_hash(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()


def open_final_once(seal_path: str | Path, config: dict) -> dict:
    """Record the one opening of the final period. A second opening with a different configuration is
    refused, so the final period cannot be used for tuning. The same configuration may be re-run."""
    p = Path(seal_path)
    h = config_hash(config)
    if p.exists():
        prev = json.loads(p.read_text())
        if prev["config_sha256"] != h:
            raise PermissionError(f"final period already opened on {prev['opened_at']} with another configuration; "
                                  "report that result, do not re-tune")
        return prev
    rec = {"opened_at": datetime.now(timezone.utc).isoformat(), "config_sha256": h, "config": config}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec, indent=1, default=str))
    return rec
