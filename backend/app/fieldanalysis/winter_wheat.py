"""Winter wheat growth stages from daily mean temperature and day length (EXPERIMENTAL).

Off unless the server sets ``DALA_EXPERIMENTAL_WINTER_WHEAT=1`` and the request supplies ``winterWheat``.
Pure functions; no network, no clock. Equations, units, sources and limits: docs/MATHEMATICS.md section 15.7a.

Development stage DVS: -0.1 at sowing, 0 at emergence, 1 at flowering, 2 at maturity.

Sources:
  [R] Rezaei et al. 2018, Scientific Reports 8:4891 (doi 10.1038/s41598-018-23101-2): temperature, day-length
      and vernalisation responses and the emergence-to-flowering sums of German winter wheat.
  [A] APSIM-Wheat Module 7.5 R3008 (Zheng et al.): sowing-to-emergence sum, temperature response, civil twilight.
  [B] Boons-Prins et al. 1993 (edepot.wur.nl/308997): flowering-to-maturity sums of European winter wheat.
  [V] van Bussel et al. 2015: upper vernalisation requirement (70 days, one fifth of it as base).
  [E] ETCCDI growing season length: spans of six days with daily mean temperature above or below 5 C.
  [F] FAO-56 chapters 6 and 8, Tables 11, 12 and 22, Annex 8.

No parameter was fitted to a Kyrgyz variety or field. The published range is carried as three parameter
sets, so a caller can show how much the stage depends on that choice.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

from .crops import CropParams
from .fao56 import InputError, solar_declination

CROP_KEY = "winter_wheat"

CROP = CropParams(
    key=CROP_KEY,
    label="Winter wheat (experimental)",
    kc_ini=0.40,  # Table 12, Winter Wheat with frozen soils (0.7 with non-frozen soils)
    kc_mid=1.15,
    kc_end=0.25,  # Table 12, 0.25-0.4; 0.4 for hand-harvested crops (footnote 10)
    height_m=1.0,
    l_ini=160, l_dev=75, l_mid=75, l_late=25,  # Table 11, October, Idaho. Reference only: stages come from DVS
    p_table=0.55,  # Table 22
    zr_max_range_m=(1.5, 1.8),  # Table 22
    zr_min_m=0.15,
    sources=("FAO-56 Table 11", "FAO-56 Table 12", "FAO-56 Table 22", "Rezaei et al. 2018", "APSIM-Wheat 7.5",
             "Boons-Prins et al. 1993", "van Bussel et al. 2015", "ETCCDI growing season length"),
    notes=("Experimental: parameters come from European and Australian work, none from Kyrgyz varieties or fields.",
           "Kc_end 0.25 assumes machine harvest; 0.4 for hand harvest."),
)

# [A] germination 1 degC d, shoot lag 40 degC d, 1.5 degC d per mm of sowing depth
GERMINATION_TT, SHOOT_LAG_TT, SHOOT_RATE_TT_PER_MM = 1.0, 40.0, 1.5
DEFAULT_SOWING_DEPTH_MM = 50.0  # assumption, not from a source; 10 mm changes emergence by 15 degC d
MID_SHARE = 75.0 / (75.0 + 25.0)  # [F] Table 11, October, Idaho: mid / (mid + late); a share of days used as a share of heat
SPAN_DAYS = 6  # [E]
SPAN_T_C = 5.0  # [E]
SOWING_MONTHS = (8, 9, 10, 11, 12)
T_RANGE_C = (-60.0, 50.0)
MAX_DAYS = 420
RETURN_MAX_DVS = 0.5  # DALA's choice, no source: half way from emergence to flowering
SECOND_WINTER_FROM = (8, 1)  # DALA's choice, no source: a six-day cold run from this day of the harvest year ends an unripe crop
# Input check only, not a prediction: the early set never flowers before 25 April (Osh, ERA5,
# sown 1 October 2014-2023); sown in August it can be mid April (Batken).
EARLIEST_FLOWERING = (4, 1)


@dataclass(frozen=True)
class ParameterSet:
    key: str
    tsum_flowering: float  # degC d (temperature x day length x vernalisation), emergence to flowering [R]
    tsum_maturity: float  # degC d above 0 C, flowering to maturity [B]
    vern_base_d: float  # vernalisation days below which development stops
    vern_sat_d: float  # vernalisation days for full development rate
    sun_angle_deg: float  # sun elevation that starts and ends the day


# [R] reports 554-768 degC d over varieties and two seasons; "central" is the middle of that range, not a variety.
# [R] does not say which day length it used: civil twilight (-6 deg, as [A]) or sunrise to sunset (-0.833 deg).
PARAMETER_SETS: dict[str, ParameterSet] = {
    "central": ParameterSet("central", 661.0, 1000.0, 0.0, 30.0, -6.0),
    "early": ParameterSet("early", 554.0, 950.0, 0.0, 30.0, -6.0),
    "late": ParameterSet("late", 768.0, 1000.0, 14.0, 70.0, -0.833),  # [V] for vernalisation
}


@dataclass
class WinterWheatInput:
    latitude: float
    temperature: dict[str, float | None]  # daily mean air temperature (C) by local date, sowing .. projection end
    flowering_date: str | None = None  # flowering seen in the field; replaces the prediction
    sowing_depth_mm: float = DEFAULT_SOWING_DEPTH_MM
    parameter_set: str = "central"


# ----------------------------------------------------------------- response functions

def effective_temperature(t_c: float) -> float:
    """[R] degC d per day before flowering: 0 at 1 C, rising to 31 at 32 C, falling to 0 at 40 C."""
    if t_c <= 1.0 or t_c >= 40.0:
        return 0.0
    return t_c - 1.0 if t_c <= 32.0 else 31.0 * (40.0 - t_c) / 8.0


def emergence_temperature(t_c: float) -> float:
    """[A] degC d per day from sowing to emergence: 0 at 0 C, 26 at 26 C, 0 at 34 C."""
    if t_c <= 0.0 or t_c >= 34.0:
        return 0.0
    return t_c if t_c <= 26.0 else 26.0 * (34.0 - t_c) / 8.0


def ripening_temperature(t_c: float) -> float:
    """[B] degC d per day from flowering to maturity: daily mean above 0 C, constant above 30 C."""
    return min(max(t_c, 0.0), 30.0)


def vernalisation_rate(t_c: float) -> float:
    """[R] vernalisation days gained per day: 0 at -4 C, 1 from 4 to 10 C, 0 at 17 C, linear between."""
    if t_c <= -4.0 or t_c >= 17.0:
        return 0.0
    if t_c < 4.0:
        return (t_c + 4.0) / 8.0
    return 1.0 if t_c <= 10.0 else (17.0 - t_c) / 7.0


def day_length_h(latitude: float, day: dt.date, sun_angle_deg: float) -> float:
    """Hours with the sun above ``sun_angle_deg`` (declination: FAO-56 eq. 24)."""
    phi = math.radians(latitude)
    dec = solar_declination(day.timetuple().tm_yday)
    c = (math.sin(math.radians(sun_angle_deg)) - math.sin(phi) * math.sin(dec)) / (math.cos(phi) * math.cos(dec))
    return 24.0 / math.pi * math.acos(min(max(c, -1.0), 1.0))


def photoperiod_factor(hours: float) -> float:
    """[R] 0 at 7 h, 1 at 17 h, linear between."""
    return min(max((hours - 7.0) / 10.0, 0.0), 1.0)


def vernalisation_factor(days: float, ps: ParameterSet) -> float:
    return min(max((days - ps.vern_base_d) / (ps.vern_sat_d - ps.vern_base_d), 0.0), 1.0)


# ----------------------------------------------------------------- development

@dataclass
class DayStage:
    dvs_start: float
    dvs_end: float
    vern_end: float


@dataclass
class Development:
    days: dict[dt.date, DayStage] = field(default_factory=dict)
    emergence: dt.date | None = None
    vernalised: dt.date | None = None
    flowering: dt.date | None = None
    maturity: dt.date | None = None


def develop(sowing: dt.date, last: dt.date, w: WinterWheatInput, ps: ParameterSet, observed_flowering: dt.date | None) -> Development:
    """Daily DVS from sowing (or from an observed flowering date) to ``last``, maturity, or the first day
    without a temperature. Factors use the vernalisation reached at the start of the day; heat beyond a
    stage's end is not carried into the next stage (the WOFOST convention, at most one day)."""
    out = Development()
    tt_emergence = GERMINATION_TT + SHOOT_LAG_TT + SHOOT_RATE_TT_PER_MM * w.sowing_depth_mm
    dvs, vern, day = -0.1, 0.0, sowing
    if observed_flowering is not None:
        dvs, day = 1.0, observed_flowering + dt.timedelta(days=1)
        out.flowering = observed_flowering
        out.days[observed_flowering] = DayStage(1.0, 1.0, math.nan)
    while day <= last and out.maturity is None:
        t = w.temperature.get(day.isoformat())
        if t is None:
            break
        start = dvs
        if out.emergence is None and out.flowering is None:
            dvs += 0.1 * emergence_temperature(t) / tt_emergence
            if dvs >= -1e-12:
                dvs, out.emergence = 0.0, day
        elif out.flowering is None:
            f = photoperiod_factor(day_length_h(w.latitude, day, ps.sun_angle_deg)) * vernalisation_factor(vern, ps)
            dvs += effective_temperature(t) * f / ps.tsum_flowering
            if out.vernalised is None:
                vern += vernalisation_rate(t)
                if vern >= ps.vern_sat_d:
                    out.vernalised = day
            if dvs >= 1.0:
                dvs, out.flowering = 1.0, day
        else:
            dvs += ripening_temperature(t) / ps.tsum_maturity
            if dvs >= 2.0:
                dvs, out.maturity = 2.0, day
        out.days[day] = DayStage(start, dvs, vern)
        day += dt.timedelta(days=1)
    return out


