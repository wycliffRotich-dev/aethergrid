"""ADR 0114: migration 0011 creates the table of scenario run records."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from tests.infrastructure.test_baseline_migration import Db
from tests.support.public_views import ROLE

TABLE = "scenario_runs"

PRIVILEGES = [
    "SELECT",
    "INSERT",
    "UPDATE",
    "DELETE",
    "TRUNCATE",
    "REFERENCES",
    "TRIGGER",
]

EXPECTED_COLUMNS = [
    ("id", "uuid", "NO"),
    ("tenant_id", "uuid", "NO"),
    ("job_id", "uuid", "NO"),
    ("lease_id", "uuid", "NO"),
    ("lease_length_seconds", "integer", "NO"),
    ("job_created_at", "timestamp with time zone", "NO"),
    ("lease_acquired_at", "timestamp with time zone", "NO"),
    ("last_renewed_at", "timestamp with time zone", "NO"),
    ("lease_expires_at", "timestamp with time zone", "NO"),
    ("reclaimed_at", "timestamp with time zone", "NO"),
    ("second_lease_acquired_at", "timestamp with time zone", "NO"),
    ("completed_at", "timestamp with time zone", "NO"),
    ("refused_at", "timestamp with time zone", "NO"),
    ("stale_renew_status", "integer", "NO"),
    ("stale_renew_body", "text", "NO"),
    ("recorded_at", "timestamp with time zone", "NO"),
]

EXPECTED_FOREIGN_KEYS = [
    (
        "scenario_runs_job_same_tenant",
        ["job_id", "tenant_id"],
        "jobs",
        ["id", "tenant_id"],
    ),
    (
        "scenario_runs_reclaim_same_job",
        ["tenant_id", "lease_id", "job_id"],
        "lease_reclaims",
        ["tenant_id", "lease_id", "job_id"],
    ),
]

EXPECTED_UNIQUE_KEYS = [
    ("scenario_runs_tenant_job_key", ["tenant_id", "job_id"]),
]

_COLUMNS = """
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema = current_schema() AND table_name = %s
ORDER BY ordinal_position
"""

_PRIMARY_KEY = """
SELECT ARRAY(
    SELECT a.attname
    FROM unnest(c.conkey) WITH ORDINALITY k(attnum, ord)
    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
    ORDER BY k.ord
)
FROM pg_constraint c
WHERE c.conrelid = to_regclass(%s::text) AND c.contype = 'p'
"""

_UNIQUE_KEYS = """
SELECT c.conname,
       ARRAY(SELECT a.attname
             FROM unnest(c.conkey) WITH ORDINALITY k(attnum, ord)
             JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
             ORDER BY k.ord)
FROM pg_constraint c
WHERE c.contype = 'u' AND c.conrelid = to_regclass(%s::text)
ORDER BY c.conname
"""

_FOREIGN_KEYS = """
SELECT c.conname,
       ARRAY(SELECT a.attname
             FROM unnest(c.conkey) WITH ORDINALITY k(attnum, ord)
             JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
             ORDER BY k.ord),
       c.confrelid::regclass::text,
       ARRAY(SELECT a.attname
             FROM unnest(c.confkey) WITH ORDINALITY k(attnum, ord)
             JOIN pg_attribute a ON a.attrelid = c.confrelid AND a.attnum = k.attnum
             ORDER BY k.ord)
