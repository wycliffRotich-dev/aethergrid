from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone, tzinfo
from uuid import uuid4

import pytest

from app.domain.exceptions.invalid_scenario_run import InvalidScenarioRun
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId
from tests.support.scenario_runs import RUN_START, make_scenario_run

ALL_TIMES = (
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

# Pairs of (earlier, later) in the order of ADR 0114, decision 1, where the
# later time can move on its own. The expiry and the last renew are tied to
# each other by the lease length, so they have tests of their own.
FREE_PAIRS = (
    ("job_created_at", "lease_acquired_at"),
    ("lease_expires_at", "reclaimed_at"),
    ("reclaimed_at", "second_lease_acquired_at"),
    ("second_lease_acquired_at", "completed_at"),
    ("completed_at", "refused_at"),
    ("refused_at", "recorded_at"),
)

ONE_MICROSECOND = timedelta(microseconds=1)


def test_the_record_keeps_every_field_it_is_given() -> None:
    run_id = uuid4()
    lease_id = uuid4()
    tenant_id = TenantId.new()
    job_id = JobId.new()

    run = make_scenario_run(
        id=run_id,
        tenant_id=tenant_id,
        job_id=job_id,
        lease_id=lease_id,
        lease_length_seconds=30,
        stale_renew_body='{"detail":"no active lease"}',
    )

    assert run.id == run_id
    assert run.tenant_id == tenant_id
    assert run.job_id == job_id
    assert run.lease_id == lease_id
    assert run.lease_length_seconds == 30
    assert run.job_created_at == RUN_START
    assert run.last_renewed_at == run.lease_expires_at - timedelta(seconds=30)
    assert run.stale_renew_status == 409
    assert run.stale_renew_body == '{"detail":"no active lease"}'


def test_the_record_cannot_be_changed() -> None:
    run = make_scenario_run()

    with pytest.raises(FrozenInstanceError):
        run.stale_renew_status = 200  # type: ignore[misc]


@pytest.mark.parametrize(("earlier", "later"), FREE_PAIRS)
def test_a_time_equal_to_the_one_before_it_is_accepted(
    earlier: str,
    later: str,
) -> None:
    base = make_scenario_run()

    run = make_scenario_run(**{later: getattr(base, earlier)})

    assert getattr(run, later) == getattr(base, earlier)


@pytest.mark.parametrize(("earlier", "later"), FREE_PAIRS)
def test_a_time_earlier_than_the_one_before_it_is_refused(
    earlier: str,
    later: str,
) -> None:
    base = make_scenario_run()

    with pytest.raises(InvalidScenarioRun):
        make_scenario_run(**{later: getattr(base, earlier) - ONE_MICROSECOND})


def test_the_last_renew_must_be_later_than_the_acquire() -> None:
    base = make_scenario_run()

    with pytest.raises(InvalidScenarioRun):
        make_scenario_run(lease_acquired_at=base.last_renewed_at)


def test_the_last_renew_one_microsecond_after_the_acquire_is_accepted() -> None:
    base = make_scenario_run()

    run = make_scenario_run(
        lease_acquired_at=base.last_renewed_at - ONE_MICROSECOND,
    )

    assert run.last_renewed_at - run.lease_acquired_at == ONE_MICROSECOND


@pytest.mark.parametrize("offset_seconds", [-1, 1])
def test_the_last_renew_must_be_the_expiry_minus_the_lease_length(
    offset_seconds: int,
) -> None:
    base = make_scenario_run()
    moved = base.last_renewed_at + timedelta(seconds=offset_seconds)

    with pytest.raises(InvalidScenarioRun):
        make_scenario_run(last_renewed_at=moved)


@pytest.mark.parametrize("name", ALL_TIMES)
def test_a_time_without_a_zone_is_refused(name: str) -> None:
    base = make_scenario_run()
    naive = getattr(base, name).replace(tzinfo=None)

    with pytest.raises(InvalidScenarioRun):
        make_scenario_run(**{name: naive})


@pytest.mark.parametrize("length", [0, -1])
def test_a_lease_length_that_is_not_positive_is_refused(length: int) -> None:
    with pytest.raises(InvalidScenarioRun):
        make_scenario_run(lease_length_seconds=length)


@pytest.mark.parametrize("status", [200, 404, 410, 500])
def test_a_status_other_than_409_is_refused(status: int) -> None:
    with pytest.raises(InvalidScenarioRun):
        make_scenario_run(stale_renew_status=status)


class _NoOffset(tzinfo):
    """A zone that reports no offset, so a time that carries it is still naive."""

    def utcoffset(self, dt: datetime | None) -> timedelta | None:
        return None

    def dst(self, dt: datetime | None) -> timedelta | None:
        return None

    def tzname(self, dt: datetime | None) -> str | None:
        return None


@pytest.mark.parametrize("name", ALL_TIMES)
def test_a_time_whose_zone_gives_no_offset_is_refused(name: str) -> None:
    base = make_scenario_run()
    odd = getattr(base, name).replace(tzinfo=_NoOffset())

    with pytest.raises(InvalidScenarioRun):
        make_scenario_run(**{name: odd})


def test_a_time_in_another_zone_is_accepted() -> None:
    base = make_scenario_run()
    moved = base.refused_at.astimezone(timezone(timedelta(hours=3)))

    run = make_scenario_run(refused_at=moved)

    assert run.refused_at == base.refused_at


def test_a_lease_length_of_one_second_is_accepted() -> None:
    run = make_scenario_run(lease_length_seconds=1)

    assert run.lease_length_seconds == 1
    assert run.last_renewed_at == run.lease_expires_at - timedelta(seconds=1)
