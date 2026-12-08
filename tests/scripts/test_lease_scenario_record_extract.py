"""ADR 0114, slice 5, rules 3, 4 and 5: from a saved result to the four fields.

The command sends exactly four fields, each taken from a named step. A file
that does not have the shape of a result is damaged. A run that failed is not
damaged, and is never sent. The service reads the rows and decides, so nothing
here compares the two lease ids or the status with 409.
"""

from __future__ import annotations

from typing import Any

import pytest

from scripts.lease_scenario_record import (
    DamagedResultError,
    FailedRunError,
    RecordRequest,
    extract_record_request,
)

JOB = "11111111-1111-4111-8111-111111111111"
LEASE = "22222222-2222-4222-8222-222222222222"
OTHER_LEASE = "33333333-3333-4333-8333-333333333333"
BODY = '{"detail":"a text of the API"}'
AT = "2026-12-08T09:00:00+00:00"
CANARY = "canary-7b3e90"


def _step(name: str, **detail: object) -> dict[str, Any]:
    return {"name": name, "at": AT, "detail": detail}


def _steps() -> list[dict[str, Any]]:
    return [
        _step("start_check", node_a_alive=True),
        _step("job_created", job_id=JOB, max_retries=1),
        _step("worker_a_takes_job", lease_id=OTHER_LEASE),
        _step("stale_renew_refused", status=409, body=BODY, lease_id=LEASE),
    ]


def _result(**changes: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"ok": True, "failed_step": None, "steps": _steps()}
    result.update(changes)
    return result


def _steps_without(name: str) -> list[dict[str, Any]]:
    return [step for step in _steps() if step["name"] != name]


def _steps_twice(name: str) -> list[dict[str, Any]]:
    return _steps() + [step for step in _steps() if step["name"] == name]


def _with_extra_step(step: object) -> dict[str, Any]:
    # The two steps that are read stay in place, so only the shape check can refuse.
    return _result(steps=[*_steps(), step])


def _with_detail(step_name: str, detail: dict[str, Any]) -> dict[str, Any]:
    steps = _steps()
    for step in steps:
        if step["name"] == step_name:
            step["detail"] = detail
    return _result(steps=steps)


def _refused(**changes: Any) -> dict[str, Any]:
    detail: dict[str, Any] = {"status": 409, "body": BODY, "lease_id": LEASE}
    detail.update(changes)
    return _with_detail("stale_renew_refused", detail)


def _created(**changes: Any) -> dict[str, Any]:
    detail: dict[str, Any] = {"job_id": JOB}
    detail.update(changes)
    return _with_detail("job_created", detail)


def _without_key(result: dict[str, Any], key: str) -> dict[str, Any]:
    return {name: value for name, value in result.items() if name != key}


def _drop(step_name: str, field: str) -> dict[str, Any]:
    result = _result()
    for step in result["steps"]:
        if step["name"] == step_name:
            del step["detail"][field]
    return result


def test_a_result_that_passed_gives_the_four_fields() -> None:
    request = extract_record_request(_result())

    assert request == RecordRequest(
        job_id=JOB, lease_id=LEASE, stale_renew_status=409, stale_renew_body=BODY
    )


def test_the_payload_holds_exactly_the_four_fields() -> None:
    payload = extract_record_request(_result()).as_payload()

    assert payload == {
        "job_id": JOB,
        "lease_id": LEASE,
        "stale_renew_status": 409,
        "stale_renew_body": BODY,
    }


def test_the_lease_id_is_the_one_of_the_refused_renew_and_not_of_the_first_take() -> None:
    request = extract_record_request(_result())

    assert request.lease_id == LEASE
    assert request.lease_id != OTHER_LEASE


def test_a_field_that_a_step_gains_later_changes_nothing() -> None:
    steps = _steps()
    for step in steps:
        step["detail"]["added_later"] = CANARY
    result = _result(steps=steps)

    payload = extract_record_request(result).as_payload()

    assert payload == extract_record_request(_result()).as_payload()
    assert CANARY not in str(payload)


@pytest.mark.parametrize(
    "written",
    [
        pytest.param(JOB.upper(), id="capitals"),
        pytest.param("{" + JOB + "}", id="braces"),
        pytest.param("urn:uuid:" + JOB, id="a urn"),
        pytest.param(JOB.replace("-", ""), id="no hyphens"),
    ],
)
def test_an_id_is_sent_in_canonical_form(written: str) -> None:
    request = extract_record_request(_created(job_id=written))

    assert request.job_id == JOB


