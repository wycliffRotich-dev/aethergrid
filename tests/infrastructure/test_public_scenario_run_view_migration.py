"""
ADR 0114, decision 10: migration 0013 creates public_scenario_runs.

The view names every column of scenario_runs except tenant_id, runs with
owner rights, is security_barrier and joins public_demo_scope on tenant_id,
like the views of migrations 0007 and 0010. The migration grants the role
nothing. These tests give the role USAGE on a scratch schema and SELECT on
the view, the way the operator script will, and check what it can then
reach. The denial of the base table is paired with a deliberate grant that
makes the same statement succeed, so the denial is proven able to fail.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from tests.infrastructure import test_public_read_views_migration as views_0007
from tests.infrastructure.test_baseline_migration import Db
from tests.support.public_views import (
    ROLE,
    SCENARIO_RUN_VIEW,
    SCENARIO_RUN_VIEW_MIGRATION,
    allow_scenario_run_view,
    make_tenant,
    seed_scenario_run,
    set_scope,
)

VIEW = SCENARIO_RUN_VIEW
TABLE = "scenario_runs"
COLUMNS = [
    "id",
    "job_id",
    "lease_id",
    "lease_length_seconds",
    "job_created_at",
    "lease_acquired_at",
    "last_renewed_at",
    "lease_expires_at",
    "reclaimed_at",
    "second_lease_acquired_at",
    "completed_at",
    "refused_at",
    "stale_renew_status",
    "stale_renew_body",
    "recorded_at",
]

DENIED_WRITE = (
    psycopg.errors.InsufficientPrivilege,
    psycopg.errors.FeatureNotSupported,
    psycopg.errors.WrongObjectType,
    psycopg.errors.ObjectNotInPrerequisiteState,
)

WRITES = [
    pytest.param(statement, id=kind)
    for kind, statement in [
        ("update", f"UPDATE {VIEW} SET id = gen_random_uuid()"),
        ("delete", f"DELETE FROM {VIEW}"),
        ("insert", f"INSERT INTO {VIEW} (id) VALUES (gen_random_uuid())"),
        ("truncate", f"TRUNCATE {VIEW}"),
    ]
]


@pytest.fixture
def db(test_database_url: str) -> Iterator[Db]:
    schema = f"scenario_run_view_{uuid.uuid4().hex[:12]}"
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


def _migrated(db: Db) -> str:
    applied = db.run_up_to(SCENARIO_RUN_VIEW_MIGRATION)
    assert SCENARIO_RUN_VIEW_MIGRATION in applied, (
        f"migration {SCENARIO_RUN_VIEW_MIGRATION:04d} does not exist yet"
    )
    row = db.conn.execute("SELECT current_schema()").fetchone()
    assert row is not None
    return str(row[0])


def _as_role(
    db: Db, statement: str, params: tuple[Any, ...] | None = None
) -> list[tuple[Any, ...]]:
    with db.conn.transaction():
        db.conn.execute(f"SET LOCAL ROLE {ROLE}")
        return db.conn.execute(statement, params).fetchall()


def test_the_migration_adds_exactly_one_view(db: Db) -> None:
    schema = _migrated(db)

    rows = db.conn.execute(
        "SELECT viewname FROM pg_views WHERE schemaname = %s", (schema,)
    ).fetchall()

    assert sorted(row[0] for row in rows) == sorted(
        {*views_0007.GRANTED_VIEWS, VIEW}
    )


def test_the_view_has_exactly_the_named_columns_in_order(db: Db) -> None:
    schema = _migrated(db)

    rows = db.conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = %s "
        "ORDER BY ordinal_position",
        (schema, VIEW),
    ).fetchall()

    assert [row[0] for row in rows] == COLUMNS


def test_the_view_exposes_no_tenant_and_no_private_column(db: Db) -> None:
    schema = _migrated(db)

    rows = db.conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = %s",
        (schema, VIEW),
    ).fetchall()
    names = [row[0] for row in rows]

    assert names, "the checks below must have columns to look at"
    assert "tenant_id" not in names
    assert [n for n in names if n in views_0007.PRIVATE_COLUMNS] == []


def test_the_view_is_security_barrier_and_not_security_invoker(db: Db) -> None:
    schema = _migrated(db)

    rows = db.conn.execute(
        "SELECT coalesce(c.reloptions, ARRAY[]::text[]) FROM pg_class c "
        "WHERE c.relnamespace = %s::regnamespace AND c.relkind = 'v' "
        "AND c.relname = %s",
        (f'"{schema}"', VIEW),
    ).fetchall()

    assert len(rows) == 1
    options = rows[0][0]
    assert "security_barrier=true" in options
    assert not [o for o in options if o.startswith("security_invoker")]


@pytest.mark.parametrize("relation", [VIEW, TABLE])
def test_the_migration_grants_the_role_nothing(db: Db, relation: str) -> None:
    schema = _migrated(db)

    row = db.conn.execute(
        "SELECT has_table_privilege(%s::name, %s::text, %s::text)",
        (
            ROLE,
            f'"{schema}"."{relation}"',
            "SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER",
        ),
    ).fetchone()

    assert row == (False,), relation


def test_an_empty_scope_shows_no_rows(db: Db) -> None:
    schema = _migrated(db)
    tenant = make_tenant(db.conn, "a")
    seed_scenario_run(db.conn, tenant)
    allow_scenario_run_view(db.conn, schema)

    assert _as_role(db, f"SELECT count(*) FROM {VIEW}") == [(0,)]

    set_scope(db.conn, tenant)
    assert _as_role(db, f"SELECT count(*) FROM {VIEW}") == [(1,)]


def test_the_view_shows_only_the_scoped_tenant(db: Db) -> None:
    schema = _migrated(db)
    tenant_a = make_tenant(db.conn, "a")
    tenant_b = make_tenant(db.conn, "b")
    run_a = seed_scenario_run(db.conn, tenant_a)
    run_b = seed_scenario_run(db.conn, tenant_b)
    set_scope(db.conn, tenant_a)
    allow_scenario_run_view(db.conn, schema)

    assert _as_role(db, f"SELECT id::text FROM {VIEW}") == [(str(run_a),)]

    db.conn.execute("UPDATE public_demo_scope SET tenant_id = %s", (tenant_b,))
    assert _as_role(db, f"SELECT id::text FROM {VIEW}") == [(str(run_b),)]


def test_the_view_row_is_the_row_of_its_base_table(db: Db) -> None:
    schema = _migrated(db)
    tenant = make_tenant(db.conn, "a")
    run = seed_scenario_run(db.conn, tenant)
    set_scope(db.conn, tenant)
    allow_scenario_run_view(db.conn, schema)
    columns = ", ".join(COLUMNS)

    expected = db.conn.execute(
        f"SELECT {columns} FROM {TABLE} WHERE id = %s", (run,)
    ).fetchall()
    shown = _as_role(db, f"SELECT {columns} FROM {VIEW} WHERE id = %s", (run,))

    assert len(expected) == 1
    assert shown == expected


def test_the_role_cannot_read_the_base_table_even_with_the_view(db: Db) -> None:
    schema = _migrated(db)
    allow_scenario_run_view(db.conn, schema)

    with pytest.raises(psycopg.errors.InsufficientPrivilege) as refused:
        _as_role(db, f"SELECT 1 FROM {TABLE}")
    assert TABLE in str(refused.value)

    db.conn.execute(f"GRANT SELECT ON {TABLE} TO {ROLE}")
    _as_role(db, f"SELECT 1 FROM {TABLE}")


@pytest.mark.parametrize("statement", WRITES)
def test_the_role_cannot_write_through_the_view(db: Db, statement: str) -> None:
    schema = _migrated(db)
    allow_scenario_run_view(db.conn, schema)

    # A view that joins the scope table cannot be updated at all, so no
    # grant makes these succeed. The privilege check pins the grant.
    row = db.conn.execute(
        "SELECT has_table_privilege(%s::name, %s::text, "
        "'INSERT, UPDATE, DELETE, TRUNCATE')",
        (ROLE, f'"{schema}"."{VIEW}"'),
    ).fetchone()
    assert row == (False,)

    with pytest.raises(DENIED_WRITE):
        _as_role(db, statement)
