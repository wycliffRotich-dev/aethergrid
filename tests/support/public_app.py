"""
Shared helpers for tests of the public app (ADR 0102).

A fake reader stands behind the port, records what it was asked and can be
told to fail. The settings are the ones the tests build the app from, and
there is one factory for each kind of record.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from app.application.public_read_port import (
    PublicEventRecord,
    PublicJobRecord,
    PublicLeaseReclaimRecord,
    PublicLeaseRecord,
    PublicLeaseRefusalRecord,
    PublicNodeRecord,
    PublicRunSnapshot,
    PublicScenarioRunRecord,
    PublicWorkerRecord,
)
from app.presentation.public.settings import PublicSettings

ORIGIN = "https://demo.example.org"
URL = "postgresql://aethergrid_public_app@db.internal:5432/aethergrid"
PASSWORD_FILE = "/run/secrets/public_db_password"
# Every path the public app serves. A route is added here on purpose, in
# the same change that adds the route.
PUBLIC_PATHS = {
    "/healthz",
    "/public/events",
    "/public/jobs",
    "/public/lease-reclaims",
    "/public/lease-refusals",
    "/public/leases",
    "/public/nodes",
    "/public/run",
    "/public/scenario-runs",
    "/public/workers",
}
NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
LATER = datetime(2026, 1, 2, 3, 9, 5, tzinfo=UTC)


def make_settings(hops: int = 0) -> PublicSettings:
    return PublicSettings.from_environment(
        {
            "AETHERGRID_PUBLIC_ALLOWED_ORIGIN": ORIGIN,
            "AETHERGRID_PUBLIC_DATABASE_URL": URL,
            "AETHERGRID_PUBLIC_DATABASE_PASSWORD_FILE": PASSWORD_FILE,
            "AETHERGRID_PUBLIC_TRUSTED_PROXY_HOPS": str(hops),
        }
    )


class FakePublicReader:
    """Answers from lists, remembers each call, and raises when told to."""

    def __init__(
        self,
        *,
        nodes: Sequence[PublicNodeRecord] = (),
        jobs: Sequence[PublicJobRecord] = (),
        workers: Sequence[PublicWorkerRecord] = (),
        leases: Sequence[PublicLeaseRecord] = (),
        events: Sequence[PublicEventRecord] = (),
        lease_reclaims: Sequence[PublicLeaseReclaimRecord] = (),
        lease_refusals: Sequence[PublicLeaseRefusalRecord] = (),
        scenario_runs: Sequence[PublicScenarioRunRecord] = (),
        run_snapshot: PublicRunSnapshot | None = None,
        error: BaseException | None = None,
    ) -> None:
        self.nodes = nodes
        self.jobs = jobs
        self.workers = workers
        self.leases = leases
        self.events = events
        self.lease_reclaims = lease_reclaims
        self.lease_refusals = lease_refusals
        self.scenario_runs = scenario_runs
        self.run_snapshot = run_snapshot
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def _answer(self, method: str, limit: int, rows: Sequence[Any]) -> list[Any]:
        self.calls.append((method, limit))

        if self.error is not None:
            raise self.error

        return list(rows)

    def list_nodes(self, limit: int) -> Sequence[PublicNodeRecord]:
        return self._answer("list_nodes", limit, self.nodes)

    def list_jobs(self, limit: int) -> Sequence[PublicJobRecord]:
        return self._answer("list_jobs", limit, self.jobs)

    def list_workers(self, limit: int) -> Sequence[PublicWorkerRecord]:
        return self._answer("list_workers", limit, self.workers)

    def list_leases(self, limit: int) -> Sequence[PublicLeaseRecord]:
        return self._answer("list_leases", limit, self.leases)

    def list_events(self, limit: int) -> Sequence[PublicEventRecord]:
        return self._answer("list_events", limit, self.events)

    def list_lease_reclaims(
        self, limit: int
    ) -> Sequence[PublicLeaseReclaimRecord]:
        return self._answer("list_lease_reclaims", limit, self.lease_reclaims)

    def list_lease_refusals(
        self, limit: int
    ) -> Sequence[PublicLeaseRefusalRecord]:
        return self._answer("list_lease_refusals", limit, self.lease_refusals)

    def list_scenario_runs(
        self, limit: int
    ) -> Sequence[PublicScenarioRunRecord]:
        return self._answer("list_scenario_runs", limit, self.scenario_runs)

    def read_latest_run(self) -> PublicRunSnapshot | None:
        self.calls.append(("read_latest_run", 0))

        if self.error is not None:
            raise self.error

        return self.run_snapshot


def node(**changes: Any) -> PublicNodeRecord:
    values: dict[str, Any] = {
        "id": uuid4(),
        "name": "node-a",
        "capacity_cpu_cores": 8,
        "capacity_memory_mib": 16384,
        "capacity_vram_mib": 2048,
        "available_cpu_cores": 3,
        "available_memory_mib": 5000,
        "available_vram_mib": 2000,
        "last_seen_at": NOW,
        "draining": True,
    }
    return PublicNodeRecord(**{**values, **changes})


def job(**changes: Any) -> PublicJobRecord:
    values: dict[str, Any] = {
        "id": uuid4(),
        "cpu_cores": 2,
        "memory_mib": 512,
        "vram_mib": 128,
        "priority": 7,
        "max_retries": 4,
        "retry_count": 1,
        "status": "RUNNING",
        "assigned_node_id": uuid4(),
        "submitted_at": NOW,
        "started_at": LATER,
        "completed_at": None,
        "execution_timeout_seconds": 90.5,
    }
    return PublicJobRecord(**{**values, **changes})


def worker(**changes: Any) -> PublicWorkerRecord:
    values: dict[str, Any] = {
        "id": uuid4(),
        "node_id": uuid4(),
        "status": "BUSY",
        "running_job_id": uuid4(),
        "last_seen_at": NOW,
    }
    return PublicWorkerRecord(**{**values, **changes})


def lease() -> PublicLeaseRecord:
    return PublicLeaseRecord(
        id=uuid4(),
        worker_id=uuid4(),
        job_id=uuid4(),
        acquired_at=NOW,
        expires_at=LATER,
    )


def event() -> PublicEventRecord:
    return PublicEventRecord(
        id=uuid4(),
        aggregate_id="job-1",
        aggregate_type="job",
        event_type="JOB_STARTED",
        occurred_at=LATER,
    )


def lease_reclaim() -> PublicLeaseReclaimRecord:
    return PublicLeaseReclaimRecord(
        id=uuid4(),
        lease_id=uuid4(),
        worker_id=uuid4(),
        job_id=uuid4(),
        lease_acquired_at=NOW,
        lease_expires_at=LATER,
        reclaimed_at=LATER,
        recovered_by="expired_lease",
    )


def lease_refusal() -> PublicLeaseRefusalRecord:
    return PublicLeaseRefusalRecord(
        id=uuid4(),
        lease_id=uuid4(),
        worker_id=uuid4(),
        job_id=uuid4(),
        operation="renew",
        reason="no_active_lease",
        refused_at=LATER,
    )


def scenario_run(**changes: Any) -> PublicScenarioRunRecord:
    values: dict[str, Any] = {
        "id": uuid4(),
        "job_id": uuid4(),
        "lease_id": uuid4(),
        "lease_length_seconds": 30,
        "job_created_at": NOW,
        "lease_acquired_at": NOW + timedelta(seconds=1),
        "last_renewed_at": NOW + timedelta(seconds=2),
        "lease_expires_at": NOW + timedelta(seconds=3),
        "reclaimed_at": NOW + timedelta(seconds=4),
        "second_lease_acquired_at": NOW + timedelta(seconds=5),
        "completed_at": NOW + timedelta(seconds=6),
        "refused_at": NOW + timedelta(seconds=7),
        "stale_renew_status": 409,
        "stale_renew_body": '{"detail":"no active lease"}',
        "recorded_at": NOW + timedelta(seconds=8),
    }
    return PublicScenarioRunRecord(**{**values, **changes})


def run_snapshot(**changes: Any) -> PublicRunSnapshot:
    values: dict[str, Any] = {
        "run": scenario_run(),
        "job": job(),
        "events": (event(),),
        "reclaims": (lease_reclaim(),),
        "refusals": (lease_refusal(),),
        "nodes": (node(),),
        "workers": (worker(),),
        "read_at": LATER,
    }
    return PublicRunSnapshot(**{**values, **changes})
