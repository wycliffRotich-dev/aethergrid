from __future__ import annotations

from abc import ABC, abstractmethod

from app.domain.entities.job import Job
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId


class JobRepository(ABC):
    """
    Repository abstraction for jobs.
    """

    @abstractmethod
    def save(
        self,
        job: Job,
    ) -> None:
        """
        Store `job` unconditionally: version 0 for a new job, one more
        than the stored version otherwise, and set `job.version` to it
        (ADR 0132).
        """
        ...

    @abstractmethod
    def save_if_unchanged(
        self,
        job: Job,
        expected: Job,
    ) -> bool:
        """
        Persist `job` only when the stored row in `job.tenant_id`
        still matches `expected`: its version and its lifecycle state
        (status, retry_count, assigned_node_id, started_at,
        completed_at, exit_code, and cancellation_requested_at). The
        version catches a job that changed and changed back (ADR 0132).

        Returns True when the stored row matched and was updated, and
        then sets `job.version` to the stored version, one more than
        `expected.version`. Returns False when no job with `job.id`
        exists in `job.tenant_id` or it changed since `expected` was
        read, and leaves `job.version` as it was.
        Raises ValueError if `expected` does not share `id` and
        `tenant_id` with `job`, and raises JobTenantConflictError
        when `job.id` belongs to another tenant (ADR 0064).
        """
        ...

    @abstractmethod
    def get_by_id(
        self,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> Job | None:
        """
        Retrieve a job in this tenant. A job in another tenant is
        reported exactly like a missing one (ADR 0064, point 5).
        """
        ...

    @abstractmethod
    def list_queued(
        self,
        tenant_id: TenantId,
    ) -> list[Job]:
        """
        Return the queued jobs in this tenant.
        """
        ...

    @abstractmethod
    def list_recent(
        self,
        limit: int,
        tenant_id: TenantId,
    ) -> list[Job]:
        """
        Return the most recently submitted jobs in this tenant,
        ordered newest first, capped at `limit`.

        This is a genuine domain-level query, not a
        persistence detail leaking upward: "give me the
        most recent N jobs" is meaningful vocabulary at the
        repository interface, the same way list_queued()
        already is. Each implementation is responsible for
        pushing the ordering and limit down to its own
        storage engine rather than loading every job into
        memory and discarding most of it.
        """
        ...

    @abstractmethod
    def get_by_id_across_tenants(
        self,
        job_id: JobId,
    ) -> Job | None:
        """
        Retrieve a job in any tenant.

        Reserved for system actors that act on the whole fleet by
        design, and for callers that hold a job id but no tenant
        yet (ADR 0064, point 4). Route-facing code must not use it.
        """
        ...

    @abstractmethod
    def list_across_tenants(
        self,
    ) -> list[Job]:
        """
        List every job in every tenant. System actors only.
        """
        ...
