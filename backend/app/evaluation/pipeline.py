"""End-to-end offline evaluation: audit → pairs → splits → fit on train → score on test."""
from __future__ import annotations

from datetime import datetime

from . import EVAL_VERSION
from .dataset import MIN_FIELDS, MIN_TEST_DATES, MIN_TEST_PAIRS, TZ, audit_dataset, build_pairs
from .metrics import evaluate_models
from .models import Climatology, FaoSnapshot, Persistence, ResidualInterval
from .splits import Split, check_integrity, location_splits, temporal_split


MIN_TRAIN_PAIRS = 30


def _adequacy(s: Split) -> list[str]:
    why = []
    if len(s.train) < MIN_TRAIN_PAIRS:
        why.append(f"fewer than {MIN_TRAIN_PAIRS} training pairs")
    if len(s.test) < MIN_TEST_PAIRS:
        why.append(f"fewer than {MIN_TEST_PAIRS} test pairs")
    if len({p.issued_at.astimezone(TZ).date() for p in s.test}) < MIN_TEST_DATES:
        why.append(f"fewer than {MIN_TEST_DATES} test issue dates")
    if s.held_out_field is None and len({p.field_id for p in s.train}) < MIN_FIELDS:
        why.append(f"fewer than {MIN_FIELDS} training fields")
    return why


def _run_split(s: Split, interval_level: float) -> dict:
    problems = check_integrity(s)
    if problems:
        raise AssertionError(f"split {s.name} leaks: {problems}")
    models = {m.name: m.fit(s.train) for m in (Persistence(), Climatology(), FaoSnapshot())}
    intervals = {n: ResidualInterval(interval_level).fit(m, s.train) for n, m in models.items()}
    res = {"split": s.name, "train_pairs": len(s.train), "test_pairs": len(s.test), "purged_pairs": s.purged,
           "notes": s.notes, "test": evaluate_models(models, intervals, s.test)}
    why = _adequacy(s)
    res["adequate"], res["inadequate_because"] = not why, why
    if s.final is not None:
        res["final"] = evaluate_models(models, intervals, s.final)
    return res


def evaluate(snapshots: list, observations: list[dict], *, train_end: datetime, final_start: datetime,
             kind: str = "forecast", open_final: bool = False, include_uncalibrated: bool = False,
             interval_level: float = 0.8, label: str | None = None) -> dict:
    pairs, skipped = build_pairs(snapshots, observations, kind=kind, include_uncalibrated=include_uncalibrated)
    audit = audit_dataset(snapshots, observations, pairs, skipped)
    # The label always says what the data is; a custom label is added, it never replaces that.
    if audit["evidence_kind"] == "synthetic":
        base = "SYNTHETIC — NOT EVIDENCE"
    elif audit["evidence_ready"]:
        base = kind.upper()
    else:
        base = f"{kind.upper()} — NOT EVIDENCE"
    report = {
        "eval_version": EVAL_VERSION,
        "label": base if not label or label == base else f"{base} · {label}",
        "kind": kind,
        "config": {"train_end": train_end.isoformat(), "final_start": final_start.isoformat(), "open_final": open_final,
                   "include_uncalibrated": include_uncalibrated, "interval_level": interval_level},
        "audit": audit,
        "splits": [],
    }
    if not pairs:
        report["result"] = "no matched pairs; nothing to score"
        return report
    report["splits"].append(_run_split(temporal_split(pairs, train_end, final_start, open_final=open_final), interval_level))
    fields = sorted({p.field_id for p in pairs})
    if len(fields) >= MIN_FIELDS + 1:
        for s in location_splits(pairs, train_end, final_start):
            report["splits"].append(_run_split(s, interval_level))
    else:
        report["location_splits"] = f"not run: leave-one-field-out needs at least {MIN_FIELDS + 1} fields ({len(fields)} present)"
    weak = [f"{r['split']}: {', '.join(r['inadequate_because'])}" for r in report["splits"] if not r["adequate"]]
    if audit["evidence_ready"] and not weak:
        report["result"] = "scored"
    else:
        report["result"] = "scored, but NOT evidence: " + "; ".join(audit["not_ready_because"] + weak)
    return report
