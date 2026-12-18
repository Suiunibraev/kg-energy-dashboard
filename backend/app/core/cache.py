"""A tiny thread-safe TTL cache. Upstream sources are slow (OWID is a ~10 MB CSV), so each
loader result is kept in memory and every derived calculation is memoised against it."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any


class TTLCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key_locks: dict[str, threading.Lock] = {}
        self._items: dict[str, tuple[float, float, Any]] = {}

    def get_or_set(self, key: str, ttl: float, factory: Callable[[], Any]) -> tuple[Any, float, bool]:
        """Return (value, stored_at_epoch, was_cached)."""
        with self._lock:
            key_lock = self._key_locks.setdefault(key, threading.Lock())
        with key_lock:
            now = time.time()
            item = self._items.get(key)
            if item and now - item[0] < ttl:
                return item[2], item[1], True
            value = factory()
            self._items[key] = (now, now, value)
            return value, now, False

    def stored_at(self, key: str) -> float | None:
        item = self._items.get(key)
        return item[1] if item else None

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


cache = TTLCache()
