"""Limits that keep one small server responsive: request size and work admitted at the same time.

``BodyLimit`` reads each request body itself, counts it as it arrives and refuses it at the limit, before
any JSON is parsed. ``Gate`` admits a fixed number of slow jobs; a fixed number of others wait on the event
loop, holding no worker thread, and the rest are told at once that the service is busy.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

from starlette.responses import JSONResponse

MAX_BODY_BYTES = 256 * 1024
# A cloud copy sends up to 100 fields in one request. Used only while account sync is switched on.
MAX_LAND_BODY_BYTES = 5 * 1024 * 1024
LAND_PREFIX = "/api/v1/land/"


def body_limit(path: str) -> int:
    if path.startswith(LAND_PREFIX) and os.environ.get("DALA_LAND_SYNC") == "1":
        return MAX_LAND_BODY_BYTES
    return MAX_BODY_BYTES


def _refusal(status: int, code: str, message: str) -> JSONResponse:
    # The rest of the body is not read, so the connection cannot be used again.
    return JSONResponse({"detail": {"code": code, "message": message}}, status_code=status,
                        headers={"Cache-Control": "no-store", "Connection": "close"})


class BodyLimit:
    """ASGI middleware: hands the app a complete body of at most ``body_limit(path)`` bytes."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = body_limit(scope["path"])
        declared = next((v for k, v in scope["headers"] if k == b"content-length"), None)
        if declared is not None and not declared.isdigit():
            return await _refusal(400, "bad_request", "unreadable content length")(scope, receive, send)
        too_large = _refusal(413, "too_large", "request body too large")
        if declared is not None and int(declared[:20]) > limit:
            return await too_large(scope, receive, send)
        body = bytearray()
        more = True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return None  # the client left before the body was complete
            body += message.get("body", b"")
            if len(body) > limit:
                return await too_large(scope, receive, send)
            more = message.get("more_body", False)
        pending = {"type": "http.request", "body": bytes(body), "more_body": False}

        async def replay():
            nonlocal pending
            if pending is not None:
                message, pending = pending, None
                return message
            return await receive()

        return await self.app(scope, replay, send)


class Busy(Exception):
    """No place to run or wait for this job; the caller should answer "try again shortly"."""


class Left(Exception):
    """The client went away while its job was waiting, so the job must not run."""


class Gate:
    """``async with gate.hold():`` runs the block in one of ``running`` places. When all are taken, up to
    ``waiting`` callers wait at most ``wait_s`` seconds; others get :class:`Busy` immediately."""

    def __init__(self, name: str, *, running: int, waiting: int, wait_s: float = 20.0):
        self.name, self.running, self.waiting, self.wait_s = name, running, waiting, wait_s
        self.inside = self.waiting_now = 0  # running and waiting together; waiting only
        self._loop: asyncio.AbstractEventLoop | None = None
        self._places: asyncio.Semaphore | None = None

    def _semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._places is None or self._loop is not loop:  # a semaphore belongs to one event loop
            self._loop, self._places = loop, asyncio.Semaphore(self.running)
            self.inside = self.waiting_now = 0
        return self._places

    @asynccontextmanager
    async def hold(self, left: Callable[[], Awaitable[object]] | None = None):
        """``left`` returns once the client has gone. It is watched only while waiting: a job that has
        started keeps its place until it ends, because its thread cannot be stopped."""
        places = self._semaphore()
        if self.inside >= self.running + self.waiting:
            raise Busy(self.name)
        self.inside += 1
        try:
            if places.locked():
                await self._wait(places, left)
            else:
                await places.acquire()  # a place is free: returns without waiting
            try:
                yield
            finally:
                places.release()
        finally:
            self.inside -= 1

    async def _wait(self, places: asyncio.Semaphore, left) -> None:
        self.waiting_now += 1
        place = asyncio.ensure_future(places.acquire())
        gone = asyncio.ensure_future(left()) if left else None
        kept = False
        try:
            await asyncio.wait({place, gone} - {None}, timeout=self.wait_s, return_when=asyncio.FIRST_COMPLETED)
            if gone is not None and gone.done():
                raise Left(self.name)
            if not place.done():
                raise Busy(self.name)
            kept = True
        finally:
            self.waiting_now -= 1
            if gone is not None:
                gone.cancel()
            if not kept and not place.cancel():  # the place arrived at the same moment: give it back
                places.release()
