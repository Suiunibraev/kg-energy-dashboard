#!/usr/bin/env python3
"""Run the SYNTHETIC pilot dry run and write docs/reports/pilot/dry_run.json.

Fictional people, fields and readings only. The output shows the capture workflow and its error
handling; it is not field validation and must never be cited as evidence about DALA's accuracy.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.pilot.dryrun import run  # noqa: E402

if __name__ == "__main__":
    out = ROOT / "docs" / "reports" / "pilot" / "dry_run.json"
    rep = run()
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    refused = sum(s["outcome"] == "refused" for s in rep["steps"])
    print(f"{len(rep['steps'])} steps, {refused} refused as intended; report: {out.relative_to(ROOT)}")
