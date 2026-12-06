"""The reset between tests also empties the lease state.

On PostgreSQL the reset deletes jobs, nodes and workers, and the foreign keys
of the leases, the reclaim records, the refusal records and the scenario runs
carry that delete through to them. On sqlite and memory those four stores are
in memory and no key does that, so the reset has to empty them itself. This
test fills all four, requires each to be non-empty, runs the reset and
requires each to be empty. The reclaim, the refusal and the run come from a
whole scenario recorded through the real routes, as in
test_scenario_run_wiring.py, because the database refuses a record that has no
lease, job or reclaim behind it.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from app.domain.entities.lease import Lease
from app.domain.value_objects.api_key_scope import RUNS_RECORD
from app.domain.value_objects.tenant_id import TenantId
from app.domain.value_objects.worker_id import WorkerId
from app.presentation import dependencies
from app.presentation.api import app
from app.presentation.auth import require_api_key
from scripts.lease_scenario import run_scenario
from tests.support.api_keys import make_api_key
from tests.support.jobs import make_job
from tests.support.lease_scenario import (
    World,
    build_cluster,
    get_of,
    make_client,
    post_of,
    silence_node_b,
)
from tests.support.repository_reset import empty_repositories

RUN_LIMIT = 100


def _step(result: Any, name: str) -> dict[str, object]:
    return dict(next(step.detail for step in result.steps if step.name == name))


def _fill_the_lease_state() -> tuple[UUID, TenantId]:
    test_client = make_client()
    cluster = build_cluster(test_client)
    silence_node_b(cluster)
    world = World(shift_history=True)
    result = run_scenario(
        post_of(test_client),
        get_of(test_client),
        cluster,
        sleep=world.sleep,
        now=world.now,
    )
    assert result.ok is True
    refused = _step(result, "stale_renew_refused")
    lease_id = UUID(str(refused["lease_id"]))
    body = {
        "job_id": str(_step(result, "job_created")["job_id"]),
        "lease_id": str(lease_id),
        "stale_renew_status": refused["status"],
        "stale_renew_body": refused["body"],
    }
    caller, _ = make_api_key(label="recorder", scopes=frozenset({RUNS_RECORD}))
    app.dependency_overrides[require_api_key] = lambda: caller
    response = TestClient(app).post("/scenario-runs", json=body)
    assert response.status_code == 201, response.text

    job = make_job()
    dependencies._job_repository.save(job)
    dependencies._lease_repository.save(
        Lease.create(
            worker_id=WorkerId(cluster.worker_a),
            job_id=job.id,
            tenant_id=job.tenant_id,
        )
    )
    return lease_id, caller.tenant_id


def _sizes(lease_id: UUID, tenant_id: TenantId) -> dict[str, int]:
    reclaim = dependencies._lease_reclaim_repository.get_by_lease_id(lease_id, tenant_id)
    return {
        "leases": len(dependencies._lease_repository.list_across_tenants()),
        "reclaims": 0 if reclaim is None else 1,
        "refusals": len(dependencies._lease_refusal_repository.list_for_lease(lease_id, tenant_id)),
        "runs": len(dependencies._scenario_run_repository.list_recent(tenant_id, RUN_LIMIT)),
    }


def test_the_reset_empties_leases_reclaims_refusals_and_runs() -> None:
    lease_id, tenant_id = _fill_the_lease_state()
    before = _sizes(lease_id, tenant_id)
    assert all(count > 0 for count in before.values()), before

    empty_repositories()

    assert _sizes(lease_id, tenant_id) == {"leases": 0, "reclaims": 0, "refusals": 0, "runs": 0}
