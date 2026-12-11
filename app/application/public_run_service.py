"""Serve the newest scenario run from a short cache (ADR 0116, decision 5).

One lock covers the read, so a burst of requests causes one read: the others
wait for it and then find a fresh entry. An empty answer and a failed read are
held for the window like a snapshot, so a database that is down, or one with
no run in it, is not asked harder as traffic grows. The caller that made a
failed read gets the original error, so the log of the route keeps the cause.
Callers served from a held failure get PublicRunUnavailable, which carries
nothing of it. The window starts when the read ends, so a slow read does not
leave an entry that is already out of date. A clock that steps back counts as
expired.
A caller waits for a read in progress no longer than
RUN_READ_WAIT_SECONDS, and then gets PublicRunUnavailable.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from dataclasses import dataclass

from app.application.public_read_port import PublicReadPort, PublicRunSnapshot

RUN_CACHE_WINDOW_SECONDS = 5.0
RUN_READ_WAIT_SECONDS = 2.0


class PublicRunUnavailable(Exception):
    """The run could not be read, now or within the window of a failed read."""


@dataclass(frozen=True, slots=True)
class _Entry:
    stored_at: float
    snapshot: PublicRunSnapshot | None
    failed: bool


class PublicRunService:
    def __init__(
        self,
        port: PublicReadPort,
        clock: Callable[[], float],
        window_seconds: float = RUN_CACHE_WINDOW_SECONDS,
        wait_seconds: float = RUN_READ_WAIT_SECONDS,
    ) -> None:
        if not (math.isfinite(window_seconds) and window_seconds > 0):
            raise ValueError("the window must be positive and finite")
        if not (math.isfinite(wait_seconds) and wait_seconds > 0):
            raise ValueError("the wait must be positive and finite")
        self._port = port
        self._clock = clock
        self._window_seconds = window_seconds
        self._wait_seconds = wait_seconds
        self._lock = threading.Lock()
        self._entry: _Entry | None = None

    def latest_run(self) -> PublicRunSnapshot | None:
        if not self._lock.acquire(timeout=self._wait_seconds):
            raise PublicRunUnavailable
        try:
            entry = self._entry
            if entry is not None and self._is_fresh(entry):
                if entry.failed:
                    raise PublicRunUnavailable
                return entry.snapshot
            try:
                snapshot = self._port.read_latest_run()
            except Exception:
                self._entry = _Entry(self._clock(), None, True)
                raise
            self._entry = _Entry(self._clock(), snapshot, False)
            return snapshot
        finally:
            self._lock.release()

    def _is_fresh(self, entry: _Entry) -> bool:
        age = self._clock() - entry.stored_at
        return 0 <= age < self._window_seconds
