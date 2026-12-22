#!/usr/bin/env python3
"""
Field-team command line for pilot records (Phase 8). Offline; reads and writes local files only.

  pilot.py add       --store DIR record.json [record2.json ...]   # validate and append records
  pilot.py audit     --store DIR                                   # data-quality summary (JSON)
  pilot.py export    --store DIR --out DIR [--synthetic]           # CSV + bundle.json, never contacts
  pilot.py delete    --store DIR --contacts FILE --participant P-XXXX
  pilot.py snapshot  --store DIR --forecast FILE --field F-XXXX --id S-XXXX --shown|--not-shown [--same-field]   # file saved on the web page
  pilot.py snapshot  --store DIR --request req.json --response resp.json --field F-XXXX --id S-XXXX [--shown]
  pilot.py retract   --store DIR --snapshot S-XXXX --id R-XXXX --reason TEXT   # keep it, but never score it

Records are JSON objects in the shape of docs/pilot/DATA_DICTIONARY.md. Keep the contacts file in a
different folder from the store (for example an encrypted drive).
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.pilot.records import Retraction, parse_record  # noqa: E402
from app.pilot.snapshot import read_export, snapshot_from_export, snapshot_from_response  # noqa: E402
from app.pilot.store import ContactBook, PilotError, PilotStore  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("--store", required=True); a.add_argument("files", nargs="+")
    b = sub.add_parser("audit"); b.add_argument("--store", required=True)
    c = sub.add_parser("export"); c.add_argument("--store", required=True); c.add_argument("--out", required=True); c.add_argument("--synthetic", action="store_true")
    d = sub.add_parser("delete"); d.add_argument("--store", required=True); d.add_argument("--contacts", required=True); d.add_argument("--participant", required=True)
    e = sub.add_parser("snapshot"); e.add_argument("--store", required=True); e.add_argument("--forecast"); e.add_argument("--request"); e.add_argument("--response")
    e.add_argument("--field", required=True); e.add_argument("--id", required=True)
    g = e.add_mutually_exclusive_group()
    g.add_argument("--shown", action="store_true", help="the grower saw this forecast before the outcome")
    g.add_argument("--not-shown", action="store_true", help="the grower did not see it (required choice with --forecast)")
    e.add_argument("--same-field", action="store_true", help="you checked that the file is of this field although its area or planting date differs")
    h = sub.add_parser("retract"); h.add_argument("--store", required=True); h.add_argument("--snapshot", required=True)
    h.add_argument("--id", required=True); h.add_argument("--reason", required=True)
    args = ap.parse_args(argv)
    store = PilotStore(args.store)
    try:
        if args.cmd == "add":
            for f in args.files:
                res = store.add(parse_record(json.loads(Path(f).read_text(encoding="utf-8"))))
                print(f"{f}: {res.status}" + "".join(f"\n  warning: {w}" for w in res.warnings))
        elif args.cmd == "audit":
            print(json.dumps(store.audit(), indent=1, ensure_ascii=False))
        elif args.cmd == "export":
            print(json.dumps(store.export(args.out, include_synthetic=args.synthetic)))
        elif args.cmd == "delete":
            if Path(args.contacts).resolve().parent == Path(args.store).resolve():
                print("refusing: keep the contacts file outside the store folder", file=sys.stderr)
                return 2
            if not Path(args.contacts).is_file():
                print("refused: the contacts file was not found, so the name would be left behind; nothing was deleted", file=sys.stderr)
                return 1
            print(json.dumps(store.delete_participant(args.participant, contacts=ContactBook(args.contacts))))
            print("This store and the contacts file only. Also delete by hand: earlier exports, and forecast files on phones and computers.", file=sys.stderr)
        elif args.cmd == "snapshot":
            now, warnings = datetime.now(timezone.utc), []
            if bool(args.forecast) == bool(args.request or args.response) or bool(args.request) != bool(args.response):
                print("refused: give --forecast, or both --request and --response", file=sys.stderr)
                return 2
            if args.same_field and not args.forecast:
                print("refused: --same-field is only for --forecast; request and response are not compared with the field", file=sys.stderr)
                return 2
            if args.forecast and not (args.shown or args.not_shown):
                print("refused: say whether the grower saw this forecast, with --shown or --not-shown", file=sys.stderr)
                return 2
            if args.forecast:
                snap, warnings = snapshot_from_export(read_export(Path(args.forecast)), snapshot_id=args.id,
                                                      field=store.get_field(args.field), now=now, shown_to_grower=args.shown,
                                                      same_field_confirmed=args.same_field)
            else:
                snap = snapshot_from_response(snapshot_id=args.id, field_id=args.field, request=json.loads(Path(args.request).read_text()),
                                              response=json.loads(Path(args.response).read_text()), issued_at=now, shown_to_grower=args.shown)
            res = store.add(snap)
            print(f"{args.id}: {res.status}" + "".join(f"\n  warning: {w}" for w in [*warnings, *res.warnings]))
            if args.forecast:
                print("  The forecast is now in the store; delete the file from the phone and this computer.")
        elif args.cmd == "retract":
            res = store.add(Retraction(retraction_id=args.id, snapshot_id=args.snapshot, retracted_at=datetime.now(timezone.utc),
                                       reason=args.reason, synthetic=args.id.startswith("SYN-")))
            print(f"{args.id}: {res.status}" + "".join(f"\n  warning: {w}" for w in res.warnings))
    except (PilotError, ValueError, OSError) as err:
        print(f"refused: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
