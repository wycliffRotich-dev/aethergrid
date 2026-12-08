from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import scripts.lease_scenario_cli as cli
from scripts.lease_scenario import Cluster, Get, Now, Post, RunResult, Sleep, Step
from scripts.lease_scenario_cli import EXIT_FAILED_RUN, EXIT_OK, EXIT_USAGE, main
from scripts.lease_scenario_io import result_to_json, save_cluster

# ADR 0113: before a run the driver keeps worker A and node A alive and waits
# for node B to go quiet, so the start check holds. Then it plays the scenario.

BASE = "http://127.0.0.1:8000"
KEY = "s3cret-key"
STEP = "wait_for_node_b_to_go_quiet"
NA = "aaaaaaaa-0000-4000-8000-000000000001"
NB = "bbbbbbbb-0000-4000-8000-000000000002"
WA = "cccccccc-0000-4000-8000-000000000003"
WB = "dddddddd-0000-4000-8000-000000000004"
CLUSTER = Cluster(node_a=NA, node_b=NB, worker_a=WA, worker_b=WB)
START = datetime(2026, 11, 30, 9, 0, 0, tzinfo=UTC)
ALIVE = (200, '{"is_alive": true}')
QUIET = (200, '{"is_alive": false}')
BODY = "SECRET-BODY"

BEAT_WORKER = f"post /workers/{WA}/heartbeat"
BEAT_NODE = f"post /nodes/{NA}/heartbeat"
POLL = f"get /nodes/{NB}"
SLEEP = "sleep 5.0"
PLAY = "run_scenario"
ROUND = [BEAT_WORKER, BEAT_NODE, POLL]


def _step(name: str) -> Step:
    return Step(name=name, at=START, detail={})


OK_RESULT = RunResult(ok=True, failed_step=None, steps=(_step("start_check"),))
FAILED_RESULT = RunResult(ok=False, failed_step="job_created", steps=(_step("job_created"),))


def _now() -> datetime:
    return START


class Timeline:
    """Every call, sleep and run of one command, in the order they happened."""

    def __init__(
        self,
        poll: Callable[[int], tuple[int, str]],
        *,
        worker_heartbeat: tuple[int, str] = (200, "{}"),
        node_heartbeat: tuple[int, str] = (200, "{}"),
    ) -> None:
        self.events: list[str] = []
        self.polls = 0
        self._poll = poll
        self._worker_heartbeat = worker_heartbeat
        self._node_heartbeat = node_heartbeat

    def transport(self, base_url: str, key: str) -> tuple[Post, Get]:
        assert base_url == BASE
        assert key == KEY

        def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
            self.events.append(f"post {path}")
            assert dict(payload) == {}
            if path == f"/workers/{WA}/heartbeat":
                return self._worker_heartbeat
            if path == f"/nodes/{NA}/heartbeat":
                return self._node_heartbeat
            raise AssertionError(f"unexpected post {path}")

        def get(path: str) -> tuple[int, str]:
            self.events.append(f"get {path}")
            if path != f"/nodes/{NB}":
                raise AssertionError(f"unexpected get {path}")
            self.polls += 1
            return self._poll(self.polls)

        return post, get

    def sleep(self, seconds: float) -> None:
        self.events.append(f"sleep {seconds}")


class Played:
    """Stands in for run_scenario and records how it was called."""

    def __init__(self, timeline: Timeline, result: RunResult) -> None:
        self._timeline = timeline
        self._result = result
        self.calls = 0
        self.cluster: Cluster | None = None
        self.sleep: Sleep | None = None
        self.now: Now | None = None

    def __call__(
        self, post: Post, get: Get, cluster: Cluster, *, sleep: Sleep, now: Now
    ) -> RunResult:
        self._timeline.events.append(PLAY)
        self.calls += 1
        self.cluster = cluster
        self.sleep = sleep
        self.now = now
        return self._result


def _install(
    monkeypatch: pytest.MonkeyPatch, timeline: Timeline, result: RunResult = OK_RESULT
) -> Played:
    played = Played(timeline, result)
    monkeypatch.setattr(cli, "run_scenario", played)
    return played


