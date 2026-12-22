"""Field analysis endpoints (Phases 2-4). See docs/API_REFERENCE.md section 6.1.

All routes are POST so coordinates never appear in URLs or access logs. Bodies are capped,
validated and never logged or stored. Responses carry ``Cache-Control: no-store``.
"""

from __future__ import annotations

import logging
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from app.fieldanalysis import ENGINE_VERSION, planner, selfcheck, service, winter_wheat
from app.fieldanalysis.fao56 import InputError
from app.fieldanalysis.providers.http import ProviderError
from app.fieldanalysis.ranges import SoilMapLayer, ranges_or_reason, unavailable
from app.fieldanalysis.waterbalance import SoilLayer
from app.core.limits import MAX_BODY_BYTES, Busy, Gate, Left

router = APIRouter(prefix="/fields/analysis", tags=["field-analysis"])
log = logging.getLogger("kg-api.fields")
MAX_DAILY_RECORDS = 4000  # rain readings or waterings in one request, one entry per date (over ten years)
MAX_SCHEDULE_EVENTS = 60
NO_STORE = {"Cache-Control": "no-store"}

# Work admitted at the same time, per kind, so slow providers leave worker threads for other pages. SATELLITE.running equals the service's own limit on heavy analyses.
SATELLITE = Gate("satellite", running=2, waiting=8, wait_s=60)  # the page gives up after 90 s
LOOKUPS = Gate("lookups", running=12, waiting=24)
BALANCES = Gate("balances", running=4, waiting=24)
RANGES = Gate("ranges", running=1, waiting=24, wait_s=5)  # one at a time for its memory; refused: the balance goes out without a range
GATES = (SATELLITE, LOOKUPS, BALANCES, RANGES)
RETRY_AFTER_S = 15


class Polygon(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["Polygon"]
    # fail_fast: one unreadable point refuses the boundary, without an error for each of the others.
    coordinates: list[Annotated[list[list[float]], Field(fail_fast=True)]] = Field(max_length=1)


class ObservationsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_: Literal["dala.analysis.request.v1"] = Field("dala.analysis.request.v1", alias="schema")
    boundary: Polygon
    from_: str = Field(alias="from")
    to: str
    maxScenes: int = Field(6, ge=1, le=service.MAX_SCENES)
    layers: bool = True


class HistoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    boundary: Polygon
    from_: str = Field(alias="from")
    to: str
    yearsBack: int = Field(3, ge=1, le=service.MAX_HISTORY_YEARS)
    scenesPerSeason: int = Field(2, ge=1, le=3)


class PointRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: float = Field(ge=36, le=46)
    lon: float = Field(ge=66, le=82)
    pastDays: int = Field(45, ge=0, le=92)
    forecastDays: int = Field(7, ge=1, le=16)
    fieldElevationM: float | None = Field(None, ge=-500, le=8000)


Fraction = Annotated[float, Field(ge=0, le=1)]
Triple = Annotated[list[Fraction], Field(min_length=3, max_length=3)]  # a list, not a tuple: saved forecast files are checked in strict mode


class SoilMapLayerIn(BaseModel):
    """Low, middle and high map value (SoilGrids Q0.05, mean, Q0.95): fine-earth theta and stone fraction."""
    model_config = ConfigDict(extra="forbid")
    topM: float = Field(ge=0, lt=5)
    bottomM: float = Field(gt=0, le=5)
    fc: Triple
    wp: Triple
    stones: Triple


class RangesIn(BaseModel):
    """Asks for the ranges block. ``soilMap`` null: the soil values are the grower's own."""
    model_config = ConfigDict(extra="forbid")
    soilMap: list[SoilMapLayerIn] | None = Field(None, min_length=1, max_length=12)


class SoilRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: float = Field(ge=36, le=46)
    lon: float = Field(ge=66, le=82)


class LayerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topM: float = Field(ge=0, le=5)
    bottomM: float = Field(gt=0, le=5)
    thetaFc: float = Field(gt=0, le=1)
    thetaWp: float = Field(ge=0, lt=1)


class DayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: str
    kind: str = "model_past"
    et0: float | None = Field(None, ge=0, le=20)
    rain: float | None = Field(None, ge=0, le=500)
    snowWe: float = Field(0.0, ge=0, le=500)
    u2: float | None = Field(None, ge=0, le=60)
    rhMin: float | None = Field(None, ge=0, le=100)


class TemperatureIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: str
    tMean: float | None = Field(ge=winter_wheat.T_RANGE_C[0], le=winter_wheat.T_RANGE_C[1])


class WinterWheatIn(BaseModel):
    """Experimental. Latitude only (day length); one decimal is enough, so no field position is needed."""
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=36, le=46)
    temperature: list[TemperatureIn] = Field(max_length=winter_wheat.MAX_DAYS + 1)
    floweringDate: str | None = None
    sowingDepthMm: float = Field(winter_wheat.DEFAULT_SOWING_DEPTH_MM, ge=10, le=120)


class WaterBalanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    crop: str
    plantingDate: str
    today: str
    weather: list[DayIn] = Field(max_length=200)
    layers: list[LayerIn] = Field(min_length=1, max_length=10)
    areaHa: float = Field(gt=0, le=500)
    initialKind: Literal["depletion", "theta", "unknown"] = "unknown"
    initialDate: str | None = None
    initialDepletionMm: float | None = Field(None, ge=0, le=2000)
    initialTheta: list[float] | None = None
    efficiency: float | None = Field(None, gt=0, le=1)
    flowLps: float | None = Field(None, gt=0, le=10000)
    rainFed: bool = False
    runoffFraction: float = Field(0.0, ge=0, lt=1)
    capillaryRiseMm: float = Field(0.0, ge=0, le=10)
    rootDepthMaxM: float | None = Field(None, gt=0.05, le=3)
    stageOverride: Literal["initial", "development", "mid", "late"] | None = None
    kcClimateAdjust: bool = True
    userRain: dict[str, float] = Field(default_factory=dict, max_length=MAX_DAILY_RECORDS)
    irrigationLog: dict[str, float] = Field(default_factory=dict, max_length=MAX_DAILY_RECORDS)
    schedules: dict[str, Annotated[dict[str, float], Field(max_length=MAX_SCHEDULE_EVENTS)]] = Field(default_factory=dict, max_length=5)
    refillTargetFractionOfRaw: float | None = Field(0.0, ge=0, le=1)
    maxNetPerEventMm: float | None = Field(None, gt=0, le=300)
    rotationDates: list[str] = Field(default_factory=list, max_length=60)
    sensitivity: bool = True
    ranges: RangesIn | None = None
    experimentalOptimizer: bool = False
    optimizerStepMm: float = Field(5.0, ge=1, le=50)
    winterWheat: WinterWheatIn | None = None


