from __future__ import annotations

import json
import os
import socket
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from scripts import lease_scenario_io
from scripts.lease_scenario import Cluster, RunResult, Step
from scripts.lease_scenario_io import (
    ClusterFileError,
    KeyFileError,
    load_cluster,
    make_transport,
    read_key_file,
    result_to_json,
    save_cluster,
)

# ADR 0113, decision 1: the key is read from a file, is sent only to the
# loopback address, and is never printed or put in an error.


class _Handler(BaseHTTPRequestHandler):
    def _answer(self) -> None:
        server = self.server
        assert isinstance(server, _Server)
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        server.received.append(
            (self.command, self.path, self.headers.get("Authorization"), body)
        )
        server.content_types.append(self.headers.get("Content-Type"))
        if server.delay:
            time.sleep(server.delay)
        try:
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
        self.received: list[tuple[str, str, str | None, bytes]] = []
        self.content_types: list[str | None] = []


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


def test_the_post_sends_the_key_and_the_json_body(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.status = 201
    server.reply = b'{"id": "abc"}'
    post, _get = make_transport(_base(server), "k3y")

    status, body = post("/nodes", {"a": 1})

    assert status == 201
    assert json.loads(body) == {"id": "abc"}
    assert server.received == [("POST", "/nodes", "Bearer k3y", b'{"a": 1}')]


def test_the_get_sends_the_key_and_no_body(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.reply = b'{"ok": true}'
    _post, get = make_transport(_base(server), "k3y")

    status, body = get("/nodes/x")

    assert (status, json.loads(body)) == (200, {"ok": True})
    assert server.received == [("GET", "/nodes/x", "Bearer k3y", b"")]


def test_a_refused_request_returns_its_status_and_body(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.status = 422
    server.reply = b'{"detail": "no"}'
    post, _get = make_transport(_base(server), "k3y")

    status, body = post("/workers", {})

    assert (status, json.loads(body)) == (422, {"detail": "no"})


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com:80",
        "https://127.0.0.1:8000",
        "http://127.0.0.1:80@example.com",
        "http://127.0.0.1",
        "http://localhost:8000",
        "http://user@127.0.0.1:80",
        "http://127.0.0.1:80/evil",
    ],
)
def test_the_key_is_only_sent_to_the_loopback_address(url: str) -> None:
    with pytest.raises(ValueError, match="loopback"):
        make_transport(url, "k")


def test_a_redirect_is_not_followed_and_the_key_goes_nowhere_else(
    start_server: Callable[[], _Server],
) -> None:
    target = start_server()
    first = start_server()
    first.status = 302
    first.location = f"{_base(target)}/elsewhere"
    post, _get = make_transport(_base(first), "k3y")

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
    post, _get = make_transport(_base(target), "k3y")

    status, _body = post("/nodes", {})

    assert status == 200
    assert len(target.received) == 1
    assert proxy.received == []


def test_a_refused_connection_is_a_status_of_zero_and_never_shows_the_key() -> None:
    post, get = make_transport(f"http://127.0.0.1:{_closed_port()}", "s3cret-key")

    for status, body in (post("/nodes", {}), get("/nodes")):
        assert status == 0
        assert body.startswith("transport error: ")
        assert "s3cret-key" not in body


def test_a_slow_answer_is_a_status_of_zero(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.delay = 1.5
    post, get = make_transport(_base(server), "k3y", timeout=0.3)

    for status, body in (post("/nodes", {}), get("/nodes")):
        assert status == 0
        assert body.startswith("transport error: ")


def test_an_answer_that_is_not_text_is_a_status_of_zero(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.reply = b"\xff\xfe"
    _post, get = make_transport(_base(server), "k3y")

    status, body = get("/nodes")

    assert status == 0
    assert body.startswith("transport error: ")


def _key_file(tmp_path: Path, content: str, mode: int) -> Path:
    path = tmp_path / "key"
    path.write_bytes(content.encode("utf-8"))
    os.chmod(path, mode)
    return path


@pytest.mark.parametrize("mode", [0o600, 0o400])
def test_the_key_is_read_without_its_line_end(tmp_path: Path, mode: int) -> None:
    path = _key_file(tmp_path, "abc.DEF-123_xyz\n", mode)

    assert read_key_file(path) == "abc.DEF-123_xyz"


def test_a_missing_key_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(KeyFileError):
        read_key_file(tmp_path / "nothing")


@pytest.mark.parametrize("content", ["", "\n", "  \n"])
def test_an_empty_key_file_is_refused(tmp_path: Path, content: str) -> None:
    with pytest.raises(KeyFileError):
        read_key_file(_key_file(tmp_path, content, 0o600))


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o644, 0o660])
def test_a_key_file_that_others_can_read_is_refused(
    tmp_path: Path, mode: int
) -> None:
    path = _key_file(tmp_path, "s3cret\n", mode)

    with pytest.raises(KeyFileError) as raised:
        read_key_file(path)

    assert "s3cret" not in str(raised.value)


@pytest.mark.parametrize(
    "content",
    [
        "s3cret cd",
        "s3cret\r\ncd",
        "s3cret\tcd",
        "s3cret\u00e9",
        "s3cret\ncd",
        "s3cret \n",
        "s3cret\r\n",
        " s3cret\n",
        "s3cret\x7fcd",
    ],
)
def test_a_key_with_a_space_or_a_control_character_is_refused(
    tmp_path: Path, content: str
) -> None:
    path = _key_file(tmp_path, content, 0o600)

    with pytest.raises(KeyFileError) as raised:
        read_key_file(path)

    assert "s3cret" not in str(raised.value)


IDS = {
    "node_a": "aaaaaaaa-0000-4000-8000-000000000001",
    "node_b": "bbbbbbbb-0000-4000-8000-000000000002",
    "worker_a": "cccccccc-0000-4000-8000-000000000003",
    "worker_b": "dddddddd-0000-4000-8000-000000000004",
}
CLUSTER = Cluster(**IDS)


def test_a_saved_cluster_loads_back_the_same(tmp_path: Path) -> None:
    path = tmp_path / "cluster.json"

    save_cluster(path, CLUSTER)

    assert load_cluster(path) == CLUSTER


def test_a_cluster_file_is_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "cluster.json"
    path.write_text("keep")

    with pytest.raises(ClusterFileError):
        save_cluster(path, CLUSTER)

    assert path.read_text() == "keep"


def test_a_missing_cluster_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ClusterFileError):
        load_cluster(tmp_path / "nothing.json")


