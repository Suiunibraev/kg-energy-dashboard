"""Soil water retention priors from ISRIC SoilGrids v2.0 and manual inputs.

SoilGrids (CC BY 4.0, ~250 m, modelled): volumetric water content at 10 kPa (wv0010), 33 kPa
(wv0033) and 1500 kPa (wv1500); mapped units "(10^-2 cm3/cm3) * 10", so theta [m3/m3] =
value / 1000 (d_factor 10 to percent, /100 to fraction). Coarse fragments cfvo in cm3/dm3 * 10
-> fraction = value / 1000.

Field capacity proxy: 33 kPa for medium/fine soils (the common FAO/USDA convention); 10 kPa is
often closer for sandy soils. Both are returned so the sensitivity is visible. Wilting point
proxy: 1500 kPa. Basis assumption (UNVERIFIED): the retention values refer to the fine-earth
fraction; whole-soil theta = theta_fine * (1 - cfvo). Callers choose and the choice is recorded.
A soil map cannot initialise today's soil moisture.
"""

from __future__ import annotations

from .fao56 import InputError
from .providers.http import get_json
from .waterbalance import SoilLayer

PROVIDER = "soilgrids"
URL = "https://rest.isric.org/soilgrids/v2.0/properties/query"
ALLOWED_HOSTS = frozenset({"rest.isric.org"})
DEPTHS = ("0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm")


# Only the statistic ``to_layers`` uses. The provider computes the answer per request: measured 2026-12-22 at two
# points, 4.4 and 7.4 s for mean, Q0.05 and Q0.95 against 1.6 and 2.1 s for the mean alone.
VALUES = ("mean",)


def fetch(lat: float, lon: float, session=None) -> dict:
    params = [("lon", lon), ("lat", lat)] + [("property", p) for p in ("wv0010", "wv0033", "wv1500", "cfvo")]
    params += [("depth", d) for d in DEPTHS] + [("value", v) for v in VALUES]
    return get_json(URL, provider=PROVIDER, allowed=ALLOWED_HOSTS, params=params, timeout=20, retries=1)


def parse(resp: dict) -> list[dict]:
    """Returns one dict per depth with theta values (m3/m3) for each requested statistic."""
    layers = {}
    for lay in resp.get("properties", {}).get("layers", []):
        name = lay.get("name")
        um = lay.get("unit_measure", {})
        if name.startswith("wv") and (um.get("d_factor") != 10 or "10-2 cm³/cm³" not in um.get("target_units", "")):
            raise InputError("soil_units_changed", f"unexpected SoilGrids units for {name}")
        if name == "cfvo" and (um.get("d_factor") != 10 or um.get("mapped_units") != "cm³/dm³"):
            raise InputError("soil_units_changed", "unexpected SoilGrids units for cfvo")
        for dep in lay.get("depths", []):
            rng = dep["range"]
            key = (rng["top_depth"], rng["bottom_depth"])
            row = layers.setdefault(key, {"top_m": rng["top_depth"] / 100, "bottom_m": rng["bottom_depth"] / 100})
            for stat, v in dep.get("values", {}).items():
                row.setdefault(name, {})[stat] = None if v is None else v / 1000.0
    return [layers[k] for k in sorted(layers)]


def to_layers(rows: list[dict], *, fc_property: str = "wv0033", stat: str = "mean", whole_soil: bool = True) -> list[SoilLayer]:
    out = []
    for r in rows:
        fc = (r.get(fc_property) or {}).get(stat)
        wp = (r.get("wv1500") or {}).get(stat)
        if fc is None or wp is None:
            raise InputError("soil_missing", f"SoilGrids has no {fc_property}/wv1500 at {r['top_m']}-{r['bottom_m']} m")
        if whole_soil:
            cf = (r.get("cfvo") or {}).get("mean") or 0.0
            fc, wp = fc * (1 - cf), wp * (1 - cf)
        out.append(SoilLayer(r["top_m"], r["bottom_m"], fc, wp))
    return out
