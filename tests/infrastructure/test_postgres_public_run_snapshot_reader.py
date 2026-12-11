"""
ADR 0116, decisions 1 and 2. The Postgres reader of the run snapshot.

The reader runs as the read role, in a scratch schema that holds migration
0013, through a pool with the options of the public pool. A second
connection writes while the reader is between two of its statements.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from psycopg.pq import TransactionStatus
from psycopg_pool import ConnectionPool

from app.application.public_read_port import RunSnapshotRefused
from app.infrastructure.public_read import postgres_public_reader as reader_module
from app.infrastructure.public_read.postgres_public_reader import (
    PostgresPublicReader,
)
from tests.infrastructure.test_baseline_migration import Db
from tests.support.public_views import (
    ROLE,
    SCENARIO_RUN_VIEW,
    SCENARIO_RUN_VIEW_MIGRATION,
    allow_lease_record_views,
    allow_scenario_run_view,
    allow_views,
    current_schema,
    make_tenant,
    seed_scenario_run,
    set_scope,
)


@dataclass(frozen=True)
class World:
    db: Db
    schema: str
    tenant: uuid.UUID


class Interruption:
    """Runs one action after the first statement that names a relation."""

    def __init__(self) -> None:
        self.relation = ""
        self.action: Callable[[], None] | None = None
        self.fired = False
        self.statements: list[str] = []

    def seen(self, query: object) -> None:
        self.statements.append(str(query))

        if self.fired or self.action is None or self.relation not in str(query):
            return

        self.fired = True
        self.action()


@pytest.fixture
def db(test_database_url: str) -> Iterator[Db]:
    schema = f"public_snapshot_{uuid.uuid4().hex[:12]}"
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
def world(db: Db) -> World:
    applied = db.run_up_to(SCENARIO_RUN_VIEW_MIGRATION)
    assert SCENARIO_RUN_VIEW_MIGRATION in applied
    schema = current_schema(db.conn)
    tenant = make_tenant(db.conn, "shown")
    set_scope(db.conn, tenant)
    allow_views(db.conn, schema)
    allow_lease_record_views(db.conn, schema)
    allow_scenario_run_view(db.conn, schema)

    return World(db=db, schema=schema, tenant=tenant)


@pytest.fixture
def interruption() -> Interruption:
    return Interruption()


@pytest.fixture
def pool(world: World, interruption: Interruption) -> Iterator[ConnectionPool]:
    class Watched(psycopg.Cursor[Any]):
        def execute(self, query: Any, params: Any = None, **kwargs: Any) -> Any:
            result = super().execute(query, params, **kwargs)
            interruption.seen(query)

            return result

    def configure(conn: psycopg.Connection[Any]) -> None:
        conn.execute(f"SET ROLE {ROLE}")
        conn.cursor_factory = Watched

    opened = ConnectionPool(
        world.db.url,
        min_size=1,
        max_size=2,
        timeout=2.0,
        open=False,
        configure=configure,
        kwargs={
            "autocommit": True,
            "options": (
                f"-c search_path={world.schema} "
                "-c default_transaction_read_only=on"
            ),
        },
    )
    opened.open(wait=True, timeout=5.0)
    try:
        yield opened
    finally:
        opened.close()


@pytest.mark.parametrize("after", ["clock_timestamp", SCENARIO_RUN_VIEW])
def test_a_write_made_during_the_read_is_not_in_the_snapshot(
    after: str, world: World, pool: ConnectionPool, interruption: Interruption
) -> None:
    conn = world.db.conn
    run_id = seed_scenario_run(conn, world.tenant)
    job_id = conn.execute(
        "SELECT job_id FROM scenario_runs WHERE id = %s", (run_id,)
    ).fetchone()[0]
    name = conn.execute("SELECT name FROM nodes").fetchone()[0]

    def write() -> None:
        conn.execute(
            "INSERT INTO events (id, job_id, aggregate_id, aggregate_type, "
            "event_type, occurred_at, tenant_id) "
            "VALUES (%s, %s, %s, 'job', 'JOB_STARTED', now(), %s)",
            (uuid.uuid4(), job_id, str(job_id), world.tenant),
        )
        conn.execute("UPDATE nodes SET name = 'renamed'")

    interruption.relation = after
    interruption.action = write
    reader = PostgresPublicReader(pool)

    first = reader.read_latest_run()

    assert first is not None
    assert interruption.fired
    assert len(first.events) == 1
    assert [node.name for node in first.nodes] == [name]

    second = reader.read_latest_run()

    assert second is not None
    assert len(second.events) == 2
    assert [node.name for node in second.nodes] == ["renamed"]


def test_the_caps_of_a_run_are_pinned() -> None:
    caps = (
        reader_module.MAX_RUN_EVENTS,
        reader_module.MAX_RUN_RECLAIMS,
        reader_module.MAX_RUN_REFUSALS,
    )

    assert caps == (100, 20, 20)


def test_with_no_run_recorded_there_is_no_snapshot(
    world: World, pool: ConnectionPool
) -> None:
    assert PostgresPublicReader(pool).read_latest_run() is None


def test_the_newest_run_of_the_tenant_is_read_with_its_own_rows(
    world: World, pool: ConnectionPool
) -> None:
    conn = world.db.conn
    now = datetime.now(UTC)
    seed_scenario_run(conn, world.tenant, recorded_at=now - timedelta(minutes=2))
    newest = seed_scenario_run(
        conn, world.tenant, recorded_at=now - timedelta(minutes=1)
    )
    seed_scenario_run(conn, make_tenant(conn, "hidden"), recorded_at=now)

    snapshot = PostgresPublicReader(pool).read_latest_run()

    assert snapshot is not None
    run = snapshot.run
    assert run.id == newest
    assert snapshot.job.id == run.job_id
    assert [e.aggregate_id for e in snapshot.events] == [str(run.job_id)]
    assert [r.lease_id for r in snapshot.reclaims] == [run.lease_id]
    assert [r.lease_id for r in snapshot.refusals] == [run.lease_id]
    assert len(snapshot.nodes) == 2
    assert len(snapshot.workers) == 2


def test_the_transaction_is_set_first_and_the_database_gives_the_time(
    world: World, pool: ConnectionPool, interruption: Interruption
) -> None:
    conn = world.db.conn
    seed_scenario_run(conn, world.tenant)
    before = conn.execute("SELECT clock_timestamp()").fetchone()[0]

    snapshot = PostgresPublicReader(pool).read_latest_run()

    after = conn.execute("SELECT clock_timestamp()").fetchone()[0]
    assert snapshot is not None
    assert before <= snapshot.read_at <= after
    assert interruption.statements[:2] == [
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY",
        "SELECT clock_timestamp()",
    ]


@pytest.mark.parametrize(
    "cap", ["MAX_RUN_EVENTS", "MAX_RUN_RECLAIMS", "MAX_RUN_REFUSALS"]
)
def test_a_read_that_reaches_its_cap_refuses_the_snapshot(
    cap: str, world: World, pool: ConnectionPool, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_scenario_run(world.db.conn, world.tenant)
    reader = PostgresPublicReader(pool)

    monkeypatch.setattr(reader_module, cap, 2)
    assert reader.read_latest_run() is not None

    monkeypatch.setattr(reader_module, cap, 1)
    # The pool holds two connections, so a leak shows on the third call.
    for _ in range(3):
        with pytest.raises(RunSnapshotRefused):
            reader.read_latest_run()


def test_nothing_of_the_read_is_left_on_a_pooled_connection(
    world: World, pool: ConnectionPool
) -> None:
    seed_scenario_run(world.db.conn, world.tenant)
    PostgresPublicReader(pool).read_latest_run()

    with pool.connection() as one, pool.connection() as two:
        for conn in (one, two):
            assert conn.info.transaction_status == TransactionStatus.IDLE
            assert conn.isolation_level is None
            assert conn.read_only is None
            assert conn.execute("SHOW transaction_isolation").fetchone() == (
                "read committed",
            )
