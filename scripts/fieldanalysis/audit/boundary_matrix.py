#!/usr/bin/env python3
"""
Boundary-case matrix for the water-balance API (early-finish item 1 of the overnight brief).

Factors (levels) are combined with a greedy all-pairs design, so every pair of levels from any two factors
appears in at least one case. Each case is sent to POST /api/v1/fields/analysis/water-balance through the
FastAPI TestClient (no network) with fictional weather. Invariants checked on every response:

  I1  HTTP status is 200 or 422 (never 5xx); a 422 carries a machine-readable code.
  I2  for every daily row: 0 ≤ D_end ≤ TAW, 0 ≤ Ks ≤ 1, 0 ≤ ETa ≤ ETc, |residual| < 1e-6 mm.
  I3  dates in replay + projection are consecutive, without repeats.
  I4  a single prescription is allowed only when status is "ok".
  I5  when status is "incomplete_history" or "partial_projection", no current-state recommendation is offered.
  I6  a profile with θFC − θWP < 0.02 m³/m³ is flagged and gets no single prescription (added after the first
      run of this matrix found it silently accepted).

Writes docs/reports/fieldanalysis/audit2/boundary_matrix.json and prints a summary.
"""
from __future__ import annotations

import itertools
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FACTORS: dict[str, list[str]] = {
    "crop": ["maize", "potato", "spring_wheat"],
    "season_point": ["before_planting", "planting_day", "early", "mid", "season_end", "after_harvest"],
    "calendar": ["july_2025", "feb29_2028", "year_end_2026"],
    "soil": ["uniform_2m", "layered_3", "thin_10cm", "fc_near_wp"],
    "initial": ["unknown", "depletion_yesterday", "theta_today", "depletion_60d_ago", "depletion_above_taw"],
    "weather": ["normal", "null_rain_history", "null_et0_forecast", "extreme_heat", "cloudburst_150mm", "zero_et0"],
    "water": ["rain_fed", "irrigated_default", "low_flow_capacity", "schedule_with_cap"],
    "climate": ["humid_calm", "dry_windy", "no_adjust"],
}

# Invalid levels are not mixed into the pairwise design (a refusal would hide the other factors); each is
# sent once on its own against a valid base case.
SINGLE_FAULTS = {"crop": ["winter_wheat", "unknown_crop"]}
RANDOM_CASES = 300

SEASON_OFFSET = {"before_planting": -10, "planting_day": 0, "early": 20, "mid": 70, "season_end": 125, "after_harvest": 220}
CAL_PLANT = {"july_2025": date(2025, 5, 1), "feb29_2028": date(2028, 2, 29), "year_end_2026": date(2026, 8, 20)}


def all_pairs(factors: dict[str, list[str]]) -> list[dict[str, str]]:
    names = list(factors)
    uncovered = {((a, va), (b, vb)) for a, b in itertools.combinations(names, 2) for va in factors[a] for vb in factors[b]}
    cases: list[dict[str, str]] = []
    while uncovered:
        best, best_cov = None, -1
        # Start from an uncovered pair, then pick each remaining factor's level greedily.
        (a, va), (b, vb) = sorted(uncovered)[0]
        case = {a: va, b: vb}
        for n in names:
            if n in case:
                continue
            scores = []
            for v in factors[n]:
                cov = sum(1 for m, mv in case.items() if (((m, mv), (n, v)) if names.index(m) < names.index(n) else ((n, v), (m, mv))) in uncovered)
                scores.append((cov, v))
            case[n] = max(scores)[1]
        covered = {((x, case[x]), (y, case[y])) for x, y in itertools.combinations(names, 2)}
        uncovered -= covered
        cases.append(case)
        del best, best_cov
    return cases


