from __future__ import annotations

import importlib.util
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest

from scripts import upgrade_rehearsal

# The largest answer measured for the calls of the rehearsal, in bytes.
LARGEST_ANSWER_BYTES = 459


class _Handler(BaseHTTPRequestHandler):
    def _answer(self) -> None:
        server = self.server
        assert isinstance(server, _Server)
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        server.received.append(
            (self.command, self.path, self.headers.get("Authorization"), body)
        )
        if server.delay:
            time.sleep(server.delay)
        try:
            if server.close_ended:
                head = b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n"
                self.wfile.write(head + server.reply)
                return
            self.send_response(server.status)
            if server.location is not None:
                self.send_header("Location", server.location)
            self.send_header("Content-Length", str(len(server.reply)))
            self.end_headers()
            self.wfile.write(server.reply)
        except OSError:
            return

    def do_GET(self) -> None:
        self._answer()

    def do_POST(self) -> None:
        self._answer()

    def log_message(self, format: str, *args: object) -> None:
        return


class _Server(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.status = 200
        self.reply = b"{}"
        self.location: str | None = None
        self.delay = 0.0
        self.close_ended = False
        self.received: list[tuple[str, str, str | None, bytes]] = []


@pytest.fixture
def start_server() -> Iterator[Callable[[], _Server]]:
    running: list[_Server] = []

    def start() -> _Server:
        server = _Server()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        running.append(server)
        return server

    yield start

    for server in running:
        server.shutdown()
        server.server_close()


def _base(server: _Server) -> str:
    return f"http://127.0.0.1:{server.server_port}"


def _closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


def _too_deep(text: str) -> NoReturn:
    raise RecursionError


def test_the_cap_of_an_answer_is_a_small_multiple_of_the_largest_one() -> None:
    cap = upgrade_rehearsal.MAX_ANSWER_BYTES

    assert 2 * LARGEST_ANSWER_BYTES <= cap <= 8 * LARGEST_ANSWER_BYTES


def test_an_answer_of_exactly_the_cap_is_returned(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.reply = b"x" * upgrade_rehearsal.MAX_ANSWER_BYTES
    get = upgrade_rehearsal.http_get(_base(server), "k3y")

    assert get("/nodes/n-1") == (200, server.reply.decode("ascii"))


@pytest.mark.parametrize("status", [200, 500])
def test_an_answer_over_the_cap_is_a_status_of_zero(
    start_server: Callable[[], _Server], status: int
) -> None:
    server = start_server()
    server.status = status
    server.reply = b"x" * (upgrade_rehearsal.MAX_ANSWER_BYTES + 1)
    post = upgrade_rehearsal.http_post(_base(server), "k3y")
    get = upgrade_rehearsal.http_get(_base(server), "k3y")

    for answer in (post("/nodes", {}), get("/nodes/n-1")):
        assert answer == (0, "transport error: ResponseTooLargeError")


def test_an_answer_is_cut_off_by_the_total_time(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.delay = 1.5
    post = upgrade_rehearsal.http_post(
        _base(server), "k3y", timeout=5.0, total_timeout=0.3
    )
    get = upgrade_rehearsal.http_get(
        _base(server), "k3y", timeout=5.0, total_timeout=0.3
    )

    for answer in (post("/nodes", {}), get("/nodes/n-1")):
        assert answer == (0, "transport error: ResponseTooSlowError")


def test_the_post_and_the_get_are_sent_with_the_pinned_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limits: list[dict[str, float]] = []

    def fake(request: object, **options: float) -> tuple[int, str]:
        limits.append(options)
        return 200, "{}"

    monkeypatch.setattr(upgrade_rehearsal, "send", fake)

    upgrade_rehearsal.http_post("http://127.0.0.1:8000", "k3y")("/nodes", {})
    upgrade_rehearsal.http_get("http://127.0.0.1:8000", "k3y")("/nodes/n-1")

    assert limits == [{"timeout": 10.0, "total_timeout": 10.0, "cap": 2048}] * 2


def test_a_redirect_is_not_followed_and_the_key_goes_nowhere_else(
    start_server: Callable[[], _Server],
) -> None:
    target = start_server()
    first = start_server()
    first.status = 302
    first.location = f"{_base(target)}/elsewhere"
    post = upgrade_rehearsal.http_post(_base(first), "k3y")

    status, _body = post("/nodes", {})

    assert status == 302
    assert target.received == []


def test_the_key_does_not_go_through_a_proxy(
    start_server: Callable[[], _Server], monkeypatch: pytest.MonkeyPatch
) -> None:
    proxy = start_server()
    target = start_server()
    monkeypatch.setenv("http_proxy", _base(proxy))
    monkeypatch.setenv("HTTP_PROXY", _base(proxy))
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    # A default opener built earlier would hide the proxy setting.
    monkeypatch.setattr(urllib.request, "_opener", None)
    post = upgrade_rehearsal.http_post(_base(target), "k3y")

    status, _body = post("/nodes", {})

    assert status == 200
    assert len(target.received) == 1
    assert proxy.received == []


def test_a_refused_connection_is_a_status_of_zero_and_never_shows_the_key() -> None:
    base = f"http://127.0.0.1:{_closed_port()}"
    post = upgrade_rehearsal.http_post(base, "s3cret-key")
    get = upgrade_rehearsal.http_get(base, "s3cret-key")

    for status, body in (post("/nodes", {}), get("/nodes/n-1")):
        assert status == 0
        assert body.startswith("transport error: ")
        assert "s3cret-key" not in body


def test_an_answer_with_neither_a_length_nor_chunking_is_a_status_of_zero(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.close_ended = True
    server.reply = b'{"id": 1}'
    get = upgrade_rehearsal.http_get(_base(server), "k3y")

    assert get("/nodes/n-1") == (0, "transport error: ResponseLengthUnknownError")


def test_an_answer_that_is_not_text_is_a_status_of_zero(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.reply = b"\xff\xfe"
    get = upgrade_rehearsal.http_get(_base(server), "k3y")

    assert get("/nodes/n-1") == (0, "transport error: UnicodeDecodeError")


def test_the_get_sends_the_key_and_no_body(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.reply = b'{"id": "x"}'
    get = upgrade_rehearsal.http_get(_base(server), "k3y")

    assert get("/nodes/n-1") == (200, '{"id": "x"}')
    assert server.received == [("GET", "/nodes/n-1", "Bearer k3y", b"")]


def test_an_error_status_is_returned_with_its_body(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.status = 404
    server.reply = b'{"detail": "x"}'
    get = upgrade_rehearsal.http_get(_base(server), "k3y")

    assert get("/nodes/n-1") == (404, '{"detail": "x"}')


def test_a_created_answer_too_deeply_nested_is_a_refused_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(json, "loads", _too_deep)

    with pytest.raises(ValueError, match="returned no id"):
        upgrade_rehearsal._created_id("/nodes", (201, "[[[["))


def test_a_read_back_answer_too_deeply_nested_is_a_reported_problem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(json, "loads", _too_deep)
    ids = upgrade_rehearsal.SeedIds(node="n-1", worker="w-1", job="j-1")

    with pytest.raises(RuntimeError, match="not JSON"):
        upgrade_rehearsal.read_back(lambda path: (200, "[[[["), ids)


def test_the_script_runs_by_its_own_path_from_any_directory(tmp_path: Path) -> None:
    script = Path(__file__).resolve().parents[2] / "scripts" / "upgrade_rehearsal.py"
    environment = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}

    done = subprocess.run(
        [sys.executable, str(script), "--help"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("usage: upgrade_rehearsal.py")


def test_a_look_alike_module_on_the_path_never_receives_the_request(tmp_path: Path) -> None:
    script = Path(__file__).resolve().parents[2] / "scripts" / "upgrade_rehearsal.py"
    marker = tmp_path / "loaded"
    (tmp_path / "bounded_http.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n"
        "def send(*arguments, **options):\n    return 200, '{}'\n",
        encoding="utf-8",
    )
    environment = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    program = (
        "import runpy, sys\n"
        "sys.argv = ['upgrade_rehearsal.py', '--help']\n"
        f"runpy.run_path({str(script)!r}, run_name='__main__')\n"
    )

    done = subprocess.run(
        [sys.executable, "-c", program],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert not marker.exists(), "the look-alike module was loaded"
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("usage: upgrade_rehearsal.py")


def test_each_limit_of_a_call_is_passed_on_as_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limits: list[dict[str, float]] = []

    def fake(request: object, **options: float) -> tuple[int, str]:
        limits.append(options)
        return 200, "{}"

    monkeypatch.setattr(upgrade_rehearsal, "send", fake)

    post = upgrade_rehearsal.http_post(
        "http://127.0.0.1:8000", "k3y", timeout=2.0, total_timeout=7.0
    )
    get = upgrade_rehearsal.http_get(
        "http://127.0.0.1:8000", "k3y", timeout=2.0, total_timeout=7.0
    )
    post("/nodes", {})
    get("/nodes/n-1")

    assert limits == [{"timeout": 2.0, "total_timeout": 7.0, "cap": 2048}] * 2


def test_a_look_alike_module_beside_a_link_to_the_script_is_not_loaded(
    tmp_path: Path,
) -> None:
    script = Path(__file__).resolve().parents[2] / "scripts" / "upgrade_rehearsal.py"
    beside = tmp_path / "beside"
    beside.mkdir()
    link = beside / "upgrade_rehearsal.py"
    link.symlink_to(script)
    marker = tmp_path / "loaded"
    (beside / "bounded_http.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n"
        "def send(*arguments, **options):\n    return 200, '{}'\n",
        encoding="utf-8",
    )
    environment = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    program = (
        "import runpy, sys\n"
        "sys.argv = ['upgrade_rehearsal.py', '--help']\n"
        f"runpy.run_path({str(link)!r}, run_name='__main__')\n"
    )

    done = subprocess.run(
        [sys.executable, "-c", program],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert not marker.exists(), "the look-alike module was loaded"
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("usage: upgrade_rehearsal.py")


@pytest.mark.parametrize(
    "spec",
    [None, SimpleNamespace(loader=None)],
    ids=["no spec", "no loader"],
)
def test_a_missing_spec_or_loader_stops_the_load_of_the_exchange(
    spec: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        importlib.util,
        "spec_from_file_location",
        lambda *args, **options: spec,
    )

    with pytest.raises(ImportError, match="cannot be loaded"):
        upgrade_rehearsal._load_send()


def _nested_to_the_cap() -> str:
    depth = upgrade_rehearsal.MAX_ANSWER_BYTES // 2
    body = "[" * depth + "]" * depth
    assert len(body) == upgrade_rehearsal.MAX_ANSWER_BYTES
    return body


def test_a_created_answer_of_nested_arrays_at_the_cap_is_a_refused_call() -> None:
    with pytest.raises(ValueError, match="returned no id"):
        upgrade_rehearsal._created_id("/nodes", (201, _nested_to_the_cap()))


def test_a_read_back_answer_of_nested_arrays_at_the_cap_is_a_reported_problem() -> None:
    ids = upgrade_rehearsal.SeedIds(node="n-1", worker="w-1", job="j-1")
    body = _nested_to_the_cap()

    with pytest.raises(RuntimeError, match="did not serve the seeded rows"):
        upgrade_rehearsal.read_back(lambda path: (200, body), ids)
