from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.domain.entities.scenario_run import ScenarioRun
from app.domain.repositories.scenario_run_repository import (
    ScenarioRunRepository,
)
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId

_SELECT = """
    SELECT id, tenant_id, job_id, lease_id, lease_length_seconds,
           job_created_at, lease_acquired_at, last_renewed_at,
           lease_expires_at, reclaimed_at, second_lease_acquired_at,
           completed_at, refused_at, stale_renew_status,
           stale_renew_body, recorded_at
    FROM scenario_runs
"""


class PostgresScenarioRunRepository(ScenarioRunRepository):
    """
    PostgreSQL-backed implementation of ScenarioRunRepository (ADR 0114).

    The table refuses a record whose job or reclaim record is missing, is
    in another tenant or belongs to another job, and a second record for
    the same job in the same tenant. save() lets the first refusal raise
    as the driver reports it, and turns the second into no change.
    """

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def save(self, run: ScenarioRun) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO scenario_runs (
                    id, tenant_id, job_id, lease_id, lease_length_seconds,
                    job_created_at, lease_acquired_at, last_renewed_at,
                    lease_expires_at, reclaimed_at, second_lease_acquired_at,
                    completed_at, refused_at, stale_renew_status,
                    stale_renew_body, recorded_at
                ) VALUES (
                    %(id)s, %(tenant_id)s, %(job_id)s, %(lease_id)s,
                    %(lease_length_seconds)s, %(job_created_at)s,
                    %(lease_acquired_at)s, %(last_renewed_at)s,
                    %(lease_expires_at)s, %(reclaimed_at)s,
                    %(second_lease_acquired_at)s, %(completed_at)s,
                    %(refused_at)s, %(stale_renew_status)s,
                    %(stale_renew_body)s, %(recorded_at)s
                )
                ON CONFLICT (tenant_id, job_id) DO NOTHING
                """,
                {
                    "id": str(run.id),
                    "tenant_id": str(run.tenant_id.value),
                    "job_id": str(run.job_id),
                    "lease_id": str(run.lease_id),
                    "lease_length_seconds": run.lease_length_seconds,
                    "job_created_at": run.job_created_at,
                    "lease_acquired_at": run.lease_acquired_at,
                    "last_renewed_at": run.last_renewed_at,
                    "lease_expires_at": run.lease_expires_at,
                    "reclaimed_at": run.reclaimed_at,
                    "second_lease_acquired_at": run.second_lease_acquired_at,
                    "completed_at": run.completed_at,
                    "refused_at": run.refused_at,
                    "stale_renew_status": run.stale_renew_status,
                    "stale_renew_body": run.stale_renew_body,
                    "recorded_at": run.recorded_at,
                },
            )

    def get_for_job(
        self,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> ScenarioRun | None:
        with self._pool.connection() as conn:
            row = conn.cursor(row_factory=dict_row).execute(
                _SELECT + " WHERE job_id = %s AND tenant_id = %s",
                (str(job_id), str(tenant_id.value)),
            ).fetchone()

        return self._to_entity(row) if row else None

    def list_recent(
        self,
        tenant_id: TenantId,
        limit: int,
    ) -> list[ScenarioRun]:
        if limit < 1:
            return []

        with self._pool.connection() as conn:
            rows = conn.cursor(row_factory=dict_row).execute(
                _SELECT
                + " WHERE tenant_id = %s ORDER BY recorded_at DESC, id ASC LIMIT %s",
                (str(tenant_id.value), limit),
            ).fetchall()

        return [self._to_entity(row) for row in rows]

    @staticmethod
    def _to_entity(row: dict[str, Any]) -> ScenarioRun:
        return ScenarioRun(
            id=row["id"],
            tenant_id=TenantId(row["tenant_id"]),
            job_id=JobId(row["job_id"]),
            lease_id=row["lease_id"],
            lease_length_seconds=row["lease_length_seconds"],
            job_created_at=row["job_created_at"],
            lease_acquired_at=row["lease_acquired_at"],
            last_renewed_at=row["last_renewed_at"],
            lease_expires_at=row["lease_expires_at"],
            reclaimed_at=row["reclaimed_at"],
            second_lease_acquired_at=row["second_lease_acquired_at"],
            completed_at=row["completed_at"],
            refused_at=row["refused_at"],
            stale_renew_status=row["stale_renew_status"],
            stale_renew_body=row["stale_renew_body"],
            recorded_at=row["recorded_at"],
        )
