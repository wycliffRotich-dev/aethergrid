from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

import pytest

from scripts.lease_scenario import Get, Post
from scripts.lease_scenario_cli import EXIT_OK, EXIT_USAGE, main, parse_args
from scripts.lease_scenario_io import load_cluster

# ADR 0113, decision 2: two standing nodes with one worker each, made once, and
# both workers managed by an agent.

BASE = "http://127.0.0.1:8000"


def _key_file(tmp_path: Path, mode: int = 0o600) -> Path:
    path = tmp_path / "key"
    path.write_text("s3cret-key\n")
    os.chmod(path, mode)
    return path


def _id(number: int) -> str:
    return f"00000000-0000-4000-8000-{number:012d}"


class FakeApi:
    def __init__(self, fail_at: int | None = None) -> None:
        self.calls: list[tuple[str, Mapping[str, object]]] = []
        self.fail_at = fail_at
        self.keys_seen: list[str] = []
        self.base_urls_seen: list[str] = []

    def transport(self, base_url: str, key: str) -> tuple[Post, Get]:
        self.keys_seen.append(key)
        self.base_urls_seen.append(base_url)

        def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
            self.calls.append((path, dict(payload)))
            if self.fail_at is not None and len(self.calls) == self.fail_at:
                return 500, '{"detail": "boom"}'
            return 201, json.dumps({"id": _id(len(self.calls))})

        def get(path: str) -> tuple[int, str]:
            return 200, "{}"

        return post, get


def _setup_args(tmp_path: Path) -> list[str]:
    return [
        "setup",
        "--base-url", BASE,
        "--key-file", str(_key_file(tmp_path)),
        "--cluster-file", str(tmp_path / "cluster.json"),
    ]


def test_setup_makes_two_nodes_then_two_agent_workers(tmp_path: Path) -> None:
    api = FakeApi()

    code = main(_setup_args(tmp_path), transport=api.transport)

    assert code == EXIT_OK
    assert api.calls == [
        ("/nodes", {"cpu_cores": 4, "memory_mib": 8192, "vram_mib": 0, "name": "scenario-a"}),
        ("/nodes", {"cpu_cores": 2, "memory_mib": 2048, "vram_mib": 0, "name": "scenario-b"}),
        ("/workers", {"node_id": _id(1), "managed_by": "AGENT"}),
        ("/workers", {"node_id": _id(2), "managed_by": "AGENT"}),
    ]


def test_setup_saves_the_four_ids(tmp_path: Path) -> None:
    api = FakeApi()
    main(_setup_args(tmp_path), transport=api.transport)

    cluster = load_cluster(tmp_path / "cluster.json")

    assert (cluster.node_a, cluster.node_b) == (_id(1), _id(2))
    assert (cluster.worker_a, cluster.worker_b) == (_id(3), _id(4))


def test_setup_reads_the_key_from_the_file(tmp_path: Path) -> None:
    api = FakeApi()

    main(_setup_args(tmp_path), transport=api.transport)

    assert api.keys_seen == ["s3cret-key"]


def test_setup_refuses_when_the_cluster_file_exists(tmp_path: Path) -> None:
    (tmp_path / "cluster.json").write_text("keep")
    api = FakeApi()

    code = main(_setup_args(tmp_path), transport=api.transport)

    assert code == EXIT_USAGE
    assert api.calls == []
    assert (tmp_path / "cluster.json").read_text() == "keep"


@pytest.mark.parametrize("fail_at", [1, 2, 3, 4])
def test_setup_stops_at_the_first_refused_call_and_saves_nothing(
    tmp_path: Path, fail_at: int
) -> None:
    api = FakeApi(fail_at=fail_at)

    code = main(_setup_args(tmp_path), transport=api.transport)

    assert code == 1
    assert len(api.calls) == fail_at
    assert not (tmp_path / "cluster.json").exists()


