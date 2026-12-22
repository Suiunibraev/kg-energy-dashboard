"""End-to-end offline evaluation: audit → pairs → splits → fit on train → score on test."""
from __future__ import annotations

from datetime import datetime

from . import EVAL_VERSION
from .dataset import MIN_FIELDS, MIN_TEST_DATES, MIN_TEST_PAIRS, audit_dataset, build_pairs, late_retraction_reason, retraction_summary
from .metrics import MIN_SCORED, evaluate_models
from .models import Climatology, FaoSnapshot, Persistence, ResidualInterval
from .splits import Split, check_integrity, location_splits, temporal_split


MIN_TRAIN_PAIRS = 30


def _comparison(ev: dict, what: str, late: str | None = None) -> dict:
    """Verdict for one scored set, from the rows that were actually compared (the common set, where
    every model has a prediction). Raw split sizes stay in the report for diagnostics only.

    insufficient_data: fewer than MIN_SCORED rows compared, so no metric exists;
    descriptive_only:  a metric exists but the set is below the evidence thresholds;
    eligible:          at least MIN_TEST_PAIRS rows on at least MIN_TEST_DATES issue dates were compared, and no
                       forecast was retracted after a later reading (``late`` says so)."""
    n, dates = ev["pairs_scored_common"], ev["issue_dates_common"]
    why = []
    if n < MIN_TEST_PAIRS:
        why.append(f"fewer than {MIN_TEST_PAIRS} {what} pairs compared ({n} of {ev['pairs_in_test']})")
    if dates < MIN_TEST_DATES:
        why.append(f"fewer than {MIN_TEST_DATES} {what} issue dates compared ({dates})")
    if why and ev["pairs_dropped"]:  # say why rows are missing, but dropped rows alone do not fail a set
        missing = ", ".join(f"{k} {v}" for k, v in ev["dropped_because"].items() if v)
        why.append(f"{ev['pairs_dropped']} {what} pairs dropped for a missing prediction ({missing})")
    if late:
        why.append(late)
    status = "insufficient_data" if n < MIN_SCORED else ("descriptive_only" if why else "eligible")
    return {"status": status, "pairs_in_split": ev["pairs_in_test"], "pairs_compared": n, "pairs_dropped": ev["pairs_dropped"],
            "dropped_because": ev["dropped_because"], "issue_dates_compared": dates, "fields_compared": ev["fields_common"],
            "because": why}


def _training_adequacy(s: Split) -> list[str]:
    why = []
    if len(s.train) < MIN_TRAIN_PAIRS:
        why.append(f"fewer than {MIN_TRAIN_PAIRS} training pairs")
    if s.held_out_field is None and len({p.field_id for p in s.train}) < MIN_FIELDS:
        why.append(f"fewer than {MIN_FIELDS} training fields")
    return why


def _run_split(s: Split, interval_level: float, late: str | None = None) -> dict:
    problems = check_integrity(s)
    if problems:
        raise AssertionError(f"split {s.name} leaks: {problems}")
    models = {m.name: m.fit(s.train) for m in (Persistence(), Climatology(), FaoSnapshot())}
    intervals = {n: ResidualInterval(interval_level).fit(m, s.train) for n, m in models.items()}
    res = {"split": s.name, "train_pairs": len(s.train), "test_pairs": len(s.test), "purged_pairs": s.purged,
           "notes": s.notes, "test": evaluate_models(models, intervals, s.test)}
    res["comparison"] = _comparison(res["test"], "test", late)
    why = _training_adequacy(s) + res["comparison"]["because"]
    res["adequate"], res["inadequate_because"] = not why, why
    if s.final is not None:
        res["final"] = evaluate_models(models, intervals, s.final)
        res["final_comparison"] = _comparison(res["final"], "final-period", late)
    return res


def evaluate(snapshots: list, observations: list[dict], *, train_end: datetime, final_start: datetime,
             kind: str = "forecast", open_final: bool = False, include_uncalibrated: bool = False,
             interval_level: float = 0.8, label: str | None = None,
             retractions: list[dict] | None = None) -> dict:
    """``retractions``: PilotStore.retractions(). Leaving it out means the report cannot say whether any were made."""
    pairs, skipped = build_pairs(snapshots, observations, kind=kind, include_uncalibrated=include_uncalibrated)
    audit = audit_dataset(snapshots, observations, pairs, skipped, retractions)
    late = late_retraction_reason(retractions)
    # The label always says what the data is; a custom label is added, it never replaces that. It starts
    # as NOT EVIDENCE and is upgraded only at the end, when a comparison was actually made and is eligible:
    # a passing input audit alone proves nothing about the comparison.
    synthetic = audit["evidence_kind"] == "synthetic"
    base = "SYNTHETIC — NOT EVIDENCE" if synthetic else f"{kind.upper()} — NOT EVIDENCE"

    def labelled(b: str) -> str:
        return b if not label or label == b else f"{b} · {label}"

    report = {
        "eval_version": EVAL_VERSION,
        "label": labelled(base),
        "kind": kind,
        "config": {"train_end": train_end.isoformat(), "final_start": final_start.isoformat(), "open_final": open_final,
                   "include_uncalibrated": include_uncalibrated, "interval_level": interval_level},
        "audit": audit,
        "retractions": retraction_summary(retractions),
        "splits": [],
    }
    if not pairs:
        report["result"] = "no matched pairs; nothing to score"
        report["comparison"] = {"status": "insufficient_data", "pairs_compared": 0, "pairs_dropped": 0,
                                "input_audit_ready": audit["evidence_ready"], "because": audit["not_ready_because"]}
        return report
    report["splits"].append(_run_split(temporal_split(pairs, train_end, final_start, open_final=open_final), interval_level, late))
    fields = sorted({p.field_id for p in pairs})
    if len(fields) >= MIN_FIELDS + 1:
        for s in location_splits(pairs, train_end, final_start):
            report["splits"].append(_run_split(s, interval_level, late))
    else:
        report["location_splits"] = f"not run: leave-one-field-out needs at least {MIN_FIELDS + 1} fields ({len(fields)} present)"
    weak = [f"{r['split']}: {', '.join(r['inadequate_because'])}" for r in report["splits"] if not r["adequate"]]
    main = report["splits"][0]["comparison"]   # the temporal split is the primary comparison
    status = main["status"]
    if status == "eligible" and (weak or not audit["evidence_ready"]):
        status = "descriptive_only"
    report["comparison"] = {"status": status, "primary_split": report["splits"][0]["split"],
                            "pairs_compared": main["pairs_compared"], "pairs_dropped": main["pairs_dropped"],
                            "input_audit_ready": audit["evidence_ready"], "because": audit["not_ready_because"] + weak}
    if status == "eligible":
        report["result"] = "scored"
        if not synthetic:
            report["label"] = labelled(kind.upper())
    elif status == "descriptive_only":
        report["result"] = "scored, but NOT evidence: " + "; ".join(audit["not_ready_because"] + weak)
    else:
        report["result"] = "not scored: insufficient data: " + "; ".join(audit["not_ready_because"] + weak)
    return report
