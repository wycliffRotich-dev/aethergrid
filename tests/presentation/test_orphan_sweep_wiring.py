"""ADR 0131: the reconciliation loop the API runs includes the orphan sweep."""

from __future__ import annotations

from app.application.reconciliation.recover_orphaned_job_service import (
    RecoverOrphanedJobService,
)

from app.presentation.dependencies import get_reconciliation_loop


def test_the_reconciliation_loop_runs_the_orphan_sweep() -> None:
    loop = get_reconciliation_loop()

    assert isinstance(
        loop._recover_orphaned_job_service,
        RecoverOrphanedJobService,
    )