def test_setup_with_a_bad_key_file_never_calls_the_api(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = _setup_args(tmp_path)
    os.chmod(tmp_path / "key", 0o644)
    api = FakeApi()

    code = main(args, transport=api.transport)

    assert code == EXIT_USAGE
    assert api.calls == []
    assert "s3cret-key" not in capsys.readouterr().err


def test_a_refused_setup_never_prints_the_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = FakeApi(fail_at=1)

    main(_setup_args(tmp_path), transport=api.transport)

    captured = capsys.readouterr()
    assert "s3cret-key" not in captured.out + captured.err


BAD_URLS = ["http://example.com:80", "https://127.0.0.1:8000", "not a url"]


@pytest.mark.parametrize("url", BAD_URLS)
def test_a_base_url_that_is_not_loopback_is_an_exit_of_2_before_any_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str
) -> None:
    args = _setup_args(tmp_path)
    args[args.index(BASE)] = url

    code = main(args)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.out == ""
    assert captured.err == "the key is only sent to the loopback address\n"
    assert "s3cret-key" not in captured.out + captured.err
    assert not (tmp_path / "cluster.json").exists()


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["setup"],
        ["setup", "--base-url", BASE],
        ["setup", "--base-url", BASE, "--key-file", "k"],
        ["unknown", "--base-url", BASE, "--key-file", "k", "--cluster-file", "c"],
    ],
)
def test_missing_or_unknown_arguments_are_a_usage_error(
    argv: list[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        parse_args(argv)

    assert raised.value.code == 2


def test_run_needs_the_same_three_arguments() -> None:
    args = parse_args(
        ["run", "--base-url", BASE, "--key-file", "k", "--cluster-file", "c"]
    )

    assert args.command == "run"
    assert (args.base_url, args.key_file, args.cluster_file) == (BASE, "k", "c")


class ScriptedApi(FakeApi):
    def __init__(self, answer: tuple[int, str], at: int) -> None:
        super().__init__()
        self.answer = answer
        self.at = at

    def transport(self, base_url: str, key: str) -> tuple[Post, Get]:
        real_post, get = super().transport(base_url, key)

        def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
            answer = real_post(path, payload)
            return self.answer if len(self.calls) == self.at else answer

        return post, get


ODD_STATUSES = [200, 202, 404, 500]
BODIES_WITHOUT_AN_ID = [
    "",
    "not json",
    "null",
    "[]",
    '["id"]',
    "{}",
    '{"id": ""}',
    '{"id": 7}',
    '{"id": null}',
    '{"id": ["x"]}',
]


@pytest.mark.parametrize("at", [1, 3])
@pytest.mark.parametrize("status", ODD_STATUSES)
def test_a_status_other_than_201_stops_setup_even_when_the_body_has_an_id(
    tmp_path: Path, status: int, at: int
) -> None:
    api = ScriptedApi((status, json.dumps({"id": _id(9)})), at=at)

    code = main(_setup_args(tmp_path), transport=api.transport)

    assert code == 1
    assert len(api.calls) == at
    assert not (tmp_path / "cluster.json").exists()


@pytest.mark.parametrize("body", BODIES_WITHOUT_AN_ID)
def test_a_201_without_a_usable_id_stops_setup(tmp_path: Path, body: str) -> None:
    api = ScriptedApi((201, body), at=1)

    code = main(_setup_args(tmp_path), transport=api.transport)

    assert code == 1
    assert len(api.calls) == 1
    assert not (tmp_path / "cluster.json").exists()


@pytest.mark.parametrize(
    ("fail_at", "path"),
    [(1, "/nodes"), (2, "/nodes"), (3, "/workers"), (4, "/workers")],
)
def test_a_refused_call_prints_only_its_path_and_status(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    fail_at: int,
    path: str,
) -> None:
    api = FakeApi(fail_at=fail_at)

    main(_setup_args(tmp_path), transport=api.transport)

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"POST {path} was refused with status 500\n"


def test_a_made_cluster_is_reported_in_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = FakeApi()

    main(_setup_args(tmp_path), transport=api.transport)

    captured = capsys.readouterr()
    assert captured.out == "the cluster is made and its ids are saved\n"
    assert captured.err == ""


def test_an_existing_cluster_file_is_reported_on_stderr_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "cluster.json").write_text("keep")
    api = FakeApi()

    main(_setup_args(tmp_path), transport=api.transport)

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "the cluster file exists and is not overwritten\n"


@pytest.mark.parametrize("status", ODD_STATUSES)
def test_a_refused_call_names_the_status_it_got(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], status: int
) -> None:
    api = ScriptedApi((status, json.dumps({"id": _id(9)})), at=2)

    code = main(_setup_args(tmp_path), transport=api.transport)

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == f"POST /nodes was refused with status {status}\n"


