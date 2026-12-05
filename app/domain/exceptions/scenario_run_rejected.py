from __future__ import annotations

from app.domain.enums.scenario_run_rejection_reason import (
    ScenarioRunRejectionReason,
)
from app.domain.exceptions.domain_error import DomainError


class ScenarioRunRejected(DomainError):
    """
    Raised when a scenario run is not recorded because one rule of
    ADR 0114, decision 5 did not hold. The message holds the reason code
    and nothing a caller sent, so a route can answer with it as it is.
    """

    def __init__(self, reason: ScenarioRunRejectionReason) -> None:
        self.reason = reason
        super().__init__(f"the scenario run was rejected: {reason.value}")
