"""FastAPI backend for Kyrgyzstan Water & Energy Intelligence."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.core.config import settings  # noqa: I001 - sets up sys.path for energy_dashboard first
from app.api import electricity, meta, overview, water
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
    title="Kyrgyzstan Water & Energy Intelligence API",
    version=meta.API_VERSION,
    description="Every response carries metadata on source, period, units, method and whether a value is measured, "
    "modelled, derived, reported or forecast.",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_methods=["GET"],
    allow_headers=["*"],
)

for module in (overview, water, electricity, meta):
    app.include_router(module.router, prefix=settings.api_prefix)


@app.get("/health")
def health() -> dict:
    return {"ok": True}
