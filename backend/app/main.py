"""FastAPI backend for Kyrgyzstan Water & Energy Intelligence, by DALA."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.core.config import settings  # noqa: I001 - sets up sys.path for energy_dashboard first
from app.core.limits import BodyLimit
from app.core.response_cache import ResponseCache
from app.api import electricity, fields, land, meta, overview, water
from app.services import datasets

log = logging.getLogger("kg-api")


def _warm() -> None:
    try:
        datasets.national_bundle()
        datasets.water_bundle()
        log.info("Data cache warmed")
    except Exception:  # noqa: BLE001
        log.exception("Cache warm-up failed; endpoints will retry on demand")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.warm_cache_on_startup:
        threading.Thread(target=_warm, daemon=True).start()
    yield


app = FastAPI(
    title="Kyrgyzstan Water & Energy Intelligence API, by DALA",
    version=meta.API_VERSION,
    description="Every response carries metadata on source, period, units, method and whether a value is measured, "
    "modelled, derived, reported or forecast.",
    lifespan=lifespan,
)
app.add_middleware(ResponseCache)  # innermost: compression and CORS headers are still made per request
app.add_middleware(BodyLimit)  # added before CORS, so it runs inside CORS and its refusals carry CORS headers
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

for module in (overview, water, electricity, meta, fields, land):
    app.include_router(module.router, prefix=settings.api_prefix)


MAX_REPORTED_ERRORS = 20


@app.exception_handler(RequestValidationError)
async def validation_error(_request, exc: RequestValidationError):
    # Never echo request values (boundaries, coordinates) back in validation errors.
    errors = [{"loc": list(e.get("loc", [])), "type": e.get("type"), "msg": e.get("msg")} for e in exc.errors()[:MAX_REPORTED_ERRORS]]
    return JSONResponse(status_code=422, content={"detail": errors}, headers={"Cache-Control": "no-store"})


@app.get("/health")
async def health() -> dict:  # async: answers from the event loop even when every worker thread is taken
    return {"ok": True}
