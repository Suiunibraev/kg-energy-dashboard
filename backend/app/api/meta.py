from __future__ import annotations

import io
from datetime import datetime, timezone

import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.api.common import national_availability
from app.calculations import NARYN_LATITUDE, NARYN_LONGITUDE
from app.core.config import REPO_ROOT
from app.models.schemas import SourceInfo, Sources, SourceState, Status
from app.services import datasets
from app.services.datasets import iso

router = APIRouter(tags=["meta"])
API_VERSION = "2.0.0"

SOURCES = [
    SourceInfo(id="owid", name="Our World in Data, energy dataset", url="https://github.com/owid/energy-data",
               provides="Annual electricity generation, demand, hydropower, fossil generation and net imports", licence="CC BY 4.0",
               kind="measured", cadence="Annual, loaded live; packaged backup if unavailable"),
    SourceInfo(id="worldbank", name="World Bank, World Development Indicators", url="https://data.worldbank.org/country/kyrgyz-republic",
               provides="Electricity access and population (fills gaps)", licence="CC BY 4.0", kind="measured", cadence="Annual, loaded live"),
    SourceInfo(id="glofas", name="Copernicus GloFAS via Open-Meteo Flood API", url="https://open-meteo.com/en/docs/flood-api",
               provides="Modelled daily Naryn discharge since 1997 for one grid cell", licence="CC BY 4.0 (Open-Meteo); Copernicus licence",
               kind="modelled", cadence="Daily model output, averaged to complete months; packaged snapshot if unavailable"),
    SourceInfo(id="esep", name="Kyrgyz Electricity Settlement Center", url="https://esep.energo.kg/",
               provides="Official 2024 useful electricity supply by distribution area (ПЭС)", licence="Public document",
               kind="measured", cadence="Annual report, packaged"),
    SourceInfo(id="statkg", name="National Statistical Committee of the Kyrgyz Republic", url="https://stat.gov.kg/",
               provides="Population by oblast, 1 January 2025", licence="Public document", kind="measured", cadence="Annual, packaged"),
    SourceInfo(id="toktogul", name="Toktogul volume reports (press quotes of officials)", url="https://en.fergana.agency/news/138144/",
               provides="Scattered reported reservoir volumes", licence="Quoted figures with links", kind="reported", cadence="Irregular"),
    SourceInfo(id="season", name="Antipova et al. (2002), Water International 27(4)", url="http://caee.webhost.utexas.edu/prof/mckinney/papers/aral/28-Antipova-WI-02.pdf",
               provides="April–September vegetation (irrigation) season convention for the Syr Darya basin", licence="Citation",
               kind="reported", cadence="Static"),
    SourceInfo(id="copdem", name="Copernicus DEM GLO-90", url="https://registry.opendata.aws/copernicus-dem/",
               provides="Terrain elevation for the 3D model", licence="Copernicus DEM licence (free, attribution)", kind="measured", cadence="Static asset"),
    SourceInfo(id="naturalearth", name="Natural Earth 1:10m", url="https://www.naturalearthdata.com/",
               provides="Borders, oblasts, lakes and reservoirs, glaciers, named rivers", licence="Public domain", kind="measured", cadence="Static asset"),
    SourceInfo(id="worldcover", name="ESA WorldCover 2021 v200", url="https://esa-worldcover.org/",
               provides="Cropland extent (class 40) for the agriculture layer", licence="CC BY 4.0", kind="measured", cadence="Static asset"),
    SourceInfo(id="gppd", name="WRI Global Power Plant Database v1.3", url="https://datasets.wri.org/dataset/globalpowerplantdatabase",
               provides="Power plant locations and capacities", licence="CC BY 4.0", kind="reported", cadence="Static asset"),
]


@router.get("/sources", response_model=Sources)
def sources() -> Sources:
    return Sources(sources=SOURCES)