def test_a_cluster_file_that_is_not_json_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "cluster.json"
    path.write_text("{not json")

    with pytest.raises(ClusterFileError):
        load_cluster(path)


def _cluster_text(**changes: object) -> str:
    return json.dumps({**IDS, **changes})


# Each case differs from a good cluster file in one thing only.
WRONG_CLUSTERS = [
    json.dumps({name: value for name, value in IDS.items() if name != "worker_b"}),
    _cluster_text(worker_b=7),
    _cluster_text(worker_b=""),
    json.dumps(sorted(IDS)),
    "5",
    _cluster_text(x=IDS["node_a"]),
]


@pytest.mark.parametrize("text", WRONG_CLUSTERS)
def test_a_cluster_file_with_a_wrong_field_is_refused(
    tmp_path: Path, text: str
) -> None:
    path = tmp_path / "cluster.json"
    path.write_text(text)

    with pytest.raises(ClusterFileError):
        load_cluster(path)


AT = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)


def test_a_result_becomes_json_with_its_steps_in_order() -> None:
    result = RunResult(
        ok=True,
        failed_step=None,
        steps=(
            Step(name="one", at=AT, detail={"x": 1}),
            Step(name="two", at=AT + timedelta(seconds=5), detail={"y": "z"}),
        ),
    )

    assert json.loads(result_to_json(result)) == {
        "ok": True,
        "failed_step": None,
        "steps": [
            {"name": "one", "at": "2026-11-29T12:00:00+00:00", "detail": {"x": 1}},
            {"name": "two", "at": "2026-11-29T12:00:05+00:00", "detail": {"y": "z"}},
        ],
    }


def test_a_failed_result_names_its_step() -> None:
    result = RunResult(
        ok=False,
        failed_step="start_check",
        steps=(Step(name="start_check", at=AT, detail={"node_a_alive": False}),),
    )

    parsed = json.loads(result_to_json(result))

    assert parsed["ok"] is False
    assert parsed["failed_step"] == "start_check"


