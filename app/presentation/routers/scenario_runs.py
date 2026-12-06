import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import ValidationError
from starlette.requests import ClientDisconnect

from app.application.services.record_scenario_run_service import (
    RecordScenarioRunService,
)
from app.domain.entities.api_key import ApiKey
from app.domain.entities.scenario_run import ScenarioRun
from app.domain.exceptions.scenario_run_rejected import ScenarioRunRejected
from app.domain.exceptions.scope_denied_error import ScopeDeniedError
from app.domain.services.run_authorization import authorize_run_recording
from app.domain.value_objects.job_id import JobId
from app.presentation.auth import (
    require_api_key,
    require_rate_limit,
)
from app.presentation.dependencies import get_record_scenario_run_service
from app.presentation.schemas.record_scenario_run_request import (
    MAX_REQUEST_BYTES,
    RecordScenarioRunRequest,
)
from app.presentation.schemas.scenario_run_response import ScenarioRunResponse

logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/scenario-runs",
    tags=["ScenarioRuns"],
    dependencies=[
        Depends(require_api_key),
        Depends(require_rate_limit),
    ],
)

INVALID_REQUEST = "invalid_request"


def require_run_recording_scope(
    caller: Annotated[
        ApiKey,
        Depends(require_api_key),
    ],
) -> ApiKey:
    """
    Check the scope before the body is read (ADR 0114, slice 4, rules 2
    and 4), so a key without runs:record gets 403 for any body. The log
    line holds the key id and the missing scope and nothing from the
    request.
    """
    try:
        authorize_run_recording(caller.scopes)
    except ScopeDeniedError as exc:
        logger.warning(
            "scenario run denied: caller_id=%s "
            "missing_scope=%s route=POST /scenario-runs",
            caller.id,
            exc.scope,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    return caller


def _invalid_request() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=INVALID_REQUEST,
    )


async def read_scenario_run_request(
    request: Request,
    caller: Annotated[
        ApiKey,
        Depends(require_run_recording_scope),
    ],
) -> RecordScenarioRunRequest:
    """
    Read and check the body after the scope (ADR 0114, slice 4, rules 3
    and 4). The caller parameter is there for the order: this runs only
    once the scope check has passed.

    The body is read in pieces and refused as soon as it is past
    MAX_REQUEST_BYTES. Every refusal answers the same fixed code, and so
    does a client that leaves before the body is whole. The error of the
    model is dropped, because it holds what the caller sent.
    """
    received = bytearray()
    try:
        async for chunk in request.stream():
            received.extend(chunk)
            if len(received) > MAX_REQUEST_BYTES:
                raise _invalid_request()
    except ClientDisconnect:
        raise _invalid_request() from None
    try:
        return RecordScenarioRunRequest.model_validate_json(bytes(received))
    except ValidationError:
        raise _invalid_request() from None


def _response_of(run: ScenarioRun) -> ScenarioRunResponse:
    return ScenarioRunResponse(
        id=str(run.id),
        job_id=str(run.job_id),
        lease_id=str(run.lease_id),
        lease_length_seconds=run.lease_length_seconds,
        job_created_at=run.job_created_at,
        lease_acquired_at=run.lease_acquired_at,
        last_renewed_at=run.last_renewed_at,
        lease_expires_at=run.lease_expires_at,
        reclaimed_at=run.reclaimed_at,
        second_lease_acquired_at=run.second_lease_acquired_at,
        completed_at=run.completed_at,
        refused_at=run.refused_at,
        stale_renew_status=run.stale_renew_status,
        stale_renew_body=run.stale_renew_body,
        recorded_at=run.recorded_at,
    )


@router.post(
    "",
    response_model=ScenarioRunResponse,
    status_code=status.HTTP_201_CREATED,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": RecordScenarioRunRequest.model_json_schema(),
                },
            },
        },
    },
    responses={
        status.HTTP_200_OK: {
            "description": (
                "the run was already recorded and this repeat passes "
                "every rule (ADR 0114)."
            ),
        },
        status.HTTP_403_FORBIDDEN: {
            "description": "the API key lacks the runs:record scope.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": (
                "a rule did not hold, or the request was refused. The "
                "detail is a fixed code and nothing the caller sent."
            ),
        },
    },
)
def record_scenario_run(
    response: Response,
    caller: Annotated[
        ApiKey,
        Depends(require_run_recording_scope),
    ],
    payload: Annotated[
        RecordScenarioRunRequest,
        Depends(read_scenario_run_request),
    ],
    service: Annotated[
        RecordScenarioRunService,
        Depends(get_record_scenario_run_service),
    ],
) -> ScenarioRunResponse:
    """
    Record one run of the lease scenario, read from rows (ADR 0114).

    201 for a new record, 200 for a repeat that passes every rule, 422
    with the reason code for a rejection. The tenant is the tenant of the
    key.
    """
    try:
        recording = service.record(
            tenant_id=caller.tenant_id,
            job_id=JobId(value=payload.job_id),
            lease_id=payload.lease_id,
            stale_renew_status=payload.stale_renew_status,
            stale_renew_body=payload.stale_renew_body,
        )
    except ScenarioRunRejected as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.reason.value,
        ) from None

    if not recording.created:
        response.status_code = status.HTTP_200_OK

    return _response_of(recording.run)
