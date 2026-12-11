"""
The Postgres reader of the eight public views (ADR 0102, decision 2, and
ADR 0109, decision 6, and ADR 0114, decision 10).

It implements the read port of the public demo and selects from the eight
public views and from nothing else. Each query is a fixed string with a
named column list, a fixed order that ends with the id, and a bound limit.
Nothing is built from text and nothing writes. A test reads the source of
this package and refuses any other shape.

The limit is checked before the pool is used. A value that is not an integer
raises TypeError, a bool included, and an integer below one raises
ValueError. A larger limit is cut to MAX_LIMIT, which is read each time a
call is made.

read_latest_run reads the newest scenario run and its rows in one
REPEATABLE READ, READ ONLY transaction, so every row is from one snapshot
(ADR 0116). A read of the run that reaches its cap refuses the whole
snapshot.

The tenant is never an argument. The views show the one tenant named in the
scope table of the database (ADR 0098).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, TypeVar

from psycopg import Connection
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool

from app.application.public_read_port import (
    PublicEventRecord,
    PublicJobRecord,
    PublicLeaseReclaimRecord,
    PublicLeaseRecord,
    PublicLeaseRefusalRecord,
    PublicNodeRecord,
    PublicRunSnapshot,
    PublicScenarioRunRecord,
    PublicWorkerRecord,
    RunSnapshotRefused,
)

MAX_LIMIT = 100
MAX_RUN_EVENTS = 100
MAX_RUN_RECLAIMS = 20
MAX_RUN_REFUSALS = 20

_Record = TypeVar("_Record")

_NODES = (
    "SELECT id, name, capacity_cpu_cores, capacity_memory_mib, "
    "capacity_vram_mib, available_cpu_cores, available_memory_mib, "
    "available_vram_mib, last_seen_at, draining "
    "FROM public_nodes "
    "ORDER BY name, id "
    "LIMIT %s"
)

_JOBS = (
    "SELECT id, cpu_cores, memory_mib, vram_mib, priority, max_retries, "
    "retry_count, status, assigned_node_id, submitted_at, started_at, "
    "completed_at, execution_timeout_seconds "
    "FROM public_jobs "
    "ORDER BY submitted_at DESC, id "
    "LIMIT %s"
)

_WORKERS = (
    "SELECT id, node_id, status, running_job_id, last_seen_at "
    "FROM public_workers "
    "ORDER BY last_seen_at DESC, id "
    "LIMIT %s"
)

_LEASES = (
    "SELECT id, worker_id, job_id, acquired_at, expires_at "
    "FROM public_leases "
    "ORDER BY expires_at, id "
    "LIMIT %s"
)

_EVENTS = (
    "SELECT id, aggregate_id, aggregate_type, event_type, occurred_at "
    "FROM public_events "
    "ORDER BY occurred_at DESC, id "
    "LIMIT %s"
)

_LEASE_RECLAIMS = (
    "SELECT id, lease_id, worker_id, job_id, lease_acquired_at, "
    "lease_expires_at, reclaimed_at, recovered_by "
    "FROM public_lease_reclaims "
    "ORDER BY reclaimed_at DESC, id "
    "LIMIT %s"
)

_LEASE_REFUSALS = (
    "SELECT id, lease_id, worker_id, job_id, operation, reason, "
    "refused_at "
    "FROM public_lease_refusals "
    "ORDER BY refused_at DESC, id "
    "LIMIT %s"
)

_SCENARIO_RUNS = (
    "SELECT id, job_id, lease_id, lease_length_seconds, job_created_at, "
    "lease_acquired_at, last_renewed_at, lease_expires_at, reclaimed_at, "
    "second_lease_acquired_at, completed_at, refused_at, "
    "stale_renew_status, stale_renew_body, recorded_at "
    "FROM public_scenario_runs "
    "ORDER BY recorded_at DESC, id "
    "LIMIT %s"
)


_SET_SNAPSHOT = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"

_CLOCK = "SELECT clock_timestamp()"

_RUN_JOB = (
    "SELECT id, cpu_cores, memory_mib, vram_mib, priority, max_retries, "
    "retry_count, status, assigned_node_id, submitted_at, started_at, "
    "completed_at, execution_timeout_seconds "
    "FROM public_jobs "
    "WHERE id = %s "
    "ORDER BY submitted_at DESC, id "
    "LIMIT %s"
)

_RUN_EVENTS = (
    "SELECT id, aggregate_id, aggregate_type, event_type, occurred_at "
    "FROM public_events "
    "WHERE aggregate_id = %s "
    "ORDER BY occurred_at DESC, id "
    "LIMIT %s"
)

_RUN_RECLAIMS = (
    "SELECT id, lease_id, worker_id, job_id, lease_acquired_at, "
    "lease_expires_at, reclaimed_at, recovered_by "
    "FROM public_lease_reclaims "
    "WHERE lease_id = %s "
    "ORDER BY reclaimed_at DESC, id "
    "LIMIT %s"
)

_RUN_REFUSALS = (
    "SELECT id, lease_id, worker_id, job_id, operation, reason, "
    "refused_at "
    "FROM public_lease_refusals "
    "WHERE lease_id = %s "
    "ORDER BY refused_at DESC, id "
    "LIMIT %s"
)


def _rows(
    conn: Connection[Any],
    query: str,
    record: type[_Record],
    params: tuple[object, ...],
) -> list[_Record]:
    with conn.cursor(row_factory=class_row(record)) as cursor:
        cursor.execute(query, params)

        return cursor.fetchall()


def _whole(
    conn: Connection[Any],
    query: str,
    record: type[_Record],
    key: object,
    cap: int,
) -> tuple[_Record, ...]:
    rows = _rows(conn, query, record, (key, cap))

    if len(rows) >= cap:
        raise RunSnapshotRefused("a read of the run reached its cap")

    return tuple(rows)


def _latest_run(conn: Connection[Any]) -> PublicRunSnapshot | None:
    conn.execute(_SET_SNAPSHOT)
    # The first query takes the snapshot, so the clock is read after it.
    [(read_at,)] = conn.execute(_CLOCK).fetchall()
    runs = _rows(conn, _SCENARIO_RUNS, PublicScenarioRunRecord, (1,))

    if not runs:
        return None

    run = runs[0]
    # The keys of a run guarantee its job.
    (job,) = _rows(conn, _RUN_JOB, PublicJobRecord, (run.job_id, 1))

    return PublicRunSnapshot(
        run=run,
        job=job,
        events=_whole(
            conn, _RUN_EVENTS, PublicEventRecord, str(run.job_id), MAX_RUN_EVENTS
        ),
        reclaims=_whole(
            conn,
            _RUN_RECLAIMS,
            PublicLeaseReclaimRecord,
            run.lease_id,
            MAX_RUN_RECLAIMS,
        ),
        refusals=_whole(
            conn,
            _RUN_REFUSALS,
            PublicLeaseRefusalRecord,
            run.lease_id,
            MAX_RUN_REFUSALS,
        ),
        nodes=tuple(_rows(conn, _NODES, PublicNodeRecord, (MAX_LIMIT,))),
        workers=tuple(_rows(conn, _WORKERS, PublicWorkerRecord, (MAX_LIMIT,))),
        read_at=read_at,
    )


def _bounded(limit: object) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise TypeError("limit must be an integer")

    if limit < 1:
        raise ValueError("limit must be at least 1")

    return min(limit, MAX_LIMIT)


class PostgresPublicReader:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def list_nodes(self, limit: int) -> Sequence[PublicNodeRecord]:
        return self._read(_NODES, PublicNodeRecord, limit)

    def list_jobs(self, limit: int) -> Sequence[PublicJobRecord]:
        return self._read(_JOBS, PublicJobRecord, limit)

    def list_workers(self, limit: int) -> Sequence[PublicWorkerRecord]:
        return self._read(_WORKERS, PublicWorkerRecord, limit)

    def list_leases(self, limit: int) -> Sequence[PublicLeaseRecord]:
        return self._read(_LEASES, PublicLeaseRecord, limit)

    def list_events(self, limit: int) -> Sequence[PublicEventRecord]:
        return self._read(_EVENTS, PublicEventRecord, limit)

    def list_lease_reclaims(
        self, limit: int
    ) -> Sequence[PublicLeaseReclaimRecord]:
        return self._read(_LEASE_RECLAIMS, PublicLeaseReclaimRecord, limit)

    def list_lease_refusals(
        self, limit: int
    ) -> Sequence[PublicLeaseRefusalRecord]:
        return self._read(_LEASE_REFUSALS, PublicLeaseRefusalRecord, limit)

    def list_scenario_runs(
        self, limit: int
    ) -> Sequence[PublicScenarioRunRecord]:
        return self._read(_SCENARIO_RUNS, PublicScenarioRunRecord, limit)

    def read_latest_run(self) -> PublicRunSnapshot | None:
        with self._pool.connection() as conn, conn.transaction():
            snapshot = _latest_run(conn)

        return snapshot

    def _read(
        self, query: str, record: type[_Record], limit: object
    ) -> list[_Record]:
        bound = _bounded(limit)

        with self._pool.connection() as conn:
            return _rows(conn, query, record, (bound,))
