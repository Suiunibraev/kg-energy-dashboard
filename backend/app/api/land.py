"""Phase 5 land sync API (development flag; fail closed).

Enabled only when DALA_LAND_SYNC=1, DALA_LAND_DATABASE_URL is set and an OpenID Connect issuer is
configured (app/land/auth.py). Otherwise every route answers 503 ``sync_unavailable`` and the
browser keeps working locally. Endpoints follow docs/API_REFERENCE.md §6.2.
"""
from __future__ import annotations

import logging
import os
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

# psycopg and PyJWT are optional (requirements-sync.txt): they are imported only when sync is
# enabled, so the public API starts without them.

log = logging.getLogger("kg-api.land")
router = APIRouter(prefix="/land", tags=["land (phase 5, development)"])
NO_STORE = {"Cache-Control": "no-store, private", "Vary": "Authorization"}

LandClass = Literal["agricultural_field", "pasture", "orchard", "greenhouse", "other"]
Crop = Literal["wheat", "barley", "maize", "potatoes", "cotton", "rice", "alfalfa", "vegetables", "grassland", "other"]
Irrigation = Literal["none", "furrow", "flood", "sprinkler", "drip", "unknown"]
Name = Field(min_length=1, max_length=120)


class Boundary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    geometry: dict
    crs: Literal["EPSG:4326"] = "EPSG:4326"
    source: Literal["drawn", "imported"]


class FarmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID | None = None
    name: str = Name
    createdAt: str | None = None
    updatedAt: str | None = None

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name is empty")
        return v.strip()


class FarmPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Name
    ifUpdatedAt: str | None = None


class FieldIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID | None = None
    farmId: UUID
    name: str = Name
    landClass: LandClass
    crop: Crop
    plantingDate: date | None = None
    irrigation: Irrigation
    notes: str = Field("", max_length=2000)
    boundary: Boundary
    createdAt: str | None = None
    updatedAt: str | None = None
    schemaVersion: Literal[1] = 1


class FieldPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    farmId: UUID | None = None
    name: str | None = Field(None, min_length=1, max_length=120)
    landClass: LandClass | None = None
    crop: Crop | None = None
    plantingDate: date | None = None
    irrigation: Irrigation | None = None
    notes: str | None = Field(None, max_length=2000)
    boundary: Boundary | None = None
    ifUpdatedAt: str | None = None
    newFarm: FarmIn | None = None  # create this farm and move the field into it, in one transaction


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    farms: list[FarmIn] = Field(default_factory=list, max_length=500)
    fields: list[FieldIn] = Field(default_factory=list, max_length=500)


class RecordVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    updatedAt: str = Field(min_length=1, max_length=40)


class RollbackIn(BaseModel):
    """Delete records one copy created. With ``versions``, a record whose server ``updatedAt`` differs
    (edited after the copy) is kept and reported. A farm that still has other fields is kept and reported."""
    model_config = ConfigDict(extra="forbid")
    farmIds: list[UUID] = Field(default_factory=list, max_length=500)
    fieldIds: list[UUID] = Field(default_factory=list, max_length=500)
    versions: list[RecordVersion] = Field(default_factory=list, max_length=1000)


def _s():
    from app.land import store
    return store


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": {"code": code, "message": message}}, headers=NO_STORE)


def _config():
    if os.environ.get("DALA_LAND_SYNC") != "1":
        return None, "cloud sync is not enabled on this server"
    url = os.environ.get("DALA_LAND_DATABASE_URL")
    if not url:
        return None, "no database is configured"
    try:
        from app.land.auth import AuthConfig, AuthError, Verifier
    except ImportError:
        return None, "sync dependencies are not installed"
    try:
        cfg = AuthConfig.from_env()
    except AuthError as e:
        log.error("land sync auth misconfigured: %s", e.code)
        return None, "sign-in is misconfigured"
    if cfg is None:
        return None, "no sign-in provider is configured"
    return (url, Verifier(cfg)), None


_cache: dict = {}


def _ctx():
    key = tuple(os.environ.get(k) for k in ("DALA_LAND_SYNC", "DALA_LAND_DATABASE_URL", "DALA_AUTH_ISSUER", "DALA_AUTH_AUDIENCE", "DALA_AUTH_JWKS_URL", "DALA_AUTH_TEST_JWKS", "DALA_ENV"))
    if key not in _cache:
        _cache.clear()
        _cache[key] = _config()
    return _cache[key]