def test_the_post_declares_a_json_body(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    post, _get = make_transport(_base(server), "k3y")

    post("/nodes", {"a": 1})

    assert server.content_types == ["application/json"]


def test_an_error_that_carries_the_key_never_shows_it(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    post, get = make_transport(_base(server), "s3cret\nkey")

    for status, body in (post("/nodes", {}), get("/nodes")):
        assert status == 0
        assert body == "transport error: ValueError"
        assert "s3cret" not in body
    assert server.received == []


def test_an_answer_that_is_not_http_is_a_status_of_zero() -> None:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port: int = listener.getsockname()[1]

    def serve() -> None:
        connection, _address = listener.accept()
        with connection:
            connection.recv(4096)
            connection.sendall(b"NOT HTTP\r\n\r\n")

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    _post, get = make_transport(f"http://127.0.0.1:{port}", "k3y")

    status, body = get("/nodes")

    thread.join(timeout=5)
    listener.close()
    assert status == 0
    assert body == "transport error: BadStatusLine"


def test_a_refusal_that_is_not_text_is_a_status_of_zero(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.status = 500
    server.reply = b"\xff\xfe"
    post, _get = make_transport(_base(server), "k3y")

    status, body = post("/nodes", {})

    assert status == 0
    assert body == "transport error: UnicodeDecodeError"


@pytest.mark.parametrize("field", sorted(IDS))
@pytest.mark.parametrize(
    "write",
    [
        pytest.param(lambda good: "n-a", id="not a uuid"),
        pytest.param(lambda good: "{" + good + "}", id="braces"),
        pytest.param(lambda good: good.upper(), id="capitals"),
    ],
)
def test_a_cluster_id_that_is_not_canonical_is_refused(
    tmp_path: Path, field: str, write: Callable[[str], str]
) -> None:
    path = tmp_path / "cluster.json"
    path.write_text(_cluster_text(**{field: write(IDS[field])}))

    with pytest.raises(ClusterFileError, match="does not hold the four ids"):
        load_cluster(path)


# The largest answer measured in the scenario runs, in bytes.
LARGEST_ANSWER_BYTES = 736


def test_the_cap_of_an_answer_is_a_small_multiple_of_the_largest_one() -> None:
    cap = lease_scenario_io.MAX_ANSWER_BYTES

    assert 2 * LARGEST_ANSWER_BYTES <= cap <= 8 * LARGEST_ANSWER_BYTES


def test_an_answer_of_exactly_the_cap_is_returned(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.reply = b"x" * lease_scenario_io.MAX_ANSWER_BYTES
    _post, get = make_transport(_base(server), "k3y")

    assert get("/nodes") == (200, server.reply.decode("ascii"))


@pytest.mark.parametrize("status", [200, 500])
def test_an_answer_over_the_cap_is_a_status_of_zero(
    start_server: Callable[[], _Server], status: int
) -> None:
    server = start_server()
    server.status = status
    server.reply = b"x" * (lease_scenario_io.MAX_ANSWER_BYTES + 1)
    post, get = make_transport(_base(server), "k3y")

    for answer in (post("/nodes", {}), get("/nodes")):
        assert answer == (0, "transport error: ResponseTooLargeError")


def test_an_answer_is_cut_off_by_the_total_time(
    start_server: Callable[[], _Server],
) -> None:
    server = start_server()
    server.delay = 1.5
    post, get = make_transport(_base(server), "k3y", timeout=5.0, total_timeout=0.3)

    for answer in (post("/nodes", {}), get("/nodes")):
        assert answer == (0, "transport error: ResponseTooSlowError")


def test_the_post_and_the_get_are_sent_with_the_pinned_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limits: list[dict[str, float]] = []

    def fake(request: object, **options: float) -> tuple[int, str]:
        limits.append(options)
        return 200, "{}"

    monkeypatch.setattr(lease_scenario_io, "send", fake)
    post, get = make_transport("http://127.0.0.1:8000", "k3y")

    post("/nodes", {})
    get("/nodes")

    assert limits == [{"timeout": 10.0, "total_timeout": 10.0, "cap": 4096}] * 2
