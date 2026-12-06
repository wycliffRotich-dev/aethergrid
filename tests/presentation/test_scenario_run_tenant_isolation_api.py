"""ADR 0064, point 10, and ADR 0114: POST /scenario-runs is tenant scoped.

The real service runs over the real repositories, with no stub. A job
of one tenant, named by the key of another, is answered exactly as a job
that does not exist, so a caller cannot learn that it exists.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.domain.entities.tenant import Tenant
from app.domain.value_objects.api_key_scope import RUNS_RECORD
from app.domain.value_objects.tenant_id import TenantId
from app.presentation.api import app
from app.presentation.auth import require_api_key
from app.presentation.dependencies import _job_repository, _tenant_repository
from tests.support.api_keys import make_api_key
from tests.support.jobs import make_job


def _new_tenant() -> TenantId:
    tenant = Tenant.create(f"t-{uuid4().hex[:8]}")
    _tenant_repository.save(tenant)
    return tenant.id


def _as(tenant_id: TenantId) -> TestClient:
    caller, _ = make_api_key(
        label="recorder",
        scopes=frozenset({RUNS_RECORD}),
        tenant_id=tenant_id,
    )
    app.dependency_overrides[require_api_key] = lambda: caller
    return TestClient(app)


def _body(job_id: str) -> dict[str, object]:
    return {
        "job_id": job_id,
        "lease_id": str(uuid4()),
        "stale_renew_status": 409,
        "stale_renew_body": "x",
    }


@pytest.fixture
def tenant_a() -> TenantId:
    return _new_tenant()


@pytest.fixture
def tenant_b() -> TenantId:
    return _new_tenant()


def test_another_tenant_gets_the_answer_of_a_job_that_does_not_exist(
    tenant_a: TenantId, tenant_b: TenantId
) -> None:
    job = make_job(tenant_id=tenant_a)
    _job_repository.save(job)

    of_another_tenant = _as(tenant_b).post("/scenario-runs", json=_body(str(job.id)))
    of_no_job = _as(tenant_b).post("/scenario-runs", json=_body(str(uuid4())))

    assert of_another_tenant.status_code == of_no_job.status_code == 422
    assert of_another_tenant.json() == of_no_job.json() == {"detail": "not_found"}


def test_the_owner_of_the_job_is_not_told_it_is_missing(
    tenant_a: TenantId,
) -> None:
    job = make_job(tenant_id=tenant_a)
    _job_repository.save(job)

    response = _as(tenant_a).post("/scenario-runs", json=_body(str(job.id)))

    assert response.status_code == 422
    assert response.json() == {"detail": "job_not_completed"}
