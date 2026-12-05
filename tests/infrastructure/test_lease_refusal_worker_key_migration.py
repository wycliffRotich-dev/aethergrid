"""ADR 0108: migration 0012 ties a refusal to the worker of its reclaim record."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import psycopg
import pytest
from psycopg_pool import ConnectionPool

from app.domain.entities.lease_refusal import LeaseRefusal
from app.domain.enums.lease_refusal_operation import LeaseRefusalOperation
from app.domain.enums.lease_refusal_reason import LeaseRefusalReason
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId
from app.domain.value_objects.worker_id import WorkerId
from app.infrastructure.migrations.runner import MIGRATIONS_DIR, load_migrations
from app.infrastructure.repositories.postgres_lease_refusal_repository import (
    PostgresLeaseRefusalRepository,
)
from tests.infrastructure.test_baseline_migration import Db
from tests.support.public_views import ROLE

OPERATIONS = ["renew", "release"]
REASONS = ["no_active_lease", "lease_not_current"]
TABLES = ["lease_refusals", "lease_reclaims"]

PRIVILEGES = [
    "SELECT",
    "INSERT",
    "UPDATE",
    "DELETE",
    "TRUNCATE",
    "REFERENCES",
    "TRIGGER",
]

EXPECTED_FOREIGN_KEYS = [
    (
        "lease_refusals_job_same_tenant",
        ["job_id", "tenant_id"],
        "jobs",
        ["id", "tenant_id"],
        "c",
        True,
    ),
    (
        "lease_refusals_reclaim_same_job",
        ["tenant_id", "lease_id", "job_id"],
        "lease_reclaims",
        ["tenant_id", "lease_id", "job_id"],
        "c",
        False,
    ),
    (
        "lease_refusals_reclaim_same_tenant",
        ["tenant_id", "lease_id"],
        "lease_reclaims",
        ["tenant_id", "lease_id"],
        "c",
        True,
    ),
    (
        "lease_refusals_reclaim_same_worker",
        ["tenant_id", "lease_id", "worker_id"],
        "lease_reclaims",
        ["tenant_id", "lease_id", "worker_id"],
        "c",
        False,
    ),
]

_INDEXES = """
SELECT i.relname,
       ix.indisunique,
       ARRAY(SELECT a.attname
             FROM unnest(ix.indkey::int2[]) WITH ORDINALITY k(attnum, ord)
             JOIN pg_attribute a
               ON a.attrelid = ix.indrelid AND a.attnum = k.attnum
             ORDER BY k.ord)
FROM pg_index ix
JOIN pg_class i ON i.oid = ix.indexrelid
WHERE ix.indrelid = to_regclass(%s::text)
ORDER BY i.relname
"""

_FOREIGN_KEYS = """
SELECT c.conname,
       ARRAY(SELECT a.attname
             FROM unnest(c.conkey) WITH ORDINALITY k(attnum, ord)
             JOIN pg_attribute a
               ON a.attrelid = c.conrelid AND a.attnum = k.attnum
             ORDER BY k.ord),
       c.confrelid::regclass::text,
       ARRAY(SELECT a.attname
             FROM unnest(c.confkey) WITH ORDINALITY k(attnum, ord)
             JOIN pg_attribute a
               ON a.attrelid = c.confrelid AND a.attnum = k.attnum
             ORDER BY k.ord),
       c.confdeltype,
       c.convalidated
