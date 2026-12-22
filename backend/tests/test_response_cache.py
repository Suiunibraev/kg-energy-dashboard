"""Kept dashboard answers: what is kept, for how long, and what never is."""

import asyncio
import re
from pathlib import Path

import pytest

from app.core import response_cache as rc
from app.core.cache import cache

PATH = "/api/v1/overview"


class Upstream:
    """Counts calls and answers with the call number."""

    def __init__(self, status=200, body=None, during=None):
        self.calls, self.status, self.body, self.during = 0, status, body, during

    async def __call__(self, scope, receive, send):
        self.calls += 1
        if self.during:
            self.during()
        body = self.body if self.body is not None else str(self.calls).encode()
        await send({"type": "http.response.start", "status": self.status, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": body[:1], "more_body": True})
        await send({"type": "http.response.body", "body": body[1:]})


def ask(app, path=PATH, query=b"", method="GET"):
    out = []

    async def send(m):
        out.append(m)

    asyncio.run(app({"type": "http", "method": method, "path": path, "query_string": query, "headers": []}, None, send))
    return out[0]["status"], b"".join(m.get("body", b"") for m in out[1:])


@pytest.fixture
def versions(monkeypatch):
    v = {"national": 1.0, "water": 1.0}
    monkeypatch.setattr(cache, "stored_at", v.get)
    return v


def test_second_visitor_gets_the_same_answer_without_work(versions):
    up = Upstream()
    app = rc.ResponseCache(up)
    assert ask(app) == ask(app) == (200, b"1")
    assert up.calls == 1
    assert ask(app, query=b"scenario=Dry")[1] == b"2"  # another query is another answer


def test_expires_at_the_time_limit(versions):
    now = [0.0]
    app = rc.ResponseCache(Upstream(), clock=lambda: now[0])  # the limit the app uses: 10 minutes
    ask(app)
    now[0] = 599.9
    assert ask(app)[1] == b"1"
    now[0] = 600.0
    assert ask(app)[1] == b"2"


@pytest.mark.parametrize("dataset", ["national", "water"])
def test_dropped_when_a_dataset_reloads(versions, dataset):
    app = rc.ResponseCache(Upstream())
    ask(app)
    versions[dataset] = 2.0
    assert ask(app)[1] == b"2"
    assert ask(app)[1] == b"2"


def test_answer_made_during_a_reload_is_not_kept(versions):
    up = Upstream(during=lambda: versions.update(national=versions["national"] + 1))
    app = rc.ResponseCache(up)
    ask(app)
    up.during = None
    assert ask(app)[1] == b"2"


def test_first_load_after_a_start_is_kept(versions):
    versions.update(national=None, water=None)
    app = rc.ResponseCache(Upstream(during=lambda: versions.update(national=1.0, water=1.0)))
    ask(app)
    assert ask(app)[1] == b"1"


@pytest.mark.parametrize("status", [404, 422, 500, 503])
def test_errors_are_never_kept(versions, status):
    up = Upstream(status)
    app = rc.ResponseCache(up)
    ask(app), ask(app)
    assert up.calls == 2


@pytest.mark.parametrize("path,method", [
    ("/api/v1/fields/analysis/status", "GET"), ("/api/v1/fields/analysis/observations", "POST"), ("/api/v1/land/farms", "GET"),
    ("/api/v1/electricity/briefing.pdf", "GET"), ("/api/v1/exports/national.csv", "GET"), ("/health", "GET"), (PATH, "HEAD"), (PATH, "POST"),
])
def test_other_requests_always_reach_the_app(versions, path, method):
    up = Upstream()
    app = rc.ResponseCache(up)
    ask(app, path, method=method), ask(app, path, method=method)
    assert up.calls == 2


def test_memory_is_bounded(versions):
    app = rc.ResponseCache(Upstream())
    for i in range(rc.MAX_ITEMS + 10):
        ask(app, query=f"q={i}".encode())
    assert len(app._items) == rc.MAX_ITEMS
    for size, kept in ((rc.MAX_BODY_BYTES, 1), (rc.MAX_BODY_BYTES + 1, 0)):
        big = rc.ResponseCache(Upstream(body=b"x" * size))
        assert len(ask(big)[1]) == size
        assert len(big._items) == kept
    for length, kept in ((rc.MAX_QUERY_BYTES, 1), (rc.MAX_QUERY_BYTES + 1, 0)):
        long = rc.ResponseCache(Upstream())
        ask(long, query=b"q" * length)
        assert len(long._items) == kept


def test_cached_paths_exist_and_are_public_dashboard_routes(client):
    known = set(client.app.openapi()["paths"])
    assert rc.CACHED_PATHS <= known
    assert not [p for p in rc.CACHED_PATHS if "/fields/" in p or "/land/" in p]


def test_real_app_keeps_answers_but_not_encoding_or_origin(client, monkeypatch):
    from app.api import overview

    first = client.get(PATH, headers={"Origin": "https://a.vercel.app", "Accept-Encoding": "gzip"})
    monkeypatch.setattr(overview, "calculate_security_index", lambda *_a: 1 / 0)  # any recalculation would fail
    client.get(PATH, headers={"Accept-Encoding": "gzip"})  # a compressed hit must not alter the kept answer
    plain = client.get(PATH, headers={"Origin": "https://b.vercel.app", "Accept-Encoding": "identity"})
    assert first.status_code == plain.status_code == 200
    assert first.json() == plain.json()
    assert first.headers["content-encoding"] == "gzip" and "content-encoding" not in plain.headers
    assert int(plain.headers["content-length"]) == len(plain.content)
    assert plain.headers["access-control-allow-origin"] == "https://b.vercel.app"


def test_image_limits_allocator_pools():
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
    assert re.search(r"^ENV MALLOC_ARENA_MAX=2$", dockerfile, re.M)
