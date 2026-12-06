"""The reset between tests empties every store that the fixture owns.

The fixture in conftest.py calls empty_repositories() before and after each
test. Under sqlite it deletes rows with its own statements, so a dropped
statement would leave state behind for the next test and nothing else would
notice. This test fills each store, requires each to be non-empty, runs the
reset and requires each to be empty. On a sqlite file it also reads through
a second connection, which sees only committed rows, so a delete that was
never committed shows as rows that are still there.
"""

from __future__ import annotations

from app.domain.entities.event import Event
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.event_id import EventId
from app.presentation import dependencies
from tests.support.jobs import make_job
from tests.support.lease_scenario import build_cluster, make_client
from tests.support.repository_reset import empty_repositories
from tests.support.sqlite_committed import committed_rows, sqlite_file_path

COMMITTED_TABLES = ("jobs", "nodes", "events")


def _sizes() -> dict[str, int]:
    return {
        "jobs": len(dependencies._job_repository.list_across_tenants()),
        "nodes": len(dependencies._node_repository.list_across_tenants()),
        "workers": len(dependencies._worker_repository.list_across_tenants()),
        "events": len(dependencies._event_repository.list(DEFAULT_TENANT_ID)),
    }


def _committed_sizes(path: str) -> dict[str, int]:
    return {
        table: committed_rows(path, f"SELECT COUNT(*) FROM {table}")[0][0]
        for table in COMMITTED_TABLES
    }


def test_the_reset_empties_jobs_nodes_workers_and_events() -> None:
    build_cluster(make_client())
    job = make_job()
    dependencies._job_repository.save(job)
    dependencies._event_repository.save(
        Event(
            id=EventId.new(),
            aggregate_id=str(job.id),
            aggregate_type="Job",
            tenant_id=DEFAULT_TENANT_ID,
            event_type="JobCreated",
        )
    )
    before = _sizes()
    assert all(count > 0 for count in before.values()), before
    path = sqlite_file_path()
    if path is not None:
        committed_before = _committed_sizes(path)
        assert all(count > 0 for count in committed_before.values()), committed_before

    empty_repositories()

    assert _sizes() == {"jobs": 0, "nodes": 0, "workers": 0, "events": 0}
    if path is not None:
        assert _committed_sizes(path) == {"jobs": 0, "nodes": 0, "events": 0}