def _err(status: int, code: str, message: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": {"code": code, "message": message, **extra}}, headers=NO_STORE)


async def _client_left(request: Request) -> None:
    while (await request.receive())["type"] != "http.disconnect":
        pass


async def _run(request: Request, gate: Gate, fn, then=None):
    """Run blocking work (provider I/O, raster reads, planning) in the thread pool, so a slow request cannot
    stall the event loop, and behind ``gate``, so many of them cannot take every thread. ``then``
    gets the result once the place is free again."""
    try:
        async with gate.hold(lambda: _client_left(request)):
            data = await run_in_threadpool(fn)
        if then is not None:
            data = await then(data)
    except Left:
        return Response(status_code=499)  # nobody receives this
    except Busy:
        r = _err(503, "busy", "analysis capacity is busy; retry shortly", provider="dala")
        r.headers["Retry-After"] = str(RETRY_AFTER_S)
        return r
    except InputError as e:
        return _err(422, e.code, str(e))
    except ProviderError as e:
        log.warning("provider failure: %s %s", e.provider, e.code)  # no request data in logs
        return _err(503, e.code, f"{e.provider} unavailable", provider=e.provider)
    return JSONResponse(content=data, headers=NO_STORE)


@router.post("/observations")
async def observations(body: ObservationsRequest, request: Request):
    return await _run(request, SATELLITE, lambda: service.observations(body.boundary.model_dump(), body.from_, body.to, body.maxScenes, with_layers=body.layers))


@router.post("/history")
async def history(body: HistoryRequest, request: Request):
    return await _run(request, SATELLITE, lambda: service.field_history(body.boundary.model_dump(), body.from_, body.to, body.yearsBack, body.scenesPerSeason))


@router.post("/weather")
async def weather(body: PointRequest, request: Request):
    return await _run(request, LOOKUPS, lambda: service.weather_summary(body.lat, body.lon, body.pastDays, body.forecastDays, field_elevation_m=body.fieldElevationM))


@router.post("/soil")
async def soil(body: SoilRequest, request: Request):
    return await _run(request, LOOKUPS, lambda: service.soil_prior(body.lat, body.lon))


def to_plan_request(b: WaterBalanceRequest) -> planner.PlanRequest:
    return planner.PlanRequest(
        crop=b.crop, planting_date=b.plantingDate, today=b.today,
        weather=[planner.WeatherInput(d.date, d.kind, d.et0, d.rain, d.snowWe, d.u2, d.rhMin) for d in b.weather],
        layers=[SoilLayer(l.topM, l.bottomM, l.thetaFc, l.thetaWp) for l in b.layers],
        area_ha=b.areaHa, initial_kind=b.initialKind, initial_date=b.initialDate, initial_depletion_mm=b.initialDepletionMm,
        initial_theta=b.initialTheta, efficiency=b.efficiency, flow_l_s=b.flowLps, rain_fed=b.rainFed,
        runoff_fraction=b.runoffFraction, capillary_rise_mm=b.capillaryRiseMm, zr_max_m=b.rootDepthMaxM,
        stage_override=b.stageOverride, kc_climate_adjust=b.kcClimateAdjust, user_rain=b.userRain,
        irrigation_log=b.irrigationLog, schedules=b.schedules, refill_target_fraction_of_raw=b.refillTargetFractionOfRaw,
        max_net_per_event_mm=b.maxNetPerEventMm, rotation_dates=b.rotationDates,
        experimental_optimizer=b.experimentalOptimizer, optimizer_step_mm=b.optimizerStepMm,
        winter_wheat=_winter_wheat_input(b.winterWheat),
    )


def _winter_wheat_input(b: WinterWheatIn | None) -> winter_wheat.WinterWheatInput | None:
    if b is None:
        return None
    temperature: dict[str, float | None] = {}
    for row in b.temperature:
        if row.date in temperature:
            raise InputError("duplicate_date", f"temperature has two rows for {row.date}")
        temperature[row.date] = row.tMean
    return winter_wheat.WinterWheatInput(b.latitude, temperature, b.floweringDate, b.sowingDepthMm)


def winter_wheat_enabled() -> bool:
    """Winter wheat stages are not validated on any field: the server operator must switch them on
    (DALA_EXPERIMENTAL_WINTER_WHEAT=1). Off in every deployment by default."""
    return os.environ.get("DALA_EXPERIMENTAL_WINTER_WHEAT", "") == "1"


def optimizer_enabled() -> bool:
    """The constrained scheduler is experimental: a request may ask for it only when the server
    operator has switched it on (DALA_EXPERIMENTAL_OPTIMIZER=1). Off in every deployment by default."""
    return os.environ.get("DALA_EXPERIMENTAL_OPTIMIZER", "") == "1"


@router.post("/water-balance")
async def water_balance(body: WaterBalanceRequest, request: Request):
    if body.experimentalOptimizer and not optimizer_enabled():
        return _err(422, "feature_disabled", "the experimental scheduler is not enabled on this server")
    if body.winterWheat is not None and not winter_wheat_enabled():
        return _err(422, "feature_disabled", "experimental winter wheat stages are not enabled on this server")

    planned: list[planner.PlanRequest] = []  # as the planner completed it

    def go():
        req = to_plan_request(body)
        out = planner.plan(req)
        planned.append(req)
        if body.sensitivity and out.get("status") == "ok":
            states = out["initialStates"]
            base = states.get("recorded", states.get("intermediate"))
            try:  # optional: a failure here must never remove a valid base result
                out["sensitivity"] = planner.sensitivity(req, base["initialDepletionMm"], out["window"]["start"])
            except InputError as e:
                out["sensitivity"] = {"status": "unavailable", "reason": e.code, "ranked": [], "skipped": []}
        elif body.sensitivity:
            out["sensitivity"] = {"status": "unavailable", "reason": f"plan_{out.get('status')}", "ranked": [], "skipped": []}
        out["engineVersion"] = ENGINE_VERSION
        return out

    async def add_ranges(out: dict) -> dict:
        """After the balance has given its place back, so a queue for ranges never refuses a balance."""
        rows = body.ranges.soilMap
        soil_map = None if rows is None else [SoilMapLayer(l.topM, l.bottomM, tuple(l.fc), tuple(l.wp), tuple(l.stones)) for l in rows]
        try:
            async with RANGES.hold(lambda: _client_left(request)):
                out["ranges"] = await run_in_threadpool(ranges_or_reason, planned[0], out, soil_map)
        except Busy:
            out["ranges"] = unavailable("busy")
        return out

    return await _run(request, BALANCES, go, None if body.ranges is None else add_ranges)


def _weather_source() -> str:
    try:
        return service.weather_source()
    except ValueError:
        return "invalid_setting"


@router.get("/status")
def status():
    return JSONResponse(
        content={
            "engineVersion": ENGINE_VERSION,
            # Checked during a rollout: the frontend shows water balances only for this version.
            "waterBalanceSchema": planner.PLAN_SCHEMA,
            # False when the raster library cannot load in this deployment: every satellite request
            # would fail. Checked after a deploy (docs/DEPLOYMENT.md); see KNOWN_ISSUES PROD-01.
            "rasterReady": selfcheck.raster_ready(),
            # Preferred weather source (DALA_WEATHER_SOURCE); "ecmwf" falls back to Open-Meteo per request.
            "weatherSource": _weather_source(),
            # What this process's last weather request actually used ({} before the first one): source
            # ecmwf / openmeteo / none, the model run, and the reason when the tiles were not used.
            "weatherLast": dict(service.LAST_WEATHER),
            "providers": [
                {"id": "ecmwf-open-data", "use": "weather (daily tiles built by the weather-ingest workflow, read from GitHub)",
                 "account": False, "terms": "CC BY 4.0, commercial use allowed"},
                {"id": "era5-baseline", "use": "past-years comparison, withheld and not requested today (ERA5 tiles "
                 "built by the weather-baseline workflow from the Copernicus Climate Data Store, read from GitHub)", "account": False,
                 "terms": "CC BY 4.0 (Copernicus), commercial use allowed"},
                {"id": "copernicus-dem", "use": "field height for the weather height adjustment (GLO-90, AWS open data)",
                 "account": False, "terms": "free licence for any use, with attribution"},
                {"id": "earth-search", "use": "Sentinel-2 L2A scenes (STAC API, S3 inventory fallback)", "account": False},
                {"id": "open-meteo", "use": "weather fallback; past-years comparison (ERA5 archive), withheld and not requested today",
                 "account": False, "terms": "non-commercial free tier"},
                {"id": "soilgrids", "use": "soil water retention prior", "account": False, "terms": "beta REST API, may be paused"},
            ],
            "limits": {"maxAreaHa": 500, "maxScenes": service.MAX_SCENES, "maxDateRangeDays": service.MAX_DATE_RANGE_DAYS,
                       "maxHistoryYears": service.MAX_HISTORY_YEARS, "maxBodyBytes": MAX_BODY_BYTES},
            "experimentalOptimizer": optimizer_enabled(),
            "experimentalWinterWheat": winter_wheat_enabled(),
            "privacy": "Boundaries are processed in memory for one request and not stored or logged.",
        },
        headers=NO_STORE,
    )
