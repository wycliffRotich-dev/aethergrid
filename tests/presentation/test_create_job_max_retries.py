from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.application.services.create_job_service import (
    CreateJobService,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)
from app.presentation.api import app
from app.presentation.auth import require_api_key
from app.presentation.dependencies import get_create_job_service
from app.presentation.schemas.create_job_request import (
    CreateJobRequest,
)
from tests.support.api_keys import make_api_key

RESOURCES = {"cpu_cores": 1, "memory_mib": 128, "vram_mib": 0}


def _request(**extra: object) -> CreateJobRequest:
    return CreateJobRequest.model_validate({**RESOURCES, **extra})


def test_the_budget_defaults_to_zero() -> None:
    assert _request().max_retries == 0


@pytest.mark.parametrize("budget", [0, 1, 2, 3])
def test_a_budget_from_zero_to_three_is_accepted(budget: int) -> None:
    assert _request(max_retries=budget).max_retries == budget


@pytest.mark.parametrize("budget", [-1, 4, 100])
def test_a_budget_outside_zero_to_three_is_refused(budget: int) -> None:
    with pytest.raises(ValidationError):
        _request(max_retries=budget)


@pytest.mark.parametrize(
    "budget", ["2", 1.5, 2.0, True, None]
)
def test_a_budget_that_is_not_an_integer_is_refused(
    budget: object,
) -> None:
    with pytest.raises(ValidationError):
        _request(max_retries=budget)


@pytest.fixture
def jobs():
    repository = InMemoryJobRepository()
    service = CreateJobService(
        job_repository=repository,
        record_job_events_service=RecordJobEventsService(
            event_repository=InMemoryEventRepository(),
        ),
    )
    caller, _ = make_api_key(label="plain")
    app.dependency_overrides[require_api_key] = lambda: caller
    app.dependency_overrides[get_create_job_service] = lambda: service
    yield repository
    app.dependency_overrides.pop(require_api_key, None)
    app.dependency_overrides.pop(get_create_job_service, None)


def test_an_unscoped_key_can_set_a_budget_and_the_job_keeps_it(
    jobs,
) -> None:
    response = TestClient(app).post(
        "/jobs", json={**RESOURCES, "max_retries": 2}
    )

    assert response.status_code == 201
    assert [job.max_retries for job in jobs.list_across_tenants()] == [2]


def test_a_job_with_no_budget_keeps_zero(jobs) -> None:
    response = TestClient(app).post("/jobs", json=RESOURCES)

    assert response.status_code == 201
    assert [job.max_retries for job in jobs.list_across_tenants()] == [0]


@pytest.mark.parametrize("budget", [4, -1, "2"])
def test_a_refused_budget_answers_422_and_makes_no_job(
    jobs,
    budget: object,
) -> None:
    response = TestClient(app).post(
        "/jobs", json={**RESOURCES, "max_retries": budget}
    )

    assert response.status_code == 422
    assert jobs.list_across_tenants() == []
