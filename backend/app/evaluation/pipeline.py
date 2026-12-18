"""End-to-end offline evaluation: audit → pairs → splits → fit on train → score on test."""
from __future__ import annotations

from datetime import datetime

from . import EVAL_VERSION
from .dataset import audit_dataset, build_pairs
from .metrics import evaluate_models
from .models import Climatology, FaoSnapshot, Persistence, ResidualInterval
from .splits import Split, check_integrity, location_splits, temporal_split


def _run_split(s: Split, interval_level: float) -> dict:
    problems = check_integrity(s)
    if problems:
        raise AssertionError(f"split {s.name} leaks: {problems}")
    models = {m.name: m.fit(s.train) for m in (Persistence(), Climatology(), FaoSnapshot())}
    intervals = {n: ResidualInterval(interval_level).fit(m, s.train) for n, m in models.items()}
    res = {"split": s.name, "train_pairs": len(s.train), "test_pairs": len(s.test), "purged_pairs": s.purged,
           "notes": s.notes, "test": evaluate_models(models, intervals, s.test)}
    if s.final is not None:
        res["final"] = evaluate_models(models, intervals, s.final)
    return res


def evaluate(snapshots: list, observations: list[dict], *, train_end: datetime, final_start: datetime,
             kind: str = "forecast", open_final: bool = False, include_uncalibrated: bool = False,
             interval_level: float = 0.8, label: str | None = None) -> dict:
    pairs, skipped = build_pairs(snapshots, observations, kind=kind, include_uncalibrated=include_uncalibrated)
    audit = audit_dataset(snapshots, observations, pairs, skipped)
    report = {
        "eval_version": EVAL_VERSION,
        "label": label or ("SYNTHETIC — NOT EVIDENCE" if audit["synthetic_values_present"] == [True] else kind.upper()),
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
    for s in location_splits(pairs, train_end, final_start):
        report["splits"].append(_run_split(s, interval_level))
    report["result"] = "scored" if audit["evidence_ready"] else "scored, but NOT evidence: " + "; ".join(audit["not_ready_because"])
    return report
