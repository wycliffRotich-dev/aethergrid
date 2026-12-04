from __future__ import annotations

from collections.abc import Collection

from app.domain.exceptions.scope_denied_error import (
    ScopeDeniedError,
)
from app.domain.value_objects.api_key_scope import RUNS_RECORD


def authorize_run_recording(scopes: Collection[str]) -> None:
    """
    Decide whether a caller holding scopes may record a
    scenario run (ADR 0114, decision 7).

    Recording needs runs:record and nothing implies it: not
    jobs:execute and not keys:manage. A key may hold other
    scopes beside it without losing it.

    Pure policy: no I/O, no request or framework types.
    """
    if RUNS_RECORD not in scopes:
        raise ScopeDeniedError(RUNS_RECORD)
