"""ADR 0114, slice 4: the truth table of POST /scenario-runs.

The service is a stub that keeps every call, so a guard is proved by a
call count of zero. The rules of the service are tested in
tests/application/test_record_scenario_run_service.py.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import fields
from datetime import datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.application.services.rate_limiter_service import RateLimiterService
from app.application.services.record_scenario_run_service import (
    ScenarioRunRecording,
)
from app.domain.entities.api_key import ApiKey
from app.domain.entities.scenario_run import ScenarioRun
from app.domain.enums.scenario_run_rejection_reason import (
    ScenarioRunRejectionReason,
)
from app.domain.exceptions.scenario_run_rejected import ScenarioRunRejected
from app.domain.exceptions.scope_denied_error import ScopeDeniedError
from app.domain.value_objects.api_key_scope import (
    JOBS_EXECUTE,
    KEYS_MANAGE,
    RUNS_RECORD,
)
from app.domain.value_objects.job_id import JobId
from app.presentation.api import app
from app.presentation.auth import require_api_key, require_rate_limit
from app.presentation.dependencies import (
    get_rate_limiter_service,
    get_record_scenario_run_service,
)
from app.presentation.schemas.record_scenario_run_request import (
    MAX_REQUEST_BYTES,
    MAX_STALE_RENEW_BODY_LENGTH,
)
from tests.support.api_keys import make_api_key
from tests.support.scenario_runs import make_scenario_run

CANARY = "canary-8f3a91"
TIME_FIELDS = (
    "job_created_at",
    "lease_acquired_at",
    "last_renewed_at",
    "lease_expires_at",
    "reclaimed_at",
    "second_lease_acquired_at",
    "completed_at",
    "refused_at",
    "recorded_at",
)
FIXED_422 = {"detail": "invalid_request"}


def _valid() -> dict[str, Any]:
    return {
        "job_id": str(uuid4()),
        "lease_id": str(uuid4()),
        "stale_renew_status": 409,
        "stale_renew_body": "x",
    }


def _raw(**changes: Any) -> bytes:
    return json.dumps({**_valid(), **changes}).encode()


def _without(name: str) -> bytes:
    payload = _valid()
    del payload[name]
    return json.dumps(payload).encode()


def _padded(size: int) -> bytes:
    raw = _raw()
    assert len(raw) <= size
    return raw + b" " * (size - len(raw))


def _post(client: TestClient, content: bytes) -> Any:
    return client.post(
        "/scenario-runs",
        content=content,
        headers={"content-type": "application/json"},
    )


class _Service:
    """A stand-in for RecordScenarioRunService that keeps every call."""

    def __init__(self, outcome: ScenarioRunRecording | Exception) -> None:
        self.outcome = outcome
        self.calls: list[dict[str, Any]] = []

    def record(self, **kwargs: Any) -> ScenarioRunRecording:
        self.calls.append(kwargs)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def service() -> Iterator[_Service]:
    stub = _Service(ScenarioRunRecording(run=make_scenario_run(), created=True))
    app.dependency_overrides[get_record_scenario_run_service] = lambda: stub
    yield stub
    app.dependency_overrides.pop(get_record_scenario_run_service, None)


@pytest.fixture
def recorder() -> ApiKey:
    caller, _ = make_api_key(label="recorder", scopes=frozenset({RUNS_RECORD}))
    app.dependency_overrides[require_api_key] = lambda: caller
    return caller


@pytest.fixture
def real_auth() -> Iterator[None]:
    """Put the real key check and the real limit back, which conftest replaces."""
    saved = {
        dep: app.dependency_overrides.pop(dep)
        for dep in (require_api_key, require_rate_limit)
        if dep in app.dependency_overrides
    }
    yield
    app.dependency_overrides.update(saved)


@pytest.fixture
def one_token_limiter() -> Iterator[None]:
    """The real limit with a bucket of one token and no refill during a test."""
    app.dependency_overrides.pop(require_rate_limit, None)
    limiter = RateLimiterService(
        capacity=1, refill_rate_per_second=0.001, clock=lambda: 0.0
    )
    app.dependency_overrides[get_rate_limiter_service] = lambda: limiter
    yield
    app.dependency_overrides.pop(get_rate_limiter_service, None)


def test_a_new_record_answers_201_with_every_field_but_the_tenant(
    recorder: ApiKey, service: _Service
) -> None:
    run = make_scenario_run()
    service.outcome = ScenarioRunRecording(run=run, created=True)

    response = _post(TestClient(app), _raw())

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {f.name for f in fields(ScenarioRun)} - {"tenant_id"}
    assert body["id"] == str(run.id)
    assert body["job_id"] == str(run.job_id)
    assert body["lease_id"] == str(run.lease_id)
    assert body["lease_length_seconds"] == run.lease_length_seconds
    assert body["stale_renew_status"] == 409
    assert body["stale_renew_body"] == run.stale_renew_body
    for name in TIME_FIELDS:
        assert datetime.fromisoformat(body[name]) == getattr(run, name)
    assert str(run.tenant_id) not in response.text


def test_a_repeat_answers_200_with_the_kept_record(
    recorder: ApiKey, service: _Service
) -> None:
    run = make_scenario_run()
    service.outcome = ScenarioRunRecording(run=run, created=False)

    response = _post(TestClient(app), _raw())

    assert response.status_code == 200
    assert response.json()["id"] == str(run.id)


def test_the_service_is_called_by_keyword_with_the_tenant_of_the_key(
    recorder: ApiKey, service: _Service
) -> None:
    job, lease = uuid4(), uuid4()
    payload = {
        "job_id": str(job),
        "lease_id": str(lease),
        "stale_renew_status": 409,
        "stale_renew_body": "text",
    }

    _post(TestClient(app), json.dumps(payload).encode())

    assert service.calls == [
        {
            "tenant_id": recorder.tenant_id,
            "job_id": JobId(job),
            "lease_id": lease,
            "stale_renew_status": 409,
            "stale_renew_body": "text",
        }
    ]


@pytest.mark.parametrize(
    "reason", list(ScenarioRunRejectionReason), ids=lambda reason: reason.value
)
def test_every_rejection_answers_422_with_its_code_and_nothing_else(
    reason: ScenarioRunRejectionReason, recorder: ApiKey, service: _Service
) -> None:
    service.outcome = ScenarioRunRejected(reason)

    response = _post(TestClient(app), _raw())

    assert response.status_code == 422
    assert response.json() == {"detail": reason.value}


REFUSED = [
    pytest.param(b"{not json", id="malformed json"),
    pytest.param(b"", id="empty body"),
    pytest.param(b"[]", id="an array"),
    pytest.param(b"null", id="null"),
    pytest.param(b"5", id="a number"),
    pytest.param(b"\xff\xfe", id="bytes that are not utf-8"),
    pytest.param(_raw(tenant_id=CANARY), id="an extra field"),
    pytest.param(_raw(stale_renew_status="409"), id="status as text"),
    pytest.param(_raw(stale_renew_status=409.0), id="status as a decimal"),
    pytest.param(_raw(stale_renew_status=True), id="status as a boolean"),
    pytest.param(_raw(job_id=CANARY), id="job id that is not a uuid"),
    pytest.param(_without("lease_id"), id="lease id missing"),
    pytest.param(_raw(stale_renew_body=5), id="body that is not text"),
    pytest.param(
        _raw(stale_renew_body="a" * (MAX_STALE_RENEW_BODY_LENGTH + 1)),
        id="body one character too long",
    ),
]


@pytest.mark.parametrize("content", REFUSED)
def test_a_refused_request_answers_the_fixed_422_and_reaches_no_rule(
    content: bytes, recorder: ApiKey, service: _Service
) -> None:
    response = _post(TestClient(app), content)

    assert response.status_code == 422
    assert response.json() == FIXED_422
    assert service.calls == []


def test_a_body_of_exactly_the_cap_is_read(
    recorder: ApiKey, service: _Service
) -> None:
    response = _post(TestClient(app), _padded(MAX_REQUEST_BYTES))

    assert response.status_code == 201
    assert len(service.calls) == 1


def test_a_body_one_byte_over_the_cap_is_refused_before_any_rule(
    recorder: ApiKey, service: _Service
) -> None:
    response = _post(TestClient(app), _padded(MAX_REQUEST_BYTES + 1))

    assert response.status_code == 422
    assert response.json() == FIXED_422
    assert service.calls == []


def test_the_longest_valid_text_written_as_escapes_is_inside_the_cap(
    recorder: ApiKey, service: _Service
) -> None:
    text = "\U0001f600" * MAX_STALE_RENEW_BODY_LENGTH
    payload = {**_valid(), "stale_renew_body": text}
    raw = json.dumps(payload, separators=(",", ":")).encode()

    response = _post(TestClient(app), raw)

    assert len(raw) <= MAX_REQUEST_BYTES
    assert response.status_code == 201
    assert service.calls[0]["stale_renew_body"] == text


def test_the_status_reaches_the_service_as_it_was_sent(
    recorder: ApiKey, service: _Service
) -> None:
    # The service decides whether the status is 409. The route only passes it
    # on, so a status that is not 409 must arrive as sent.
    payload = {**_valid(), "stale_renew_status": 200}

    response = _post(TestClient(app), json.dumps(payload).encode())

    assert response.status_code == 201
    assert service.calls[0]["stale_renew_status"] == 200


def test_a_body_sent_from_a_generator_reaches_the_service_whole(
    recorder: ApiKey, service: _Service
) -> None:
    raw = json.dumps(_valid(), separators=(",", ":")).encode()
    middle = len(raw) // 2

    def pieces() -> Iterator[bytes]:
        yield raw[:middle]
        yield raw[middle:]

    response = TestClient(app).post(
        "/scenario-runs",
        content=pieces(),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 201
    assert len(service.calls) == 1


def test_the_byte_cap_is_close_to_the_longest_valid_request() -> None:
    # The cap may not drift upward without a test failing. The longest valid
    # request is built here, so the bound is measured and not typed by hand.
    text = "\U0001f600" * MAX_STALE_RENEW_BODY_LENGTH
    payload = {**_valid(), "stale_renew_body": text}
    longest = len(json.dumps(payload, separators=(",", ":")).encode())
    slack = 512

    assert longest <= MAX_REQUEST_BYTES <= longest + slack


@pytest.mark.parametrize(
    ("headers", "detail"),
    [
        ({}, "missing or malformed Authorization header"),
        ({"authorization": "Basic abc"}, "missing or malformed Authorization header"),
        ({"authorization": "Bearer not-a-key"}, "invalid or revoked credential"),
    ],
    ids=["no header", "not a bearer header", "unknown key"],
)
@pytest.mark.parametrize(
    "content", [_raw(), b"{not json"], ids=["valid body", "malformed body"]
)
def test_without_a_valid_key_the_answer_is_401_for_any_body(
    headers: dict[str, str],
    detail: str,
    content: bytes,
    real_auth: None,
    service: _Service,
) -> None:
    response = TestClient(app).post(
        "/scenario-runs",
        content=content,
        headers={"content-type": "application/json", **headers},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": detail}
    assert response.headers["www-authenticate"] == "Bearer"
    assert service.calls == []


@pytest.mark.parametrize(
    "scopes",
    [frozenset(), frozenset({JOBS_EXECUTE, KEYS_MANAGE})],
    ids=["no scopes", "other scopes"],
)
@pytest.mark.parametrize(
    "content", [_raw(), b"{not json"], ids=["valid body", "malformed body"]
)
def test_a_key_without_runs_record_gets_403_for_any_body(
    scopes: frozenset[str], content: bytes, service: _Service
) -> None:
    caller, _ = make_api_key(label="other", scopes=scopes)
    app.dependency_overrides[require_api_key] = lambda: caller

    response = _post(TestClient(app), content)

    assert response.status_code == 403
    assert response.json() == {"detail": str(ScopeDeniedError(RUNS_RECORD))}
    assert service.calls == []


def test_a_denied_scope_is_logged_with_the_key_and_the_scope_only(
    service: _Service, caplog: pytest.LogCaptureFixture
) -> None:
    caller, _ = make_api_key(label="plain")
    app.dependency_overrides[require_api_key] = lambda: caller

    with caplog.at_level(logging.WARNING):
        _post(TestClient(app), _raw(stale_renew_body=CANARY))

    denied = [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("scenario run denied")
    ]
    assert denied == [
        f"scenario run denied: caller_id={caller.id} "
        "missing_scope=runs:record route=POST /scenario-runs"
    ]
    assert CANARY not in caplog.text


def test_a_call_over_the_limit_answers_429_with_retry_after(
    recorder: ApiKey, service: _Service, one_token_limiter: None
) -> None:
    client = TestClient(app)
    _post(client, _raw())

    response = _post(client, _raw())

    assert response.status_code == 429
    assert response.json() == {"detail": "rate limit exceeded"}
    assert int(response.headers["retry-after"]) >= 1
    assert len(service.calls) == 1


def test_a_refused_request_spends_a_token_of_the_limit(
    recorder: ApiKey, service: _Service, one_token_limiter: None
) -> None:
    client = TestClient(app)

    first = _post(client, b"{not json")
    second = _post(client, _raw())

    assert first.status_code == 422
    assert second.status_code == 429
    assert service.calls == []


def test_a_denied_scope_spends_a_token_of_the_limit(
    service: _Service, one_token_limiter: None
) -> None:
    caller, _ = make_api_key(label="plain")
    app.dependency_overrides[require_api_key] = lambda: caller
    client = TestClient(app)

    first = _post(client, _raw())
    second = _post(client, _raw())

    assert first.status_code == 403
    assert second.status_code == 429
