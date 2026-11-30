from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from app.domain.entities.node import utc_now
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.node_id import NodeId
from app.presentation.api import app
from app.presentation.auth import require_api_key
from app.presentation.dependencies import (
    get_cluster_tick_service,
    get_node_repository,
)
from tests.support.api_keys import make_api_key

# ADR 0113: the scenario runs through the API with a key that holds no
# scope and a job that has no command. These tests pin what the code
# already does for that setup. They were written before the driver.

NODE_A = {"cpu_cores": 4, "memory_mib": 8192, "vram_mib": 0, "name": "scenario-a"}
NODE_B = {"cpu_cores": 2, "memory_mib": 2048, "vram_mib": 0, "name": "scenario-b"}
JOB = {"cpu_cores": 1, "memory_mib": 512, "vram_mib": 0, "max_retries": 1}


def _client() -> TestClient:
    # A plain client, never the lifespan context manager, so the
    # background cluster loop cannot run while a test reads state.
    caller, _ = make_api_key(label="scenario")
    app.dependency_overrides[require_api_key] = lambda: caller
    return TestClient(app)


def _created(client: TestClient, path: str, payload: dict[str, Any]) -> str:
    response = client.post(path, json=payload)
    assert response.status_code == 201, response.text
    identifier: str = response.json()["id"]
    return identifier


def _cluster(client: TestClient) -> tuple[str, str, str, str]:
    node_a = _created(client, "/nodes", NODE_A)
    node_b = _created(client, "/nodes", NODE_B)
    worker_a = _created(
        client, "/workers", {"node_id": node_a, "managed_by": "AGENT"}
    )
    worker_b = _created(
        client, "/workers", {"node_id": node_b, "managed_by": "AGENT"}
    )
    return node_a, node_b, worker_a, worker_b


def _worker(client: TestClient, worker_id: str) -> dict[str, Any]:
    response = client.get(f"/workers/{worker_id}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _silence(node_id: str) -> None:
    repository = get_node_repository()
    node = repository.get_by_id(NodeId.from_string(node_id), DEFAULT_TENANT_ID)
    assert node is not None
    node.last_seen_at = utc_now() - timedelta(minutes=2)
    repository.save(node)


def test_a_job_with_no_command_goes_to_the_worker_on_the_tighter_node() -> None:
    client = _client()
    _node_a, _node_b, worker_a, worker_b = _cluster(client)
    job_id = _created(client, "/jobs", JOB)

    get_cluster_tick_service().execute()

    held = _worker(client, worker_b)["running_job"]
    assert held is not None
    assert held["id"] == job_id
    assert held["status"] == "SCHEDULED"
    assert held["command"] is None
    assert held["lease_id"] is not None
    assert _worker(client, worker_a)["running_job"] is None


def test_start_confirms_a_job_that_has_no_command() -> None:
    client = _client()
    _node_a, _node_b, _worker_a, worker_b = _cluster(client)
    job_id = _created(client, "/jobs", JOB)
    get_cluster_tick_service().execute()
    held = _worker(client, worker_b)["running_job"]
    assert held is not None

    response = client.post(f"/workers/{worker_b}/jobs/{job_id}/start")

    assert response.status_code == 200, response.text
    started = response.json()["running_job"]
    assert started["status"] == "RUNNING"
    assert started["lease_id"] == held["lease_id"]


def test_the_job_goes_to_node_a_while_node_b_is_not_alive() -> None:
    client = _client()
    node_a, node_b, worker_a, worker_b = _cluster(client)
    _silence(node_b)
    assert client.get(f"/nodes/{node_b}").json()["is_alive"] is False
    assert client.get(f"/nodes/{node_a}").json()["is_alive"] is True
    job_id = _created(client, "/jobs", JOB)

    get_cluster_tick_service().execute()

    held = _worker(client, worker_a)["running_job"]
    assert held is not None
    assert held["id"] == job_id
    assert _worker(client, worker_b)["running_job"] is None


def test_a_heartbeat_makes_node_b_alive_again() -> None:
    client = _client()
    _node_a, node_b, _worker_a, _worker_b = _cluster(client)
    _silence(node_b)
    assert client.get(f"/nodes/{node_b}").json()["is_alive"] is False

    response = client.post(f"/nodes/{node_b}/heartbeat")

    assert response.status_code == 200, response.text
    assert response.json()["is_alive"] is True
    assert client.get(f"/nodes/{node_b}").json()["is_alive"] is True
