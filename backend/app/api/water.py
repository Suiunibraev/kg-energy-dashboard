from __future__ import annotations

import numpy as np
from fastapi import APIRouter, HTTPException

from app.api.common import GLOFAS, OWID, SEASONS, meta, num
from app.calculations import (
    FLOW_BASELINE_YEARS,
    NARYN_LATITUDE,
    NARYN_LONGITUDE,
    TOKTOGUL_RESTRICTION_URL,
    VEGETATION_MONTHS,
    carryover_link,
)
from app.models.schemas import (
    Carryover,
    CarryoverData,
    CarryoverRow,
    Climatology,
    Flow,
    FlowData,
    FlowRow,
    ReservoirData,
    ReservoirReport,
    Reservoirs,
    SeasonRow,
    Seasons,
    SeasonsData,
    SourceRef,
)
from app.services import datasets
from app.services.datasets import iso

router = APIRouter(prefix="/water", tags=["water"])

# Only feeds the deprecated `classification` field that pages before 2026-12-22 read (KNOWN_ISSUES HY-01). It sorts the
# model's own numbers; checked against official inflow it put 8 of 29 seasons in the wrong class, so nothing shows it.
SEASON_THRESHOLD_PCT = 20.0
FLOW_NOTE = (
    "Modelled discharge for one GloFAS grid cell on the Naryn arm of Toktogul, not a gauge measurement. "
    "It runs well below the reservoir's published inflow and can differ from it on whether a season was above or "
    "below average, so it does not show whether a season was dry or wet."
)


def _water():
    wb = datasets.water_bundle()
    if wb.monthly is None:
        raise HTTPException(status_code=503, detail=f"River-flow data unavailable: {wb.error}")
    return wb


def _availability(wb) -> str:
    return "live" if wb.status and wb.status.status == "live" else "snapshot"


@router.get("/flow", response_model=Flow)
def flow() -> Flow:
    wb = _water()
    m = wb.monthly
    clim = (
        m.drop_duplicates("month_num")[["month_num", "normal_m3s", "p10_m3s", "p90_m3s"]].sort_values("month_num")
    )
    rows = [
        FlowRow(
            month=r.month,
            flow_m3s=num(r.mean_discharge_m3s, 2),
            normal_m3s=num(r.normal_m3s, 2),
            p10_m3s=num(r.p10_m3s, 2),
            p90_m3s=num(r.p90_m3s, 2),
            anomaly_pct=num(r.anomaly_pct, 2),
            season=r.season,
            days_with_data=int(r.days_with_data) if "days_with_data" in m and r.days_with_data == r.days_with_data else None,
        )
        for r in m.itertuples()
    ]
    return Flow(
        meta=meta(
            sources=[GLOFAS],
            units={"flow": "m³/s (monthly mean of daily discharge)", "anomaly": "% vs same calendar month"},
            reporting_period=f"{m['date'].min():%b %Y} – {m['date'].max():%b %Y}",
            retrieved_at=iso(wb.loaded_at),
            method="Daily GloFAS discharge averaged by calendar month (incomplete current month dropped). "
            f"Normal and 10th–90th percentile range per calendar month over {FLOW_BASELINE_YEARS[0]}–{FLOW_BASELINE_YEARS[1]}.",
            kind="modelled",
            availability=_availability(wb),
            notes=[FLOW_NOTE],
        ),
        data=FlowData(
            rows=rows,
            climatology=[
                Climatology(month_num=int(c.month_num), normal_m3s=num(c.normal_m3s, 2), p10_m3s=num(c.p10_m3s, 2), p90_m3s=num(c.p90_m3s, 2))
                for c in clim.itertuples()
            ],
            baseline_years=FLOW_BASELINE_YEARS,
            gauge={"lat": NARYN_LATITUDE, "lon": NARYN_LONGITUDE, "label": "GloFAS cell, Naryn arm of Toktogul"},
        ),
    )


