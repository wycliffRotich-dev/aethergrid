from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from uuid import UUID

from app.domain.entities.job import DEFAULT_EXECUTION_TIMEOUT, Job
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
from app.domain.exceptions.job_tenant_conflict_error import (
    JobTenantConflictError,
)
from app.domain.repositories.job_repository import (
    JobRepository,
)
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.node_id import NodeId
from app.domain.value_objects.resource_requirements import (
    ResourceRequirements,
)
from app.domain.value_objects.tenant_id import TenantId
from app.infrastructure.repositories.sqlite_connection import (
    SerializedConnection,
)

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    cpu_cores INTEGER NOT NULL,
    memory_mib INTEGER NOT NULL,
    vram_mib INTEGER NOT NULL,
    priority INTEGER NOT NULL,
    constraints TEXT NOT NULL,
    max_retries INTEGER NOT NULL,
    retry_count INTEGER NOT NULL,
    status TEXT NOT NULL,
    assigned_node_id TEXT,
    submitted_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    command TEXT,
    exit_code INTEGER,
    cancellation_requested_at TEXT,
    execution_timeout_seconds REAL,
    tenant_id TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 0
);
"""


class SqliteJobRepository(JobRepository):
    """
    SQLite-backed implementation of the job repository.
    """

    def __init__(
        self,
        connection: SerializedConnection,
    ) -> None:
        self._connection = connection
        self._connection.execute(_CREATE_TABLE_SQL)
        self._upgrade_tenant_column()
        self._upgrade_execution_timeout_column()
        self._upgrade_version_column()
        self._connection.commit()

    def _upgrade_tenant_column(self) -> None:
        """
        Bring a jobs table that predates tenancy up to date
        (ADR 0064).

        SQLite only accepts NOT NULL on an added column that has a
        default, and a default would let an insert that forgets the
        tenant land in the default tenant. So an upgraded file keeps
        a nullable column, while a fresh one is NOT NULL. The
        repository always writes the tenant, and ADR 0064 point 7
        makes no database-constraint claim for SQLite. The backfill
        runs on every start and is idempotent, so a crash between
        the two statements is repaired by the next start.
        """
        columns = {
            row["name"]
            for row in self._connection.execute(
                "PRAGMA table_info(jobs)",
            )
        }

        if "tenant_id" not in columns:
            self._connection.execute(
                "ALTER TABLE jobs ADD COLUMN tenant_id TEXT",
            )

        self._connection.execute(
            "UPDATE jobs SET tenant_id = ? WHERE tenant_id IS NULL",
            (str(DEFAULT_TENANT_ID),),
        )

    def _upgrade_execution_timeout_column(self) -> None:
        """
        Add the execution timeout column to a jobs table that
        predates it. The column is nullable and NULL means the
        domain default, so no backfill is needed.
        """
        columns = {
            row["name"]
            for row in self._connection.execute(
                "PRAGMA table_info(jobs)",
            )
        }

        if "execution_timeout_seconds" not in columns:
            self._connection.execute(
                "ALTER TABLE jobs ADD COLUMN execution_timeout_seconds REAL",
            )

    def _upgrade_version_column(self) -> None:
        """
        Add the version column (ADR 0132) to a jobs table that predates
        it. Every existing job starts at version 0, which the column's
        default gives it, so no backfill is needed.
        """
        columns = {
            row["name"]
            for row in self._connection.execute(
                "PRAGMA table_info(jobs)",
            )
        }

        if "version" not in columns:
            self._connection.execute(
                "ALTER TABLE jobs ADD COLUMN version INTEGER NOT NULL DEFAULT 0",
            )

    def save(
        self,
        job: Job,
    ) -> None:
        command = (
            json.dumps(job.command)
            if job.command is not None
            else None
        )

        cursor = self._connection.execute(
            """
            INSERT INTO jobs (
                id,
                cpu_cores,
                memory_mib,
                vram_mib,
                priority,
                constraints,
                max_retries,
                retry_count,
                status,
                assigned_node_id,
                submitted_at,
                started_at,
                completed_at,
                command,
                exit_code,
                cancellation_requested_at,
                execution_timeout_seconds,
                tenant_id,
                version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            ON CONFLICT(id) DO UPDATE SET
                cpu_cores = excluded.cpu_cores,
                memory_mib = excluded.memory_mib,
                vram_mib = excluded.vram_mib,
                priority = excluded.priority,
                constraints = excluded.constraints,
                max_retries = excluded.max_retries,
                retry_count = excluded.retry_count,
                status = excluded.status,
                assigned_node_id = excluded.assigned_node_id,
                submitted_at = excluded.submitted_at,
                started_at = excluded.started_at,
                completed_at = excluded.completed_at,
                command = excluded.command,
                exit_code = excluded.exit_code,
                cancellation_requested_at = excluded.cancellation_requested_at,
                execution_timeout_seconds = excluded.execution_timeout_seconds,
                version = jobs.version + 1
            WHERE jobs.tenant_id = excluded.tenant_id
            RETURNING version
            """,
            (
                str(job.id),
                job.resources.cpu_cores,
                job.resources.memory_mib,
                job.resources.vram_mib,
                job.priority,
                json.dumps(job.constraints),
                job.max_retries,
                job.retry_count,
                job.status.value,
                (str(job.assigned_node_id) if job.assigned_node_id is not None else None),
                job.submitted_at.isoformat(),
                (job.started_at.isoformat() if job.started_at is not None else None),
                (job.completed_at.isoformat() if job.completed_at is not None else None),
                command,
                job.exit_code,
                (
                    job.cancellation_requested_at.isoformat()
                    if job.cancellation_requested_at is not None
                    else None
                ),
                job.execution_timeout.total_seconds(),
                str(job.tenant_id),
            ),
        )

        rows = cursor.fetchall()

        if not rows:
            raise JobTenantConflictError(
                f"job {job.id} belongs to another tenant"
            )

        self._connection.commit()
        job.version = rows[0]["version"]

    def save_if_unchanged(
        self,
        job: Job,
        expected: Job,
    ) -> bool:
        if job.id != expected.id or job.tenant_id != expected.tenant_id:
            raise ValueError(
                "expected snapshot must share id and tenant_id with job"
            )

        command = (
            json.dumps(job.command)
            if job.command is not None
            else None
        )

        cursor = self._connection.execute(
            """
            UPDATE jobs SET
                cpu_cores = ?,
                memory_mib = ?,
                vram_mib = ?,
                priority = ?,
                constraints = ?,
                max_retries = ?,
                retry_count = ?,
                status = ?,
                assigned_node_id = ?,
                submitted_at = ?,
                started_at = ?,
                completed_at = ?,
                command = ?,
                exit_code = ?,
                cancellation_requested_at = ?,
                execution_timeout_seconds = ?,
                version = version + 1
            WHERE id = ?
              AND tenant_id = ?
              AND version = ?
              AND status = ?
              AND retry_count = ?
              AND assigned_node_id IS ?
              AND started_at IS ?
              AND completed_at IS ?
              AND exit_code IS ?
              AND cancellation_requested_at IS ?
            """,
            (
                job.resources.cpu_cores,
                job.resources.memory_mib,
                job.resources.vram_mib,
                job.priority,
                json.dumps(job.constraints),
                job.max_retries,
                job.retry_count,
                job.status.value,
                (
                    str(job.assigned_node_id)
                    if job.assigned_node_id is not None
                    else None
                ),
                job.submitted_at.isoformat(),
                (
                    job.started_at.isoformat()
                    if job.started_at is not None
                    else None
                ),
                (
                    job.completed_at.isoformat()
                    if job.completed_at is not None
                    else None
                ),
                command,
                job.exit_code,
                (
                    job.cancellation_requested_at.isoformat()
                    if job.cancellation_requested_at is not None
                    else None
                ),
                job.execution_timeout.total_seconds(),
                str(job.id),
                str(job.tenant_id),
                expected.version,
                expected.status.value,
                expected.retry_count,
                (
                    str(expected.assigned_node_id)
                    if expected.assigned_node_id is not None
                    else None
                ),
                (
                    expected.started_at.isoformat()
                    if expected.started_at is not None
                    else None
                ),
                (
                    expected.completed_at.isoformat()
                    if expected.completed_at is not None
                    else None
                ),
                expected.exit_code,
                (
                    expected.cancellation_requested_at.isoformat()
                    if expected.cancellation_requested_at is not None
                    else None
                ),
            ),
        )

        # Commit regardless of rowcount: when zero rows match, SQLite
        # still opened an implicit write transaction (RESERVED lock).
        # Committing the zero-row no-op releases that lock without
        # rolling back pending statements from sibling repositories
        # sharing this connection.
        self._connection.commit()

        if cursor.rowcount == 1:
            job.version = expected.version + 1
            return True

        owner_row = self._connection.execute(
            "SELECT tenant_id FROM jobs WHERE id = ?",
            (str(job.id),),
        ).fetchone()

        if (
            owner_row is not None
            and owner_row["tenant_id"] != str(job.tenant_id)
        ):
            raise JobTenantConflictError(
                f"job {job.id} belongs to another tenant"
            )

        return False

    def get_by_id(
        self,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> Job | None:
        row = self._connection.execute(
            "SELECT * FROM jobs WHERE id = ? AND tenant_id = ?",
            (str(job_id), str(tenant_id)),
        ).fetchone()

        if row is None:
            return None

        return self._row_to_job(row)

    def list_queued(
        self,
        tenant_id: TenantId,
    ) -> list[Job]:
        """
        Return the queued jobs in this tenant.
        """
        rows = self._connection.execute(
            "SELECT * FROM jobs WHERE status = ? AND tenant_id = ?",
            (JobStatus.QUEUED.value, str(tenant_id)),
        ).fetchall()

        return [self._row_to_job(row) for row in rows]

    def list_recent(
        self,
        limit: int,
        tenant_id: TenantId,
    ) -> list[Job]:
        """
        Return the most recently submitted jobs in this tenant,
        newest first, capped at `limit`. Ordering and the limit
        are both pushed down to SQLite via ORDER BY/LIMIT,
        rather than loading every row and slicing in Python.
        """
        rows = self._connection.execute(
            "SELECT * FROM jobs WHERE tenant_id = ? "
            "ORDER BY submitted_at DESC LIMIT ?",
            (str(tenant_id), limit),
        ).fetchall()

        return [self._row_to_job(row) for row in rows]

    def get_by_id_across_tenants(
        self,
        job_id: JobId,
    ) -> Job | None:
        row = self._connection.execute(
            "SELECT * FROM jobs WHERE id = ?",
            (str(job_id),),
        ).fetchone()

        if row is None:
            return None

        return self._row_to_job(row)

    def list_across_tenants(
        self,
    ) -> list[Job]:
        rows = self._connection.execute(
            "SELECT * FROM jobs",
        ).fetchall()

        return [self._row_to_job(row) for row in rows]

    def _row_to_job(
        self,
        row: sqlite3.Row,
    ) -> Job:
        assigned_node_id = (
            NodeId(value=UUID(row["assigned_node_id"]))
            if row["assigned_node_id"] is not None
            else None
        )

        command = (
            json.loads(row["command"])
            if row["command"] is not None
            else None
        )

        return Job(
            id=JobId(value=UUID(row["id"])),
            tenant_id=TenantId(row["tenant_id"]),
            resources=ResourceRequirements(
                cpu_cores=row["cpu_cores"],
                memory_mib=row["memory_mib"],
                vram_mib=row["vram_mib"],
            ),
            priority=row["priority"],
            constraints=json.loads(row["constraints"]),
            max_retries=row["max_retries"],
            retry_count=row["retry_count"],
            status=JobStatus(row["status"]),
            assigned_node_id=assigned_node_id,
            submitted_at=datetime.fromisoformat(
                row["submitted_at"],
            ),
            started_at=(
                datetime.fromisoformat(row["started_at"])
                if row["started_at"] is not None
                else None
            ),
            completed_at=(
                datetime.fromisoformat(row["completed_at"])
                if row["completed_at"] is not None
                else None
            ),
            command=command,
            exit_code=row["exit_code"],
            cancellation_requested_at=(
                datetime.fromisoformat(row["cancellation_requested_at"])
                if row["cancellation_requested_at"] is not None
                else None
            ),
            execution_timeout=(
                timedelta(seconds=row["execution_timeout_seconds"])
                if row["execution_timeout_seconds"] is not None
                else DEFAULT_EXECUTION_TIMEOUT
            ),
            version=row["version"],
        )
