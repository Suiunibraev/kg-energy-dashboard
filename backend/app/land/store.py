"""SQL for user-owned farms and fields. Every function runs inside a transaction that has already
switched to the ``dala_app`` role and set ``dala.user_id`` (see ``session``), so row-level security
scopes every statement to the signed-in owner. Ownership is never taken from the request body.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row

from .auth import Identity

MAX_VERTICES = 5000  # same limit as the browser validator (frontend/lib/land/geometry.ts)
MIN_AREA_M2 = 1.0
MAX_AREA_M2 = 10_000 * 1e6

TS = "to_char({c} AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"')"
NOW_MS = "date_trunc('milliseconds', clock_timestamp())"

FARM_COLS = f"id::text AS id, name, {TS.format(c='created_at')} AS \"createdAt\", {TS.format(c='updated_at')} AS \"updatedAt\""
FIELD_COLS = (
    "id::text AS id, farm_id::text AS \"farmId\", name, land_class::text AS \"landClass\", crop::text AS crop, "
    "to_char(planting_date, 'YYYY-MM-DD') AS \"plantingDate\", irrigation::text AS irrigation, notes, "
    "ST_AsGeoJSON(boundary, 8)::json AS geometry, boundary_source::text AS source, schema_version AS \"schemaVersion\", "
    f"{TS.format(c='created_at')} AS \"createdAt\", {TS.format(c='updated_at')} AS \"updatedAt\", area_m2 AS \"areaM2\""
)


class StoreError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


@contextmanager
def session(url: str, ident: Identity) -> Iterator[psycopg.Connection]:
    """One transaction as the least-privilege role, scoped to this identity. Any exception rolls
    the whole request back (interrupted writes leave nothing behind)."""
    with psycopg.connect(url, row_factory=dict_row, connect_timeout=5) as conn:
        with conn.transaction():
            conn.execute("SET LOCAL ROLE dala_app")
            uid = conn.execute("SELECT dala_ensure_user(%s, %s) AS id", (ident.issuer, ident.subject)).fetchone()["id"]
            conn.execute("SELECT set_config('dala.user_id', %s, true)", (str(uid),))
            yield conn


def _field_out(r: dict) -> dict:
    g = r.pop("geometry")
    src = r.pop("source")
    r["boundary"] = {"geometry": g if isinstance(g, dict) else json.loads(g), "crs": "EPSG:4326", "source": src}
    return r


# ------------------------------------------------------------------ geometry checks (before SQL)

COORDINATE_DECIMALS = 8  # same as frontend/lib/land/geometry.ts; stored == returned == compared


def check_polygon(geom: Any) -> str:
    """Validate shape and normalise positions to 8 decimals (about 1 mm), so a record read back
    equals what the browser stores and an import retry is recognised as unchanged."""
    if not isinstance(geom, dict) or geom.get("type") != "Polygon":
        raise StoreError(422, "invalid_geometry", "boundary must be a GeoJSON Polygon")
    rings = geom.get("coordinates")
    if not isinstance(rings, list) or len(rings) != 1:
        raise StoreError(422, "invalid_geometry", "exactly one ring (no holes) is supported")
    ring = rings[0]
    if not isinstance(ring, list) or not 4 <= len(ring) <= MAX_VERTICES + 1:
        raise StoreError(422, "invalid_geometry", "a ring needs 4 to 5001 positions")
    for p in ring:
        if (not isinstance(p, list) or len(p) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p)
                or not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90)):
            raise StoreError(422, "invalid_geometry", "positions must be [longitude, latitude] in WGS 84 degrees")
    if ring[0] != ring[-1]:
        raise StoreError(422, "invalid_geometry", "the ring must be closed")
    norm = [[round(float(p[0]), COORDINATE_DECIMALS), round(float(p[1]), COORDINATE_DECIMALS)] for p in ring]
    return json.dumps({"type": "Polygon", "coordinates": [norm]})


def _validate_geometry_in_db(conn, gj: str) -> None:
    r = conn.execute(
        "SELECT ST_IsValid(g) AS ok, ST_IsValidReason(g) AS why, ST_Area(g::geography) AS area FROM (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS g) s",
        (gj,)).fetchone()
    if not r["ok"]:
        raise StoreError(422, "invalid_geometry", f"boundary is not a valid polygon ({r['why']})")
    if not MIN_AREA_M2 <= r["area"] <= MAX_AREA_M2:
        raise StoreError(422, "invalid_geometry", "boundary area is outside 1 m² to 10 000 km²")


# ------------------------------------------------------------------ farms

def list_farms(conn) -> list[dict]:
    return conn.execute(f"SELECT {FARM_COLS} FROM farm ORDER BY name, created_at, id").fetchall()


def create_farm(conn, fid: str | None, name: str, created_at: str | None = None, updated_at: str | None = None) -> dict:
    try:
        return conn.execute(
            f"INSERT INTO farm (id, owner_id, name, created_at, updated_at) VALUES (coalesce(%s::uuid, gen_random_uuid()), dala_current_user(), %s, "
            f"coalesce(%s::timestamptz, {NOW_MS}), coalesce(%s::timestamptz, %s::timestamptz, {NOW_MS})) RETURNING {FARM_COLS}",
            (fid, name, created_at, updated_at, created_at)).fetchone()
    except psycopg.errors.UniqueViolation as e:
        raise StoreError(409, "id_conflict", "that id is already in use") from e


def rename_farm(conn, fid: str, name: str, if_updated_at: str | None) -> dict:
    r = conn.execute(f"SELECT {FARM_COLS} FROM farm WHERE id = %s::uuid FOR UPDATE", (fid,)).fetchone()
    if r is None:
        raise StoreError(404, "not_found", "farm not found")
    if if_updated_at and r["updatedAt"] != if_updated_at:
        raise StoreError(412, "conflict", "the farm changed elsewhere; reload and try again")
    return conn.execute(f"UPDATE farm SET name = %s, updated_at = {NOW_MS} WHERE id = %s::uuid RETURNING {FARM_COLS}", (name, fid)).fetchone()


def delete_farm(conn, fid: str) -> None:
    if conn.execute("DELETE FROM farm WHERE id = %s::uuid", (fid,)).rowcount == 0:
        raise StoreError(404, "not_found", "farm not found")


# ------------------------------------------------------------------ fields

def list_fields(conn, farm_id: str | None = None) -> list[dict]:
    if farm_id:
        rows = conn.execute(f"SELECT {FIELD_COLS} FROM field WHERE farm_id = %s::uuid ORDER BY name, created_at, id", (farm_id,)).fetchall()
    else:
        rows = conn.execute(f"SELECT {FIELD_COLS} FROM field ORDER BY name, created_at, id").fetchall()
    return [_field_out(r) for r in rows]


def get_field(conn, fid: str) -> dict | None:
    r = conn.execute(f"SELECT {FIELD_COLS} FROM field WHERE id = %s::uuid", (fid,)).fetchone()
    return _field_out(r) if r else None


def _farm_visible(conn, farm_id: str) -> None:
    if conn.execute("SELECT 1 FROM farm WHERE id = %s::uuid", (farm_id,)).fetchone() is None:
        raise StoreError(422, "unknown_farm", "the farm does not exist")


def create_field(conn, d: dict) -> dict:
    gj = check_polygon(d["boundary"]["geometry"])
    _validate_geometry_in_db(conn, gj)
    _farm_visible(conn, d["farmId"])
    try:
        r = conn.execute(
            f"""INSERT INTO field (id, owner_id, farm_id, name, land_class, crop, planting_date, irrigation, notes, boundary, boundary_source, created_at, updated_at)
            VALUES (coalesce(%(id)s::uuid, gen_random_uuid()), dala_current_user(), %(farmId)s::uuid, %(name)s, %(landClass)s::land_class, %(crop)s::crop_type, %(plantingDate)s::date,
                    %(irrigation)s::irrigation_method, %(notes)s, ST_SetSRID(ST_GeomFromGeoJSON(%(gj)s), 4326), %(source)s::boundary_source,
                    coalesce(%(createdAt)s::timestamptz, {NOW_MS}), coalesce(%(updatedAt)s::timestamptz, %(createdAt)s::timestamptz, {NOW_MS}))
            RETURNING {FIELD_COLS}""",
            {**d, "gj": gj, "source": d["boundary"]["source"], "id": d.get("id"), "createdAt": d.get("createdAt"), "updatedAt": d.get("updatedAt")},
        ).fetchone()
    except psycopg.errors.UniqueViolation as e:
        raise StoreError(409, "id_conflict", "that id is already in use") from e
    return _field_out(r)


PATCHABLE = {"name": "name", "landClass": "land_class", "crop": "crop", "plantingDate": "planting_date", "irrigation": "irrigation", "notes": "notes", "farmId": "farm_id"}


def update_field(conn, fid: str, patch: dict, if_updated_at: str | None) -> dict:
    cur = conn.execute(f"SELECT {TS.format(c='updated_at')} AS u FROM field WHERE id = %s::uuid FOR UPDATE", (fid,)).fetchone()
    if cur is None:
        raise StoreError(404, "not_found", "field not found")
    if if_updated_at and cur["u"] != if_updated_at:
        raise StoreError(412, "conflict", "the field changed elsewhere; reload and try again")
    sets, params = [], {"id": fid}
    for k, col in PATCHABLE.items():
        if k in patch:
            if k == "farmId":
                _farm_visible(conn, patch[k])
            cast = {"farm_id": "::uuid", "planting_date": "::date", "land_class": "::land_class", "crop": "::crop_type", "irrigation": "::irrigation_method"}.get(col, "")
            sets.append(f"{col} = %({k})s{cast}")
            params[k] = patch[k]
    if "boundary" in patch:
        gj = check_polygon(patch["boundary"]["geometry"])
        _validate_geometry_in_db(conn, gj)
        sets += ["boundary = ST_SetSRID(ST_GeomFromGeoJSON(%(gj)s), 4326)", "boundary_source = %(src)s::boundary_source"]
        params.update(gj=gj, src=patch["boundary"]["source"])
    sets.append(f"updated_at = {NOW_MS}")
    r = conn.execute(f"UPDATE field SET {', '.join(sets)} WHERE id = %(id)s::uuid RETURNING {FIELD_COLS}", params).fetchone()
    return _field_out(r)


def delete_field(conn, fid: str) -> None:
    if conn.execute("DELETE FROM field WHERE id = %s::uuid", (fid,)).rowcount == 0:
        raise StoreError(404, "not_found", "field not found")


# ------------------------------------------------------------------ import / export / delete my data

def export_all(conn) -> dict:
    return {"schema": "dala.land.export.v1", "farms": list_farms(conn), "fields": list_fields(conn)}


def _same_field(a: dict, b: dict) -> bool:
    keys = ("farmId", "name", "landClass", "crop", "plantingDate", "irrigation", "notes", "createdAt")
    return all(a.get(k) == b.get(k) for k in keys) and a["boundary"]["geometry"]["coordinates"] == b["boundary"]["geometry"]["coordinates"]


def import_batch(conn, farms: list[dict], fields: list[dict]) -> dict:
    """All-or-nothing, idempotent by client id. A record that already exists for this owner with
    the same content is 'unchanged'; with different content it is a 'conflict' and the server copy
    is kept (the client decides). An id owned by someone else is refused as id_conflict."""
    out = {"createdFarms": [], "createdFields": [], "unchanged": 0, "conflicts": []}
    existing_farms = {f["id"]: f for f in list_farms(conn)}
    for f in farms:
        e = existing_farms.get(f["id"])
        if e is None:
            create_farm(conn, f["id"], f["name"], f.get("createdAt"), f.get("updatedAt"))
            out["createdFarms"].append(f["id"])
        elif e["name"] == f["name"]:
            out["unchanged"] += 1
        else:
            out["conflicts"].append({"kind": "farm", "id": f["id"]})
    for f in fields:
        e = get_field(conn, f["id"])
        if e is None:
            create_field(conn, f)
            out["createdFields"].append(f["id"])
        elif _same_field(e, {**f, "boundary": {"geometry": json.loads(check_polygon(f["boundary"]["geometry"]))}}):
            out["unchanged"] += 1
        else:
            out["conflicts"].append({"kind": "field", "id": f["id"]})
    return out


def delete_ids(conn, farm_ids: list[str], field_ids: list[str], versions: dict[str, str] | None = None) -> dict:
    """Rollback of one copy: removes only these records (only the owner's, by RLS), fields before farms.

    * A record listed in ``versions`` is deleted only while its ``updated_at`` still equals that time
      (compared as timestamps), so a record edited after the copy is kept (``keptEdited``).
    * A farm that still has fields after this request's field deletions is kept (``keptNonEmptyFarms``),
      never deleted with someone else's fields. Repeating a request is safe: missing ids count 0."""
    versions = versions or {}
    kept_edited: list[str] = []

    def guarded(table: str, ids: list[str]) -> list[str]:
        ok = []
        for i in ids:
            v = versions.get(i)
            if v is None:
                ok.append(i)
                continue
            r = conn.execute(f"SELECT updated_at = %s::timestamptz AS same FROM {table} WHERE id = %s::uuid", (v, i)).fetchone()
            if r is None:
                continue  # already gone (repeated request)
            if r["same"]:
                ok.append(i)
            else:
                kept_edited.append(i)
        return ok

    fids = guarded("field", field_ids)
    nf = conn.execute("DELETE FROM field WHERE id = ANY(%s::uuid[])", (fids,)).rowcount if fids else 0
    farms_ok = guarded("farm", farm_ids)
    busy = {r["id"] for r in conn.execute("SELECT DISTINCT farm_id::text AS id FROM field WHERE farm_id = ANY(%s::uuid[])", (farms_ok,)).fetchall()} if farms_ok else set()
    deletable = [f for f in farms_ok if f not in busy]
    nfa = conn.execute("DELETE FROM farm WHERE id = ANY(%s::uuid[])", (deletable,)).rowcount if deletable else 0
    return {"deletedFields": nf, "deletedFarms": nfa, "keptEdited": kept_edited, "keptNonEmptyFarms": sorted(busy)}


def delete_me(conn) -> None:
    conn.execute("SELECT dala_delete_me()")
