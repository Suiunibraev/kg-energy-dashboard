"""Finished answers of the public dashboard endpoints, kept in memory for a few minutes.

The data behind these endpoints reloads every hour or six hours, but each page visit used to recalculate
and re-serialise the same answers. ``ResponseCache`` replays the first answer to later visitors.

Only the GET paths in ``CACHED_PATHS`` are kept: public national data, the same for everyone. Field analysis
and account routes never pass through here. Only complete 200 answers are kept, and an answer is dropped as
soon as either dataset behind it has been reloaded.
"""

from __future__ import annotations

import time
from collections import OrderedDict

from app.core.cache import cache

TTL_S = 600.0
MAX_ITEMS = 64  # distinct path and query pairs; the least recently used goes first
MAX_BODY_BYTES = 256 * 1024
MAX_QUERY_BYTES = 200
CACHED_PATHS = frozenset("/api/v1" + p for p in (
    "/status", "/sources", "/geography", "/overview",
    "/water/flow", "/water/seasons", "/water/reservoirs", "/water/carryover",
    "/electricity/balance", "/electricity/forecast", "/electricity/risk", "/electricity/regions",
))


def _data_version() -> tuple:
    """When each dataset was loaded; read without loading anything."""
    return cache.stored_at("national"), cache.stored_at("water")


class ResponseCache:
    """ASGI middleware. Add it before GZip and CORS so those still run for every request: a kept answer
    is plain and carries no header that belongs to one visitor's origin or encoding."""

    def __init__(self, app, ttl_s: float = TTL_S, clock=time.monotonic):
        self.app, self.ttl_s, self.clock = app, ttl_s, clock
        self._items: OrderedDict[tuple, tuple] = OrderedDict()  # touched only on the event loop

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "GET" or scope["path"] not in CACHED_PATHS
                or len(scope["query_string"]) > MAX_QUERY_BYTES):
            return await self.app(scope, receive, send)
        key = (scope["path"], scope["query_string"])
        hit = self._items.get(key)
        if hit is not None:
            stored_at, version, start, body = hit
            if self.clock() - stored_at < self.ttl_s and version == _data_version():
                self._items.move_to_end(key)
                await send({**start, "headers": list(start["headers"])})
                return await send({"type": "http.response.body", "body": body})
            del self._items[key]

        start, chunks, size = None, [], 0
        before = _data_version()

        async def record(message):
            nonlocal start, size
            if message["type"] == "http.response.start":
                start = {**message, "headers": list(message.get("headers", []))}
            elif message["type"] == "http.response.body":
                size += len(message.get("body", b""))
                if size <= MAX_BODY_BYTES:
                    chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    self._keep(key, before, start, chunks, size)
            await send(message)

        return await self.app(scope, receive, record)

    def _keep(self, key, before, start, chunks, size) -> None:
        version = _data_version()
        # A reload while the answer was being made could mix old and new data, so it is not kept. The first
        # load after a start is not a reload: there was nothing older to mix in.
        reloaded = any(b is not None and b != v for b, v in zip(before, version))
        if start is None or start["status"] != 200 or size > MAX_BODY_BYTES or reloaded:
            return
        self._items[key] = (self.clock(), version, start, b"".join(chunks))
        self._items.move_to_end(key)
        while len(self._items) > MAX_ITEMS:
            self._items.popitem(last=False)
