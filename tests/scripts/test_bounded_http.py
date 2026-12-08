"""
The bounded exchange of the lease scenario transport (ADR 0114): no redirect, no proxy, an IP
address only, at most a cap of bytes read, and a total time on top of the time of each socket
operation.
"""

from __future__ import annotations

import contextlib
import socket
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import bounded_http
from scripts.bounded_http import send


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        server = self.server
        assert isinstance(server, _Server)
        server.received.append((self.path, self.headers.get("Authorization")))
        if server.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", server.location)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if server.mode == "silent":
            server.stop.wait()
            return
        if server.mode == "raw":
            try:
                self.wfile.write(server.raw)
            except OSError:
                return
            return
        if server.mode == "header_drip":
            try:
                self.wfile.write(b"HTTP/1.0 200 OK\r\nX-Pad: ")
                for _ in range(server.drips):
                    if server.stop.wait(server.interval):
                        return
                    self.wfile.write(b"a")
                self.wfile.write(b"\r\n\r\n")
            except OSError:
                return
            return
        self.send_response(server.status)
        try:
            if server.mode == "plain":
                length = len(server.body) if server.declared < 0 else server.declared
                self.send_header("Content-Length", str(length))
                self.end_headers()
                self.wfile.write(server.body)
            elif server.mode == "endless":
                self.end_headers()
                while not server.stop.is_set():
                    self.wfile.write(b"x" * 8192)
            else:
                self.send_header("Content-Length", str(server.drips))
                self.end_headers()
                for _ in range(server.drips):
                    if server.stop.wait(server.interval):
                        return
                    self.wfile.write(b"x")
        except OSError:
            return


class _Server(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.mode = "plain"
        self.status = 200
        self.body = b""
        self.raw = b""
        self.declared = -1
        self.location = ""
        self.drips = 0
        self.interval = 0.0
        self.stop = threading.Event()
        self.received: list[tuple[str, str | None]] = []


@pytest.fixture
def start() -> Iterator[Callable[[], _Server]]:
    running: list[_Server] = []

    def make() -> _Server:
        server = _Server()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        running.append(server)
        return server

    yield make
    for server in running:
        server.stop.set()
        server.shutdown()
        server.server_close()


def _send(
    server: _Server, cap: int, *, timeout: float = 2.0, total: float = 5.0
) -> tuple[int, str]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{server.server_port}/answer",
        headers={"Authorization": "Bearer canary"},
        method="GET",
    )
    return send(request, timeout=timeout, total_timeout=total, cap=cap)