def test_a_201_without_an_id_is_reported_as_a_refused_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = ScriptedApi((201, '{"id": ""}'), at=3)

    code = main(_setup_args(tmp_path), transport=api.transport)

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == "POST /workers was refused with status 201\n"


def test_a_cluster_file_that_cannot_be_written_is_an_exit_of_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = _setup_args(tmp_path)
    missing = tmp_path / "no" / "such" / "cluster.json"
    args[args.index(str(tmp_path / "cluster.json"))] = str(missing)
    api = FakeApi()

    code = main(args, transport=api.transport)

    captured = capsys.readouterr()
    assert code == 1
    assert len(api.calls) == 4
    assert captured.out == ""
    assert captured.err == "the cluster file cannot be written: FileNotFoundError\n"


def test_a_cluster_file_made_during_setup_is_not_overwritten(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "cluster.json"
    api = FakeApi()
    real_transport = api.transport

    def racing(base_url: str, key: str) -> tuple[Post, Get]:
        post, get = real_transport(base_url, key)

        def racing_post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
            answer = post(path, payload)
            if len(api.calls) == 4:
                target.write_text("keep")
            return answer

        return racing_post, get

    code = main(_setup_args(tmp_path), transport=racing)

    captured = capsys.readouterr()
    assert code == 1
    assert target.read_text() == "keep"
    assert captured.out == ""
    assert captured.err == "the cluster file exists and is not overwritten\n"


def test_setup_gives_the_transport_the_base_url_it_was_given(tmp_path: Path) -> None:
    api = FakeApi()

    main(_setup_args(tmp_path), transport=api.transport)

    assert api.base_urls_seen == [BASE]


def test_a_key_file_that_others_can_read_is_reported_with_a_fixed_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = _setup_args(tmp_path)
    os.chmod(tmp_path / "key", 0o644)
    api = FakeApi()

    main(args, transport=api.transport)

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "the key file can be read by others, set its mode to 600\n"


@pytest.mark.parametrize("omitted", ["--base-url", "--key-file", "--cluster-file"])
@pytest.mark.parametrize("command", ["setup", "run"])
def test_each_option_is_required_on_its_own(command: str, omitted: str) -> None:
    options = {"--base-url": BASE, "--key-file": "k", "--cluster-file": "c"}
    argv = [command]
    for name, value in options.items():
        if name != omitted:
            argv += [name, value]

    with pytest.raises(SystemExit) as raised:
        parse_args(argv)

    assert raised.value.code == 2


def test_a_201_with_a_deeply_nested_body_is_a_refused_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = ScriptedApi((201, "[" * 100_000 + "]" * 100_000), at=1)

    code = main(_setup_args(tmp_path), transport=api.transport)

    captured = capsys.readouterr()
    assert code == 1
    assert len(api.calls) == 1
    assert not (tmp_path / "cluster.json").exists()
    assert captured.err == "POST /nodes was refused with status 201\n"


@pytest.mark.parametrize("at", [1, 2, 3, 4])
def test_a_201_with_an_id_that_is_not_canonical_stops_setup(tmp_path: Path, at: int) -> None:
    api = ScriptedApi((201, '{"id": "not-a-uuid"}'), at=at)

    code = main(_setup_args(tmp_path), transport=api.transport)

    assert code == 1
    assert len(api.calls) == at
    assert not (tmp_path / "cluster.json").exists()
