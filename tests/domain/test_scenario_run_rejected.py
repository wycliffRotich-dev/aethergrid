"""ADR 0114, decision 5: the rejection of a scenario run and its reason codes."""

from __future__ import annotations

import pytest

from app.domain.enums.scenario_run_rejection_reason import (
    ScenarioRunRejectionReason,
)
from app.domain.exceptions.domain_error import DomainError
from app.domain.exceptions.scenario_run_rejected import ScenarioRunRejected

EXPECTED_CODES = {
    "not_found",
    "job_not_completed",
    "no_reclaim",
    "reclaim_wrong_job",
    "reclaim_wrong_path",
    "no_refusal",
    "refusal_wrong_worker",
    "refusal_wrong_job",
    "events_wrong_count",
    "events_tied",
    "events_out_of_order",
    "reclaimed_event_too_early",
    "acquired_event_too_early",
    "status_not_409",
    "body_mismatch",
    "times_inconsistent",
}


def test_the_reasons_are_exactly_these_codes() -> None:
    assert {reason.value for reason in ScenarioRunRejectionReason} == EXPECTED_CODES


def test_a_rejection_is_a_domain_error() -> None:
    error = ScenarioRunRejected(ScenarioRunRejectionReason.NOT_FOUND)

    assert isinstance(error, DomainError)


@pytest.mark.parametrize("reason", list(ScenarioRunRejectionReason))
def test_the_message_holds_the_code_and_nothing_else(
    reason: ScenarioRunRejectionReason,
) -> None:
    error = ScenarioRunRejected(reason)

    assert error.reason is reason
    assert str(error) == f"the scenario run was rejected: {reason.value}"
