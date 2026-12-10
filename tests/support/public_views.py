"""
Helpers for tests of code that reads the public views (ADR 0098, ADR 0102).

They build the state those tests need in a scratch schema that already holds
migration 0007: two tenants, one of them named in public_demo_scope, rows in
the five base tables, and the grants the operator script will give the read
role. Every function takes the plain connection of the test, so nothing here
depends on a test module.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

ROLE = "aethergrid_public_read"
VIEWS_MIGRATION = 7
VIEWS = (
    "public_events",
    "public_jobs",
    "public_leases",
    "public_nodes",
    "public_workers",
)


@dataclass(frozen=True)
class Chain:
    """The ids of one node, job, worker, lease and event that belong together."""

    node: uuid.UUID
    job: uuid.UUID
    worker: uuid.UUID
    lease: uuid.UUID
    event: uuid.UUID

    @classmethod
    def random(cls) -> Chain:
        return cls(
            uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        )

    @classmethod
    def same(cls, chain_id: uuid.UUID) -> Chain:
        return cls(chain_id, chain_id, chain_id, chain_id, chain_id)

    def of(self, table: str) -> uuid.UUID:
        return {
            "nodes": self.node,
            "jobs": self.job,
            "workers": self.worker,
            "leases": self.lease,
            "events": self.event,
        }[table]


def current_schema(conn: psycopg.Connection[Any]) -> str:
    row = conn.execute("SELECT current_schema()").fetchone()
    assert row is not None
    return str(row[0])


def make_tenant(conn: psycopg.Connection[Any], name: str) -> uuid.UUID:
    tenant_id = uuid.uuid4()
    conn.execute(
        "INSERT INTO tenants (id, name, created_at) VALUES (%s, %s, now())",
        (tenant_id, name),
    )
    return tenant_id


def set_scope(conn: psycopg.Connection[Any], tenant_id: uuid.UUID) -> None:
    conn.execute(
        "INSERT INTO public_demo_scope (tenant_id) VALUES (%s)", (tenant_id,)
    )


def allow_views(conn: psycopg.Connection[Any], schema: str) -> None:
    """Test only. This is what the operator script will do on the demo database."""
    conn.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO {ROLE}')
    for view in VIEWS:
        conn.execute(f"GRANT SELECT ON {view} TO {ROLE}")


def seed_chain(
    conn: psycopg.Connection[Any],
    tenant_id: uuid.UUID,
    *,
    ids: Chain | None = None,
    name: str | None = None,
    submitted_at: datetime | None = None,
    last_seen_at: datetime | None = None,
    expires_at: datetime | None = None,
    occurred_at: datetime | None = None,
) -> Chain:
    """
    One node, job, worker, lease and event for the tenant.

    Values that a view exposes differ from each other on purpose, for example
    capacity and available on a node, so a test that compares fields notices
    two columns that were swapped.
    """
    chain = Chain.random() if ids is None else ids
    now = datetime.now(UTC)
    submitted = now if submitted_at is None else submitted_at
    seen = now if last_seen_at is None else last_seen_at
    expires = now + timedelta(seconds=30) if expires_at is None else expires_at
    occurred = now if occurred_at is None else occurred_at

    conn.execute(
        "INSERT INTO nodes (id, name, capacity_cpu_cores, capacity_memory_mib, "
        "capacity_vram_mib, available_cpu_cores, available_memory_mib, "
        "available_vram_mib, last_seen_at, tenant_id) "
        "VALUES (%s, %s, 8, 16384, 2048, 4, 8192, 1024, %s, %s)",
        (chain.node, f"node-{chain.node}" if name is None else name, now, tenant_id),
    )
    conn.execute(
        "INSERT INTO jobs (id, cpu_cores, memory_mib, vram_mib, priority, "
        "max_retries, retry_count, status, assigned_node_id, submitted_at, "
        "started_at, execution_timeout_seconds, tenant_id) "
        "VALUES (%s, 1, 512, 128, 3, 4, 2, 'RUNNING', %s, %s, %s, 90.5, %s)",
        (
            chain.job,
            chain.node,
            submitted,
            submitted + timedelta(seconds=1),
            tenant_id,
        ),
    )
    conn.execute(
        "INSERT INTO workers (id, node_id, status, running_job_id, "
        "last_seen_at, tenant_id) VALUES (%s, %s, 'BUSY', %s, %s, %s)",
        (chain.worker, chain.node, chain.job, seen, tenant_id),
    )
    conn.execute(
        "INSERT INTO leases (id, worker_id, job_id, acquired_at, expires_at, "
        "tenant_id) VALUES (%s, %s, %s, %s, %s, %s)",
        (
            chain.lease,
            chain.worker,
            chain.job,
            expires - timedelta(seconds=30),
            expires,
            tenant_id,
        ),
    )
    conn.execute(
        "INSERT INTO events (id, job_id, aggregate_id, aggregate_type, "
        "event_type, occurred_at, tenant_id) "
        "VALUES (%s, %s, %s, 'job', 'JOB_STARTED', %s, %s)",
        (chain.event, chain.job, str(chain.job), occurred, tenant_id),
    )
    return chain


# The two views of migration 0010 (ADR 0109). They have names of their own.
# The tests of the first five views build a schema at version 7, where a
# grant on these two would fail, so VIEWS and VIEWS_MIGRATION stay as they are.
LEASE_RECORD_VIEWS_MIGRATION = 10
LEASE_RECORD_VIEWS = (
    "public_lease_reclaims",
    "public_lease_refusals",
)


@dataclass(frozen=True)
class LeaseRecordIds:
    """The ids of one reclaim record and the refusal of the same lease."""

    reclaim: uuid.UUID
    refusal: uuid.UUID
    lease: uuid.UUID
    job: uuid.UUID

    def of(self, table: str) -> uuid.UUID:
        return {
            "lease_reclaims": self.reclaim,
            "lease_refusals": self.refusal,
        }[table]


def allow_lease_record_views(conn: psycopg.Connection[Any], schema: str) -> None:
    """Test only. This is what the operator script will do on the demo database."""
    conn.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO {ROLE}')
    for view in LEASE_RECORD_VIEWS:
        conn.execute(f"GRANT SELECT ON {view} TO {ROLE}")


def seed_lease_record(
    conn: psycopg.Connection[Any],
    tenant_id: uuid.UUID,
    *,
    reclaim_id: uuid.UUID | None = None,
    refusal_id: uuid.UUID | None = None,
    reclaimed_at: datetime | None = None,
    refused_at: datetime | None = None,
) -> LeaseRecordIds:
    """
    One job for the tenant, a reclaim record of a lease of that job and one
    refusal of the same lease. The job comes from seed_chain, so the keys of
    both tables are met. Values that a view exposes differ from each other,
    so a test that compares fields notices two columns that were swapped.
    """
    job = seed_chain(conn, tenant_id).job
    now = datetime.now(UTC)
    reclaimed = now - timedelta(seconds=2) if reclaimed_at is None else reclaimed_at
    refused = now if refused_at is None else refused_at
    reclaim = uuid.uuid4() if reclaim_id is None else reclaim_id
    refusal = uuid.uuid4() if refusal_id is None else refusal_id
    lease_id = uuid.uuid4()
    worker_id = uuid.uuid4()

    conn.execute(
        "INSERT INTO lease_reclaims (id, tenant_id, lease_id, worker_id, "
        "job_id, lease_acquired_at, lease_expires_at, reclaimed_at, "
        "recovered_by) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'offline_node')",
        (
            reclaim,
            tenant_id,
            lease_id,
            worker_id,
            job,
            reclaimed - timedelta(seconds=61),
            reclaimed - timedelta(seconds=31),
            reclaimed,
        ),
    )
    conn.execute(
        "INSERT INTO lease_refusals (id, tenant_id, lease_id, worker_id, "
        "job_id, operation, reason, refused_at) "
        "VALUES (%s, %s, %s, %s, %s, 'release', 'lease_not_current', %s)",
        (refusal, tenant_id, lease_id, worker_id, job, refused),
    )
    return LeaseRecordIds(reclaim=reclaim, refusal=refusal, lease=lease_id, job=job)


# The view of migration 0013 (ADR 0114, decision 10). It has a block of its
# own for the same reason as the two views of migration 0010: a grant on it
# fails in a schema at version 7 or 10.
SCENARIO_RUN_VIEW_MIGRATION = 13
SCENARIO_RUN_VIEW = "public_scenario_runs"


def allow_scenario_run_view(conn: psycopg.Connection[Any], schema: str) -> None:
    """Test only. This is what the operator script will do on the demo database."""
    conn.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO {ROLE}')
    conn.execute(f"GRANT SELECT ON {SCENARIO_RUN_VIEW} TO {ROLE}")


def seed_scenario_run(
    conn: psycopg.Connection[Any],
    tenant_id: uuid.UUID,
    *,
    run_id: uuid.UUID | None = None,
    recorded_at: datetime | None = None,
) -> uuid.UUID:
    """
    One scenario run for the tenant, with the job, the reclaim record and
    the refusal that its keys need, taken from seed_lease_record. Every
    time differs from the others, so a test that compares fields notices
    two columns that were swapped.
    """
    records = seed_lease_record(conn, tenant_id)
    now = datetime.now(UTC)
    run = uuid.uuid4() if run_id is None else run_id
    recorded = now - timedelta(seconds=48) if recorded_at is None else recorded_at

    conn.execute(
        "INSERT INTO scenario_runs (id, tenant_id, job_id, lease_id, "
        "lease_length_seconds, job_created_at, lease_acquired_at, "
        "last_renewed_at, lease_expires_at, reclaimed_at, "
        "second_lease_acquired_at, completed_at, refused_at, "
        "stale_renew_status, stale_renew_body, recorded_at) "
        "VALUES (%s, %s, %s, %s, 30, %s, %s, %s, %s, %s, %s, %s, %s, 409, "
        "%s, %s)",
        (
            run,
            tenant_id,
            records.job,
            records.lease,
            now - timedelta(seconds=120),
            now - timedelta(seconds=119, milliseconds=700),
            now - timedelta(seconds=100),
            now - timedelta(seconds=70),
            now - timedelta(seconds=69, milliseconds=800),
            now - timedelta(seconds=68, milliseconds=600),
            now - timedelta(seconds=50),
            now - timedelta(seconds=49, milliseconds=900),
            '{"detail":"seeded answer"}',
            recorded,
        ),
    )
    return run