@router.get("/status", response_model=Status)
def status() -> Status:
    nb = datasets.national_bundle()
    wb = datasets.water_bundle()
    periods = {"electricity": f"{int(nb.national['year'].min())}–{int(nb.national['year'].max())} (annual)",
               "regional": f"{int(nb.regional['year'].max())} (annual)"}
    if wb.monthly is not None:
        periods["river_flow"] = f"{wb.monthly['date'].min():%b %Y} – {wb.monthly['date'].max():%b %Y} (monthly, modelled)"
    if not wb.reports.empty:
        periods["toktogul"] = f"latest report {wb.reports['date'].max():%d %b %Y}"
    return Status(
        api_version=API_VERSION,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        national_loaded_at=iso(nb.loaded_at),
        water_loaded_at=iso(wb.loaded_at),
        data_mode=national_availability(nb.statuses),
        sources=[SourceState(**s) for s in datasets.all_statuses()],
        periods=periods,
    )


PLANTS_PATH = REPO_ROOT / "data" / "power_plants_gppd.csv"


@router.get("/geography")
def geography() -> dict:
    """Point features for the map (the heavy terrain and polygon assets are static files on the frontend)."""
    wb = datasets.water_bundle()
    plants = pd.read_csv(PLANTS_PATH)
    latest = wb.reports.iloc[-1] if not wb.reports.empty else None
    return {
        "plants": [
            {"id": p.gppd_idnr, "name": p.display_name, "source_name": p.name, "capacity_mw": float(p.capacity_mw),
             "fuel": p.primary_fuel, "lat": float(p.latitude), "lon": float(p.longitude),
             "on_naryn": bool(p.on_naryn_cascade)}
            for p in plants.itertuples()
        ],
        "plants_source": {"name": "WRI Global Power Plant Database v1.3", "url": "https://datasets.wri.org/dataset/globalpowerplantdatabase", "licence": "CC BY 4.0"},
        "gauge": {"lat": NARYN_LATITUDE, "lon": NARYN_LONGITUDE, "name": "GloFAS model cell (Naryn arm of Toktogul)"},
        "toktogul": {
            "name": "Toktogul Reservoir",
            "latest_volume_bcm": float(latest.volume_bcm) if latest is not None else None,
            "latest_date": f"{latest.date:%Y-%m-%d}" if latest is not None else None,
            "design_capacity_note": "Volumes are as reported by officials; see /water/reservoirs for sources.",
        },
    }


EXPORTS = {
    "national": ("kyrgyzstan_energy_national.csv", lambda: datasets.national_bundle().national),
    "regional": ("kyrgyzstan_pes_useful_supply_2024.csv", lambda: datasets.national_bundle().regional),
    "river-flow": ("naryn_glofas_monthly_with_anomaly.csv", lambda: _water_frame("monthly")),
    "growing-seasons": ("naryn_growing_seasons.csv", lambda: _water_frame("seasons")),
    "toktogul": ("toktogul_volume_reports.csv", lambda: datasets.water_bundle().reports),
}


# Written into every row, because a downloaded file loses the notes on the page.
FLOW_BASIS = "modelled (GloFAS), not measured; can differ from official inflow"


def _water_frame(attr: str) -> pd.DataFrame:
    frame = getattr(datasets.water_bundle(), attr)
    if frame is None:
        raise HTTPException(status_code=503, detail="River-flow data unavailable")
    return frame.assign(flow_basis=FLOW_BASIS)


@router.get("/exports/{dataset}.csv")
def export_csv(dataset: str):
    if dataset not in EXPORTS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset. Available: {', '.join(EXPORTS)}")
    filename, getter = EXPORTS[dataset]
    buf = io.StringIO()
    getter().to_csv(buf, index=False)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/exports")
def export_index() -> dict:
    return {"datasets": [{"id": k, "filename": v[0], "url": f"/api/v1/exports/{k}.csv"} for k, v in EXPORTS.items()]}