def first_span(temperature: dict[str, float | None], start: dt.date, end: dt.date, *, above: bool) -> dt.date | None:
    """[E] First day of the first run of six days with daily mean above (or below) 5 C, wholly inside start..end."""
    run = 0
    day = start
    while day <= end:
        t = temperature.get(day.isoformat())
        ok = t is not None and (t > SPAN_T_C if above else t < SPAN_T_C)
        run = run + 1 if ok else 0
        if run == SPAN_DAYS:
            return day - dt.timedelta(days=SPAN_DAYS - 1)
        day += dt.timedelta(days=1)
    return None


def _winter(temperature: dict[str, float | None], sowing: dt.date, new_year: dt.date, end: dt.date,
            dev: Development) -> tuple[dt.date | None, dt.date | None, dt.date | None]:
    """(start of the latest winter rest, first spring growth, current spring growth) as known at the end of ``end``.
    [E] takes the first warm span from 1 January whatever comes after, which let the soil balance run through a hard
    freeze after a few mild days. Here a later cold span returns the crop to its winter rest, but only while DVS is
    below RETURN_MAX_DVS: a cold week shortly before flowering is not a new winter (REVIEW_HANDOFF WW1, C, P3, P4, Q1)."""
    dormancy = first_span(temperature, sowing, end, above=False)
    first = regrowth = first_span(temperature, new_year, end, above=True)
    while regrowth is not None:
        cold = first_span(temperature, regrowth, end, above=False)
        if cold is None or cold not in dev.days or dev.days[cold].dvs_start >= RETURN_MAX_DVS:
            break
        dormancy, regrowth = cold, first_span(temperature, cold, end, above=True)
    if dormancy is not None and regrowth is not None and dormancy >= regrowth:
        dormancy = None  # only a cold week late in spring: the crop never had a winter rest
    return dormancy, first, regrowth


