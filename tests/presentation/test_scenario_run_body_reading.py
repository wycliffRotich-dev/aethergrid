"""ADR 0114, slice 4: how the body of POST /scenario-runs is read.

The dependency is called with a request whose receive channel is a fixed
list of messages, so the test decides what arrives and in how many
pieces. The tests of the route cannot say in how many pieces a body
arrives, so the pieces, the cap and a client that leaves are tested
here. A receive that finds the list empty raises IndexError, so a reader
that goes on after it should have stopped fails the test.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import uuid4

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.domain.value_objects.api_key_scope import RUNS_RECORD
from app.presentation.routers.scenario_runs import read_scenario_run_request
from app.presentation.schemas.record_scenario_run_request import (
    MAX_REQUEST_BYTES,
    RecordScenarioRunRequest,
)
from tests.support.api_keys import make_api_key

GONE: dict[str, Any] = {"type": "http.disconnect"}


def _piece(body: bytes, *, more: bool) -> dict[str, Any]:
    return {"type": "http.request", "body": body, "more_body": more}


def _valid_bytes() -> bytes:
    payload = {
        "job_id": str(uuid4()),
        "lease_id": str(uuid4()),
        "stale_renew_status": 409,
        "stale_renew_body": "x",
    }
    return json.dumps(payload, separators=(",", ":")).encode()


def _read(messages: list[dict[str, Any]]) -> RecordScenarioRunRequest:
    queue = list(messages)

    async def receive() -> dict[str, Any]:
        return queue.pop(0)

    scope: dict[str, Any] = {
        "type": "http",
        "method": "POST",
        "path": "/scenario-runs",
        "headers": [],
        "query_string": b"",
    }
    caller, _ = make_api_key(label="recorder", scopes=frozenset({RUNS_RECORD}))
    return asyncio.run(read_scenario_run_request(Request(scope, receive), caller))


def test_a_body_in_pieces_is_joined_before_it_is_checked() -> None:
    raw = _valid_bytes()

    request = _read(
        [
            _piece(raw[:10], more=True),
            _piece(raw[10:30], more=True),
            _piece(raw[30:], more=False),
        ]
    )

    assert request == RecordScenarioRunRequest.model_validate_json(raw)


@pytest.mark.parametrize(
    "messages",
    [
        pytest.param(
            [_piece(b"x" * (MAX_REQUEST_BYTES + 1), more=True)],
            id="one piece past the cap",
        ),
        pytest.param(
            [
                _piece(b"x" * (MAX_REQUEST_BYTES // 2 + 1), more=True),
                _piece(b"x" * (MAX_REQUEST_BYTES // 2 + 1), more=True),
            ],
            id="two pieces whose sum passes the cap",
        ),
    ],
)
def test_a_body_past_the_cap_is_refused_before_more_is_read(
    messages: list[dict[str, Any]],
) -> None:
    with pytest.raises(HTTPException) as refused:
        _read(messages)

    assert refused.value.status_code == 422
    assert refused.value.detail == "invalid_request"


@pytest.mark.parametrize(
    "messages",
    [
        pytest.param([GONE], id="before the first piece"),
        pytest.param(
            [_piece(b'{"job_id": "', more=True), GONE], id="after one piece"
        ),
        pytest.param(
            [_piece(_valid_bytes(), more=True), GONE],
            id="after a whole body that was not ended",
        ),
    ],
)
def test_a_client_that_leaves_mid_body_gets_the_fixed_refusal(
    messages: list[dict[str, Any]],
) -> None:
    with pytest.raises(HTTPException) as refused:
        _read(messages)

    assert refused.value.status_code == 422
    assert refused.value.detail == "invalid_request"
