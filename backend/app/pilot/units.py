"""Explicit unit conversion for pilot capture. Unknown units raise; nothing is guessed."""
from __future__ import annotations

MM_PER = {"mm": 1.0, "cm": 10.0, "in": 25.4}
HA_PER = {"ha": 1.0, "m2": 1e-4, "sotka": 0.01, "acre": 0.40468564224}  # 1 sotka (сотка) = 100 m²


class UnitError(ValueError):
    pass


def depth_to_mm(value: float, unit: str) -> float:
    u = unit.strip().lower()
    if u not in MM_PER:
        raise UnitError(f"unknown depth unit {unit!r}; use one of {sorted(MM_PER)}")
    return value * MM_PER[u]


def area_to_ha(value: float, unit: str) -> float:
    u = unit.strip().lower().replace("²", "2")
    if u not in HA_PER:
        raise UnitError(f"unknown area unit {unit!r}; use one of {sorted(HA_PER)}")
    return value * HA_PER[u]


def volume_to_mm(volume_m3: float, area_ha: float) -> float:
    """Applied water depth over a field: 1 mm on 1 ha = 10 m³."""
    if area_ha <= 0:
        raise UnitError("area must be positive")
    return volume_m3 / (area_ha * 10.0)


def flow_time_to_mm(flow_lps: float, minutes: float, area_ha: float) -> float:
    """Gross depth from a measured flow (L/s) over a duration (min) on an area (ha)."""
    return volume_to_mm(flow_lps * minutes * 60 / 1000.0, area_ha)


def moisture_to_m3m3(value: float, unit: str) -> float:
    """Volumetric water content. '%' and 'vol%' mean percent by volume. Gravimetric % is refused:
    it needs bulk density, which must be measured and recorded separately."""
    u = unit.strip().lower()
    if u in ("m3/m3", "m³/m³", "cm3/cm3"):
        return value
    if u in ("%", "vol%", "%vol"):
        return value / 100.0
    if u in ("grav%", "g/g"):
        raise UnitError("gravimetric moisture needs bulk density; convert with theta_v = w * rho_b / rho_w and record both")
    raise UnitError(f"unknown moisture unit {unit!r}")


def round_location(lat: float, lon: float) -> tuple[float, float]:
    """Minimised location stored with a field: 0.01° (about 1.1 km north–south)."""
    return round(lat, 2), round(lon, 2)
