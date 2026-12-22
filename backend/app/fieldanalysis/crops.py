"""Single crop coefficient (Kc) curves, depletion fractions and rooting depths (FAO-56).

Every number below is copied from FAO-56 and cited by table. Values are global defaults for
sub-humid climates (RHmin ~45 %, u2 ~2 m/s) and are PROVISIONAL for Kyrgyzstan: stage lengths in
particular vary with cultivar, planting date, altitude and season and must be replaced by local
observations when available (the grower can override the stage).

Sources (read 2026-12-18 from https://www.fao.org/4/x0490e/):
  Table 11 (stage lengths), Table 12 (Kc_ini, Kc_mid, Kc_end, h), Table 22 (Zr max, p),
  eq. 62 (Kc_mid climate adjustment), eq. 65 (Kc_end adjustment), Figure 25/eq. 66 (curve).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .fao56 import InputError


@dataclass(frozen=True)
class CropParams:
    key: str
    label: str
    kc_ini: float
    kc_mid: float
    kc_end: float
    height_m: float
    l_ini: int
    l_dev: int
    l_mid: int
    l_late: int
    p_table: float
    zr_max_range_m: tuple[float, float]
    zr_min_m: float
    sources: tuple[str, ...]
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def season_days(self) -> int:
        return self.l_ini + self.l_dev + self.l_mid + self.l_late

    @property
    def zr_max_m(self) -> float:
        """Midpoint of the Table 22 range. Shallow or stony soils limit it further."""
        return sum(self.zr_max_range_m) / 2.0


CROPS: dict[str, CropParams] = {
    "maize": CropParams(
        key="maize",
        label="Maize, field (grain)",
        kc_ini=0.30,  # Table 12, group i. Cereals, Kc_ini
        kc_mid=1.20,  # Table 12, Maize field (grain)
        kc_end=0.35,  # Table 12, 0.60-0.35; 0.35 = harvest after field drying (footnote 11)
        height_m=2.0,
        l_ini=30, l_dev=40, l_mid=50, l_late=30,  # Table 11, Maize (grain), April, Spain (spr, sum.); Calif.
        p_table=0.55,  # Table 22
        zr_max_range_m=(1.0, 1.7),  # Table 22
        zr_min_m=0.15,
        sources=("FAO-56 Table 11", "FAO-56 Table 12", "FAO-56 Table 22"),
        notes=("Kc_end 0.35 assumes grain dries in the field; use 0.60 for harvest at high grain moisture.",),
    ),
    "potato": CropParams(
        key="potato",
        label="Potato",
        kc_ini=0.50,  # Table 12, group d. Roots and tubers
        kc_mid=1.15,
        kc_end=0.75,  # Table 12; ~0.40 for long-season potatoes with vine kill (footnote 4)
        height_m=0.6,
        l_ini=25, l_dev=30, l_mid=45, l_late=30,  # Table 11, Potato, May, Continental climate
        p_table=0.35,
        zr_max_range_m=(0.4, 0.6),
        zr_min_m=0.15,
        sources=("FAO-56 Table 11", "FAO-56 Table 12", "FAO-56 Table 22"),
    ),
    "spring_wheat": CropParams(
        key="spring_wheat",
        label="Spring wheat",
        kc_ini=0.30,  # Table 12, group i. Cereals
        kc_mid=1.15,
        kc_end=0.25,  # Table 12, 0.25-0.4; 0.4 for hand-harvested crops (footnote 10)
        height_m=1.0,
        l_ini=20, l_dev=25, l_mid=60, l_late=30,  # Table 11, Wheat, March/Apr, 35-45 deg latitude
        p_table=0.55,
        zr_max_range_m=(1.0, 1.5),
        zr_min_m=0.15,
        sources=("FAO-56 Table 11", "FAO-56 Table 12", "FAO-56 Table 22"),
        notes=("Kc_end 0.25 assumes machine harvest; 0.4 for hand harvest.",),
    ),
}

# Selections that look similar but need a different model. Returned as explicit reasons.
UNSUPPORTED: dict[str, str] = {
    "winter_wheat": "Winter wheat needs stages from temperature. That model is experimental: the server must enable it and the request must include winterWheat.",
    "rice": "Flooded rice needs a ponded-water balance, not the root-zone model.",
    "alfalfa": "Alfalfa needs individual cutting cycles (FAO-56 Figure 35).",
    "orchard": "Orchards need cover-crop and canopy-fraction models.",
    "greenhouse": "Greenhouses are not exposed to outdoor ET0.",
    "pasture": "Grazed pasture needs a grazing model.",
    "other": "No crop parameters are available for this selection.",
}

STAGES = ("initial", "development", "mid", "late")


def get_crop(key: str) -> CropParams:
    if key in CROPS:
        return CROPS[key]
    raise InputError("unsupported_crop", UNSUPPORTED.get(key, f"Unknown crop '{key}'."))


def adjust_kc_mid(kc_mid_tab: float, u2_mean: float, rhmin_mean: float, h_m: float) -> tuple[float, list[str]]:
    """Eq. 62. Inputs are clamped into the stated validity ranges (1 <= u2 <= 6 m/s,
    20 <= RHmin <= 80 %, 0.1 <= h <= 10 m); clamping is reported."""
    flags = []
    u = min(max(u2_mean, 1.0), 6.0)
    rh = min(max(rhmin_mean, 20.0), 80.0)
    h = min(max(h_m, 0.1), 10.0)
    if (u, rh, h) != (u2_mean, rhmin_mean, h_m):
        flags.append("kc_climate_inputs_clamped_to_valid_range")
    return kc_mid_tab + (0.04 * (u - 2.0) - 0.004 * (rh - 45.0)) * (h / 3.0) ** 0.3, flags


def adjust_kc_end(kc_end_tab: float, u2_mean: float, rhmin_mean: float, h_m: float) -> tuple[float, list[str]]:
    """Eq. 65, applied only when Kc_end >= 0.45 (FAO-56: no adjustment below 0.45)."""
    if kc_end_tab < 0.45:
        return kc_end_tab, []
    return adjust_kc_mid(kc_end_tab, u2_mean, rhmin_mean, h_m)


@dataclass
class KcPoint:
    day_after_planting: int
    stage: str
    kc: float
    zr_m: float
    in_season: bool


def kc_curve(crop: CropParams, dap: int, kc_mid: float | None = None, kc_end: float | None = None) -> tuple[str, float]:
    """Piecewise-linear Kc (FAO-56 Figure 25, eq. 66). ``dap`` = days after planting (0 = planting day)."""
    mid = crop.kc_mid if kc_mid is None else kc_mid
    end = crop.kc_end if kc_end is None else kc_end
    a = crop.l_ini
    b = a + crop.l_dev
    c = b + crop.l_mid
    d = c + crop.l_late
    if dap < 0 or dap >= d:
        return "out_of_season", math.nan
    if dap < a:
        return "initial", crop.kc_ini
    if dap < b:
        return "development", crop.kc_ini + (dap - a + 1) / crop.l_dev * (mid - crop.kc_ini)
    if dap < c:
        return "mid", mid
    return "late", mid + (dap - c + 1) / crop.l_late * (end - mid)


def root_depth(crop: CropParams, dap: int, zr_max: float | None = None) -> float:
    """Linear root growth from Zr_min at planting to Zr_max at the end of development
    (simplification of FAO-56 Annex 8 eq. 8-1; provisional)."""
    zmax = crop.zr_max_m if zr_max is None else zr_max
    full = crop.l_ini + crop.l_dev
    if dap <= 0:
        return crop.zr_min_m
    if dap >= full:
        return zmax
    return crop.zr_min_m + (zmax - crop.zr_min_m) * dap / full


def stage_offset(crop: CropParams, stage: str) -> int:
    """Day after planting at the middle of a named stage (used for a grower's stage override)."""
    starts = {
        "initial": 0,
        "development": crop.l_ini,
        "mid": crop.l_ini + crop.l_dev,
        "late": crop.l_ini + crop.l_dev + crop.l_mid,
    }
    lengths = {"initial": crop.l_ini, "development": crop.l_dev, "mid": crop.l_mid, "late": crop.l_late}
    if stage not in starts:
        raise InputError("stage", f"unknown stage '{stage}'")
    return starts[stage] + lengths[stage] // 2


def adjusted_p(p_table: float, etc_mm: float) -> float:
    """Table 22 footnote: p = p_table + 0.04 (5 - ETc), clamped to 0.1..0.8; ETc unstressed, mm/day."""
    return min(max(p_table + 0.04 * (5.0 - etc_mm), 0.1), 0.8)