@pytest.mark.parametrize("status", [409, 200, 0, -1])
def test_any_whole_number_is_left_to_the_service(status: int) -> None:
    request = extract_record_request(_refused(status=status))

    assert request.stale_renew_status == status


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(_without_key(_result(), "steps"), id="steps is missing"),
        pytest.param({**_result(), "extra": 1}, id="an extra top level key"),
        pytest.param(_result(ok=1), id="ok is a number"),
        pytest.param(_result(ok="true"), id="ok is text"),
        pytest.param(_result(ok=None), id="ok is null"),
        pytest.param(_result(steps={}), id="steps is an object"),
        pytest.param(_result(steps=5), id="steps is a number"),
        pytest.param(_with_extra_step(1), id="a step is a number"),
        pytest.param(_with_extra_step({"name": "x", "detail": {}}), id="a step has no time"),
        pytest.param(_with_extra_step({**_step("x"), "more": 1}), id="a step has an extra key"),
        pytest.param(
            _with_extra_step({"name": 5, "at": AT, "detail": {}}), id="a name is a number"
        ),
        pytest.param(
            _with_extra_step({"name": "x", "at": AT, "detail": []}), id="a detail is a list"
        ),
        pytest.param(_result(failed_step="x"), id="passed with a failed step"),
        pytest.param(_result(ok=False, failed_step=None), id="failed with no step"),
        pytest.param(_result(ok=False, failed_step=7), id="failed with a number"),
    ],
)
def test_a_file_that_is_not_the_shape_of_a_result_is_damaged(
    result: dict[str, Any],
) -> None:
    with pytest.raises(DamagedResultError):
        extract_record_request(result)


@pytest.mark.parametrize(
    "steps",
    [
        pytest.param([], id="no steps"),
        pytest.param(_steps_without("stale_renew_refused"), id="no refused renew"),
        pytest.param(
            [
                _step("job_created", job_id=JOB),
                _step("stale_renew_refused", status=500, body="x"),
            ],
            id="a refused renew without a lease id",
        ),
    ],
)
def test_a_run_that_failed_is_not_sent_and_is_not_taken_for_damaged(
    steps: list[dict[str, Any]],
) -> None:
    with pytest.raises(FailedRunError):
        extract_record_request({"ok": False, "failed_step": "job_created", "steps": steps})


@pytest.mark.parametrize(
    "steps",
    [
        pytest.param(_steps_without("job_created"), id="job_created is missing"),
        pytest.param(_steps_without("stale_renew_refused"), id="the refused renew is missing"),
        pytest.param(_steps_twice("job_created"), id="job_created twice"),
        pytest.param(_steps_twice("stale_renew_refused"), id="the refused renew twice"),
    ],
)
def test_each_of_the_two_steps_must_be_there_exactly_once(
    steps: list[dict[str, Any]],
) -> None:
    with pytest.raises(DamagedResultError):
        extract_record_request(_result(steps=steps))


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(_created(job_id="not-a-uuid"), id="job id that is not a uuid"),
        pytest.param(_created(job_id=5), id="job id that is a number"),
        pytest.param(_created(job_id=None), id="job id that is null"),
        pytest.param(_created(job_id=True), id="job id that is a boolean"),
        pytest.param(_drop("job_created", "job_id"), id="job id that is missing"),
        pytest.param(_refused(lease_id="not-a-uuid"), id="lease id that is not a uuid"),
        pytest.param(_refused(lease_id=5), id="lease id that is a number"),
        pytest.param(_refused(lease_id=None), id="lease id that is null"),
        pytest.param(_refused(lease_id=True), id="lease id that is a boolean"),
        pytest.param(_drop("stale_renew_refused", "lease_id"), id="lease id that is missing"),
        pytest.param(_refused(status=True), id="status that is a boolean"),
        pytest.param(_refused(status="409"), id="status that is text"),
        pytest.param(_refused(status=409.0), id="status that is a float"),
        pytest.param(_refused(status=None), id="status that is null"),
        pytest.param(_drop("stale_renew_refused", "status"), id="status that is missing"),
        pytest.param(_refused(body=5), id="body that is a number"),
        pytest.param(_refused(body=None), id="body that is null"),
        pytest.param(_drop("stale_renew_refused", "body"), id="body that is missing"),
    ],
)
def test_a_value_of_the_wrong_type_is_damaged(result: dict[str, Any]) -> None:
    with pytest.raises(DamagedResultError):
        extract_record_request(result)


def test_no_message_holds_what_the_file_held() -> None:
    damaged = _refused(lease_id=CANARY, body=CANARY)

    with pytest.raises(DamagedResultError) as refused:
        extract_record_request(damaged)

    assert CANARY not in str(refused.value)

    failed = {"ok": False, "failed_step": CANARY, "steps": []}
    with pytest.raises(FailedRunError) as failure:
        extract_record_request(failed)

    assert CANARY not in str(failure.value)


def test_a_further_step_of_the_right_shape_is_accepted() -> None:
    request = extract_record_request(_with_extra_step(_step("x")))

    assert request == extract_record_request(_result())
