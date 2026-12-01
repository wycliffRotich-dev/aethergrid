from __future__ import annotations

from abc import ABC, abstractmethod

from app.domain.entities.scenario_run import ScenarioRun
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId


class ScenarioRunRepository(ABC):
    """
    Repository contract for the records of scenario runs (ADR 0114).

    A record is written once and never changed. Implementations may keep
    records in memory or in PostgreSQL.
    """

    @abstractmethod
    def save(
        self,
        run: ScenarioRun,
    ) -> None:
        """
        Persist a record. A record already kept for the same job in the
        same tenant is left as it is, and nothing is raised: the first
        record of a job stays.
        """
        raise NotImplementedError

    @abstractmethod
    def get_for_job(
        self,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> ScenarioRun | None:
        """
        Return the record of this job in this tenant. A record in another
        tenant is reported exactly like a missing one (ADR 0064, point 5).
        """
        raise NotImplementedError

    @abstractmethod
    def list_recent(
        self,
        tenant_id: TenantId,
        limit: int,
    ) -> list[ScenarioRun]:
        """
        Return at most limit records of this tenant, newest recorded_at
        first and then by id ascending.
        """
        raise NotImplementedError
