"""ADR 0132: migration 0014 gives every job a version."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from app.domain.entities.tenant import DEFAULT_TENANT_ID
from tests.infrastructure.test_baseline_migration import Db

_COLUMN = """
SELECT data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = current_schema() AND table_name = 'jobs'
  AND column_name = 'version'
"""


@pytest.fixture
def db(test_database_url: str) -> Iterator[Db]:
    schema = f"job_version_{uuid.uuid4().hex[:12]}"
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


def _job(db: Db) -> str:
    job_id = str(uuid.uuid4())
    db.conn.execute(
        "INSERT INTO jobs (id, cpu_cores, memory_mib, status, submitted_at, "
        "tenant_id) VALUES (%s, 1, 512, 'QUEUED', now(), %s)",
        (job_id, str(DEFAULT_TENANT_ID)),
    )
    return job_id


def _version(db: Db, job_id: str) -> int:
    row = db.conn.execute(
        "SELECT version FROM jobs WHERE id = %s",
        (job_id,),
    ).fetchone()
    assert row is not None
    return int(row[0])


def test_migration_0014_is_the_next_after_0013(db: Db) -> None:
    assert db.run_up_to(14) == list(range(1, 15))


def test_the_version_is_a_required_bigint_that_defaults_to_zero(db: Db) -> None:
    db.run_up_to(14)

    assert db.conn.execute(_COLUMN).fetchone() == ("bigint", "NO", "0")


def test_a_job_that_exists_before_0014_starts_at_version_zero(db: Db) -> None:
    db.run_up_to(13)
    job_id = _job(db)

    assert db.run_up_to(14) == [14]

    assert _version(db, job_id) == 0


def test_an_older_image_that_names_no_version_still_inserts_a_job(db: Db) -> None:
    # ADR 0071 decision 7: an image from before 0014 does not know the column.
    db.run_up_to(14)

    job_id = _job(db)

    assert _version(db, job_id) == 0
