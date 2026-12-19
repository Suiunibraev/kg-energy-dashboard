"""Phase 5 land sync against a real disposable PostgreSQL + PostGIS database.

Two synthetic owners (A, B), a signed-out client and expired/forged tokens exercise every route;
policy tests run SQL directly as the non-owner application role, because a mock cannot prove
database isolation. All records are fictional.
"""
from __future__ import annotations

import json

import pytest

psycopg = pytest.importorskip("psycopg")
pytest.importorskip("jwt")

from fastapi.testclient import TestClient  # noqa: E402

from land_pg import AUDIENCE, ISSUER, Cluster, TestIssuer  # noqa: E402

FARM_A = "11111111-1111-4111-8111-111111111111"
FARM_A2 = "22222222-2222-4222-8222-222222222222"
FIELD_A = "33333333-3333-4333-8333-333333333333"
FARM_B = "44444444-4444-4444-8444-444444444444"


def ring(x=74.6, y=42.8, d=0.004):
    return [[x, y], [x + d, y], [x + d, y + d / 2], [x, y + d / 2], [x, y]]


def field_body(fid=FIELD_A, farm=FARM_A, name="Fictional plot A", **kw):
    b = {"id": fid, "farmId": farm, "name": name, "landClass": "agricultural_field", "crop": "maize", "plantingDate": "2026-05-01",
         "irrigation": "furrow", "notes": "fictional note", "boundary": {"geometry": {"type": "Polygon", "coordinates": [ring()]}, "crs": "EPSG:4326", "source": "drawn"},
         "createdAt": "2026-05-01T08:00:00.000Z", "updatedAt": "2026-05-01T08:00:00.000Z"}
    b.update(kw)
    return b


@pytest.fixture(scope="module")
def pg():
    try:
        c = Cluster()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no disposable PostgreSQL available: {e}")
    from app.land import migrate

    try:
        assert migrate.up(c.url("dala_owner")) == [1, 2]
    except psycopg.errors.FeatureNotSupported as e:  # pragma: no cover
        c.stop()
        pytest.skip(f"PostGIS missing: {e}")
    with psycopg.connect(c.url("dala_owner"), autocommit=True) as conn:
        conn.execute("CREATE ROLE dala_api LOGIN NOSUPERUSER NOINHERIT")
        conn.execute("GRANT dala_app TO dala_api")
    yield c
    c.stop()


@pytest.fixture(scope="module")
def issuer():
    return TestIssuer()


