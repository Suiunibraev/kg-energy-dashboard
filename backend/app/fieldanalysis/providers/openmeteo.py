"""Open-Meteo weather adapters (forecast, ERA5 archive). Licence: CC BY 4.0, attribution
"Weather data by Open-Meteo.com"; ERA5 contains modified Copernicus Climate Change Service
information. Free tier: non-commercial use, fair use limits (about 10,000 calls per day) per the
Open-Meteo terms read 2026-12-18; commercial use needs a subscription.

Queries are made for a coarse point (rounded to 0.01 deg, ~1 km) and Asia/Bishkek local days.
"""

from __future__ import annotations

from .http import get_json

PROVIDER = "open-meteo"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
ALLOWED_HOSTS = frozenset({"api.open-meteo.com", "archive-api.open-meteo.com"})
TIMEZONE = "Asia/Bishkek"
DAILY_VARS = (
    "temperature_2m_max", "temperature_2m_min", "relative_humidity_2m_max", "relative_humidity_2m_min",
    "dew_point_2m_mean", "surface_pressure_mean", "wind_speed_10m_mean", "shortwave_radiation_sum",
    "rain_sum", "showers_sum", "snowfall_sum", "precipitation_sum", "et0_fao_evapotranspiration",
)
WIND_HEIGHT_M = 10.0  # wind_speed_10m


def fetch_forecast(lat: float, lon: float, past_days: int = 31, forecast_days: int = 7, session=None) -> dict:
    params = {
        "latitude": lat, "longitude": lon, "daily": ",".join(DAILY_VARS), "wind_speed_unit": "ms",
        "timezone": TIMEZONE, "past_days": min(max(past_days, 0), 92), "forecast_days": min(max(forecast_days, 1), 16),
    }
    return get_json(FORECAST_URL, provider=PROVIDER, allowed=ALLOWED_HOSTS, params=params, timeout=15, session=session)


def fetch_archive(lat: float, lon: float, start: str, end: str, daily: tuple[str, ...] = DAILY_VARS, model: str = "era5", session=None) -> dict:
    params = {
        "latitude": lat, "longitude": lon, "start_date": start, "end_date": end, "daily": ",".join(daily),
        "wind_speed_unit": "ms", "timezone": TIMEZONE, "models": model,
    }
    return get_json(ARCHIVE_URL, provider=PROVIDER, allowed=ALLOWED_HOSTS, params=params, timeout=30, session=session,
                    max_bytes=8_000_000)
