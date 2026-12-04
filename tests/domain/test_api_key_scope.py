from __future__ import annotations

import pytest

from app.domain.exceptions.unknown_api_key_scope_error import (
    UnknownApiKeyScopeError,
)
from app.domain.value_objects.api_key_scope import (
    JOBS_EXECUTE,
    KNOWN_SCOPES,
    RUNS_RECORD,
    validate_scopes,
)
from tests.support.api_keys import make_api_key


def test_jobs_execute_is_in_the_vocabulary() -> None:
    assert JOBS_EXECUTE == "jobs:execute"
    assert JOBS_EXECUTE in KNOWN_SCOPES


def test_validate_scopes_accepts_empty() -> None:
    assert validate_scopes(frozenset()) == frozenset()


def test_validate_scopes_accepts_a_list_of_known() -> None:
    assert validate_scopes([JOBS_EXECUTE]) == frozenset(
        {JOBS_EXECUTE}
    )


def test_validate_scopes_rejects_a_typo() -> None:
    with pytest.raises(UnknownApiKeyScopeError) as excinfo:
        validate_scopes({"job:execute"})

    assert excinfo.value.scope == "job:execute"
    assert "jobs:execute" in str(excinfo.value)


def test_validate_scopes_rejects_known_mixed_with_unknown() -> None:
    with pytest.raises(UnknownApiKeyScopeError):
        validate_scopes({JOBS_EXECUTE, "jobs:everything"})


def test_validate_scopes_rejects_a_bare_string() -> None:
    with pytest.raises(TypeError):
        validate_scopes("jobs:execute")


def test_issue_rejects_an_unknown_scope() -> None:
    with pytest.raises(UnknownApiKeyScopeError):
        make_api_key(
            label="runner",
            scopes=frozenset({"job:execute"}),
        )


def test_runs_record_is_in_the_vocabulary() -> None:
    assert RUNS_RECORD == "runs:record"
    assert RUNS_RECORD in KNOWN_SCOPES


def test_validate_scopes_accepts_runs_record() -> None:
    assert validate_scopes([RUNS_RECORD]) == frozenset(
        {RUNS_RECORD}
    )
