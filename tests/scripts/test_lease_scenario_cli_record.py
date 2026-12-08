"""ADR 0114, slice 5, rules 1, 4, 6 and 7: the record command.

The transport is a fake that keeps every call, so a guard is shown by a call
count of zero. The command reads the key file, then the result file, and only
then connects. It sends the four fields once and prints one fixed line.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from scripts.lease_scenario import Get, Post
from scripts.lease_scenario_cli import (
    EXIT_FAILED_RUN,
    EXIT_OK,
    EXIT_USAGE,
    main,
)
from scripts.lease_scenario_io import read_key_file
from scripts.lease_scenario_record_io import MAX_RESULT_BYTES, read_result_file

BASE = "http://127.0.0.1:8000"
KEY = "s3cret-key"
JOB = "11111111-1111-4111-8111-111111111111"
LEASE = "22222222-2222-4222-8222-222222222222"
OTHER_LEASE = "33333333-3333-4333-8333-333333333333"
BODY = '{"detail":"a text of the API"}'
AT = "2026-12-08T09:00:00+00:00"
CANARY = "canary-4e8a12"

PAYLOAD = {
    "job_id": JOB,
    "lease_id": LEASE,
    "stale_renew_status": 409,
    "stale_renew_body": BODY,
}


def _step(name: str, **detail: object) -> dict[str, Any]:
    return {"name": name, "at": AT, "detail": detail}


def _passing() -> dict[str, Any]:
    return {
        "ok": True,
        "failed_step": None,
        "steps": [
            _step("job_created", job_id=JOB),
            _step("worker_a_takes_job", lease_id=OTHER_LEASE),
            _step("stale_renew_refused", status=409, body=BODY, lease_id=LEASE),
        ],
    }


def _failed() -> dict[str, Any]:
    return {
        "ok": False,
        "failed_step": "job_created",
        "steps": [_step("job_created", status=500, body=CANARY)],
    }


class FakeApi:
    """Keeps every call and answers the record route with a chosen answer."""

    def __init__(self, answer: tuple[int, str] = (201, "{}")) -> None:
        self.events: list[str] = []
        self.posts: list[tuple[str, dict[str, object]]] = []
        self.answer = answer

    def transport(self, base_url: str, key: str) -> tuple[Post, Get]:
        self.events.append("connect")
        assert base_url == BASE
        assert key == KEY

        def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
            self.events.append("post")
            self.posts.append((path, dict(payload)))
            return self.answer

        def get(path: str) -> tuple[int, str]:
            raise AssertionError(f"unexpected get {path}")

        return post, get


def _files(tmp_path: Path, result: object | None = None) -> list[str]:
    key = tmp_path / "key"
    key.write_text(KEY + "\n")
    os.chmod(key, 0o600)
    saved = tmp_path / "result.json"
    saved.write_text(json.dumps(_passing() if result is None else result))
    return [
        "record",
        "--base-url", BASE,
        "--key-file", str(key),
        "--result-file", str(saved),
    ]


def _record(
    args: list[str], api: FakeApi
) -> int:
    return main(args, transport=api.transport)


def _printed(capsys: pytest.CaptureFixture[str]) -> tuple[str, str]:
    captured = capsys.readouterr()
    return captured.out, captured.err


def test_a_passing_result_is_sent_once_to_the_route_with_exactly_four_fields(
    tmp_path: Path,
) -> None:
    api = FakeApi()

    code = _record(_files(tmp_path), api)

    assert code == EXIT_OK
    assert api.posts == [("/scenario-runs", PAYLOAD)]


def test_the_key_file_is_read_before_the_result_file_and_both_before_the_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = FakeApi()
    args = _files(tmp_path)
    order: list[str] = []

    def key(path: Path) -> str:
        order.append("key")
        return read_key_file(path)

    def result(path: Path) -> dict[str, Any]:
        order.append("result")
        return read_result_file(path)

    monkeypatch.setattr("scripts.lease_scenario_cli.read_key_file", key)
    monkeypatch.setattr("scripts.lease_scenario_cli.read_result_file", result)

    _record(args, api)

    assert order == ["key", "result"]
    assert api.events == ["connect", "post"]


@pytest.mark.parametrize(
    ("answer", "code", "stream", "line"),
    [
        ((201, "{}"), EXIT_OK, "out", "the run is recorded"),
        ((200, "{}"), EXIT_OK, "out", "the run was already recorded"),
        (
            (422, '{"detail":"body_mismatch"}'),
            EXIT_FAILED_RUN,
            "err",
            "the run was not recorded: body_mismatch",
        ),
        (
            (422, '{"detail":"invalid_request"}'),
            EXIT_FAILED_RUN,
            "err",
            "the run was not recorded: invalid_request",
        ),
        (
            (403, '{"detail":"x"}'),
            EXIT_FAILED_RUN,
            "err",
            "POST /scenario-runs was refused with status 403",
        ),
        (
            (401, "{}"),
            EXIT_FAILED_RUN,
            "err",
            "POST /scenario-runs was refused with status 401",
        ),
        (
            (429, "{}"),
            EXIT_FAILED_RUN,
            "err",
            "POST /scenario-runs was refused with status 429",
        ),
        (
            (500, "{}"),
            EXIT_FAILED_RUN,
            "err",
            "POST /scenario-runs was refused with status 500",
        ),
        (
            (0, "transport error: URLError"),
            EXIT_FAILED_RUN,
            "err",
            "POST /scenario-runs was refused with status 0",
        ),
    ],
)
def test_each_answer_prints_one_fixed_line_and_exits_by_it(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    answer: tuple[int, str],
    code: int,
    stream: str,
    line: str,
) -> None:
    api = FakeApi(answer)

    result = _record(_files(tmp_path), api)

    out, err = _printed(capsys)
    assert result == code
    assert (out, err) == ((line + "\n", "") if stream == "out" else ("", line + "\n"))


@pytest.mark.parametrize(
    "detail",
    [
        pytest.param("Body_Mismatch", id="capitals"),
        pytest.param("a" * 65, id="over 64 characters"),
        pytest.param("body mismatch", id="a space"),
        pytest.param("body-mismatch", id="a hyphen"),
        pytest.param("body_mismatch1", id="a digit"),
        pytest.param("", id="empty"),
        pytest.param(CANARY, id="text with a hyphen and digits"),
    ],
)
def test_a_detail_that_is_not_a_code_is_never_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], detail: str
) -> None:
    api = FakeApi((422, json.dumps({"detail": detail})))

    code = _record(_files(tmp_path), api)

    out, err = _printed(capsys)
    assert code == EXIT_FAILED_RUN
    assert (out, err) == ("", "the run was not recorded\n")


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("not json", id="text that is not JSON"),
        pytest.param("[]", id="an array"),
        pytest.param("{}", id="no detail"),
        pytest.param('{"detail": 5}', id="a number"),
        pytest.param('{"detail": ["body_mismatch"]}', id="a list"),
        pytest.param('{"detail": null}', id="null"),
        pytest.param("[" * 100000 + "]" * 100000, id="nesting too deep to parse"),
    ],
)
def test_a_422_without_a_text_detail_prints_the_line_without_a_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str
) -> None:
    api = FakeApi((422, body))

    code = _record(_files(tmp_path), api)

    out, err = _printed(capsys)
    assert code == EXIT_FAILED_RUN
    assert (out, err) == ("", "the run was not recorded\n")


@pytest.mark.parametrize("status", [0, 200, 201, 401, 403, 422, 429, 500, 503])
def test_the_route_is_called_once_whatever_the_answer(tmp_path: Path, status: int) -> None:
    # Rule 6: one call, never retried. The route makes a repeat safe, so the
    # command never needs one, and a second call could only hide a refusal.
    api = FakeApi((status, "{}"))

    _record(_files(tmp_path), api)

    assert api.events == ["connect", "post"]
    assert len(api.posts) == 1


def test_a_code_of_exactly_64_characters_is_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code_text = "a" * 64
    api = FakeApi((422, json.dumps({"detail": code_text})))

    _record(_files(tmp_path), api)

    assert _printed(capsys) == ("", f"the run was not recorded: {code_text}\n")


def test_a_run_that_failed_makes_no_call_and_prints_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = FakeApi()

    code = _record(_files(tmp_path, _failed()), api)

    out, err = _printed(capsys)
    assert code == EXIT_FAILED_RUN
    assert api.events == []
    assert api.posts == []
    assert (out, err) == ("", "the run failed, so nothing is recorded\n")
    assert CANARY not in out + err


@pytest.mark.parametrize(
    "result",
    [
        pytest.param({"ok": True}, id="a top level key is missing"),
        pytest.param({**_passing(), "extra": 1}, id="an extra top level key"),
        pytest.param({**_passing(), "ok": 1}, id="ok is a number"),
    ],
)
def test_a_damaged_result_is_a_usage_error_with_no_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], result: dict[str, Any]
) -> None:
    api = FakeApi()

    code = _record(_files(tmp_path, result), api)

    out, err = _printed(capsys)
    assert code == EXIT_USAGE
    assert api.events == []
    assert (out, err) == ("", "the result file is not the shape of a result\n")


@pytest.mark.parametrize(
    ("write", "message"),
    [
        pytest.param(lambda p: p.unlink(), "the result file cannot be read", id="missing"),
        pytest.param(
            lambda p: p.write_bytes(b"\xff"), "the result file is not UTF-8", id="not UTF-8"
        ),
        pytest.param(
            lambda p: p.write_text("{not json"), "the result file is not JSON", id="not JSON"
        ),
        pytest.param(
            lambda p: p.write_text("[]"), "the result file is not an object", id="an array"
        ),
        pytest.param(
            lambda p: p.write_bytes(b" " * (MAX_RESULT_BYTES + 1)),
            "the result file is too large",
            id="too large",
        ),
    ],
)
def test_an_unusable_result_file_is_a_usage_error_with_no_call(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write: Callable[[Path], object],
    message: str,
) -> None:
    api = FakeApi()
    args = _files(tmp_path)
    write(tmp_path / "result.json")

    code = _record(args, api)

    out, err = _printed(capsys)
    assert code == EXIT_USAGE
    assert api.events == []
    assert (out, err) == ("", message + "\n")


def test_a_bad_key_file_is_a_usage_error_and_the_result_file_is_not_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = FakeApi()
    args = _files(tmp_path)
    os.chmod(tmp_path / "key", 0o644)
    (tmp_path / "result.json").unlink()

    code = _record(args, api)

    out, err = _printed(capsys)
    assert code == EXIT_USAGE
    assert api.events == []
    assert (out, err) == ("", "the key file can be read by others, set its mode to 600\n")


@pytest.mark.parametrize("url", ["http://example.com:80", "https://127.0.0.1:8000", "not a url"])
def test_an_address_that_is_not_loopback_is_a_usage_error_before_any_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str
) -> None:
    args = _files(tmp_path)
    args[args.index(BASE)] = url

    code = main(args)

    out, err = _printed(capsys)
    assert code == EXIT_USAGE
    assert (out, err) == ("", "the key is only sent to the loopback address\n")
    assert KEY not in out + err


def test_nothing_the_file_the_answer_or_the_key_held_is_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    result = _passing()
    result["steps"][2]["detail"]["body"] = CANARY
    api = FakeApi((422, json.dumps({"detail": "body_mismatch", "extra": CANARY})))

    _record(_files(tmp_path, result), api)

    out, err = _printed(capsys)
    assert CANARY not in out + err
    assert KEY not in out + err
    assert str(tmp_path) not in out + err


@pytest.mark.parametrize("omitted", ["--base-url", "--key-file", "--result-file"])
def test_each_option_is_required_on_its_own(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], omitted: str
) -> None:
    args = _files(tmp_path)
    index = args.index(omitted)
    del args[index : index + 2]

    with pytest.raises(SystemExit) as stopped:
        main(args, transport=FakeApi().transport)

    assert stopped.value.code == EXIT_USAGE
    assert f"the following arguments are required: {omitted}" in capsys.readouterr().err
