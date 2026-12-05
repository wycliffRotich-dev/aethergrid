"""ADR 0114, decision 6: the text that a scenario run must hold as its body."""

from __future__ import annotations

import json

from app.application.services.record_scenario_run_service import (
    expected_stale_renew_body,
)
from app.domain.exceptions.no_active_lease_error import NoActiveLeaseError
from app.domain.value_objects.worker_id import WorkerId


def test_the_body_is_one_compact_object_with_the_single_key_detail() -> None:
    worker_id = WorkerId.new()

    body = expected_stale_renew_body(worker_id)

    assert body == (
        '{"detail":"Worker \'' + str(worker_id) + '\' does not own an active lease."}'
    )
    assert json.loads(body) == {"detail": str(NoActiveLeaseError(worker_id))}
    assert list(json.loads(body)) == ["detail"]


def test_the_body_has_no_space_after_a_comma_or_a_colon() -> None:
    body = expected_stale_renew_body(WorkerId.new())

    assert body.startswith('{"detail":"')
    assert body.endswith('"}')
    assert "\n" not in body


def test_two_workers_give_two_different_bodies() -> None:
    assert expected_stale_renew_body(WorkerId.new()) != expected_stale_renew_body(
        WorkerId.new()
    )
