"""Bias, MAE, RMSE and interval coverage on a common set of pairs. Units: mm of root-zone depletion.
bias = mean(pred − obs) (positive = model predicts a drier root zone than measured)."""
from __future__ import annotations

import math

from .dataset import MAX_LEAD, TZ, Pair

MIN_SCORED = 10  # fewer pairs than this: no metric value is reported for that group


def scores(errors: list[float], min_n: int = MIN_SCORED) -> dict:
    n = len(errors)
    if n < max(1, min_n):
        return {"n": n, "bias_mm": None, "mae_mm": None, "rmse_mm": None, "insufficient": True}
    return {"n": n, "bias_mm": sum(errors) / n, "mae_mm": sum(abs(e) for e in errors) / n,
            "rmse_mm": math.sqrt(sum(e * e for e in errors) / n), "insufficient": False}


def evaluate_models(models: dict, intervals: dict, test: list[Pair]) -> dict:
    """Scores every model on the SAME pairs: those where every model has a prediction. Pairs dropped for
    that reason are counted, never silently."""
    common = [p for p in test if all(m.predict(p) is not None for m in models.values())]
    out = {"pairs_in_test": len(test), "pairs_scored_common": len(common),
           "pairs_dropped": len(test) - len(common),
           # how many test pairs each model could not predict (a pair can count under several models)
           "dropped_because": {name: sum(m.predict(p) is None for p in test) for name, m in models.items()},
           "issue_dates_common": len({p.issued_at.astimezone(TZ).date() for p in common}),
           "fields_common": len({p.field_id for p in common}),
           "models": {}}
    for name, m in models.items():
        errs = [m.predict(p) - p.obs_mm for p in common]
        res = {"overall": scores(errs), "by_lead": {}}
        for L in range(1, MAX_LEAD + 1):
            res["by_lead"][L] = scores([m.predict(p) - p.obs_mm for p in common if p.lead_days == L])
        iv = intervals.get(name)
        if iv is not None:
            hits, n = 0, 0
            for p in common:
                b = iv.interval(m.predict(p), p.lead_days)
                if b is not None:
                    n += 1
                    hits += b[0] <= p.obs_mm <= b[1]
            res["coverage"] = {"nominal": iv.level, "n": n, "observed": (hits / n) if n >= MIN_SCORED else None, "insufficient": n < MIN_SCORED}
        out["models"][name] = res
    ref = out["models"].get("persistence", {}).get("overall", {}).get("mae_mm")
    for name, r in out["models"].items():
        mae = r["overall"]["mae_mm"]
        r["mae_skill_vs_persistence"] = None if not ref or mae is None else 1 - mae / ref
    return out