@router.get("/seasons", response_model=Seasons)
def seasons() -> Seasons:
    wb = _water()
    s = wb.seasons
    baseline = float(s[s["year"].between(*FLOW_BASELINE_YEARS)]["irrigation_season_flow_m3s"].mean())

    def classify(a: float) -> str:
        return "dry" if a < -SEASON_THRESHOLD_PCT else "wet" if a > SEASON_THRESHOLD_PCT else "near normal"

    return Seasons(
        meta=meta(
            sources=[GLOFAS, SEASONS],
            units={"flow": "m³/s", "anomaly": "% vs baseline-years mean"},
            reporting_period=f"Growing seasons {int(s['year'].min())}–{int(s['year'].max())}",
            retrieved_at=iso(wb.loaded_at),
            method="Mean modelled flow over each complete April–September season, compared with the "
            f"{FLOW_BASELINE_YEARS[0]}–{FLOW_BASELINE_YEARS[1]} average of the same model.",
            kind="modelled",
            availability=_availability(wb),
            notes=[FLOW_NOTE],
        ),
        data=SeasonsData(
            rows=[
                SeasonRow(year=int(r.year), flow_m3s=num(r.irrigation_season_flow_m3s, 2), anomaly_pct=num(r.anomaly_pct, 2), classification=classify(r.anomaly_pct))
                for r in s.itertuples()
            ],
            baseline_flow_m3s=num(baseline, 2),
            months=list(VEGETATION_MONTHS),
            threshold_pct=SEASON_THRESHOLD_PCT,
        ),
    )


@router.get("/reservoirs", response_model=Reservoirs)
def reservoirs() -> Reservoirs:
    wb = datasets.water_bundle()
    r = wb.reports
    return Reservoirs(
        meta=meta(
            sources=[SourceRef(name=p, url=u) for p, u in r[["source_publication", "source_url"]].drop_duplicates().itertuples(index=False)],
            units={"volume": "billion m³"},
            reporting_period=f"Scattered reports {r['date'].min():%b %Y} – {r['date'].max():%b %Y}",
            retrieved_at=iso(wb.loaded_at),
            method="Only volumes quoted by officials in published sources. No interpolation between reports.",
            kind="reported",
            availability="packaged",
            notes=[
                "Not a full record. The press reported in May 2025 that regular figures were restricted, but the bulletins "
                "of the regional water commission (ICWC) still print the volume. They are not used here yet."
            ],
        ),
        data=ReservoirData(
            name="Toktogul Reservoir",
            lat=41.79,
            lon=72.85,
            reports=[
                ReservoirReport(
                    date=f"{x.date:%Y-%m-%d}",
                    volume_bcm=float(x.volume_bcm),
                    reported_by=x.reported_by,
                    source_publication=x.source_publication,
                    source_url=x.source_url,
                    note=x.note if isinstance(x.note, str) else "",
                )
                for x in r.itertuples()
            ],
            restriction_note=TOKTOGUL_RESTRICTION_URL,
        ),
    )


@router.get("/carryover", response_model=Carryover)
def carryover() -> Carryover:
    wb = _water()
    nb = datasets.national_bundle()
    paired, corr, n = carryover_link(wb.seasons, nb.national)
    slope = intercept = None
    if n >= 3:
        slope, intercept = (float(v) for v in np.polyfit(paired["previous_summer_flow_m3s"], paired["hydro_twh"], 1))
    return Carryover(
        meta=meta(
            sources=[GLOFAS, OWID],
            units={"flow": "m³/s", "hydro": "TWh"},
            reporting_period=f"{int(paired['year'].min())}–{int(paired['year'].max())}" if n else "none",
            retrieved_at=iso(max(wb.loaded_at, nb.loaded_at)),
            method="Each year's hydropower output paired with the previous April–September modelled flow; Pearson r. "
            "Least-squares line shown for reading only.",
            kind="derived",
            availability=_availability(wb),
            notes=[
                "Descriptive signal from public data. It does not control for reservoir operation, imports or demand.",
                FLOW_NOTE,
            ],
        ),
        data=CarryoverData(
            rows=[CarryoverRow(year=int(p.year), previous_summer_flow_m3s=num(p.previous_summer_flow_m3s, 2), hydro_twh=num(p.hydro_twh, 3)) for p in paired.itertuples()],
            correlation=num(corr, 3),
            n=n,
            slope=num(slope, 5),
            intercept=num(intercept, 4),
        ),
    )
