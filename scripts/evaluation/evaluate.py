#!/usr/bin/env python3
"""
Offline evaluation of DALA forecasts against pilot measurements (Phase 7). Never farmer-facing.

  evaluate.py audit     --store DIR                          # what data exists; is anything scoreable?
  evaluate.py run       --store DIR --train-end 2026-07-01 --final-start 2026-08-15 [--hindcast]
                        [--open-final --seal FILE] [--include-uncalibrated] [--out report.json]
  evaluate.py synthetic [--out docs/reports/evaluation/synthetic_pipeline_test.json]

Dates are local (Asia/Bishkek) midnights. --open-final unseals the untouched final period once per
configuration; the seal file records it. Synthetic output is labelled "SYNTHETIC — NOT EVIDENCE".
"""
import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.evaluation import synthetic  # noqa: E402
from app.evaluation.dataset import TZ, audit_dataset, build_pairs, load_from_store, retraction_summary  # noqa: E402
from app.evaluation.pipeline import evaluate  # noqa: E402
from app.evaluation.splits import open_final_once  # noqa: E402
from app.pilot.store import PilotStore  # noqa: E402


def _midnight(s: str) -> datetime:
    d = date.fromisoformat(s)
    return datetime(d.year, d.month, d.day, tzinfo=TZ)


def _load(store_dir: str):
    p = Path(store_dir)
    if not (p / "records.jsonl").exists():
        return None, None
    return load_from_store(PilotStore(p))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit"); a.add_argument("--store", required=True)
    r = sub.add_parser("run"); r.add_argument("--store", required=True); r.add_argument("--train-end", required=True)
    r.add_argument("--final-start", required=True); r.add_argument("--hindcast", action="store_true")
    r.add_argument("--open-final", action="store_true"); r.add_argument("--seal"); r.add_argument("--include-uncalibrated", action="store_true")
    r.add_argument("--out")
    s = sub.add_parser("synthetic"); s.add_argument("--out")
    args = ap.parse_args(argv)

    if args.cmd == "synthetic":
        rep = synthetic.run()
    else:
        snaps, obs = _load(args.store)
        retractions = PilotStore(args.store).retractions() if snaps is not None else None
        if snaps is None:
            rep = {"result": "no pilot store found; no ground truth exists", "store": str(args.store)}
        elif args.cmd == "audit":
            pairs, skipped = build_pairs(snaps, obs)
            rep = audit_dataset(snaps, obs, pairs, skipped, retractions)
            rep["retractions"] = retraction_summary(retractions)
            rep["note"] = ("Input audit only: evidence_ready says the records could support a comparison, not that "
                           "one succeeded. The comparison verdict is report['comparison'] from the run command.")
        else:
            if args.open_final and not args.seal:
                ap.error("--open-final needs --seal FILE")
            cfg = {"store": str(Path(args.store).resolve()), "train_end": args.train_end, "final_start": args.final_start,
                   "hindcast": args.hindcast, "include_uncalibrated": args.include_uncalibrated}
            if args.open_final:
                open_final_once(args.seal, cfg)
            rep = evaluate(snaps, obs, train_end=_midnight(args.train_end), final_start=_midnight(args.final_start),
                           kind="hindcast" if args.hindcast else "forecast", open_final=args.open_final,
                           include_uncalibrated=args.include_uncalibrated, retractions=retractions)
    text = json.dumps(rep, indent=1, ensure_ascii=False, default=str)
    if getattr(args, "out", None):
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.out}: {rep.get('result')}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