def _run_args(tmp_path: Path) -> list[str]:
    key = tmp_path / "key"
    key.write_text(KEY + "\n")
    os.chmod(key, 0o600)
    cluster = tmp_path / "cluster.json"
    save_cluster(cluster, CLUSTER)
    return [
        "run",
        "--base-url", BASE,
        "--key-file", str(key),
        "--cluster-file", str(cluster),
    ]


def _play(tmp_path: Path, timeline: Timeline) -> int:
    return main(
        _run_args(tmp_path),
        transport=timeline.transport,
        sleep=timeline.sleep,
        now=_now,
    )


def _assert_wait_failure(
    capsys: pytest.CaptureFixture[str], detail: dict[str, object]
) -> None:
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert captured.err == ""
    assert BODY not in captured.out
    assert result["ok"] is False
    assert result["failed_step"] == STEP
    assert result["steps"] == [{"name": STEP, "at": START.isoformat(), "detail": detail}]


def test_run_keeps_a_alive_and_polls_b_until_b_is_quiet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    timeline = Timeline(lambda n: ALIVE if n <= 2 else QUIET)
    _install(monkeypatch, timeline)

    code = _play(tmp_path, timeline)

    assert code == EXIT_OK
    assert timeline.events == [*ROUND, SLEEP, *ROUND, SLEEP, *ROUND, PLAY]


def test_run_keeps_a_alive_even_when_b_is_already_quiet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    timeline = Timeline(lambda _: QUIET)
    _install(monkeypatch, timeline)

    _play(tmp_path, timeline)

    assert timeline.events == [*ROUND, PLAY]


@pytest.mark.parametrize(
    ("result", "expected"),
    [(OK_RESULT, EXIT_OK), (FAILED_RESULT, EXIT_FAILED_RUN)],
)
def test_run_prints_the_result_and_exits_by_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    result: RunResult,
    expected: int,
) -> None:
    timeline = Timeline(lambda _: QUIET)
    _install(monkeypatch, timeline, result)

    code = _play(tmp_path, timeline)

    captured = capsys.readouterr()
    assert code == expected
    assert captured.out == result_to_json(result) + "\n"
    assert captured.err == ""


def test_run_plays_the_saved_cluster_with_the_sleep_and_clock_it_was_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    timeline = Timeline(lambda _: QUIET)
    played = _install(monkeypatch, timeline)
    sleep = timeline.sleep

    main(_run_args(tmp_path), transport=timeline.transport, sleep=sleep, now=_now)

    assert played.calls == 1
    assert played.cluster == CLUSTER
    assert played.sleep is sleep
    assert played.now is _now


@pytest.mark.parametrize(
    ("worker", "node"),
    [
        ((0, "transport error: URLError"), (200, "{}")),
        ((200, "{}"), (0, "transport error: URLError")),
        ((401, BODY), (200, "{}")),
        ((200, "{}"), (404, BODY)),
        ((500, BODY), (500, BODY)),
    ],
)
def test_a_failed_heartbeat_ends_the_run_as_failed_at_the_wait(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    worker: tuple[int, str],
    node: tuple[int, str],
) -> None:
    timeline = Timeline(lambda _: ALIVE, worker_heartbeat=worker, node_heartbeat=node)

    code = _play(tmp_path, timeline)

    assert code == EXIT_FAILED_RUN
    assert timeline.events == [BEAT_WORKER, BEAT_NODE]
    _assert_wait_failure(capsys, {"worker_status": worker[0], "node_status": node[0]})


POLL_FAILURES = [
    (0, "transport error: URLError"),
    (404, BODY),
    (500, BODY),
    (200, BODY),
    (200, "[]"),
    (200, "{}"),
    (200, '{"is_alive": "' + BODY + '"}'),
    (200, '{"is_alive": null}'),
    (200, '{"is_alive": 1}'),
]


@pytest.mark.parametrize("answer", POLL_FAILURES)
def test_an_unreadable_answer_about_b_ends_the_run_as_failed_at_the_wait(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], answer: tuple[int, str]
) -> None:
    timeline = Timeline(lambda _: answer)

    code = _play(tmp_path, timeline)

    assert code == EXIT_FAILED_RUN
    assert timeline.events == ROUND
    _assert_wait_failure(capsys, {"status": answer[0]})