def build(case: dict[str, str]) -> dict:
    plant = CAL_PLANT[case["calendar"]]
    today = plant + timedelta(days=SEASON_OFFSET[case["season_point"]])
    if case["calendar"] == "year_end_2026" and case["season_point"] == "mid":
        today = date(2026, 12, 31)  # crosses into 2027 in the projection
    start = today - timedelta(days=30)
    hot = case["weather"] == "extreme_heat"
    climate = {"humid_calm": (1.0, 80.0), "dry_windy": (5.0, 20.0), "no_adjust": (2.0, 45.0)}[case["climate"]]
    weather = []
    for i in range((today - start).days + 8):
        d = start + timedelta(days=i)
        kind = "forecast" if d > today else ("today_partial" if d == today else "model_past")
        row = {"date": d.isoformat(), "kind": kind, "et0": 12.0 if hot else (0.0 if case["weather"] == "zero_et0" else 5.0), "rain": 0.0,
               "u2": climate[0], "rhMin": climate[1]}
        if case["weather"] == "null_rain_history" and d == today - timedelta(days=2):
            row["rain"] = None
        if case["weather"] == "null_et0_forecast" and d == today + timedelta(days=3):
            row["et0"] = None
        if case["weather"] == "cloudburst_150mm" and d == today + timedelta(days=1):
            row["rain"] = 150.0
        weather.append(row)
    layers = {
        "uniform_2m": [{"topM": 0, "bottomM": 2.0, "thetaFc": 0.30, "thetaWp": 0.15}],
        "layered_3": [{"topM": 0, "bottomM": 0.3, "thetaFc": 0.32, "thetaWp": 0.16}, {"topM": 0.3, "bottomM": 1.0, "thetaFc": 0.28, "thetaWp": 0.13},
                      {"topM": 1.0, "bottomM": 2.0, "thetaFc": 0.25, "thetaWp": 0.12}],
        "thin_10cm": [{"topM": 0, "bottomM": 0.1, "thetaFc": 0.30, "thetaWp": 0.15}],
        "fc_near_wp": [{"topM": 0, "bottomM": 2.0, "thetaFc": 0.150, "thetaWp": 0.149}],
    }[case["soil"]]
    req: dict = {"crop": case["crop"], "plantingDate": plant.isoformat(), "today": today.isoformat(), "weather": weather, "layers": layers,
                 "areaHa": 2.0, "kcClimateAdjust": case["climate"] != "no_adjust", "sensitivity": False}
    ini = case["initial"]
    if ini == "depletion_yesterday":
        req.update(initialKind="depletion", initialDate=(today - timedelta(days=1)).isoformat(), initialDepletionMm=30.0)
    elif ini == "depletion_60d_ago":
        req.update(initialKind="depletion", initialDate=(today - timedelta(days=60)).isoformat(), initialDepletionMm=30.0)
    elif ini == "depletion_above_taw":
        req.update(initialKind="depletion", initialDate=(today - timedelta(days=1)).isoformat(), initialDepletionMm=1500.0)
    elif ini == "theta_today":
        req.update(initialKind="theta", initialDate=today.isoformat(), initialTheta=[max(l["thetaWp"] + 0.0005, l["thetaFc"] - 0.03) for l in layers])
    w = case["water"]
    if w == "rain_fed":
        req["rainFed"] = True
    elif w == "low_flow_capacity":
        req.update(efficiency=0.5, flowLps=2.0)
    elif w == "schedule_with_cap":
        req.update(efficiency=0.6, maxNetPerEventMm=25.0, schedules={"Every 4 days": {(today + timedelta(days=k)).isoformat(): 25.0 for k in (1, 5)}})
    return req


def rows_of(resp: dict) -> list[tuple[str, list[dict]]]:
    out = []
    for name, st in (resp.get("initialStates") or {}).items():
        rows = list(st.get("replay") or [])
        for bname, b in (st.get("branches") or {}).items():
            out.append((f"{name}/{bname}", rows + list(b.get("rows") or [])))
        if not st.get("branches"):
            out.append((f"{name}/replay", rows))
    return out


