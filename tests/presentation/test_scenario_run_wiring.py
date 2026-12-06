"""ADR 0114, slice 4, rule 6: the service is built over the shared repositories.

The recorders write the rows the service reads, so the service must be
built from the same module level repositories and not from copies. The
last tests run a whole scenario through the API and record it over the
one pool of the process.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.application.services.record_scenario_run_service import (
    RecordScenarioRunService,
)
from app.domain.enums.job_status import JobStatus
from app.domain.value_objects.api_key_scope import RUNS_RECORD
from app.domain.value_objects.job_id import JobId
from app.infrastructure.repositories.in_memory_scenario_run_repository import (
    InMemoryScenarioRunRepository,
)
from app.infrastructure.repositories.postgres_scenario_run_repository import (
    PostgresScenarioRunRepository,
)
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

TIME_FIELDS = (
    "job_created_at",
    "lease_acquired_at",
    "last_renewed_at",
    "lease_expires_at",
    "reclaimed_at",
    "second_lease_acquired_at",
    "completed_at",
    "refused_at",
    "recorded_at",
)


def _step(result: object, name: str) -> dict[str, object]:
    steps = result.steps  # type: ignore[attr-defined]
    return dict(next(step.detail for step in steps if step.name == name))


def _as_recorder() -> TestClient:
    caller, _ = make_api_key(label="recorder", scopes=frozenset({RUNS_RECORD}))
    app.dependency_overrides[require_api_key] = lambda: caller
    return TestClient(app)


def test_the_service_is_built_over_the_same_repositories_as_the_recorders() -> None:
    service = dependencies.get_record_scenario_run_service()

    assert isinstance(service, RecordScenarioRunService)
    assert service._job_repository is dependencies._job_repository
    assert service._event_repository is dependencies._event_repository
    assert service._lease_reclaim_repository is dependencies._lease_reclaim_repository
    assert service._lease_refusal_repository is dependencies._lease_refusal_repository
    assert service._scenario_run_repository is dependencies._scenario_run_repository
    assert (
        service._lease_reclaim_repository
        is dependencies._record_lease_reclaim_service._lease_reclaim_repository
    )
    assert (
        service._lease_refusal_repository
        is dependencies._record_lease_refusal_service._lease_refusal_repository
    )


def test_the_repository_of_the_runs_follows_the_backend() -> None:
    repository = dependencies._scenario_run_repository

    if dependencies.get_connection_pool() is not None:
        assert isinstance(repository, PostgresScenarioRunRepository)
        assert repository._pool is dependencies.get_connection_pool()
    else:
        assert isinstance(repository, InMemoryScenarioRunRepository)


def test_a_whole_scenario_is_recorded_once_and_a_repeat_returns_the_same_record() -> None:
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
    job_id = str(_step(result, "job_created")["job_id"])
    refused = _step(result, "stale_renew_refused")
    body = {
        "job_id": job_id,
        "lease_id": str(refused["lease_id"]),
        "stale_renew_status": refused["status"],
        "stale_renew_body": refused["body"],
    }

    client = _as_recorder()
    first = client.post("/scenario-runs", json=body)
    repeat = client.post("/scenario-runs", json=body)

    assert first.status_code == 201, first.text
    assert repeat.status_code == 200, repeat.text
    assert repeat.json() == first.json()
    stored = dependencies._scenario_run_repository.get_for_job(
        JobId(value=UUID(job_id)), make_api_key(label="x")[0].tenant_id
    )
    assert stored is not None
    assert first.json()["id"] == str(stored.id)
    assert first.json()["lease_id"] == body["lease_id"]
    for name in TIME_FIELDS:
        assert datetime.fromisoformat(first.json()[name]) == getattr(stored, name)


def test_on_a_backend_that_shares_no_lease_state_the_answer_is_no_reclaim() -> None:
    # A completed job with no reclaim record is the state that a run finds on
    # the sqlite and memory backends (ADR 0114, slice 4, rule 9). The job is
    # saved on the active backend here, so this proves the answer for that
    # state and not a run under those backends.
    job = make_job(status=JobStatus.COMPLETED)
    dependencies._job_repository.save(job)
    body = {
        "job_id": str(job.id),
        "lease_id": str(uuid4()),
        "stale_renew_status": 409,
        "stale_renew_body": "x",
    }

    response = _as_recorder().post("/scenario-runs", json=body)

    assert response.status_code == 422
    assert response.json() == {"detail": "no_reclaim"}
