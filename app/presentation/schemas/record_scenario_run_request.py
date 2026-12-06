from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

MAX_STALE_RENEW_BODY_LENGTH = 96
"""
The most characters stale_renew_body may hold. It is a few characters
above the real answer of the renew route, which a test measures from
expected_stale_renew_body, so a longer text is refused before any rule
reads it (ADR 0114, slice 4, rule 3).
"""


MAX_REQUEST_BYTES = 12 * MAX_STALE_RENEW_BODY_LENGTH + 512
"""
The most bytes of a request body the route reads. The longest valid text
is MAX_STALE_RENEW_BODY_LENGTH characters, and a character outside the
basic plane is written in JSON as two escapes of six bytes each, so it
needs twelve bytes. The rest covers the field names, two ids, the status
and the punctuation. A test builds the longest valid body and requires it
to fit. A body past this size is refused without being read to its end.
"""


class RecordScenarioRunRequest(BaseModel):
    """
    Request body of POST /scenario-runs (ADR 0114, slice 4, rule 3).

    Exactly four fields and nothing else. A field that is not named here
    is refused, and a value of another type is refused and never turned
    into the expected one: the text "409" is not the number 409. The body
    is read with model_validate_json on the raw text, where strict mode
    takes an id written as text. The tenant is never a field. It comes
    from the key.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    job_id: UUID
    lease_id: UUID
    stale_renew_status: int
    stale_renew_body: str = Field(max_length=MAX_STALE_RENEW_BODY_LENGTH)