def test_a_node_b_that_stays_alive_for_130_seconds_ends_the_run_as_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    timeline = Timeline(lambda _: ALIVE)

    code = _play(tmp_path, timeline)

    assert code == EXIT_FAILED_RUN
    assert timeline.events == [*ROUND, SLEEP] * 26 + ROUND
    _assert_wait_failure(capsys, {"waited_seconds": 130.0})


def test_a_node_b_that_is_quiet_on_the_last_poll_is_still_in_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    timeline = Timeline(lambda n: QUIET if n == 27 else ALIVE)
    _install(monkeypatch, timeline)

    code = _play(tmp_path, timeline)

    assert code == EXIT_OK
    assert timeline.events == [*ROUND, SLEEP] * 26 + [*ROUND, PLAY]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (None, "the cluster file cannot be read: FileNotFoundError"),
        ("not json", "the cluster file cannot be read: JSONDecodeError"),
        ('{"node_a": "a"}', "the cluster file does not hold the four ids"),
        ("[]", "the cluster file does not hold the four ids"),
    ],
)
def test_an_unusable_cluster_file_is_a_usage_error_before_any_call(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    content: str | None,
    message: str,
) -> None:
    args = _run_args(tmp_path)
    cluster = tmp_path / "cluster.json"
    if content is None:
        cluster.unlink()
    else:
        cluster.write_text(content)
    timeline = Timeline(lambda _: QUIET)

    code = main(args, transport=timeline.transport, sleep=timeline.sleep, now=_now)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert timeline.events == []
    assert captured.out == ""
    assert captured.err == message + "\n"


def test_run_with_a_bad_key_file_never_calls_the_api(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = _run_args(tmp_path)
    os.chmod(tmp_path / "key", 0o644)
    timeline = Timeline(lambda _: QUIET)

    code = main(args, transport=timeline.transport, sleep=timeline.sleep, now=_now)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert timeline.events == []
    assert captured.out == ""
    assert captured.err == "the key file can be read by others, set its mode to 600\n"


BAD_URLS = ["http://example.com:80", "https://127.0.0.1:8000", "not a url"]


@pytest.mark.parametrize("url", BAD_URLS)
def test_run_with_a_base_url_that_is_not_loopback_is_an_exit_of_2_before_any_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str
) -> None:
    args = _run_args(tmp_path)
    args[args.index(BASE)] = url

    code = main(args)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.out == ""
    assert captured.err == "the key is only sent to the loopback address\n"
    assert KEY not in captured.out + captured.err


