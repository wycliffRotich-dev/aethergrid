from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from app.domain.entities.node import utc_now
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.node_id import NodeId
from app.domain.value_objects.worker_id import WorkerId
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_lease_reclaim_repository import (
    InMemoryLeaseReclaimRepository,
)
from app.infrastructure.repositories.sqlite_event_repository import (
    SqliteEventRepository,
)
from app.presentation.api import app
from app.presentation.auth import require_api_key
from app.presentation.dependencies import (
    _event_repository,
    _lease_reclaim_repository,
    _lease_repository,
    _worker_repository,
    get_cluster_tick_service,
    get_connection_pool,
    get_node_repository,
    get_reconciliation_loop,
)
from scripts.lease_scenario import Cluster, Get, Post
from tests.support.api_keys import make_api_key

BASE_TIME = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)

NODE_A = {"cpu_cores": 4, "memory_mib": 8192, "vram_mib": 0, "name": "scenario-a"}
NODE_B = {"cpu_cores": 2, "memory_mib": 2048, "vram_mib": 0, "name": "scenario-b"}


def make_client() -> TestClient:
    # A plain client, never the lifespan context manager, so the background
    # cluster loop cannot run while a test reads state. The key holds no
    # scope (ADR 0113, decision 1).
    caller, _ = make_api_key(label="scenario")
    app.dependency_overrides[require_api_key] = lambda: caller
    return TestClient(app)


def post_of(test_client: TestClient) -> Post:
    def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
        response = test_client.post(path, json=dict(payload))
        return response.status_code, response.text

    return post


def get_of(test_client: TestClient) -> Get:
    def get(path: str) -> tuple[int, str]:
        response = test_client.get(path)
        return response.status_code, response.text

    return get


def _created(test_client: TestClient, path: str, payload: dict[str, Any]) -> str:
    response = test_client.post(path, json=payload)
    assert response.status_code == 201, response.text
    identifier: str = response.json()["id"]
    return identifier


def build_cluster(test_client: TestClient) -> Cluster:
    node_a = _created(test_client, "/nodes", NODE_A)
    node_b = _created(test_client, "/nodes", NODE_B)
    worker_a = _created(test_client, "/workers", {"node_id": node_a, "managed_by": "AGENT"})
    worker_b = _created(test_client, "/workers", {"node_id": node_b, "managed_by": "AGENT"})
    return Cluster(node_a=node_a, node_b=node_b, worker_a=worker_a, worker_b=worker_b)


def silence_node_b(cluster: Cluster) -> None:
    """Make node B and its worker look as if they sent no heartbeat for two minutes."""
    long_ago = utc_now() - timedelta(minutes=2)
    nodes = get_node_repository()
    node = nodes.get_by_id(NodeId.from_string(cluster.node_b), DEFAULT_TENANT_ID)
    assert node is not None
    node.last_seen_at = long_ago
    nodes.save(node)
    worker = _worker_repository.get_by_id(WorkerId(cluster.worker_b), DEFAULT_TENANT_ID)
    assert worker is not None
    worker.last_seen_at = long_ago
    _worker_repository.save(worker)


def age(seconds: float) -> None:
    """Move every stored lease, node and worker time back by the given seconds."""
    delta = timedelta(seconds=seconds)
    for lease in _lease_repository.list_across_tenants():
        lease.acquired_at -= delta
        lease.expires_at -= delta
        _lease_repository.save(lease)
    nodes = get_node_repository()
    for node in nodes.list_across_tenants():
        node.last_seen_at -= delta
        nodes.save(node)
    for worker in _worker_repository.list_across_tenants():
        worker.last_seen_at -= delta
        _worker_repository.save(worker)


def _shift_sqlite_events(repository: SqliteEventRepository, delta: timedelta) -> None:
    """
    Move every stored event time back by delta. The times are TEXT in
    isoformat, so each one is parsed, shifted and written back in the
    same format, on the connection the repository itself uses.
    """
    connection = repository._connection
    rows = connection.execute("SELECT id, occurred_at FROM events").fetchall()
    for row in rows:
        shifted = datetime.fromisoformat(row["occurred_at"]) - delta
        connection.execute(
            "UPDATE events SET occurred_at = ? WHERE id = ?",
            (shifted.isoformat(), row["id"]),
        )
    connection.commit()


def age_history(seconds: float) -> None:
    """
    Move every stored event and reclaim record back by the given seconds.

    age() moves leases, nodes and workers only, so a run that waits leaves
    its history on the real clock while its leases move back. Rows written
    beside a lease must move with it, or the order that a real wait leaves is
    lost (ADR 0114, slice 4). Refusal records are not moved: the scenario
    writes its one refusal after its last wait.
    """
    pool = get_connection_pool()
    if pool is not None:
        with pool.connection() as conn:
            conn.execute(
                "UPDATE events "
                "SET occurred_at = occurred_at - %(seconds)s * interval '1 second'",
                {"seconds": float(seconds)},
            )
            conn.execute(
                "UPDATE lease_reclaims SET "
                "lease_acquired_at = lease_acquired_at - %(seconds)s * interval '1 second', "
                "lease_expires_at = lease_expires_at - %(seconds)s * interval '1 second', "
                "reclaimed_at = reclaimed_at - %(seconds)s * interval '1 second'",
                {"seconds": float(seconds)},
            )
        return
    delta = timedelta(seconds=seconds)
    if isinstance(_event_repository, SqliteEventRepository):
        _shift_sqlite_events(_event_repository, delta)
    else:
        assert isinstance(_event_repository, InMemoryEventRepository)
        events = _event_repository._events
        events[:] = [
            replace(event, occurred_at=event.occurred_at - delta) for event in events
        ]
    assert isinstance(_lease_reclaim_repository, InMemoryLeaseReclaimRepository)
    reclaims = _lease_reclaim_repository._records
    for key, record in list(reclaims.items()):
        reclaims[key] = replace(
            record,
            lease_acquired_at=record.lease_acquired_at - delta,
            lease_expires_at=record.lease_expires_at - delta,
            reclaimed_at=record.reclaimed_at - delta,
        )


class World:
    """
    Virtual time for a run. sleep() ages every stored lease, node and worker
    time by the seconds it stands for, then runs one tick and one
    reconciliation pass, as the background loop of the API would have done in
    that time. With shift_history it also moves the stored events and reclaim
    records, which a run that is recorded afterwards needs (ADR 0114, slice 4).
    """

    def __init__(self, shift_history: bool = False) -> None:
        self.elapsed = 0.0
        self._shift_history = shift_history

    def sleep(self, seconds: float) -> None:
        self.elapsed += seconds
        age(seconds)
        if self._shift_history:
            age_history(seconds)
        get_cluster_tick_service().execute()
        get_reconciliation_loop().execute()

    def now(self) -> datetime:
        return BASE_TIME + timedelta(seconds=self.elapsed)
