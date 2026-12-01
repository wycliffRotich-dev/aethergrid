from __future__ import annotations

from app.domain.exceptions.domain_error import DomainError


class InvalidScenarioRun(DomainError):
    """
    Raised when the times, the lease length or the answer of a scenario
    run do not hold together (ADR 0114).
    """