FROM pg_constraint c
WHERE c.contype = 'f' AND c.conrelid = to_regclass(%s::text)
ORDER BY c.conname
"""


@pytest.fixture
def db(test_database_url: str) -> Iterator[Db]:
    schema = f"scenario_runs_{uuid.uuid4().hex[:12]}"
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
    db.run_up_to(11)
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


def _reclaim(db: Db, tenant_id: str, job_id: str) -> str:
    lease_id = str(uuid.uuid4())
    db.conn.execute(
        "INSERT INTO lease_reclaims (id, tenant_id, lease_id, worker_id, job_id, "
        "lease_acquired_at, lease_expires_at, reclaimed_at, recovered_by) "
        "VALUES (%s, %s, %s, %s, %s, now() - interval '31 seconds', "
        "now() - interval '1 second', now(), 'expired_lease')",
        (str(uuid.uuid4()), tenant_id, lease_id, str(uuid.uuid4()), job_id),
    )
    return lease_id


def _run(
    db: Db,
    tenant_id: str,
    job_id: str,
    lease_id: str,
    *,
    status: int = 409,
    length: int = 30,
) -> str:
    run_id = str(uuid.uuid4())
    db.conn.execute(
        "INSERT INTO scenario_runs (id, tenant_id, job_id, lease_id, "
        "lease_length_seconds, job_created_at, lease_acquired_at, "
        "last_renewed_at, lease_expires_at, reclaimed_at, "
        "second_lease_acquired_at, completed_at, refused_at, "
        "stale_renew_status, stale_renew_body, recorded_at) "
        "VALUES (%s, %s, %s, %s, %s, now(), now(), now(), now(), now(), "
        "now(), now(), now(), %s, %s, now())",
        (run_id, tenant_id, job_id, lease_id, length, status, "body"),
    )
    return run_id


def _held(db: Db) -> tuple[str, str, str]:
    """A tenant, a job in it and the record of a lease reclaimed for it."""
    tenant_id = _tenant(db)
    job_id = _job(db, tenant_id)
    return tenant_id, job_id, _reclaim(db, tenant_id, job_id)


def _count(db: Db) -> int:
    row = db.conn.execute(f"SELECT count(*) FROM {TABLE}").fetchone()
    assert row is not None
    return int(row[0])


def test_the_table_has_the_columns_of_the_record(migrated: Db) -> None:
    rows = migrated.conn.execute(_COLUMNS, (TABLE,)).fetchall()

    assert [(name, kind, nullable) for name, kind, nullable in rows] == (
        EXPECTED_COLUMNS
    )


def test_the_primary_key_is_the_id(migrated: Db) -> None:
    row = migrated.conn.execute(_PRIMARY_KEY, (TABLE,)).fetchone()

    assert row is not None
    assert row[0] == ["id"]


def test_the_table_has_exactly_the_two_foreign_keys(migrated: Db) -> None:
    rows = migrated.conn.execute(_FOREIGN_KEYS, (TABLE,)).fetchall()

    assert [tuple(row) for row in rows] == [
        tuple(expected) for expected in EXPECTED_FOREIGN_KEYS
    ]


def test_the_table_has_exactly_the_one_unique_key(migrated: Db) -> None:
    rows = migrated.conn.execute(_UNIQUE_KEYS, (TABLE,)).fetchall()

    assert [tuple(row) for row in rows] == [
        tuple(expected) for expected in EXPECTED_UNIQUE_KEYS
    ]


def test_a_record_that_holds_together_is_accepted(migrated: Db) -> None:
    tenant_id, job_id, lease_id = _held(migrated)

    _run(migrated, tenant_id, job_id, lease_id)

    assert _count(migrated) == 1


@pytest.mark.parametrize("status", [200, 404, 410, 500])
def test_a_status_other_than_409_is_refused(migrated: Db, status: int) -> None:
    tenant_id, job_id, lease_id = _held(migrated)

    with pytest.raises(psycopg.errors.CheckViolation):
        _run(migrated, tenant_id, job_id, lease_id, status=status)

    assert _count(migrated) == 0


@pytest.mark.parametrize("length", [0, -1])
def test_a_lease_length_that_is_not_positive_is_refused(
    migrated: Db,
    length: int,
) -> None:
    tenant_id, job_id, lease_id = _held(migrated)

    with pytest.raises(psycopg.errors.CheckViolation):
        _run(migrated, tenant_id, job_id, lease_id, length=length)

    assert _count(migrated) == 0


def test_a_second_record_for_the_same_job_is_refused(migrated: Db) -> None:
    tenant_id, job_id, lease_id = _held(migrated)
    _run(migrated, tenant_id, job_id, lease_id)

    with pytest.raises(psycopg.errors.UniqueViolation):
        _run(migrated, tenant_id, job_id, lease_id)

    assert _count(migrated) == 1


def test_a_record_for_a_job_that_does_not_exist_is_refused(
    migrated: Db,
) -> None:
    tenant_id, _job_id, lease_id = _held(migrated)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _run(migrated, tenant_id, str(uuid.uuid4()), lease_id)

    assert _count(migrated) == 0


def test_a_record_for_a_lease_that_reclaim_never_removed_is_refused(
    migrated: Db,
) -> None:
    tenant_id = _tenant(migrated)
    job_id = _job(migrated, tenant_id)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _run(migrated, tenant_id, job_id, str(uuid.uuid4()))

    assert _count(migrated) == 0


def test_a_record_in_another_tenant_than_the_reclaim_is_refused(
    migrated: Db,
) -> None:
    _tenant_a, _job_a, lease_id = _held(migrated)
    tenant_b = _tenant(migrated)
    job_b = _job(migrated, tenant_b)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _run(migrated, tenant_b, job_b, lease_id)

    assert _count(migrated) == 0


def test_a_record_for_a_job_in_another_tenant_is_refused(
    migrated: Db,
) -> None:
    tenant_a, _job_a, lease_id = _held(migrated)
    job_b = _job(migrated, _tenant(migrated))

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _run(migrated, tenant_a, job_b, lease_id)

    assert _count(migrated) == 0


def test_a_record_goes_when_its_job_goes(migrated: Db) -> None:
    tenant_id, job_id, lease_id = _held(migrated)
    _run(migrated, tenant_id, job_id, lease_id)

    migrated.conn.execute("DELETE FROM jobs WHERE id = %s", (job_id,))

    assert _count(migrated) == 0


def test_a_record_goes_when_its_reclaim_record_goes(migrated: Db) -> None:
    tenant_id, job_id, lease_id = _held(migrated)
    _run(migrated, tenant_id, job_id, lease_id)

    migrated.conn.execute(
        "DELETE FROM lease_reclaims WHERE tenant_id = %s AND lease_id = %s",
        (tenant_id, lease_id),
    )

    assert _count(migrated) == 0


@pytest.mark.parametrize("privilege", PRIVILEGES)
def test_the_public_read_role_holds_no_privilege_on_the_table(
    migrated: Db,
    privilege: str,
) -> None:
    row = migrated.conn.execute(
        "SELECT has_table_privilege(%s, %s, %s)",
        (ROLE, TABLE, privilege),
    ).fetchone()

    assert row is not None
    assert row[0] is False


def test_migration_0011_is_the_next_after_0010(db: Db) -> None:
    assert db.run_up_to(11) == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]


def test_the_reclaim_records_that_exist_before_0011_are_kept(db: Db) -> None:
    db.run_up_to(10)
    tenant_id, job_id, _lease_id = _held(db)

    assert db.run_up_to(11) == [11]

    row = db.conn.execute(
        "SELECT count(*) FROM lease_reclaims WHERE tenant_id = %s AND job_id = %s",
        (tenant_id, job_id),
    ).fetchone()
    assert row is not None
    assert row[0] == 1


def test_the_reclaim_records_have_a_unique_key_on_tenant_lease_and_job(
    migrated: Db,
) -> None:
    row = migrated.conn.execute(
        "SELECT indexdef FROM pg_indexes "
        "WHERE schemaname = current_schema() AND tablename = 'lease_reclaims' "
        "AND indexname = 'lease_reclaims_tenant_lease_job_key'",
    ).fetchone()

    assert row is not None
    assert row[0].startswith(
        "CREATE UNIQUE INDEX lease_reclaims_tenant_lease_job_key ON "
    )
    assert row[0].endswith("USING btree (tenant_id, lease_id, job_id)")


def test_a_record_for_another_job_than_the_reclaims_is_refused(
    migrated: Db,
) -> None:
    tenant_id, _job_id, lease_id = _held(migrated)
    other_job = _job(migrated, tenant_id)

    with pytest.raises(psycopg.errors.ForeignKeyViolation) as refused:
        _run(migrated, tenant_id, other_job, lease_id)

    assert refused.value.diag.constraint_name == "scenario_runs_reclaim_same_job"
    assert _count(migrated) == 0
