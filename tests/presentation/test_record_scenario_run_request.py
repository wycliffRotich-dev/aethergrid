"""ADR 0114, slice 4, rule 3: the request of POST /scenario-runs."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.application.services.record_scenario_run_service import (
    expected_stale_renew_body,
)
from app.domain.value_objects.worker_id import WorkerId
from app.presentation.schemas.record_scenario_run_request import (
    MAX_STALE_RENEW_BODY_LENGTH,
    RecordScenarioRunRequest,
)

FIELDS = ("job_id", "lease_id", "stale_renew_status", "stale_renew_body")
SLACK = 16


def _payload(**changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "job_id": str(uuid4()),
        "lease_id": str(uuid4()),
        "stale_renew_status": 409,
        "stale_renew_body": expected_stale_renew_body(WorkerId.new()),
    }
    payload.update(changes)
    return payload


def _parse(payload: dict[str, Any]) -> RecordScenarioRunRequest:
    return RecordScenarioRunRequest.model_validate_json(json.dumps(payload))


def test_the_request_holds_exactly_four_fields() -> None:
    assert set(RecordScenarioRunRequest.model_fields) == set(FIELDS)


def test_a_complete_request_is_accepted_with_the_ids_as_uuids() -> None:
    job_id, lease_id = uuid4(), uuid4()

    request = _parse(_payload(job_id=str(job_id), lease_id=str(lease_id)))

    assert request.job_id == job_id
    assert request.lease_id == lease_id
    assert isinstance(request.job_id, UUID)
    assert request.stale_renew_status == 409


@pytest.mark.parametrize(
    "name", ["tenant_id", "id", "recorded_at", "created", "worker_id"]
)
def test_a_field_that_is_not_one_of_the_four_is_refused(name: str) -> None:
    with pytest.raises(ValidationError) as caught:
        _parse(_payload(**{name: "x"}))

    assert [error["type"] for error in caught.value.errors()] == ["extra_forbidden"]


@pytest.mark.parametrize("name", FIELDS)
def test_a_missing_field_is_refused(name: str) -> None:
    payload = _payload()
    del payload[name]

    with pytest.raises(ValidationError) as caught:
        _parse(payload)

    assert [error["type"] for error in caught.value.errors()] == ["missing"]


@pytest.mark.parametrize("status", ["409", 409.0, True, None, [409]])
def test_a_status_that_is_not_a_whole_number_is_refused(status: object) -> None:
    with pytest.raises(ValidationError):
        _parse(_payload(stale_renew_status=status))


@pytest.mark.parametrize("status", [200, 409, 500])
def test_any_whole_number_status_is_left_to_the_service_rules(status: int) -> None:
    assert _parse(_payload(stale_renew_status=status)).stale_renew_status == status


@pytest.mark.parametrize("name", ["job_id", "lease_id"])
@pytest.mark.parametrize("value", ["not-a-uuid", "", 5, None, ["x"]])
def test_an_id_that_is_not_a_uuid_is_refused(name: str, value: object) -> None:
    with pytest.raises(ValidationError):
        _parse(_payload(**{name: value}))


@pytest.mark.parametrize("body", [5, None, ["x"], {"detail": "x"}])
def test_a_body_that_is_not_text_is_refused(body: object) -> None:
    with pytest.raises(ValidationError):
        _parse(_payload(stale_renew_body=body))


def test_the_real_text_is_the_same_length_for_every_worker() -> None:
    first = expected_stale_renew_body(WorkerId.new())
    second = expected_stale_renew_body(WorkerId.new())

    assert len(first) == len(second)


def test_the_limit_on_the_body_is_just_above_the_real_text() -> None:
    real = len(expected_stale_renew_body(WorkerId.new()))

    assert real <= MAX_STALE_RENEW_BODY_LENGTH <= real + SLACK


def test_a_body_at_the_limit_is_accepted() -> None:
    body = "a" * MAX_STALE_RENEW_BODY_LENGTH

    assert _parse(_payload(stale_renew_body=body)).stale_renew_body == body


def test_a_body_one_character_over_the_limit_is_refused() -> None:
    body = "a" * (MAX_STALE_RENEW_BODY_LENGTH + 1)

    with pytest.raises(ValidationError) as caught:
        _parse(_payload(stale_renew_body=body))

    assert [error["type"] for error in caught.value.errors()] == ["string_too_long"]