def test_run_sleeps_for_real_when_no_sleep_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept: list[float] = []

    def record(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(time, "sleep", record)
    timeline = Timeline(lambda n: ALIVE if n == 1 else QUIET)
    played = _install(monkeypatch, timeline)

    code = main(_run_args(tmp_path), transport=timeline.transport, now=_now)

    assert code == EXIT_OK
    assert slept == [5.0]
    assert played.sleep is record


def test_a_failed_wait_is_stamped_with_the_real_utc_time_when_no_clock_is_given(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    timeline = Timeline(lambda _: ALIVE, worker_heartbeat=(500, "x"))
    before = datetime.now(UTC)

    main(_run_args(tmp_path), transport=timeline.transport, sleep=timeline.sleep)

    after = datetime.now(UTC)
    result = json.loads(capsys.readouterr().out)
    at = datetime.fromisoformat(result["steps"][0]["at"])
    assert at.utcoffset() == timedelta(0)
    assert before <= at <= after


ROOT = Path(__file__).resolve().parents[2]

FAILING_WAITS: dict[str, Callable[[], Timeline]] = {
    "heartbeat": lambda: Timeline(lambda _: ALIVE, worker_heartbeat=(500, BODY)),
    "poll": lambda: Timeline(lambda _: (500, BODY)),
    "limit": lambda: Timeline(lambda _: ALIVE),
}

KEY_IN_THE_ANSWER: dict[str, Callable[[], Timeline]] = {
    "heartbeat": lambda: Timeline(lambda _: ALIVE, worker_heartbeat=(401, KEY)),
    "poll": lambda: Timeline(lambda _: (500, KEY)),
}


@pytest.mark.parametrize("name", sorted(FAILING_WAITS))
def test_a_failed_wait_never_plays_the_scenario(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    timeline = FAILING_WAITS[name]()
    played = _install(monkeypatch, timeline)

    code = _play(tmp_path, timeline)

    assert code == EXIT_FAILED_RUN
    assert played.calls == 0
    assert PLAY not in timeline.events


@pytest.mark.parametrize("name", sorted(KEY_IN_THE_ANSWER))
def test_a_failed_wait_never_prints_the_key_even_when_the_api_sends_it_back(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    timeline = KEY_IN_THE_ANSWER[name]()

    code = _play(tmp_path, timeline)

    captured = capsys.readouterr()
    assert code == EXIT_FAILED_RUN
    assert KEY not in captured.out + captured.err


def test_run_reads_the_key_file_before_the_cluster_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = _run_args(tmp_path)
    os.chmod(tmp_path / "key", 0o644)
    (tmp_path / "cluster.json").unlink()
    timeline = Timeline(lambda _: QUIET)

    code = main(args, transport=timeline.transport, sleep=timeline.sleep, now=_now)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert timeline.events == []
    assert captured.out == ""
    assert captured.err == "the key file can be read by others, set its mode to 600\n"


def test_the_scenario_is_played_with_the_post_and_get_of_the_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    timeline = Timeline(lambda _: QUIET)
    made: list[tuple[Post, Get]] = []
    seen: list[tuple[Post, Get]] = []

    def transport(base_url: str, key: str) -> tuple[Post, Get]:
        pair = timeline.transport(base_url, key)
        made.append(pair)
        return pair

    def fake(
        post: Post, get: Get, cluster: Cluster, *, sleep: Sleep, now: Now
    ) -> RunResult:
        seen.append((post, get))
        return OK_RESULT

    monkeypatch.setattr(cli, "run_scenario", fake)

    main(_run_args(tmp_path), transport=transport, sleep=timeline.sleep, now=_now)

    assert len(made) == 1
    assert len(seen) == 1
    assert seen[0][0] is made[0][0]
    assert seen[0][1] is made[0][1]


def test_the_module_runs_as_a_command_and_reports_a_usage_error() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "scripts.lease_scenario_cli"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 2
    assert done.stdout == ""
    assert "usage:" in done.stderr


@pytest.mark.parametrize("status", [201, 204, 404, 500])
def test_a_poll_status_other_than_200_ends_the_run_even_when_the_body_says_quiet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], status: int
) -> None:
    timeline = Timeline(lambda _: (status, '{"is_alive": false}'))

    code = _play(tmp_path, timeline)

    assert code == EXIT_FAILED_RUN
    assert timeline.events == ROUND
    _assert_wait_failure(capsys, {"status": status})


def test_the_module_exits_with_the_code_main_returns(tmp_path: Path) -> None:
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.lease_scenario_cli",
            "setup",
            "--base-url",
            BASE,
            "--key-file",
            str(tmp_path / "missing"),
            "--cluster-file",
            str(tmp_path / "cluster.json"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr == "the key file cannot be read\n"


def test_a_deeply_nested_node_answer_ends_the_wait_as_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deep = "[" * 100_000 + "]" * 100_000
    timeline = Timeline(lambda _: (200, deep))

    code = main(_run_args(tmp_path), transport=timeline.transport, sleep=timeline.sleep, now=_now)

    assert code == 1
    assert timeline.events == ROUND
    assert STEP in capsys.readouterr().out


def test_a_deeply_nested_cluster_file_is_a_usage_error_before_any_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = _run_args(tmp_path)
    (tmp_path / "cluster.json").write_text("[" * 512 + "]" * 512)
    timeline = Timeline(lambda _: QUIET)

    code = main(args, transport=timeline.transport, sleep=timeline.sleep, now=_now)

    assert code == EXIT_USAGE
    assert timeline.events == []
    assert capsys.readouterr().err == "the cluster file does not hold the four ids\n"
