from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from app.domain.entities.node import utc_now
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.node_id import NodeId
from app.domain.value_objects.worker_id import WorkerId
from app.presentation.api import app
from app.presentation.auth import require_api_key
from app.presentation.dependencies import (
    _lease_repository,
    _worker_repository,
    get_cluster_tick_service,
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


class World:
    """
    Virtual time for a run. sleep() ages every stored time by the seconds it
    stands for, then runs one tick and one reconciliation pass, as the
    background loop of the API would have done in that time.
    """

    def __init__(self) -> None:
        self.elapsed = 0.0

    def sleep(self, seconds: float) -> None:
        self.elapsed += seconds
        age(seconds)
        get_cluster_tick_service().execute()
        get_reconciliation_loop().execute()

    def now(self) -> datetime:
        return BASE_TIME + timedelta(seconds=self.elapsed)