FROM pg_constraint c
WHERE c.contype = 'f' AND c.conrelid = to_regclass(%s::text)
ORDER BY c.conname
"""


@pytest.fixture
def db(test_database_url: str) -> Iterator[Db]:
    schema = f"refusal_worker_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(test_database_url, autocommit=True) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
        conn.execute(f'SET search_path TO "{schema}"')
        try:
            yield Db(
                url=test_database_url,
                connect_kwargs={"options": f"-c search_path={schema}"},
                lock_key=uuid.uuid4().int >> 66,
                conn=conn,
            )
        finally:
            conn.execute("SET search_path TO public")
            conn.execute(f'DROP SCHEMA "{schema}" CASCADE')


@pytest.fixture
def migrated(db: Db) -> Db:
    db.run_up_to(12)
    return db


def _tenant(db: Db) -> str:
    tenant_id = str(uuid.uuid4())
    db.conn.execute(
        "INSERT INTO tenants (id, name, created_at) VALUES (%s, %s, now())",
        (tenant_id, f"tenant-{tenant_id}"),
    )
    return tenant_id


def _job(db: Db, tenant_id: str) -> str:
    job_id = str(uuid.uuid4())
    db.conn.execute(
        "INSERT INTO jobs (id, cpu_cores, memory_mib, status, submitted_at, "
        "tenant_id) VALUES (%s, 1, 512, 'QUEUED', now(), %s)",
        (job_id, tenant_id),
    )
    return job_id


def _reclaim(db: Db, tenant_id: str, job_id: str, worker_id: str) -> str:
    lease_id = str(uuid.uuid4())
    db.conn.execute(
        "INSERT INTO lease_reclaims (id, tenant_id, lease_id, worker_id, "
        "job_id, lease_acquired_at, lease_expires_at, reclaimed_at, "
        "recovered_by) VALUES (%s, %s, %s, %s, %s, "
        "now() - interval '31 seconds', now() - interval '1 second', now(), "
        "'expired_lease')",
        (str(uuid.uuid4()), tenant_id, lease_id, worker_id, job_id),
    )
    return lease_id


def _refusal(
    db: Db,
    tenant_id: str,
    lease_id: str,
    job_id: str,
    worker_id: str,
    *,
    operation: str = "renew",
    reason: str = "no_active_lease",
) -> str:
    refusal_id = str(uuid.uuid4())
    db.conn.execute(
        "INSERT INTO lease_refusals (id, tenant_id, lease_id, worker_id, "
        "job_id, operation, reason, refused_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, now())",
        (
            refusal_id,
            tenant_id,
            lease_id,
            worker_id,
            job_id,
            operation,
            reason,
        ),
    )
    return refusal_id


def _held(db: Db) -> tuple[str, str, str, str]:
    """A tenant, a job, the worker that held a lease and the reclaim record."""
    tenant_id = _tenant(db)
    job_id = _job(db, tenant_id)
    worker_id = str(uuid.uuid4())
    return tenant_id, job_id, worker_id, _reclaim(db, tenant_id, job_id, worker_id)


def _count(db: Db, table: str = "lease_refusals") -> int:
    row = db.conn.execute(f"SELECT count(*) FROM {table}").fetchone()
    assert row is not None
    return int(row[0])


def test_0012_is_one_of_the_migration_files() -> None:
    versions = [m.version for m in load_migrations(MIGRATIONS_DIR)]

    assert 12 in versions


def test_the_reclaim_table_has_a_unique_index_that_names_the_worker(
    migrated: Db,
) -> None:
    rows = migrated.conn.execute(_INDEXES, ("lease_reclaims",)).fetchall()

    assert (
        "lease_reclaims_tenant_lease_worker_key",
        True,
        ["tenant_id", "lease_id", "worker_id"],
    ) in [tuple(row) for row in rows]


def test_the_refusal_table_has_four_foreign_keys_and_checks_new_rows(
    migrated: Db,
) -> None:
    rows = migrated.conn.execute(_FOREIGN_KEYS, ("lease_refusals",)).fetchall()

    assert [tuple(row) for row in rows] == [
        tuple(expected) for expected in EXPECTED_FOREIGN_KEYS
    ]


def test_a_refusal_of_the_worker_of_the_reclaim_record_is_accepted(
    migrated: Db,
) -> None:
    tenant_id, job_id, worker_id, lease_id = _held(migrated)

    _refusal(migrated, tenant_id, lease_id, job_id, worker_id)

    assert _count(migrated) == 1


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("reason", REASONS)
def test_a_refusal_of_another_worker_is_refused(
    migrated: Db,
    operation: str,
    reason: str,
) -> None:
    tenant_id, job_id, _worker_id, lease_id = _held(migrated)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _refusal(
            migrated,
            tenant_id,
            lease_id,
            job_id,
            str(uuid.uuid4()),
            operation=operation,
            reason=reason,
        )

    assert _count(migrated) == 0


def test_changing_the_worker_of_a_refusal_to_another_worker_is_refused(
    migrated: Db,
) -> None:
    tenant_id, job_id, worker_id, lease_id = _held(migrated)
    refusal_id = _refusal(migrated, tenant_id, lease_id, job_id, worker_id)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        migrated.conn.execute(
            "UPDATE lease_refusals SET worker_id = %s WHERE id = %s",
            (str(uuid.uuid4()), refusal_id),
        )

    row = migrated.conn.execute(
        "SELECT worker_id FROM lease_refusals WHERE id = %s", (refusal_id,)
    ).fetchone()
    assert row is not None
    assert str(row[0]) == worker_id


def test_an_insert_written_for_the_older_image_is_still_accepted(
    migrated: Db,
) -> None:
    tenant_id, job_id, worker_id, lease_id = _held(migrated)
    sql = (
        "INSERT INTO lease_refusals (id, tenant_id, lease_id, worker_id, "
        "job_id, operation, reason, refused_at) "
        "VALUES (%s, %s, %s, %s, %s, 'renew', 'no_active_lease', now()) "
        "ON CONFLICT (tenant_id, lease_id, operation, reason) DO NOTHING"
    )

    migrated.conn.execute(
        sql, (str(uuid.uuid4()), tenant_id, lease_id, worker_id, job_id)
    )
    migrated.conn.execute(
        sql, (str(uuid.uuid4()), tenant_id, lease_id, worker_id, job_id)
    )

    assert _count(migrated) == 1


def test_a_refusal_written_before_0012_is_kept_and_new_ones_are_checked(
    db: Db,
) -> None:
    db.run_up_to(11)
    tenant_id, job_id, _worker_id, lease_id = _held(db)
    _refusal(db, tenant_id, lease_id, job_id, str(uuid.uuid4()))

    db.run_up_to(12)

    assert _count(db) == 1
    assert _count(db, "lease_reclaims") == 1
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _refusal(
            db,
            tenant_id,
            lease_id,
            job_id,
            str(uuid.uuid4()),
            reason="lease_not_current",
        )
    assert _count(db) == 1


def test_a_refusal_goes_when_its_reclaim_record_goes(migrated: Db) -> None:
    tenant_id, job_id, worker_id, lease_id = _held(migrated)
    _refusal(migrated, tenant_id, lease_id, job_id, worker_id)

    migrated.conn.execute(
        "DELETE FROM lease_reclaims WHERE tenant_id = %s AND lease_id = %s",
        (tenant_id, lease_id),
    )

    assert _count(migrated) == 0


@pytest.mark.parametrize("privilege", PRIVILEGES)
@pytest.mark.parametrize("table", TABLES)
def test_the_public_read_role_holds_no_privilege_on_either_table(
    migrated: Db,
    table: str,
    privilege: str,
) -> None:
    row = migrated.conn.execute(
        "SELECT has_table_privilege(%s, %s, %s)",
        (ROLE, table, privilege),
    ).fetchone()

    assert row is not None
    assert row[0] is False


def test_a_later_refusal_replaces_one_of_another_worker_written_before_0012(
    db: Db,
) -> None:
    db.run_up_to(11)
    tenant_id, job_id, worker_id, lease_id = _held(db)
    _refusal(db, tenant_id, lease_id, job_id, str(uuid.uuid4()))
    db.run_up_to(12)

    pool = ConnectionPool(
        db.url,
        min_size=1,
        max_size=2,
        open=True,
        kwargs={"autocommit": True, **db.connect_kwargs},
    )
    try:
        repository = PostgresLeaseRefusalRepository(pool)
        right = LeaseRefusal(
            id=uuid.uuid4(),
            tenant_id=TenantId(UUID(tenant_id)),
            lease_id=UUID(lease_id),
            worker_id=WorkerId(worker_id),
            job_id=JobId(UUID(job_id)),
            operation=LeaseRefusalOperation.RENEW,
            reason=LeaseRefusalReason.NO_ACTIVE_LEASE,
            refused_at=datetime.now(UTC) + timedelta(hours=1),
        )

        repository.save(right)

        assert repository.list_for_lease(
            right.lease_id, right.tenant_id
        ) == [right]
    finally:
        pool.close()


def test_a_refusal_for_another_job_than_the_reclaim_is_refused(
    migrated: Db,
) -> None:
    tenant_id, _job_id, worker_id, lease_id = _held(migrated)
    other_job = _job(migrated, tenant_id)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _refusal(migrated, tenant_id, lease_id, other_job, worker_id)

    assert _count(migrated) == 0


def test_a_refusal_written_before_0012_for_another_job_is_kept_and_new_ones_are_checked(
    db: Db,
) -> None:
    db.run_up_to(11)
    tenant_id, job_id, worker_id, lease_id = _held(db)
    other_job = _job(db, tenant_id)
    _refusal(db, tenant_id, lease_id, other_job, worker_id)

    db.run_up_to(12)

    assert _count(db) == 1
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _refusal(
            db,
            tenant_id,
            lease_id,
            other_job,
            worker_id,
            reason="lease_not_current",
        )
    _refusal(db, tenant_id, lease_id, job_id, worker_id, reason="lease_not_current")
    assert _count(db) == 2
