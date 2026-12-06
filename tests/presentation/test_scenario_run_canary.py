"""ADR 0114, slice 4, rule 5: nothing a caller sent comes back or is logged.

A canary string is placed in every input field of a rejected call, of a
refused request and of a denied scope, and in the query string and a
header. It must appear in no response and in no log record. A record is
searched as its message, its extra fields and the text and traceback of
its exception.
"""

from __future__ import annotations

import json
import logging
import traceback
from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.application.services.error_tracking_service import ErrorTrackingService
from app.application.services.record_scenario_run_service import (
    RecordScenarioRunService,
)
from app.domain.entities.api_key import ApiKey
from app.domain.value_objects.api_key_scope import RUNS_RECORD
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)
from app.infrastructure.repositories.in_memory_lease_reclaim_repository import (
    InMemoryLeaseReclaimRepository,
)
from app.infrastructure.repositories.in_memory_lease_refusal_repository import (
    InMemoryLeaseRefusalRepository,
)
from app.infrastructure.repositories.in_memory_scenario_run_repository import (
    InMemoryScenarioRunRepository,
)
from app.presentation.api import app
from app.presentation.auth import require_api_key
from app.presentation.dependencies import get_record_scenario_run_service
from app.presentation.request_logging_middleware import RequestLoggingMiddleware
from tests.support.api_keys import make_api_key

CANARY = "canary-8f3a91"
REPOSITORY_MESSAGE = "database down at the job repository"
URL = f"/scenario-runs?note={CANARY}"
HEADERS = {"content-type": "application/json", "x-note": CANARY}


class _JobsThatFail(InMemoryJobRepository):
    def get_by_id(self, job_id: Any, tenant_id: Any) -> Any:
        raise RuntimeError(REPOSITORY_MESSAGE)


def _service(**overrides: Any) -> RecordScenarioRunService:
    repositories: dict[str, Any] = {
        "job_repository": InMemoryJobRepository(),
        "event_repository": InMemoryEventRepository(),
        "lease_reclaim_repository": InMemoryLeaseReclaimRepository(),
        "lease_refusal_repository": InMemoryLeaseRefusalRepository(),
        "scenario_run_repository": InMemoryScenarioRunRepository(),
    }
    repositories.update(overrides)
    return RecordScenarioRunService(**repositories)


@pytest.fixture
def recorder() -> ApiKey:
    caller, _ = make_api_key(label="recorder", scopes=frozenset({RUNS_RECORD}))
    app.dependency_overrides[require_api_key] = lambda: caller
    return caller


@pytest.fixture
def plain_key() -> ApiKey:
    caller, _ = make_api_key(label="plain")
    app.dependency_overrides[require_api_key] = lambda: caller
    return caller


@pytest.fixture
def service_over() -> Iterator[Any]:
    def install(service: RecordScenarioRunService) -> None:
        app.dependency_overrides[get_record_scenario_run_service] = lambda: service

    yield install
    app.dependency_overrides.pop(get_record_scenario_run_service, None)


def _post(client: TestClient, content: bytes) -> Any:
    return client.post(URL, content=content, headers=HEADERS)


def _everything_logged(caplog: pytest.LogCaptureFixture) -> str:
    parts: list[str] = []
    for record in caplog.records:
        parts.append(record.getMessage())
        parts.append(repr(vars(record)))
        if record.exc_info is not None:
            parts.append("".join(traceback.format_exception(*record.exc_info)))
    return "\n".join(parts)


def _assert_nothing_comes_back(response: Any, caplog: pytest.LogCaptureFixture) -> None:
    assert CANARY not in response.text
    assert CANARY not in str(dict(response.headers))
    assert any(record.name == "aethergrid.requests" for record in caplog.records)
    assert CANARY not in _everything_logged(caplog)


def _error_tracker() -> ErrorTrackingService:
    layer = app.middleware_stack
    while layer is not None:
        if isinstance(layer, RequestLoggingMiddleware):
            tracker: ErrorTrackingService = layer._error_tracking_service
            return tracker
        layer = getattr(layer, "app", None)
    raise AssertionError("no request logging middleware in the stack")


EVERY_FIELD = json.dumps(
    {
        "job_id": CANARY,
        "lease_id": CANARY,
        "stale_renew_status": CANARY,
        "stale_renew_body": CANARY,
        CANARY: CANARY,
    }
).encode()

REFUSED = [
    pytest.param(EVERY_FIELD, id="the canary in every field and as an extra field"),
    pytest.param(b"{" + CANARY.encode(), id="malformed json holding the canary"),
    pytest.param(
        b'{"stale_renew_body": "' + CANARY.encode() * 400 + b'"}',
        id="a body past the cap",
    ),
]


@pytest.mark.parametrize("content", REFUSED)
def test_a_refused_request_returns_and_logs_nothing_the_caller_sent(
    content: bytes,
    recorder: ApiKey,
    service_over: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    service_over(_service())

    with caplog.at_level(logging.DEBUG):
        response = _post(TestClient(app), content)

    assert response.status_code == 422
    assert response.json() == {"detail": "invalid_request"}
    _assert_nothing_comes_back(response, caplog)


@pytest.mark.parametrize(
    "content",
    [EVERY_FIELD, b"{" + CANARY.encode()],
    ids=["the canary in every field", "malformed json holding the canary"],
)
def test_a_denied_scope_returns_and_logs_nothing_the_caller_sent(
    content: bytes,
    plain_key: ApiKey,
    service_over: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    service_over(_service())

    with caplog.at_level(logging.DEBUG):
        response = _post(TestClient(app), content)

    assert response.status_code == 403
    _assert_nothing_comes_back(response, caplog)


def test_a_rejected_call_returns_and_logs_nothing_the_caller_sent(
    recorder: ApiKey,
    service_over: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    service_over(_service())
    body = json.dumps(
        {
            "job_id": str(uuid4()),
            "lease_id": str(uuid4()),
            "stale_renew_status": 409,
            "stale_renew_body": CANARY,
        }
    ).encode()

    with caplog.at_level(logging.DEBUG):
        response = _post(TestClient(app), body)

    assert response.status_code == 422
    assert response.json() == {"detail": "not_found"}
    _assert_nothing_comes_back(response, caplog)


def test_a_failing_repository_returns_and_stores_nothing_the_caller_sent(
    recorder: ApiKey,
    service_over: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    service_over(_service(job_repository=_JobsThatFail()))
    body = json.dumps(
        {
            "job_id": str(uuid4()),
            "lease_id": str(uuid4()),
            "stale_renew_status": 409,
            "stale_renew_body": CANARY,
        }
    ).encode()

    with caplog.at_level(logging.DEBUG):
        response = _post(TestClient(app, raise_server_exceptions=False), body)

    assert response.status_code == 500
    assert REPOSITORY_MESSAGE not in response.text
    _assert_nothing_comes_back(response, caplog)
    assert REPOSITORY_MESSAGE in _everything_logged(caplog)
    kept = [
        error
        for error in _error_tracker().recent_errors()
        if REPOSITORY_MESSAGE in error.exception_message
    ]
    assert len(kept) >= 1
    for error in kept:
        assert CANARY not in error.exception_message
        assert CANARY not in error.traceback
        assert CANARY not in str(error.context)