def _second_winter(temperature: dict[str, float | None], sowing: dt.date, yesterday: dt.date, maturity: dt.date | None) -> dt.date | None:
    """First day of a six-day cold run that finds the crop still unripe after the summer, or None."""
    cold = first_span(temperature, dt.date(sowing.year + 1, *SECOND_WINTER_FROM), yesterday, above=False)
    if cold is None or (maturity is not None and maturity < cold + dt.timedelta(days=SPAN_DAYS)):
        return None  # ripe before the run was known: the reason given on those days stays
    return cold


# ----------------------------------------------------------------- season model used by the planner

@dataclass
class Season:
    """Stages for one sowing. Dormancy and regrowth use complete past days only, so a forecast cannot
    move them. ``development`` is the chosen parameter set; ``alternatives`` holds all three."""
    sowing: dt.date
    dormancy: dt.date | None
    regrowth: dt.date | None
    observed_flowering: dt.date | None
    parameter_set: str
    alternatives: dict[str, Development]
    second_winter: dt.date | None = None  # the crop did not ripen before this cold run
    first_regrowth: dt.date | None = None  # differs from ``regrowth`` after a return to the winter rest
    temperature: dict[str, float | None] = field(default_factory=dict)  # keys normalised to YYYY-MM-DD

    @property
    def development(self) -> Development:
        return self.alternatives[self.parameter_set]

    @property
    def growth_start(self) -> dt.date | None:
        """First day of the crop-development stage: spring regrowth, or emergence if that is later."""
        em = self.development.emergence
        if self.regrowth is None or em is None:
            return None
        return max(self.regrowth, em)

    @property
    def is_dormant(self) -> bool:
        return self.dormancy is not None and self.regrowth is None and self.observed_flowering is None

    @property
    def balance_start(self) -> dt.date:
        """Earliest day whose soil water can be followed to today without crossing the winter."""
        if self.observed_flowering is not None:
            return self.observed_flowering
        # Without a winter rest nothing interrupts the balance: it can start at sowing.
        return self.regrowth if self.regrowth is not None and self.dormancy is not None else self.sowing

    def stage(self, day: dt.date, kc_mid: float, kc_end: float, development: Development | None = None) -> tuple[str, float]:
        dev = development or self.development
        s = dev.days.get(day)
        if s is None:
            return "out_of_season", math.nan
        x = s.dvs_end
        if dev.flowering is None or day < dev.flowering:
            # Kc counts from the first spring growth, so it never drops after a return to the winter rest.
            begin = None if self.regrowth is None or dev.emergence is None else max(self.first_regrowth or self.regrowth, dev.emergence)
            if begin is None or day < begin or begin not in dev.days:
                return "initial", CROP.kc_ini
            x0 = dev.days[begin].dvs_start if begin != dev.emergence else 0.0
            if x0 >= 1.0:
                return "mid", kc_mid
            return "development", CROP.kc_ini + (x - x0) / (1.0 - x0) * (kc_mid - CROP.kc_ini)
        ripe = x - 1.0
        if ripe <= MID_SHARE:
            return "mid", kc_mid
        return "late", kc_mid + (ripe - MID_SHARE) / (1.0 - MID_SHARE) * (kc_end - kc_mid)

    def root_depth(self, day: dt.date, zr_max: float | None) -> float:
        """Roots grow with DVS from the FAO-56 starting depth at emergence to Zr_max at flowering ([F] Annex 8,
        eq. 8-3 with DVS in place of days)."""
        zmax = CROP.zr_max_m if zr_max is None else zr_max
        dev = self.development
        s = dev.days.get(day)
        if s is not None:
            x = s.dvs_start
        else:  # no temperature on this day: its start is the end of the last known day, not a seedling
            before = [d for d in dev.days if d < day]
            x = dev.days[max(before)].dvs_end if before else 0.0
        return CROP.zr_min_m + (zmax - CROP.zr_min_m) * min(max(x, 0.0), 1.0)

    def to_dict(self, today: dt.date) -> dict:
        def iso(d: dt.date | None) -> str | None:
            return d.isoformat() if d else None

        sets = {}
        for name, dev in self.alternatives.items():
            s = dev.days.get(today)
            stage, kc = self.stage(today, CROP.kc_mid, CROP.kc_end, dev)
            sets[name] = {
                "emergence": iso(dev.emergence), "vernalised": iso(dev.vernalised), "flowering": iso(dev.flowering),
                "maturity": iso(dev.maturity), "dvsToday": s.dvs_end if s else None, "stageToday": stage,
                "kcTableToday": kc if math.isfinite(kc) else None,
            }
        return {
            "experimental": True, "parameterSet": self.parameter_set, "dormancyStart": iso(self.dormancy),
            "regrowthStart": iso(self.regrowth), "secondWinterStart": iso(self.second_winter), "observedFlowering": iso(self.observed_flowering), "sets": sets,
            "note": "Stages are estimated from temperature with parameters published for other regions. No parameter was "
                    "fitted to Kyrgyz varieties. The early and late sets show the published range, not a probability.",
        }


