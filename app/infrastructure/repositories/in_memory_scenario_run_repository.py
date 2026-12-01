from __future__ import annotations

from app.domain.entities.scenario_run import ScenarioRun
from app.domain.repositories.scenario_run_repository import (
    ScenarioRunRepository,
)
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId


class InMemoryScenarioRunRepository(
    ScenarioRunRepository,
):
    """
    In-memory implementation of the ScenarioRunRepository.
    """

    def __init__(
        self,
    ) -> None:
        self._runs: dict[tuple[TenantId, JobId], ScenarioRun] = {}

    def save(
        self,
        run: ScenarioRun,
    ) -> None:
        self._runs.setdefault(
            (run.tenant_id, run.job_id),
            run,
        )

    def get_for_job(
        self,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> ScenarioRun | None:
        return self._runs.get((tenant_id, job_id))

    def list_recent(
        self,
        tenant_id: TenantId,
        limit: int,
    ) -> list[ScenarioRun]:
        if limit < 1:
            return []
        mine = [run for run in self._runs.values() if run.tenant_id == tenant_id]
        mine.sort(key=lambda run: run.id)
        mine.sort(key=lambda run: run.recorded_at, reverse=True)
        return mine[:limit]
