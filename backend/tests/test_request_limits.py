"""Limits that keep the API responsive under load (backend/app/core/limits.py). Synthetic input, no network."""
import asyncio
import json
import re
import threading
import time
from pathlib import Path

import httpx
import pytest

from app.api import fields
from app.core import limits
from app.fieldanalysis import service
from app.main import app

BASE = "/api/v1/fields/analysis"
RING = [[74.35, 42.92], [74.354, 42.92], [74.354, 42.923], [74.35, 42.923], [74.35, 42.92]]  # fictional field
OBS = {"boundary": {"type": "Polygon", "coordinates": [RING]}, "from": "2026-06-01", "to": "2026-06-30"}


async def call_asgi(chunks, headers=(), path=f"{BASE}/soil", method="POST"):
    """Send body chunks straight to the app; returns (status, body, headers, number of chunks the app asked for)."""
    pulled, sent = 0, []

    async def receive():
        nonlocal pulled
        if pulled < len(chunks):
            pulled += 1
            return {"type": "http.request", "body": chunks[pulled - 1], "more_body": pulled < len(chunks)}
        await asyncio.sleep(3600)

    async def send(m):
        sent.append(m)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "headers": [(b"host", b"t"), (b"content-type", b"application/json"), *headers],
             "client": ("127.0.0.1", 1), "server": ("t", 80), "state": {}}
    await asyncio.wait_for(app(scope, receive, send), 20)
    start = next(m for m in sent if m["type"] == "http.response.start")
    return start["status"], b"".join(m.get("body", b"") for m in sent), dict(start["headers"]), pulled


def test_body_without_a_declared_size_is_refused_as_soon_as_it_passes_the_limit():
    status, body, headers, pulled = asyncio.run(call_asgi([b" " * 65536] * 100))
    assert status == 413 and json.loads(body)["detail"]["code"] == "too_large"
    assert pulled == 5  # 4 x 64 KB is the limit; the fifth chunk passes it and nothing more is read
    assert headers[b"cache-control"] == b"no-store"


def test_declared_size_over_the_limit_is_refused_without_reading():
    status, _, _, pulled = asyncio.run(call_asgi([b" " * 65536] * 100, [(b"content-length", b"6553600")]))
    assert (status, pulled) == (413, 0)


@pytest.mark.parametrize("value", [b"abc", b"-1", b""])
def test_unreadable_declared_size_is_refused(value):
    assert asyncio.run(call_asgi([b"{}"], [(b"content-length", value)]))[0] == 400


@pytest.mark.parametrize("path", ["/api/v1/land/import", "/api/v1/no-such-route", "/health"])
def test_the_limit_covers_every_route(path):
    assert asyncio.run(call_asgi([b" " * 65536] * 100, path=path))[0] == 413


@pytest.mark.parametrize("extra,refused", [(-1, False), (0, False), (1, True)])
@pytest.mark.parametrize("declared", [True, False])
def test_body_limit_boundary(extra, refused, declared):
    n = limits.MAX_BODY_BYTES + extra
    body = b'{"lat": 1' + b" " * (n - 10) + b"}"
    assert len(body) == n
    h = [(b"content-length", str(n).encode())] if declared else []
    status = asyncio.run(call_asgi([body[:1000], body[1000:]], h))[0]
    assert status == (413 if refused else 422)  # 422: the body was read whole and its content judged


def test_account_routes_accept_larger_copies_only_when_sync_is_on(monkeypatch):
    monkeypatch.delenv("DALA_LAND_SYNC", raising=False)
    assert limits.body_limit("/api/v1/land/import") == limits.MAX_BODY_BYTES
    monkeypatch.setenv("DALA_LAND_SYNC", "1")
    assert limits.body_limit("/api/v1/land/import") == limits.MAX_LAND_BODY_BYTES
    assert limits.body_limit("/api/v1/landing") == limits.body_limit(f"{BASE}/soil") == limits.MAX_BODY_BYTES