def _parse(s: str | None, what: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(s))
    except (TypeError, ValueError):
        raise InputError("invalid_date", f"{what} '{s}' is not a valid YYYY-MM-DD date") from None


def build_season(w: WinterWheatInput, sowing: dt.date, today: dt.date, last: dt.date) -> Season:
    """Validate the inputs and compute the season up to ``last`` (the end of the projection)."""
    if w.parameter_set not in PARAMETER_SETS:
        raise InputError("parameter_set", f"unknown parameter set '{w.parameter_set}'")
    if not (math.isfinite(w.latitude) and 30.0 <= w.latitude <= 60.0):
        raise InputError("latitude", "latitude must be 30..60 degrees north")
    if not (math.isfinite(w.sowing_depth_mm) and 10.0 <= w.sowing_depth_mm <= 120.0):
        raise InputError("sowing_depth", "sowing depth must be 10..120 mm")
    if sowing.month not in SOWING_MONTHS:
        raise InputError("winter_wheat_sowing_date", "winter wheat must be sown between August and December; choose spring wheat for a spring sowing")
    if (last - sowing).days > MAX_DAYS:
        raise InputError("winter_wheat_sowing_date", f"sowing on {sowing} is more than one season before the projection")
    temperature: dict[str, float | None] = {}
    for k, v in w.temperature.items():
        d = _parse(k, "temperature date")
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                              or not T_RANGE_C[0] <= v <= T_RANGE_C[1]):
            raise InputError("temperature_range", f"mean temperature on {d} must be {T_RANGE_C[0]:.0f}..{T_RANGE_C[1]:.0f} C")
        if d.isoformat() in temperature:
            raise InputError("duplicate_date", f"temperature has two rows for {d}")
        temperature[d.isoformat()] = v
    w = WinterWheatInput(w.latitude, temperature, w.flowering_date, w.sowing_depth_mm, w.parameter_set)
    new_year = dt.date(sowing.year + 1, 1, 1)
    seen = None
    if w.flowering_date is not None:
        seen = _parse(w.flowering_date, "flowering date")
        if seen > today:
            raise InputError("flowering_date", f"flowering was recorded on {seen}, after today {today}")
        if seen < dt.date(sowing.year + 1, *EARLIEST_FLOWERING):
            raise InputError("flowering_date", f"flowering on {seen} is too early for winter wheat sown on {sowing}; check the date")
    # Every complete day since the anchor is needed: a missing day is never read as zero heat.
    day = sowing if seen is None else seen + dt.timedelta(days=1)
    while day < today:
        if temperature.get(day.isoformat()) is None:
            raise InputError("temperature_history_incomplete",
                             f"daily mean temperature is missing on {day}; it is needed for every day from {'sowing' if seen is None else 'flowering'} to yesterday")
        day += dt.timedelta(days=1)
    yesterday = today - dt.timedelta(days=1)
    alternatives = {k: develop(sowing, last, w, ps, seen) for k, ps in PARAMETER_SETS.items()}
    if seen is not None:
        given = [temperature.get((sowing + dt.timedelta(days=i)).isoformat()) for i in range((seen - sowing).days + 1)]
        if None not in given and first_span(temperature, new_year, seen, above=True) is None:
            raise InputError("flowering_date", f"flowering on {seen} does not fit the temperatures supplied: spring growth had not started; check the date")
        return Season(sowing, None, None, seen, w.parameter_set, alternatives,
                      _second_winter(temperature, sowing, yesterday, alternatives[w.parameter_set].maturity), None, temperature)
    flowering = alternatives[w.parameter_set].flowering
    dormancy, first, regrowth = _winter(temperature, sowing, new_year, min(yesterday, flowering or yesterday), alternatives[w.parameter_set])
    if flowering is not None and flowering < today and regrowth is None:
        if first is None:
            raise InputError("winter_wheat_no_winter", "the temperatures supplied bring flowering before any spring growth; winter wheat stages do not apply")
        regrowth = flowering  # no six warm days in a row since the last cold run, but the crop has flowered
    second = _second_winter(temperature, sowing, yesterday, alternatives[w.parameter_set].maturity)
    return Season(sowing, dormancy, regrowth, None, w.parameter_set, alternatives, second, first, temperature)
