"""
From a saved result of a run to the four fields the record command sends
(ADR 0114, slice 5, rules 3, 4 and 5).

The result file is outside input, so its shape is checked before anything is
read from a step. A run that failed is not damaged and is never sent. Nothing
here compares the two lease ids or the status with 409: the service reads the
rows and decides. No message holds a value from the file.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

JOB_STEP = "job_created"
REFUSED_STEP = "stale_renew_refused"

_RESULT_KEYS = frozenset({"ok", "failed_step", "steps"})
_STEP_KEYS = frozenset({"name", "at", "detail"})


class DamagedResultError(Exception):
    """The file is not the shape of a result. The message is fixed text."""


class FailedRunError(Exception):
    """The run failed, so there is nothing to record. The message is fixed text."""


@dataclass(frozen=True, slots=True)
class RecordRequest:
    job_id: str
    lease_id: str
    stale_renew_status: int
    stale_renew_body: str

    def as_payload(self) -> dict[str, object]:
        return {
            "job_id": self.job_id,
            "lease_id": self.lease_id,
            "stale_renew_status": self.stale_renew_status,
            "stale_renew_body": self.stale_renew_body,
        }


def _damaged() -> DamagedResultError:
    return DamagedResultError("the result file is not the shape of a result")


def _check_shape(result: dict[str, Any]) -> list[dict[str, Any]]:
    if set(result) != _RESULT_KEYS:
        raise _damaged()
    ok = result["ok"]
    failed_step = result["failed_step"]
    steps = result["steps"]
    if not isinstance(ok, bool) or not isinstance(steps, list):
        raise _damaged()
    if ok and failed_step is not None:
        raise _damaged()
    if not ok and not isinstance(failed_step, str):
        raise _damaged()
    for step in steps:
        if (
            not isinstance(step, dict)
            or set(step) != _STEP_KEYS
            or not isinstance(step["name"], str)
            or not isinstance(step["detail"], dict)
        ):
            raise _damaged()
    return steps


def _the_step(steps: list[dict[str, Any]], name: str) -> dict[str, Any]:
    found = [step["detail"] for step in steps if step["name"] == name]
    if len(found) != 1:
        raise _damaged()
    detail: dict[str, Any] = found[0]
    return detail


def _uuid_text(value: object) -> str:
    if not isinstance(value, str):
        raise _damaged()
    try:
        return str(UUID(value))
    except ValueError:
        raise _damaged() from None


def _whole_number(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _damaged()
    return value


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise _damaged()
    return value


def extract_record_request(result: dict[str, Any]) -> RecordRequest:
    steps = _check_shape(result)
    if not result["ok"]:
        raise FailedRunError("the run failed, so nothing is recorded")
    created = _the_step(steps, JOB_STEP)
    refused = _the_step(steps, REFUSED_STEP)
    return RecordRequest(
        job_id=_uuid_text(created.get("job_id")),
        lease_id=_uuid_text(refused.get("lease_id")),
        stale_renew_status=_whole_number(refused.get("status")),
        stale_renew_body=_text(refused.get("body")),
    )
