"""Tests of the cache in front of the snapshot read (ADR 0116, decision 5)."""

from __future__ import annotations

import threading
from collections import Counter
from typing import cast

import pytest

from app.application.public_read_port import (
    PublicReadPort,
    PublicRunSnapshot,
    RunSnapshotRefused,
)
from app.application.public_run_service import (
    RUN_CACHE_WINDOW_SECONDS,
    PublicRunService,
    PublicRunUnavailable,
)

Outcome = PublicRunSnapshot | Exception | None
WINDOW = 4.0


def make_snapshot() -> PublicRunSnapshot:
    # The service never looks inside a snapshot, so each test needs only a
    # value that can be told apart from the others by identity.
    return cast(PublicRunSnapshot, object())


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakePort:
    def __init__(self, *outcomes: Outcome) -> None:
        self._outcomes = outcomes
        self.calls = 0
        self.block = False
        self.entered = threading.Event()
        self.release = threading.Event()

    def read_latest_run(self) -> PublicRunSnapshot | None:
        self.calls += 1
        index = self.calls
        self.entered.set()
        if self.block:
            self.release.wait(timeout=5)
        outcome = self._outcomes[min(index, len(self._outcomes)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_service(
    port: FakePort, clock: FakeClock, window: float = WINDOW
) -> PublicRunService:
    return PublicRunService(cast(PublicReadPort, port), clock, window)


def test_the_window_is_a_named_constant_with_a_pinned_value() -> None:
    assert RUN_CACHE_WINDOW_SECONDS == 5.0


def test_the_first_call_reads_once_and_returns_the_snapshot() -> None:
    snapshot = make_snapshot()
    port = FakePort(snapshot)
    service = make_service(port, FakeClock())
    assert service.latest_run() is snapshot
    assert port.calls == 1


def test_a_call_inside_the_window_is_served_from_the_cache() -> None:
    snapshot = make_snapshot()
    port = FakePort(snapshot, make_snapshot())
    clock = FakeClock()
    service = make_service(port, clock)
    service.latest_run()
    clock.advance(3.5)
    assert service.latest_run() is snapshot
    assert port.calls == 1


def test_a_call_at_the_end_of_the_window_reads_again() -> None:
    first, second = make_snapshot(), make_snapshot()
    port = FakePort(first, second)
    clock = FakeClock()
    service = make_service(port, clock)
    assert service.latest_run() is first
    clock.advance(3.5)
    assert service.latest_run() is first
    clock.advance(0.5)
    assert service.latest_run() is second
    assert port.calls == 2


def test_the_default_window_is_the_named_constant() -> None:
    first, second = make_snapshot(), make_snapshot()
    port = FakePort(first, second)
    clock = FakeClock()
    service = PublicRunService(cast(PublicReadPort, port), clock)
    service.latest_run()
    clock.advance(RUN_CACHE_WINDOW_SECONDS - 0.5)
    assert service.latest_run() is first
    clock.advance(0.5)
    assert service.latest_run() is second


def test_no_run_recorded_is_held_for_the_window_like_a_snapshot() -> None:
    port = FakePort(None, make_snapshot())
    service = make_service(port, FakeClock())
    assert service.latest_run() is None
    assert service.latest_run() is None
    assert port.calls == 1


def test_a_clock_that_steps_back_does_not_extend_the_cache() -> None:
    first, second = make_snapshot(), make_snapshot()
    port = FakePort(first, second)
    clock = FakeClock()
    service = make_service(port, clock)
    service.latest_run()
    clock.advance(-1.0)
    assert service.latest_run() is second
    assert port.calls == 2


def test_the_caller_that_made_a_failed_read_gets_the_original_error() -> None:
    failure = RuntimeError("database down")
    service = make_service(FakePort(failure), FakeClock())
    with pytest.raises(RuntimeError) as caught:
        service.latest_run()
    assert caught.value is failure


def test_a_failed_read_is_held_for_the_window() -> None:
    port = FakePort(RuntimeError("database down"), make_snapshot())
    clock = FakeClock()
    service = make_service(port, clock)
    with pytest.raises(RuntimeError):
        service.latest_run()
    clock.advance(3.5)
    with pytest.raises(PublicRunUnavailable):
        service.latest_run()
    assert port.calls == 1


def test_the_read_is_tried_again_when_the_window_of_a_failure_ends() -> None:
    snapshot = make_snapshot()
    port = FakePort(RuntimeError("database down"), snapshot)
    clock = FakeClock()
    service = make_service(port, clock)
    with pytest.raises(RuntimeError):
        service.latest_run()
    clock.advance(4.0)
    assert service.latest_run() is snapshot
    assert port.calls == 2


def test_a_refused_snapshot_is_held_like_any_failed_read() -> None:
    port = FakePort(RunSnapshotRefused("events"), make_snapshot())
    service = make_service(port, FakeClock())
    with pytest.raises(RunSnapshotRefused):
        service.latest_run()
    with pytest.raises(PublicRunUnavailable):
        service.latest_run()
    assert port.calls == 1


def test_the_error_held_for_the_window_says_nothing_of_the_failure() -> None:
    port = FakePort(RuntimeError("password=hunter2"))
    service = make_service(port, FakeClock())
    with pytest.raises(RuntimeError):
        service.latest_run()
    with pytest.raises(PublicRunUnavailable) as held:
        service.latest_run()
    assert "hunter2" not in repr(held.value)
    assert held.value.__cause__ is None
    assert held.value.__context__ is None


@pytest.mark.parametrize("window", [0.0, -1.0, float("nan"), float("inf")])
def test_a_window_that_is_not_positive_and_finite_is_refused(window: float) -> None:
    with pytest.raises(ValueError):
        make_service(FakePort(), FakeClock(), window)


class Collector:
    def __init__(self) -> None:
        self.results: list[PublicRunSnapshot | None] = []
        self.errors: list[Exception] = []

    def call(self, service: PublicRunService) -> None:
        try:
            self.results.append(service.latest_run())
        except (RuntimeError, PublicRunUnavailable) as error:
            self.errors.append(error)


def start(service: PublicRunService, seen: Collector) -> threading.Thread:
    thread = threading.Thread(target=seen.call, args=(service,), daemon=True)
    thread.start()
    return thread


def test_requests_that_arrive_during_a_read_wait_for_it() -> None:
    snapshot = make_snapshot()
    port = FakePort(snapshot)
    port.block = True
    service = make_service(port, FakeClock())
    seen = Collector()
    leader = start(service, seen)
    assert port.entered.wait(timeout=2)
    waiters = [start(service, seen) for _ in range(6)]
    waiters[0].join(timeout=0.3)
    assert all(waiter.is_alive() for waiter in waiters)
    assert port.calls == 1
    port.release.set()
    for thread in [leader, *waiters]:
        thread.join(timeout=5)
        assert not thread.is_alive()
    assert seen.errors == []
    assert len(seen.results) == 7
    assert all(result is snapshot for result in seen.results)
    assert port.calls == 1


def test_requests_that_waited_for_a_failed_read_do_not_start_another() -> None:
    port = FakePort(RuntimeError("database down"))
    port.block = True
    service = make_service(port, FakeClock())
    seen = Collector()
    leader = start(service, seen)
    assert port.entered.wait(timeout=2)
    waiters = [start(service, seen) for _ in range(4)]
    waiters[0].join(timeout=0.3)
    assert port.calls == 1
    port.release.set()
    for thread in [leader, *waiters]:
        thread.join(timeout=5)
        assert not thread.is_alive()
    assert seen.results == []
    assert Counter(type(error) for error in seen.errors) == {
        RuntimeError: 1,
        PublicRunUnavailable: 4,
    }
    assert port.calls == 1


def test_the_wait_for_a_read_in_progress_is_pinned() -> None:
    from app.application import public_run_service as run_module

    assert run_module.RUN_READ_WAIT_SECONDS == 2.0


@pytest.mark.parametrize("wait", [0.0, -1.0, float("inf"), float("nan")])
def test_a_wait_that_is_not_positive_and_finite_is_refused(wait: float) -> None:
    with pytest.raises(ValueError):
        PublicRunService(object(), lambda: 0.0, wait_seconds=wait)


def test_a_caller_does_not_wait_for_a_slow_read_without_end() -> None:
    import threading

    started = threading.Event()
    release = threading.Event()
    outcome: list[object] = []

    class SlowPort:
        def read_latest_run(self) -> None:
            started.set()
            release.wait(5.0)

    service = PublicRunService(SlowPort(), lambda: 0.0, wait_seconds=0.05)

    def wait_for_the_run() -> None:
        try:
            outcome.append(service.latest_run())
        except PublicRunUnavailable as error:
            outcome.append(error)

    leader = threading.Thread(target=service.latest_run)
    waiter = threading.Thread(target=wait_for_the_run)
    leader.start()
    try:
        assert started.wait(2.0)
        waiter.start()
        waiter.join(1.0)

        assert not waiter.is_alive()
        assert [type(item) for item in outcome] == [PublicRunUnavailable]
    finally:
        release.set()
        leader.join(5.0)
        if waiter.ident is not None:
            waiter.join(5.0)
