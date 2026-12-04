from __future__ import annotations

import pytest

from app.domain.exceptions.scope_denied_error import (
    ScopeDeniedError,
)
from app.domain.services.run_authorization import (
    authorize_run_recording,
)
from app.domain.value_objects.api_key_scope import (
    JOBS_EXECUTE,
    KEYS_MANAGE,
    RUNS_RECORD,
)

# (scopes held, allowed)
CASES = [
    pytest.param(frozenset(), False, id="unscoped"),
    pytest.param(
        frozenset({RUNS_RECORD}), True, id="runs-record"
    ),
    pytest.param(
        frozenset({JOBS_EXECUTE}),
        False,
        id="jobs-execute-only",
    ),
    pytest.param(
        frozenset({KEYS_MANAGE}),
        False,
        id="keys-manage-only",
    ),
    pytest.param(
        frozenset({JOBS_EXECUTE, KEYS_MANAGE}),
        False,
        id="every-other-scope",
    ),
    pytest.param(
        frozenset({"runs:other"}),
        False,
        id="unrelated-runs-scope",
    ),
    pytest.param(
        frozenset({RUNS_RECORD, JOBS_EXECUTE}),
        True,
        id="runs-record-with-another",
    ),
]


@pytest.mark.parametrize(("scopes", "allowed"), CASES)
def test_authorize_run_recording_truth_table(
    scopes: frozenset[str],
    allowed: bool,
) -> None:
    if allowed:
        authorize_run_recording(scopes)
        return

    with pytest.raises(ScopeDeniedError) as excinfo:
        authorize_run_recording(scopes)

    assert excinfo.value.scope == RUNS_RECORD
    assert "runs:record" in str(excinfo.value)
