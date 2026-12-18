from __future__ import annotations

import math

import pandas as pd
from fastapi import HTTPException

from app.calculations import SCENARIOS
from app.models.schemas import Meta, SourceRef

OWID = SourceRef(name="Our World in Data, energy dataset", url="https://github.com/owid/energy-data")
WORLD_BANK = SourceRef(name="World Bank, World Development Indicators", url="https://data.worldbank.org/country/kyrgyz-republic")
GLOFAS = SourceRef(name="Copernicus GloFAS via Open-Meteo Flood API", url="https://open-meteo.com/en/docs/flood-api")
ESEP = SourceRef(
    name="Kyrgyz Electricity Settlement Center, 2024 annual balance",
    url="https://esep.energo.kg/wp-content/uploads/2025/03/2024-%D0%B3%D0%BE%D0%B4%D0%BE%D0%B2%D0%BE%D0%B9-%D0%B4%D0%BB%D1%8F-%D1%81%D0%B0%D0%B9%D1%82%D0%B0.pdf",
)
STAT_KG = SourceRef(
    name="National Statistical Committee of the Kyrgyz Republic",
    url="https://stat.gov.kg/media/files/4c29e08a-580e-42d4-92c6-65cdf5a1554c.pptx",
)
SEASONS = SourceRef(
    name="Antipova et al. (2002), Optimization of Syr Darya Water and Energy Uses",
    url="http://caee.webhost.utexas.edu/prof/mckinney/papers/aral/28-Antipova-WI-02.pdf",
)


def num(value, digits: int | None = 4) -> float | None:
    """Convert to a JSON-safe float (NaN and inf become null)."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits) if digits is not None else f


def availability(state: str | None) -> str:
    return {"live": "live", "fallback": "fallback"}.get(state or "", "unavailable")


def national_availability(statuses) -> str:
    owid = next((s for s in statuses if s.name == "Our World in Data"), None)
    return "live" if owid is not None and owid.status == "live" else "fallback"


def check_scenario(scenario: str) -> str:
    if scenario not in SCENARIOS:
        raise HTTPException(status_code=422, detail=f"Unknown scenario. Choose one of: {', '.join(SCENARIOS)}")
    return scenario


def forecast_period(forecast: pd.DataFrame) -> str:
    future = forecast[forecast["period"].eq("Forecast")]
    if future.empty:
        return "not available"
    return f"{pd.Timestamp(future['date'].min()):%B %Y} to {pd.Timestamp(future['date'].max()):%B %Y}"


def meta(**kwargs) -> Meta:
    return Meta(**kwargs)