def _run(authorization: str | None, fn, status: int = 200):
    ctx, why = _ctx()
    if ctx is None:
        return _err(503, "sync_unavailable", why)
    url, verifier = ctx
    from app.land import store
    from app.land.auth import AuthError
    try:
        ident = verifier.verify(authorization)
    except AuthError as e:
        return _err(401, e.code, str(e))
    try:
        with store.session(url, ident) as conn:
            data = fn(conn)
    except store.StoreError as e:
        return _err(e.status, e.code, str(e))
    except Exception:  # noqa: BLE001 - never leak SQL or data in errors
        log.exception("land request failed")
        return _err(503, "unavailable", "the sync service is unavailable; your fields are still on this device")
    if status == 204:
        return Response(status_code=204, headers=NO_STORE)
    return JSONResponse(status_code=status, content=data, headers=NO_STORE)


def _field_dict(b: FieldIn | FieldPatch, exclude=()) -> dict:
    d = b.model_dump(exclude_unset=isinstance(b, FieldPatch), exclude=set(exclude))
    for k in ("id", "farmId"):
        if d.get(k) is not None:
            d[k] = str(d[k])
    if "plantingDate" in d and d["plantingDate"] is not None:
        d["plantingDate"] = d["plantingDate"].isoformat()
    return d


@router.get("/status")
def sync_status():
    ctx, why = _ctx()
    return JSONResponse({"available": ctx is not None, "reason": why}, headers=NO_STORE)


@router.get("/farms")
def farms(authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().list_farms(c))


@router.post("/farms")
def create_farm(body: FarmIn, authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().create_farm(c, str(body.id) if body.id else None, body.name, body.createdAt, body.updatedAt), 201)


@router.patch("/farms/{farm_id}")
def rename_farm(farm_id: UUID, body: FarmPatch, authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().rename_farm(c, str(farm_id), body.name.strip(), body.ifUpdatedAt))


@router.delete("/farms/{farm_id}")
def delete_farm(farm_id: UUID, authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().delete_farm(c, str(farm_id)), 204)


@router.get("/fields")
def fields(farmId: UUID | None = Query(None), authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().list_fields(c, str(farmId) if farmId else None))


@router.get("/fields/{field_id}")
def get_field(field_id: UUID, authorization: str | None = Header(None)):
    def go(c):
        from app.land import store
        f = store.get_field(c, str(field_id))
        if f is None:
            raise store.StoreError(404, "not_found", "field not found")
        return f
    return _run(authorization, go)


@router.post("/fields")
def create_field(body: FieldIn, authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().create_field(c, _field_dict(body)), 201)


@router.patch("/fields/{field_id}")
def update_field(field_id: UUID, body: FieldPatch, authorization: str | None = Header(None)):
    patch = _field_dict(body, exclude=("ifUpdatedAt", "newFarm"))
    nf = body.newFarm
    for k in ("name", "landClass", "crop", "irrigation", "notes", "farmId", "boundary"):
        if k in patch and patch[k] is None:
            return _err(422, "validation", f"{k} cannot be empty")
    def go(c):
        if nf is not None:
            if nf.id is None:
                raise _s().StoreError(422, "validation", "newFarm needs an id")
            farm = _s().create_farm(c, str(nf.id), nf.name)
            patch["farmId"] = farm["id"]
        return _s().update_field(c, str(field_id), patch, body.ifUpdatedAt)
    return _run(authorization, go)


@router.delete("/fields/{field_id}")
def delete_field(field_id: UUID, authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().delete_field(c, str(field_id)), 204)


@router.get("/export")
def export(authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().export_all(c))


@router.post("/import")
def import_(body: ImportIn, authorization: str | None = Header(None)):
    farms_ = [{**f.model_dump(), "id": str(f.id)} for f in body.farms if f.id]
    if len(farms_) != len(body.farms) or any(f.id is None for f in body.fields):
        return _err(422, "validation", "imported records need their ids")
    return _run(authorization, lambda c: _s().import_batch(c, farms_, [_field_dict(f) for f in body.fields]))


@router.post("/rollback")
def rollback(body: RollbackIn, authorization: str | None = Header(None)):
    versions = {str(v.id): v.updatedAt for v in body.versions}
    return _run(authorization, lambda c: _s().delete_ids(c, [str(x) for x in body.farmIds], [str(x) for x in body.fieldIds], versions))


@router.delete("")
def delete_my_data(authorization: str | None = Header(None)):
    return _run(authorization, lambda c: _s().delete_me(c), 204)
