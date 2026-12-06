"""age_history moves every stored event back by the seconds given.

tests/support/lease_scenario.py ages leases, nodes and workers with age()
and the rows written beside them with age_history(). A run that is recorded
afterwards depends on the order that the two leave, so each stored event
must move by exactly the seconds asked, none skipped and none moved by
another amount (ADR 0114, slice 4). On a sqlite file the move must also be
committed, which a second connection shows, because it sees only committed
rows.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.domain.entities.event import Event
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.event_id import EventId
from app.presentation import dependencies
from tests.support.jobs import make_job
from tests.support.lease_scenario import age_history
from tests.support.sqlite_committed import committed_rows, sqlite_file_path

SHIFT_SECONDS = 60
STARTS = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)
OFFSETS = (0, 10, 25)


def _event(aggregate_id: str, occurred_at: datetime) -> Event:
    return Event(
        id=EventId.new(),
        aggregate_id=aggregate_id,
        aggregate_type="Job",
        tenant_id=DEFAULT_TENANT_ID,
        event_type="JobCreated",
        occurred_at=occurred_at,
    )


def test_age_history_moves_every_stored_event_back_by_the_seconds_given() -> None:
    job = make_job()
    dependencies._job_repository.save(job)
    aggregate = str(job.id)
    before = [STARTS + timedelta(seconds=offset) for offset in OFFSETS]
    for occurred_at in before:
        dependencies._event_repository.save(_event(aggregate, occurred_at))
    expected = [moment - timedelta(seconds=SHIFT_SECONDS) for moment in before]

    age_history(SHIFT_SECONDS)

    stored = dependencies._event_repository.list_by_aggregate(aggregate, DEFAULT_TENANT_ID)
    assert sorted(event.occurred_at for event in stored) == expected

    path = sqlite_file_path()
    if path is not None:
        rows = committed_rows(
            path,
            "SELECT occurred_at FROM events WHERE aggregate_id = ?",
            (aggregate,),
        )
        committed = sorted(datetime.fromisoformat(row[0]) for row in rows)
        assert committed == expected
