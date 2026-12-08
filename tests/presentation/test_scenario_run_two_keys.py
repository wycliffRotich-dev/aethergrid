"""ADR 0114, slice 5, rule 8: the second key needs no new code.

The two keys are issued as scripts/issue_api_key.py issues them: the options
are parsed, then the key service is called with the scopes and the default
tenant. Each plaintext key then goes through the real key check and the real
limit to the real route. A body that is not JSON is the probe: the scope gate
comes before the body, so a key that holds the scope gets the fixed 422 and a
key that does not gets 403, and no job state is read or written either way.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.exceptions.scope_denied_error import ScopeDeniedError
from app.domain.value_objects.api_key_scope import RUNS_RECORD
from app.presentation.api import app
from app.presentation.auth import require_api_key, require_rate_limit
from app.presentation.dependencies import get_create_api_key_service
from scripts.issue_api_key import parse_args

VALID_BODY = json.dumps(
    {
        "job_id": str(uuid4()),
        "lease_id": str(uuid4()),
        "stale_renew_status": 409,
        "stale_renew_body": "x",
    }
).encode()
NOT_JSON = b"{not json"
FIXED_422 = {"detail": "invalid_request"}


@pytest.fixture
def real_auth() -> Iterator[None]:
    """Put the real key check and the real limit back, which conftest replaces."""
    saved = {
        dep: app.dependency_overrides.pop(dep)
        for dep in (require_api_key, require_rate_limit)
        if dep in app.dependency_overrides
    }
    yield
    app.dependency_overrides.update(saved)


def _issue(*options: str) -> tuple[frozenset[str], str]:
    # The script parses its options and calls the service with the default
    # tenant. The label is unique, so a key left on a shared backend by an
    # earlier run cannot be mistaken for this one.
    args = parse_args([f"scenario-{uuid4().hex[:8]}", *options])
    issued = get_create_api_key_service().execute(
        label=args.label,
        scopes=args.scopes,
        tenant_id=DEFAULT_TENANT_ID,
    )
    return issued.scopes, issued.plaintext_key


def _post(key: str, content: bytes) -> tuple[int, object]:
    response = TestClient(app).post(
        "/scenario-runs",
        content=content,
        headers={"content-type": "application/json", "authorization": f"Bearer {key}"},
    )
    return response.status_code, response.json()


def test_the_recording_key_holds_only_the_record_scope() -> None:
    scopes, _ = _issue("--scope", RUNS_RECORD)

    assert scopes == frozenset({RUNS_RECORD})


def test_the_key_that_plays_a_run_holds_no_scope() -> None:
    scopes, _ = _issue()

    assert scopes == frozenset()


@pytest.mark.parametrize("content", [VALID_BODY, NOT_JSON], ids=["valid body", "malformed body"])
def test_the_run_key_is_refused_by_the_real_gate_with_403(
    content: bytes, real_auth: None
) -> None:
    _, key = _issue()

    status, body = _post(key, content)

    assert status == 403
    assert body == {"detail": str(ScopeDeniedError(RUNS_RECORD))}


def test_the_recording_key_passes_the_real_gate(real_auth: None) -> None:
    _, key = _issue("--scope", RUNS_RECORD)

    status, body = _post(key, NOT_JSON)

    assert status == 422
    assert body == FIXED_422
