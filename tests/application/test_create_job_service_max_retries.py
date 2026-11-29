from __future__ import annotations

from app.application.services.create_job_service import (
    CreateJobService,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.resource_requirements import (
    ResourceRequirements,
)
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)

RESOURCES = ResourceRequirements(cpu_cores=1, memory_mib=512, vram_mib=0)


def _service() -> tuple[CreateJobService, InMemoryJobRepository]:
    repository = InMemoryJobRepository()
    service = CreateJobService(
        job_repository=repository,
        record_job_events_service=RecordJobEventsService(
            event_repository=InMemoryEventRepository(),
        ),
    )
    return service, repository


def test_the_service_stores_the_budget_it_is_given() -> None:
    service, repository = _service()

    job = service.execute(RESOURCES, DEFAULT_TENANT_ID, max_retries=2)

    stored = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
    assert stored is not None
    assert stored.max_retries == 2
    assert stored.retry_count == 0


def test_the_service_defaults_the_budget_to_zero() -> None:
    service, repository = _service()

    job = service.execute(RESOURCES, DEFAULT_TENANT_ID)

    stored = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
    assert stored is not None
    assert stored.max_retries == 0
