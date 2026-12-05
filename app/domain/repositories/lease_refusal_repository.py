from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from app.domain.entities.lease_refusal import LeaseRefusal
from app.domain.value_objects.tenant_id import TenantId


class LeaseRefusalRepository(ABC):
    """
    Repository contract for the records of renews and releases that lease
    fencing refused (ADR 0108).

    A record is replaced only by a later refusal of the same kind
    (ADR 0108, correction of 2026-12-04). Implementations may keep records
    in memory or in PostgreSQL.
    """

    @abstractmethod
    def save(
        self,
        refusal: LeaseRefusal,
    ) -> None:
        """
        Persist a record. When a record is already kept for the same lease,
        the same operation and the same reason in the same tenant, the one
        with the later refused_at is kept, as a whole. An equal or earlier
        record leaves the stored one as it is, and nothing is raised.
        """
        raise NotImplementedError

    @abstractmethod
    def list_for_lease(
        self,
        lease_id: UUID,
        tenant_id: TenantId,
    ) -> list[LeaseRefusal]:
        """
        Return the records of this lease in this tenant, oldest first. A
        record in another tenant is reported exactly like a missing one
        (ADR 0064, point 5).
        """
        raise NotImplementedError
