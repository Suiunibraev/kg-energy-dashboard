"""Reference dates for the winter wheat stages from Wageningen's own WOFOST code (PCSE), not from DALA.

    python -m venv /tmp/pcse && /tmp/pcse/bin/pip install pcse==6.1.1
    /tmp/pcse/bin/python scripts/fieldanalysis/independent/pcse_phenology.py

Runs ``pcse.crop.wofost.phenology.DVS_Phenology`` on the temperatures in
``backend/tests/fixtures/fieldanalysis/winter_wheat_temperature.json`` and writes
``winter_wheat_pcse.json`` beside it. PCSE is not a dependency of DALA; the tests read the written file.
No DALA module is imported here. The parameter values are typed in again from docs/MATHEMATICS.md section 15.7a,
so a wrong number in ``winter_wheat.py`` shows up as a different date.

It checks the arithmetic of the shared equations. It says nothing about real flowering dates.
"""
from __future__ import annotations

import datetime as dt
import json
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pcse
from pcse.base import VariableKiosk
from pcse.crop.wofost import phenology

FIXTURES = Path(__file__).resolve().parents[3] / "backend" / "tests" / "fixtures" / "fieldanalysis"
WOFOST_DAYLENGTH = phenology.daylength
SETS = {  # TSUM1, TSUM2, VERNBASE, VERNSAT, sun angle; PCSE's angle is degrees relative to the horizon
    "central": (661.0, 1000.0, 0.0, 30.0, -6.0),
    "early": (554.0, 950.0, 0.0, 30.0, -6.0),
    "late": (768.0, 1000.0, 14.0, 70.0, -0.833),
}


def run(case: dict, tsum1: float, tsum2: float, vbase: float, vsat: float, angle: float) -> dict:
    phenology.daylength = partial(WOFOST_DAYLENGTH, angle=angle)
    par = {
        "TSUMEM": 1.0 + 40.0 + 1.5 * 50.0, "TBASEM": 0.0, "TEFFMX": 26.0, "TSUM1": tsum1, "TSUM2": tsum2, "IDSL": 2,
        "DLO": 17.0, "DLC": 7.0, "DVSI": 0.0, "DVSEND": 2.0, "DTSMTB": [1.0, 0.0, 32.0, 31.0, 40.0, 0.0],
        "VERNSAT": vsat, "VERNBASE": vbase, "VERNDVS": 1.0, "VERNRTB": [-4.0, 0.0, 4.0, 1.0, 10.0, 1.0, 17.0, 0.0],
        "CROP_START_TYPE": "sowing", "CROP_END_TYPE": "maturity",
    }
    ripening = dict(par, DTSMTB=[0.0, 0.0, 30.0, 30.0, 45.0, 30.0])  # flowering to maturity has its own response
    day = dt.date.fromisoformat(case["sowing"])
    kiosk = VariableKiosk()
    model = phenology.DVS_Phenology(day, kiosk, par)
    after = phenology.DVS_Phenology.Parameters(ripening).DTSMTB
    dvs = []
    for t in case["tMean"]:
        drv = SimpleNamespace(TEMP=t, LAT=case["latitude"])
        model.calc_rates(day, drv)
        if model.states.STAGE == "reproductive":
            model.rates.unlock()
            model.rates.DTSUM = after(t)
            model.rates.DVR = after(t) / tsum2
            model.rates.lock()
        model.integrate(day)
        dvs.append(round(model.states.DVS, 4))
        if model.states.STAGE == "mature":
            break
        day += dt.timedelta(days=1)
    s = model.states
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {"emergence": iso(s.DOE), "vernalised": iso(model.vernalisation.states.DOV), "flowering": iso(s.DOA),
            "maturity": iso(s.DOM), "dvs": dvs}


def main() -> None:
    data = json.loads((FIXTURES / "winter_wheat_temperature.json").read_text())
    out = {"generatedBy": f"PCSE {pcse.__version__} DVS_Phenology and Vernalisation (Wageningen Environmental Research), "
                          "scripts/fieldanalysis/independent/pcse_phenology.py", "cases": []}
    for case in data["cases"]:
        out["cases"].append({"place": case["place"], "sowing": case["sowing"], "sets": {k: run(case, *v) for k, v in SETS.items()}})
    (FIXTURES / "winter_wheat_pcse.json").write_text(json.dumps(out, separators=(",", ":")) + "\n")
    for c in out["cases"]:
        print(c["place"], c["sowing"], {k: (v["flowering"], v["maturity"]) for k, v in c["sets"].items()})


if __name__ == "__main__":
    main()