def check(case: dict, code: int, body: dict) -> list[str]:
    bad = []
    if code not in (200, 422):
        return [f"I1 HTTP {code}"]
    if code == 422:
        if not (isinstance(body.get("detail"), dict) and body["detail"].get("code")) and not isinstance(body.get("detail"), list):
            bad.append("I1 422 without code")
        return bad
    for name, rows in rows_of(body):
        dates = [r["date"] for r in rows]
        for a, b in zip(dates, dates[1:]):
            if date.fromisoformat(b) - date.fromisoformat(a) != timedelta(days=1):
                bad.append(f"I3 {name}: {a} → {b}")
                break
        for r in rows:
            if not (-1e-9 <= r["d_end"] <= r["taw"] + 1e-6):
                bad.append(f"I2 {name} {r['date']}: D_end {r['d_end']:.3f} outside [0, TAW {r['taw']:.3f}]"); break
            if not (0 <= r["ks"] <= 1):
                bad.append(f"I2 {name} {r['date']}: Ks {r['ks']}"); break
            if not (-1e-9 <= r["eta"] <= r["etc_potential"] + 1e-9):
                bad.append(f"I2 {name} {r['date']}: ETa {r['eta']} > ETc {r['etc_potential']}"); break
            if abs(r.get("residual", 0.0)) > 1e-6:
                bad.append(f"I2 {name} {r['date']}: residual {r['residual']}"); break
    st = body.get("status")
    if case["soil"] == "fc_near_wp" and body.get("initialStates"):
        if "implausibly_low_water_holding_capacity" not in (body.get("flags") or []) or body.get("singlePrescriptionAllowed"):
            bad.append("I6 implausible soil capacity not flagged or a single amount still offered")
    if body.get("singlePrescriptionAllowed") and st != "ok":
        bad.append(f"I4 single prescription allowed with status {st}")
    if st in ("incomplete_history", "partial_projection"):
        for name, s in (body.get("initialStates") or {}).items():
            rec = ((s.get("branches") or {}).get("recommended") or {}) if isinstance(s.get("branches"), dict) else {}
            if rec.get("rows"):
                bad.append(f"I5 {name}: recommendation rows with status {st}")
    return bad


def main() -> int:
    import random
    cases = all_pairs(FACTORS)
    n_pairwise = len(cases)
    base = {k: v[0] for k, v in FACTORS.items()}
    for f, levels in SINGLE_FAULTS.items():
        cases += [{**base, f: lv} for lv in levels]
    rng = random.Random(20261218)
    cases += [{k: rng.choice(v) for k, v in FACTORS.items()} for _ in range(RANDOM_CASES)]
    client = TestClient(app, raise_server_exceptions=False)
    results, statuses = [], {}
    for i, case in enumerate(cases):
        req = build(case)
        r = client.post("/api/v1/fields/analysis/water-balance", json=req)
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        key = f"{r.status_code}:{body.get('status') or (body.get('detail') or {}).get('code') if isinstance(body.get('detail'), dict) else body.get('status') or 'validation'}"
        statuses[key] = statuses.get(key, 0) + 1
        problems = check(case, r.status_code, body)
        results.append({"case": i, **case, "http": r.status_code, "outcome": key, "problems": problems})
    pairs_total = sum(len(FACTORS[a]) * len(FACTORS[b]) for a, b in itertools.combinations(FACTORS, 2))
    failing = [x for x in results if x["problems"]]
    rep = {"factors": FACTORS, "single_faults": SINGLE_FAULTS, "cases": len(cases), "pairwise_cases": n_pairwise, "random_cases": RANDOM_CASES, "pairs_covered": pairs_total, "outcomes": dict(sorted(statuses.items())),
           "invariant_failures": len(failing), "failures": failing, "results": results}
    out = ROOT / "docs/reports/fieldanalysis/audit2/boundary_matrix.json"
    out.write_text(json.dumps(rep, indent=1) + "\n")
    print(f"{len(cases)} cases ({n_pairwise} pairwise covering all {pairs_total} level pairs, {RANDOM_CASES} random, single faults);  outcomes {rep['outcomes']}; invariant failures {len(failing)}")
    for f in failing[:15]:
        print(" ", {k: f[k] for k in FACTORS}, f["outcome"], f["problems"][:3])
    return 1 if failing else 0


if __name__ == "__main__":
    raise SystemExit(main())