@pytest.fixture()
def client(pg, issuer, monkeypatch):
    monkeypatch.setenv("DALA_LAND_SYNC", "1")
    monkeypatch.setenv("DALA_LAND_DATABASE_URL", pg.url("dala_api"))
    monkeypatch.setenv("DALA_AUTH_ISSUER", ISSUER)
    monkeypatch.setenv("DALA_AUTH_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("DALA_AUTH_TEST_JWKS", json.dumps(issuer.jwks))
    monkeypatch.setenv("DALA_ENV", "test")
    monkeypatch.delenv("DALA_AUTH_JWKS_URL", raising=False)
    from app.main import app

    with psycopg.connect(pg.url("dala_owner"), autocommit=True) as conn:  # fresh data per test
        conn.execute("TRUNCATE app_user CASCADE")
    return TestClient(app)


def H(issuer, sub, **kw):
    return {"Authorization": "Bearer " + issuer.token(sub, **kw)}


def seed_a(client, issuer):
    a = H(issuer, "owner-a")
    assert client.post("/api/v1/land/farms", json={"id": FARM_A, "name": "Fictional farm A"}, headers=a).status_code == 201
    r = client.post("/api/v1/land/fields", json=field_body(), headers=a)
    assert r.status_code == 201, r.text
    return a, r.json()


# ------------------------------------------------------------------ availability and sign-in

def test_fail_closed_without_flag_or_provider(pg, issuer, monkeypatch):
    from app.main import app

    c = TestClient(app)
    for k in ("DALA_LAND_SYNC", "DALA_AUTH_ISSUER", "DALA_AUTH_TEST_JWKS", "DALA_AUTH_JWKS_URL"):
        monkeypatch.delenv(k, raising=False)
    r = c.get("/api/v1/land/farms", headers=H(issuer, "owner-a"))
    assert r.status_code == 503 and r.json()["detail"]["code"] == "sync_unavailable"
    monkeypatch.setenv("DALA_LAND_SYNC", "1")
    monkeypatch.setenv("DALA_LAND_DATABASE_URL", pg.url("dala_api"))
    assert c.get("/api/v1/land/farms").json()["detail"]["code"] == "sync_unavailable"  # no provider


def test_test_identities_refused_in_production(client, issuer, monkeypatch):
    monkeypatch.setenv("DALA_ENV", "production")
    r = client.get("/api/v1/land/farms", headers=H(issuer, "owner-a"))
    assert r.status_code == 503 and r.json()["detail"]["message"] == "sign-in is misconfigured"
    monkeypatch.delenv("DALA_ENV")  # unset counts as production
    assert client.get("/api/v1/land/farms", headers=H(issuer, "owner-a")).status_code == 503


def test_signed_out_expired_and_forged_tokens(client, issuer):
    from cryptography.hazmat.primitives.asymmetric import rsa

    assert client.get("/api/v1/land/farms").json()["detail"]["code"] == "signed_out"
    assert client.get("/api/v1/land/farms", headers=H(issuer, "a", ttl=-120)).json()["detail"]["code"] == "session_expired"
    assert client.get("/api/v1/land/farms", headers=H(issuer, "a", iss="https://evil.invalid/")).json()["detail"]["code"] == "invalid_token"
    assert client.get("/api/v1/land/farms", headers=H(issuer, "a", aud="other")).json()["detail"]["code"] == "invalid_token"
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert client.get("/api/v1/land/farms", headers=H(issuer, "a", key=other)).json()["detail"]["code"] == "invalid_token"
    assert client.get("/api/v1/land/farms", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401
    import jwt
    none_tok = jwt.encode({"sub": "a", "iss": ISSUER, "aud": AUDIENCE, "iat": 0, "exp": 9e9}, None, algorithm="none")
    assert client.get("/api/v1/land/farms", headers={"Authorization": "Bearer " + none_tok}).status_code == 401


# ------------------------------------------------------------------ owner A: full lifecycle

def test_crud_move_conflict_and_cascade(client, issuer):
    a, f = seed_a(client, issuer)
    assert f["areaM2"] > 0 and f["boundary"]["geometry"]["type"] == "Polygon"
    assert f["createdAt"] == "2026-05-01T08:00:00.000Z"
    got = client.get(f"/api/v1/land/fields/{FIELD_A}", headers=a).json()
    assert got["name"] == "Fictional plot A" and got["notes"] == "fictional note"
    # stale edit is refused
    r = client.patch(f"/api/v1/land/fields/{FIELD_A}", json={"name": "Renamed", "ifUpdatedAt": "2020-01-01T00:00:00.000Z"}, headers=a)
    assert r.status_code == 412 and r.json()["detail"]["code"] == "conflict"
    r = client.patch(f"/api/v1/land/fields/{FIELD_A}", json={"name": "Renamed", "ifUpdatedAt": f["updatedAt"]}, headers=a)
    assert r.status_code == 200 and r.json()["name"] == "Renamed" and r.json()["updatedAt"] != f["updatedAt"]
    # move to a second farm of the same owner
    client.post("/api/v1/land/farms", json={"id": FARM_A2, "name": "Fictional farm A2"}, headers=a)
    r = client.patch(f"/api/v1/land/fields/{FIELD_A}", json={"farmId": FARM_A2}, headers=a)
    assert r.status_code == 200 and r.json()["farmId"] == FARM_A2
    assert client.get(f"/api/v1/land/fields?farmId={FARM_A}", headers=a).json() == []
    # deleting the farm removes its fields in the same transaction
    assert client.delete(f"/api/v1/land/farms/{FARM_A2}", headers=a).status_code == 204
    assert client.get(f"/api/v1/land/fields/{FIELD_A}", headers=a).status_code == 404
    assert client.delete(f"/api/v1/land/fields/{FIELD_A}", headers=a).status_code == 404


def test_server_revalidates_geometry(client, issuer):
    a = H(issuer, "owner-a")
    client.post("/api/v1/land/farms", json={"id": FARM_A, "name": "F"}, headers=a)
    bowtie = [[74.6, 42.8], [74.61, 42.81], [74.61, 42.8], [74.6, 42.81], [74.6, 42.8]]
    cases = [
        {"type": "Polygon", "coordinates": [bowtie]},
        {"type": "Polygon", "coordinates": [ring(), ring(74.601, 42.8005, 0.001)]},  # hole
        {"type": "Polygon", "coordinates": [ring()[:-1]]},  # not closed
        {"type": "Polygon", "coordinates": [[[200, 42.8], [201, 42.8], [201, 43], [200, 42.8]]]},
        {"type": "Point", "coordinates": [74.6, 42.8]},
    ]
    for g in cases:
        r = client.post("/api/v1/land/fields", json=field_body(boundary={"geometry": g, "crs": "EPSG:4326", "source": "drawn"}), headers=a)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_geometry", (g, r.text)
    assert client.get("/api/v1/land/fields", headers=a).json() == []


# ------------------------------------------------------------------ isolation between owners

def test_owner_b_cannot_see_or_touch_owner_a(client, issuer):
    a, _ = seed_a(client, issuer)
    b = H(issuer, "owner-b")
    assert client.get("/api/v1/land/farms", headers=b).json() == []
    assert client.get("/api/v1/land/fields", headers=b).json() == []
    assert client.get(f"/api/v1/land/fields/{FIELD_A}", headers=b).status_code == 404
    assert client.patch(f"/api/v1/land/fields/{FIELD_A}", json={"name": "x"}, headers=b).status_code == 404
    assert client.delete(f"/api/v1/land/fields/{FIELD_A}", headers=b).status_code == 404
    assert client.delete(f"/api/v1/land/farms/{FARM_A}", headers=b).status_code == 404
    assert client.patch(f"/api/v1/land/farms/{FARM_A}", json={"name": "x"}, headers=b).status_code == 404
    # B cannot attach a field to A's farm, or reuse A's ids
    client.post("/api/v1/land/farms", json={"id": FARM_B, "name": "Fictional farm B"}, headers=b)
    r = client.post("/api/v1/land/fields", json=field_body(fid="55555555-5555-4555-8555-555555555555", farm=FARM_A), headers=b)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_farm"
    r = client.post("/api/v1/land/fields", json=field_body(farm=FARM_B), headers=b)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "id_conflict"
    r = client.post("/api/v1/land/import", json={"farms": [{"id": FARM_A, "name": "steal"}]}, headers=b)
    assert r.status_code == 409
    # B deleting its own data leaves A intact
    assert client.delete("/api/v1/land", headers=b).status_code == 204
    assert len(client.get("/api/v1/land/fields", headers=a).json()) == 1
    assert client.get("/api/v1/land/export", headers=b).json()["farms"] == []


def test_database_policies_as_application_role(client, issuer, pg):
    seed_a(client, issuer)
    client.post("/api/v1/land/farms", json={"id": FARM_B, "name": "B"}, headers=H(issuer, "owner-b"))
    with psycopg.connect(pg.url("dala_api")) as conn:
        uid_a, uid_b = None, None
        with conn.transaction():
            conn.execute("SET LOCAL ROLE dala_app")
            uid_a = conn.execute("SELECT dala_ensure_user(%s, 'owner-a')", (ISSUER,)).fetchone()[0]
            uid_b = conn.execute("SELECT dala_ensure_user(%s, 'owner-b')", (ISSUER,)).fetchone()[0]
        # without switching role the login role has no table privileges
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute("SELECT count(*) FROM field")
        # as A: sees only A's rows, cannot write B's owner id, cannot change ownership
        with conn.transaction():
            conn.execute("SET LOCAL ROLE dala_app")
            conn.execute("SELECT set_config('dala.user_id', %s, true)", (str(uid_a),))
            assert conn.execute("SELECT count(*) FROM farm").fetchone()[0] == 1
            assert conn.execute("SELECT count(*) FROM farm WHERE id = %s", (FARM_B,)).fetchone()[0] == 0
            assert conn.execute("UPDATE farm SET name = 'x' WHERE id = %s", (FARM_B,)).rowcount == 0
            assert conn.execute("DELETE FROM farm WHERE id = %s", (FARM_B,)).rowcount == 0
            assert conn.execute("SELECT count(*) FROM app_user").fetchone()[0] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute("SET LOCAL ROLE dala_app")
                conn.execute("SELECT set_config('dala.user_id', %s, true)", (str(uid_a),))
                conn.execute("INSERT INTO farm (id, owner_id, name, created_at, updated_at) VALUES (gen_random_uuid(), %s, 'x', now(), now())", (uid_b,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute("SET LOCAL ROLE dala_app")
                conn.execute("SELECT set_config('dala.user_id', %s, true)", (str(uid_a),))
                conn.execute("UPDATE farm SET owner_id = %s", (uid_b,))
        # no user set: nothing visible
        with conn.transaction():
            conn.execute("SET LOCAL ROLE dala_app")
            assert conn.execute("SELECT count(*) FROM farm").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM field").fetchone()[0] == 0


# ------------------------------------------------------------------ import, export, rollback

def test_import_is_atomic_idempotent_and_reports_conflicts(client, issuer):
    a = H(issuer, "owner-a")
    farms = [{"id": FARM_A, "name": "Fictional farm A", "createdAt": "2026-05-01T08:00:00.000Z", "updatedAt": "2026-05-01T08:00:00.000Z"}]
    good = field_body()
    bad = field_body(fid="66666666-6666-4666-8666-666666666666", boundary={"geometry": {"type": "Polygon", "coordinates": [[[74.6, 42.8], [74.61, 42.81], [74.61, 42.8], [74.6, 42.81], [74.6, 42.8]]]}, "crs": "EPSG:4326", "source": "imported"})
    r = client.post("/api/v1/land/import", json={"farms": farms, "fields": [good, bad]}, headers=a)
    assert r.status_code == 422
    assert client.get("/api/v1/land/farms", headers=a).json() == []  # interrupted import left nothing
    r = client.post("/api/v1/land/import", json={"farms": farms, "fields": [good]}, headers=a)
    assert r.status_code == 200 and r.json()["createdFields"] == [FIELD_A] and r.json()["createdFarms"] == [FARM_A]
    r2 = client.post("/api/v1/land/import", json={"farms": farms, "fields": [good]}, headers=a)  # retry
    assert r2.json() == {"createdFarms": [], "createdFields": [], "unchanged": 2, "conflicts": []}
    changed = field_body(name="Edited on another device")
    r3 = client.post("/api/v1/land/import", json={"farms": farms, "fields": [changed]}, headers=a)
    assert r3.json()["conflicts"] == [{"kind": "field", "id": FIELD_A}]
    assert client.get(f"/api/v1/land/fields/{FIELD_A}", headers=a).json()["name"] == "Fictional plot A"  # server copy kept
    exp = client.get("/api/v1/land/export", headers=a).json()
    assert exp["schema"] == "dala.land.export.v1" and len(exp["fields"]) == 1
    # rollback removes exactly the migrated ids
    r = client.post("/api/v1/land/rollback", json={"farmIds": [FARM_A], "fieldIds": [FIELD_A]}, headers=a)
    assert r.json() == {"deletedFields": 1, "deletedFarms": 1, "keptEdited": [], "keptNonEmptyFarms": []}
    assert client.get("/api/v1/land/export", headers=a).json()["farms"] == []
    # repeating the same rollback (lost response, retry) is safe
    r = client.post("/api/v1/land/rollback", json={"farmIds": [FARM_A], "fieldIds": [FIELD_A]}, headers=a)
    assert r.status_code == 200 and r.json()["deletedFields"] == 0 and r.json()["deletedFarms"] == 0


def test_rollback_keeps_farm_with_other_fields(client, issuer):
    # Morning review 19 Dec, finding 5: a farm that still has fields is kept and reported, never deleted.
    a, _ = seed_a(client, issuer)
    r = client.post("/api/v1/land/rollback", json={"farmIds": [FARM_A], "fieldIds": []}, headers=a)
    assert r.status_code == 200 and r.json()["deletedFarms"] == 0 and r.json()["keptNonEmptyFarms"] == [FARM_A]
    assert len(client.get("/api/v1/land/fields", headers=a).json()) == 1


def test_rollback_keeps_records_edited_after_the_copy(client, issuer):
    a = H(issuer, "owner-a")
    ts = "2026-05-01T08:00:00.000Z"
    farms = [{"id": FARM_A, "name": "Fictional farm A", "createdAt": ts, "updatedAt": ts}]
    assert client.post("/api/v1/land/import", json={"farms": farms, "fields": [field_body()]}, headers=a).status_code == 200
    cur = client.get(f"/api/v1/land/fields/{FIELD_A}", headers=a).json()
    assert client.patch(f"/api/v1/land/fields/{FIELD_A}", json={"name": "Edited later", "ifUpdatedAt": cur["updatedAt"]}, headers=a).status_code == 200
    body = {"farmIds": [FARM_A], "fieldIds": [FIELD_A], "versions": [{"id": FIELD_A, "updatedAt": ts}, {"id": FARM_A, "updatedAt": ts}]}
    r = client.post("/api/v1/land/rollback", json=body, headers=a)
    assert r.status_code == 200
    assert r.json() == {"deletedFields": 0, "deletedFarms": 0, "keptEdited": [FIELD_A], "keptNonEmptyFarms": [FARM_A]}
    assert client.get(f"/api/v1/land/fields/{FIELD_A}", headers=a).json()["name"] == "Edited later"


def test_api_caps_each_array_at_500(client, issuer):
    a = H(issuer, "owner-a")
    ids = [f"00000000-0000-4000-8000-{i:012d}" for i in range(501)]
    r = client.post("/api/v1/land/import", json={"farms": [{"id": x, "name": "F"} for x in ids]}, headers=a)
    assert r.status_code == 422
    r = client.post("/api/v1/land/rollback", json={"farmIds": ids}, headers=a)
    assert r.status_code == 422
    r = client.post("/api/v1/land/import", json={"farms": [{"id": x, "name": "F"} for x in ids[:500]]}, headers=a)
    assert r.status_code == 200 and len(r.json()["createdFarms"]) == 500
    r = client.post("/api/v1/land/rollback", json={"farmIds": ids[:500]}, headers=a)
    assert r.json()["deletedFarms"] == 500


def test_responses_are_private_and_uncached(client, issuer):
    a, _ = seed_a(client, issuer)
    r = client.get("/api/v1/land/fields", headers=a)
    assert "no-store" in r.headers["cache-control"] and "private" in r.headers["cache-control"]
    assert "Authorization" in r.headers.get("vary", "")


def test_migrations_are_reversible(pg):
    from app.land import migrate

    url = pg.url("dala_owner")
    assert migrate.down(url, 2) == [2, 1]
    with psycopg.connect(url, autocommit=True) as conn:
        assert conn.execute("SELECT to_regclass('public.field')").fetchone()[0] is None
    assert migrate.up(url) == [1, 2]
    assert migrate.up(url) == []


def test_move_into_new_farm_is_one_transaction(client, issuer):
    a, _ = seed_a(client, issuer)
    new = "77777777-7777-4777-8777-777777777777"
    r = client.patch(f"/api/v1/land/fields/{FIELD_A}", json={"name": "", "newFarm": {"id": new, "name": "New farm"}}, headers=a)
    assert r.status_code == 422  # empty name fails validation before anything is written
    r = client.patch(f"/api/v1/land/fields/{FIELD_A}", json={"newFarm": {"id": new, "name": "New farm"}, "ifUpdatedAt": "2000-01-01T00:00:00.000Z"}, headers=a)
    assert r.status_code == 412
    assert [f["id"] for f in client.get("/api/v1/land/farms", headers=a).json()] == [FARM_A]  # rolled back with the failed move
    r = client.patch(f"/api/v1/land/fields/{FIELD_A}", json={"newFarm": {"id": new, "name": "New farm"}}, headers=a)
    assert r.status_code == 200 and r.json()["farmId"] == new


def test_coordinates_normalised_so_retry_is_unchanged(client, issuer):
    a = H(issuer, "owner-a")
    farms = [{"id": FARM_A, "name": "F"}]
    raw = [[74.6 + 0.004, 42.8], [74.60400000001, 42.802], [74.6, 42.802], [74.6, 42.8], [74.6 + 0.004, 42.8]]
    body = field_body(boundary={"geometry": {"type": "Polygon", "coordinates": [raw]}, "crs": "EPSG:4326", "source": "drawn"})
    client.post("/api/v1/land/import", json={"farms": farms, "fields": [body]}, headers=a)
    got = client.get(f"/api/v1/land/fields/{FIELD_A}", headers=a).json()["boundary"]["geometry"]["coordinates"][0]
    assert got[0] == [74.604, 42.8] and got[1] == [74.604, 42.802]
    r = client.post("/api/v1/land/import", json={"farms": farms, "fields": [body]}, headers=a)
    assert r.json()["conflicts"] == [] and r.json()["unchanged"] == 2