def test_refusal_keeps_cross_origin_headers(client):
    r = client.post(f"{BASE}/soil", content=b" " * (limits.MAX_BODY_BYTES + 1), headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 413 and r.headers["access-control-allow-origin"] == "http://localhost:3000"


def _dates(n):
    import datetime as dt
    return {(dt.date(2010, 1, 1) + dt.timedelta(days=i)).isoformat(): 1.0 for i in range(n)}


@pytest.mark.parametrize("name", ["userRain", "irrigationLog"])
def test_daily_records_are_limited_and_refused_not_cut(client, name):
    body = {"crop": "maize", "plantingDate": "2026-05-01", "today": "2026-07-01", "weather": [], "areaHa": 1,
            "layers": [{"topM": 0, "bottomM": 2, "thetaFc": 0.3, "thetaWp": 0.12}]}
    for n, expected in ((fields.MAX_DAILY_RECORDS, None), (fields.MAX_DAILY_RECORDS + 1, ["body", name])):
        r = client.post(f"{BASE}/water-balance", json={**body, name: _dates(n)})
        assert r.status_code == 422  # no weather is sent, so the accepted size ends in "no_weather"
        d = r.json()["detail"]
        assert (d["code"] == "no_weather") if expected is None else (d[0]["loc"] == expected)


def test_schedule_events_are_limited(client):
    def detail(n):
        r = client.post(f"{BASE}/water-balance", json={**PLAN, "schedules": {"a": _dates(n)}})
        assert r.status_code == 422
        return r.json()["detail"]
    for n in (fields.MAX_SCHEDULE_EVENTS - 1, fields.MAX_SCHEDULE_EVENTS):  # past the size check, the planner refuses the dates
        assert detail(n)["code"] == "schedule_in_past"
    assert detail(fields.MAX_SCHEDULE_EVENTS + 1)[0]["loc"][:2] == ["body", "schedules"]


# ------------------------------------------------------------------ gates

def test_gate_runs_a_fixed_number_queues_a_fixed_number_and_refuses_the_rest():
    async def go():
        gate, release, running, peak = limits.Gate("t", running=2, waiting=3, wait_s=5), asyncio.Event(), 0, 0

        async def job():
            nonlocal running, peak
            async with gate.hold():
                running += 1
                peak = max(peak, running)
                await release.wait()
                running -= 1

        tasks = [asyncio.create_task(job()) for _ in range(5)]
        await asyncio.sleep(0.01)
        t0 = time.monotonic()
        with pytest.raises(limits.Busy):
            async with gate.hold():
                pass
        assert time.monotonic() - t0 < 0.5
        release.set()
        await asyncio.gather(*tasks)
        assert peak == 2
        async with gate.hold():  # every place was given back
            pass
    asyncio.run(go())


def test_gate_gives_up_after_the_wait_and_cancelled_waiters_leave_no_trace():
    async def go():
        gate = limits.Gate("t", running=1, waiting=1, wait_s=0.05)
        async with gate.hold():
            with pytest.raises(limits.Busy):
                async with gate.hold():
                    pass
            gate.wait_s = 5
            t = asyncio.create_task(gate.hold().__aenter__())
            await asyncio.sleep(0.01)
            t.cancel()
            with pytest.raises(asyncio.CancelledError):
                await t
            assert gate.waiting_now == 0
        async with gate.hold():
            assert gate.waiting_now == 0
    asyncio.run(go())


def test_gate_works_again_on_a_new_event_loop():
    gate = limits.Gate("t", running=1, waiting=2, wait_s=1)

    async def go():
        async def job():
            async with gate.hold():
                await asyncio.sleep(0.01)
        await asyncio.gather(job(), job())
    asyncio.run(go())
    asyncio.run(go())


def test_the_gates_leave_worker_threads_for_other_pages():
    import anyio.to_thread

    async def total():
        return anyio.to_thread.current_default_thread_limiter().total_tokens
    assert sum(g.running for g in fields.GATES) <= asyncio.run(total()) / 2


def test_health_and_other_pages_answer_while_every_kind_of_analysis_is_full(monkeypatch):
    stop = threading.Event()

    def slow(*_a, **_k):
        stop.wait(20)
        return {}

    monkeypatch.setattr(service, "observations", slow)
    monkeypatch.setattr(service, "soil_prior", slow)

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", timeout=30) as c:
            tasks = [asyncio.create_task(c.post(f"{BASE}/observations", json=OBS)) for _ in range(45)]
            tasks += [asyncio.create_task(c.post(f"{BASE}/soil", json={"lat": 42.8, "lon": 74.6})) for _ in range(60)]
            try:
                await asyncio.sleep(0.5)
                t0 = time.monotonic()
                h = await asyncio.wait_for(c.get("/health"), 3)
                s = await asyncio.wait_for(c.get(f"{BASE}/status"), 3)  # uses the shared worker threads
                took = time.monotonic() - t0
            finally:
                stop.set()
            return h, s, took, await asyncio.gather(*tasks)

    h, s, took, done = asyncio.run(go())
    assert h.status_code == s.status_code == 200 and took < 3
    obs, soil = done[:45], done[45:]
    for rs, g in ((obs, fields.SATELLITE), (soil, fields.LOOKUPS)):
        assert sum(r.status_code == 200 for r in rs) == g.running + g.waiting
        refused = [r for r in rs if r.status_code != 200]
        assert all(r.status_code == 503 and r.json()["detail"]["code"] == "busy" and int(r.headers["retry-after"]) > 0 for r in refused)


def test_health_does_not_use_the_worker_threads():
    import inspect

    from app.main import health
    assert inspect.iscoroutinefunction(health)


def test_a_satellite_request_waits_long_enough_to_be_useful_and_answers_before_the_page_gives_up():
    run_ts = (Path(__file__).parents[2] / "frontend/lib/land/analysis/run.ts").read_text(encoding="utf-8")
    page_limits_s = [int(ms.replace("_", "")) / 1000 for path in ("/observations", "/history")
                     for ms in re.findall(rf'postJson<?[^(]*\("{path}".*?timeoutMs: ([\d_]+)', run_ts)]
    assert len(page_limits_s) == 2
    assert fields.SATELLITE.wait_s >= 60
    assert fields.SATELLITE.wait_s + 30 <= min(page_limits_s)  # time left to do the work after waiting


# ------------------------------------------------------------------ visitors who leave, wiring, error size

def test_a_waiter_whose_client_left_frees_its_place_and_never_runs():
    async def go():
        gate, left, ran = limits.Gate("t", running=1, waiting=1, wait_s=30), asyncio.Event(), []

        async def job():
            async with gate.hold(left.wait):
                ran.append(1)

        async with gate.hold():
            t = asyncio.create_task(job())
            await asyncio.sleep(0.01)
            assert gate.waiting_now == 1
            left.set()
            with pytest.raises(limits.Left):
                await asyncio.wait_for(t, 1)
            assert gate.waiting_now == 0
        async with gate.hold(left.wait):  # the running place came back too
            pass
        assert ran == []
    asyncio.run(go())


def test_a_place_that_frees_as_the_client_leaves_is_given_back():
    async def go():
        gate, left = limits.Gate("t", running=1, waiting=1, wait_s=30), asyncio.Event()
        first = gate.hold()
        await first.__aenter__()
        t = asyncio.create_task(gate.hold(left.wait).__aenter__())
        await asyncio.sleep(0.01)
        left.set()
        await first.__aexit__(None, None, None)
        await asyncio.wait([t], timeout=1)
        if not t.exception():
            pytest.fail("ran for a client that had left")
        assert gate.waiting_now == 0
        await asyncio.wait_for(gate.hold().__aenter__(), 1)
    asyncio.run(go())


def test_disconnected_requests_do_not_block_the_next_visitor_on_a_real_server(monkeypatch):
    import http.client
    import socket

    import uvicorn
    release, calls = threading.Event(), []

    def slow(*_a, **_k):
        calls.append(1)
        release.wait(20)
        return {}

    monkeypatch.setattr(service, "observations", slow)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()

    def wait_for(condition):
        end = time.monotonic() + 10
        while not condition() and time.monotonic() < end:
            time.sleep(0.02)
        assert condition()

    def post():
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        c.request("POST", f"{BASE}/observations", json.dumps(OBS), {"content-type": "application/json"})
        return c

    g = fields.SATELLITE
    try:
        wait_for(lambda: server.started)
        clients = [post() for _ in range(g.running + g.waiting)]
        wait_for(lambda: g.waiting_now == g.waiting and len(calls) == g.running)
        for c in clients:
            c.close()
        wait_for(lambda: g.waiting_now == 0)
        newcomer = post()
        wait_for(lambda: g.waiting_now == 1)
        release.set()
        assert newcomer.getresponse().status == 200
        assert len(calls) == g.running + 1
    finally:
        release.set()
        server.should_exit = True
        thread.join(10)


PLAN = {"crop": "maize", "plantingDate": "2026-05-01", "today": "2026-07-01", "weather": [], "areaHa": 1,
        "layers": [{"topM": 0, "bottomM": 2, "thetaFc": 0.3, "thetaWp": 0.12}]}


@pytest.mark.parametrize("path,body,gate", [
    ("observations", OBS, "SATELLITE"), ("history", OBS, "SATELLITE"),
    ("weather", {"lat": 42.8, "lon": 74.6}, "LOOKUPS"), ("soil", {"lat": 42.8, "lon": 74.6}, "LOOKUPS"),
    ("water-balance", PLAN, "BALANCES"),
])
def test_each_route_uses_its_own_gate(client, monkeypatch, path, body, gate):
    monkeypatch.setattr(fields, gate, limits.Gate("full", running=0, waiting=0))
    r = client.post(f"{BASE}/{path}", json=body)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "busy"


def test_a_long_list_of_input_errors_is_answered_briefly(client):
    for body in ({"boundary": {"type": "Polygon", "coordinates": [[["x"]] * 20_000]}, "from": "a", "to": "b"},
                 {**OBS, **{f"k{i}": 1 for i in range(5_000)}}):
        r = client.post(f"{BASE}/observations", json=body)
        assert r.status_code == 422 and len(r.json()["detail"]) <= 20 and len(r.content) < 10_000


def test_a_newcomer_is_not_refused_while_a_freed_place_is_being_handed_over():
    async def go():
        gate = limits.Gate("t", running=2, waiting=2, wait_s=5)
        running = [gate.hold(), gate.hold()]
        for h in running:
            await h.__aenter__()

        async def job():
            async with gate.hold(asyncio.Event().wait):
                pass

        waiters = [asyncio.create_task(job()) for _ in range(2)]
        await asyncio.sleep(0.01)
        for h in running:
            await h.__aexit__(None, None, None)
        await asyncio.wait_for(asyncio.gather(job(), *waiters), 1)
        await asyncio.sleep(0)
        assert gate.inside == gate.waiting_now == 0
        assert asyncio.all_tasks() == {asyncio.current_task()}  # nothing goes on watching for a disconnect
    asyncio.run(go())


def test_an_unreadable_boundary_stops_at_its_first_bad_point():
    from pydantic import ValidationError
    with pytest.raises(ValidationError) as e:
        fields.Polygon(type="Polygon", coordinates=[[["x", "y"]] * 1000])
    assert e.value.error_count() <= 2  # the first point only


def test_a_job_that_fails_gives_its_place_back():
    async def go():
        gate = limits.Gate("t", running=1, waiting=0)
        for _ in range(3):
            with pytest.raises(ValueError):
                async with gate.hold():
                    raise ValueError
        async with gate.hold():
            assert gate.inside == 1
        assert gate.inside == 0
    asyncio.run(go())


def test_the_chosen_limits():
    """Decision D-API-01. Changing a number here means changing the decision and the API reference too."""
    assert (limits.MAX_BODY_BYTES, limits.MAX_LAND_BODY_BYTES) == (256 * 1024, 5 * 1024 * 1024)
    assert (fields.MAX_DAILY_RECORDS, fields.MAX_SCHEDULE_EVENTS) == (4000, 60)
    assert {g.name: (g.running, g.waiting, g.wait_s) for g in fields.GATES} == {
        "satellite": (2, 8, 60), "lookups": (12, 24, 20), "balances": (4, 24, 20), "ranges": (1, 24, 5)}
