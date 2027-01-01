from __future__ import annotations

import dataclasses

from app.domain.entities.job import Job
from tests.infrastructure.repositories.contract.job_repository_save_if_unchanged_contract import (
    CONCURRENCY_TOKEN_FIELDS,
    FENCED_LIFECYCLE_FIELDS,
    UNFENCED_FIELDS,
)


def test_every_job_field_is_fenced_or_declared_fixed() -> None:
    """
    ADR 0128: save_if_unchanged compares a named set of fields in three
    backends. A field added to Job must be placed in one of the two sets,
    and a fenced one is then checked on every backend by
    test_refuses_when_any_one_fenced_field_changed.
    """
    fields = {f.name for f in dataclasses.fields(Job)}

    assert set(FENCED_LIFECYCLE_FIELDS).isdisjoint(UNFENCED_FIELDS)
    assert fields == (
        set(FENCED_LIFECYCLE_FIELDS)
        | set(UNFENCED_FIELDS)
        | set(CONCURRENCY_TOKEN_FIELDS)
    )