def test_an_answer_longer_than_one_chunk_is_returned_whole(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.body = b"a" * 10_000

    assert _send(server, cap=20_000) == (200, "a" * 10_000)
    assert server.received == [("/answer", "Bearer canary")]


def test_an_answer_of_exactly_the_cap_is_returned(start: Callable[[], _Server]) -> None:
    server = start()
    server.body = b"a" * 100

    assert _send(server, cap=100) == (200, "a" * 100)


def test_an_answer_one_byte_over_the_cap_is_a_status_of_zero(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.body = b"a" * 101

    assert _send(server, cap=100) == (0, "transport error: ResponseTooLargeError")


def test_an_error_answer_within_the_cap_keeps_its_status(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.status = 422
    server.body = b'{"detail": "no"}'

    assert _send(server, cap=100) == (422, '{"detail": "no"}')


def test_an_error_answer_over_the_cap_is_a_status_of_zero(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.status = 500
    server.body = b"a" * 101

    assert _send(server, cap=100) == (0, "transport error: ResponseTooLargeError")


def test_an_endless_answer_is_refused_without_reading_to_the_end(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.mode = "endless"
    outcome: list[tuple[int, str]] = []
    thread = threading.Thread(target=lambda: outcome.append(_send(server, cap=1000)), daemon=True)
    thread.start()
    thread.join(timeout=5)
    blocked = thread.is_alive()
    server.stop.set()
    thread.join(timeout=5)

    assert not blocked, "send did not return for an endless answer"
    assert outcome == [(0, "transport error: ResponseTooLargeError")]


def test_a_slow_trickle_is_cut_off_by_the_total_time(start: Callable[[], _Server]) -> None:
    server = start()
    server.mode = "drip"
    server.drips = 20
    server.interval = 0.3
    began = time.monotonic()

    result = _send(server, cap=1000, timeout=2.0, total=1.0)

    assert result == (0, "transport error: ResponseTooSlowError")
    assert time.monotonic() - began < 3.0


def test_a_slow_drip_of_the_header_is_cut_off_by_the_total_time(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.mode = "header_drip"
    server.drips = 20
    server.interval = 0.3
    began = time.monotonic()

    result = _send(server, cap=1000, timeout=2.0, total=1.0)

    assert result == (0, "transport error: ResponseTooSlowError")
    assert time.monotonic() - began < 2.0


def test_a_status_other_than_200_is_returned_as_it_is(start: Callable[[], _Server]) -> None:
    server = start()
    server.status = 201
    server.body = b'{"id": "x"}'

    assert _send(server, cap=100) == (201, '{"id": "x"}')


def test_an_answer_that_is_not_text_is_a_status_of_zero(start: Callable[[], _Server]) -> None:
    server = start()
    server.body = b"\xff\xfe\xfd"

    assert _send(server, cap=100) == (0, "transport error: UnicodeDecodeError")


def test_an_answer_that_is_not_http_is_a_status_of_zero(start: Callable[[], _Server]) -> None:
    server = start()
    server.mode = "raw"
    server.raw = b"this is not http\r\n\r\n"

    assert _send(server, cap=100) == (0, "transport error: BadStatusLine")


def test_a_silent_server_is_cut_off_by_the_total_time(start: Callable[[], _Server]) -> None:
    server = start()
    server.mode = "silent"
    began = time.monotonic()

    result = _send(server, cap=100, timeout=5.0, total=0.5)

    assert result == (0, "transport error: ResponseTooSlowError")
    assert time.monotonic() - began < 2.0


def test_a_silent_server_is_cut_off_by_the_time_of_one_operation(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.mode = "silent"
    began = time.monotonic()

    result = _send(server, cap=100, timeout=0.5, total=5.0)

    assert result == (0, "transport error: TimeoutError")
    assert time.monotonic() - began < 2.0


def test_a_total_time_that_has_already_passed_is_cut_off_at_once(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.body = b"ok"

    assert _send(server, cap=100, total=0.0) == (0, "transport error: ResponseTooSlowError")


def test_a_wait_with_exactly_no_time_left_is_cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    left, right = socket.socketpair()
    monkeypatch.setattr(bounded_http, "time", SimpleNamespace(monotonic=lambda: 100.0))
    waiting = bounded_http._DeadlineSocket(left.detach(), 100.0, 1.0)
    try:
        with pytest.raises(bounded_http.ResponseTooSlowError):
            waiting.recv_into(bytearray(4))
    finally:
        waiting.close()
        right.close()


def test_a_read_asks_for_one_chunk_at_a_time_and_never_past_the_cap() -> None:
    asked: list[int] = []

    def read1(size: int) -> bytes:
        asked.append(size)
        return b"x" * size

    with pytest.raises(bounded_http.ResponseTooLargeError):
        bounded_http._read_text(read1, 10_000)

    assert asked == [4096, 4096, 1809]


def test_a_request_that_the_server_never_reads_is_cut_off_by_the_total_time() -> None:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    began = time.monotonic()
    try:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        request = urllib.request.Request(
            f"http://127.0.0.1:{listener.getsockname()[1]}/answer",
            data=b"x" * 32_000_000,
            method="POST",
        )

        result = send(request, timeout=2.0, total_timeout=0.5, cap=100)
    finally:
        listener.close()

    assert result == (0, "transport error: ResponseTooSlowError")
    assert time.monotonic() - began < 1.5


@pytest.mark.parametrize("scheme", ["https", "ftp"])
def test_a_scheme_without_a_handler_makes_no_connection(scheme: str) -> None:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        request = urllib.request.Request(
            f"{scheme}://127.0.0.1:{listener.getsockname()[1]}/answer", method="GET"
        )

        result = send(request, timeout=0.5, total_timeout=5.0, cap=100)

        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()
    finally:
        listener.close()

    assert result == (0, "transport error: URLError")


@pytest.mark.parametrize("status", [200, 422])
def test_an_answer_shorter_than_its_declared_length_is_a_status_of_zero(
    status: int, start: Callable[[], _Server]
) -> None:
    server = start()
    server.status = status
    server.body = b"abc"
    server.declared = 10

    assert _send(server, cap=100) == (0, "transport error: IncompleteRead")


def test_a_chunked_answer_that_stops_early_is_a_status_of_zero(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.mode = "raw"
    server.raw = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n"

    assert _send(server, cap=100) == (0, "transport error: IncompleteRead")


def test_an_answer_ended_only_by_the_close_of_the_connection_is_a_status_of_zero(
    start: Callable[[], _Server],
) -> None:
    server = start()
    server.mode = "raw"
    server.raw = b"HTTP/1.0 200 OK\r\n\r\nabc"

    assert _send(server, cap=100) == (0, "transport error: ResponseLengthUnknownError")


def test_a_complete_chunked_answer_is_returned(start: Callable[[], _Server]) -> None:
    server = start()
    server.mode = "raw"
    server.raw = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n"

    assert _send(server, cap=100) == (200, "hello")


@contextlib.contextmanager
def _full_listener() -> Iterator[int]:
    """The port of a listener whose accept queue is full, so a further connect hangs."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    fillers: list[socket.socket] = []
    try:
        listener.bind(("127.0.0.1", 0))
        listener.listen(0)
        port = int(listener.getsockname()[1])
        for _ in range(8):
            filler = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            filler.setblocking(False)
            fillers.append(filler)
            with contextlib.suppress(BlockingIOError):
                filler.connect(("127.0.0.1", port))
        time.sleep(0.2)
        yield port
    finally:
        for filler in fillers:
            filler.close()
        listener.close()


def test_a_connect_that_never_completes_is_cut_off_by_the_total_time() -> None:
    with _full_listener() as port:
        request = urllib.request.Request(f"http://127.0.0.1:{port}/answer", method="GET")
        began = time.monotonic()

        result = send(request, timeout=3.0, total_timeout=0.5, cap=100)

        elapsed = time.monotonic() - began

    assert result == (0, "transport error: ResponseTooSlowError")
    assert elapsed < 1.5


def test_a_connect_that_never_completes_is_cut_off_by_the_time_of_one_operation() -> None:
    with _full_listener() as port:
        request = urllib.request.Request(f"http://127.0.0.1:{port}/answer", method="GET")
        began = time.monotonic()

        result = send(request, timeout=0.5, total_timeout=3.0, cap=100)

        elapsed = time.monotonic() - began

    # URLError when the connect itself waits, TimeoutError where the handshake completes.
    assert result in {(0, "transport error: URLError"), (0, "transport error: TimeoutError")}
    assert elapsed < 1.5


def test_a_host_that_is_a_name_is_refused_without_a_connection() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        request = urllib.request.Request(f"http://localhost:{port}/answer", method="GET")

        result = send(request, timeout=2.0, total_timeout=0.5, cap=100)

        assert result == (0, "transport error: ValueError")
        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()


@pytest.mark.parametrize("kind", ["file", "data"])
def test_a_url_that_is_not_http_is_a_status_of_zero(kind: str, tmp_path: Path) -> None:
    local = tmp_path / "local.txt"
    local.write_text("hello", encoding="utf-8")
    url = local.as_uri() if kind == "file" else "data:text/plain,hello"
    request = urllib.request.Request(url, method="GET")

    result = send(request, timeout=2.0, total_timeout=5.0, cap=100)

    assert result == (0, "transport error: URLError")


def test_a_redirect_is_not_followed_and_the_key_goes_nowhere_else(
    start: Callable[[], _Server],
) -> None:
    target = start()
    first = start()
    first.mode = "redirect"
    first.location = f"http://127.0.0.1:{target.server_port}/elsewhere"

    status, _ = _send(first, cap=1000)

    assert status == 302
    assert target.received == []


def test_a_proxy_in_the_environment_is_not_used(
    start: Callable[[], _Server], monkeypatch: pytest.MonkeyPatch
) -> None:
    proxy = start()
    target = start()
    target.body = b"ok"
    for name in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.server_port}")
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)

    assert _send(target, cap=100) == (200, "ok")
    assert proxy.received == []


def test_the_opener_holds_only_the_two_handlers_it_needs() -> None:
    opener = bounded_http._opener(time.monotonic() + 1.0, 1.0)

    names = sorted(type(handler).__name__ for handler in vars(opener)["handlers"])

    assert names == ["UnknownHandler", "_BoundedHandler"]
