from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg_pool import ConnectionPool

from app.domain.entities.lease_reclaim import LeaseReclaim
from app.domain.entities.scenario_run import ScenarioRun
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.lease_recovery_path import LeaseRecoveryPath
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId
from app.domain.value_objects.worker_id import WorkerId
from app.infrastructure.repositories.postgres_job_repository import (
    PostgresJobRepository,
)
from app.infrastructure.repositories.postgres_lease_reclaim_repository import (
    PostgresLeaseReclaimRepository,
)
from app.infrastructure.repositories.postgres_scenario_run_repository import (
    PostgresScenarioRunRepository,
)
from tests.infrastructure.repositories.contract.scenario_run_repository_contract import (
    ScenarioRunRepositoryContract,
)
from tests.support.jobs import make_job
from tests.support.scenario_runs import make_scenario_run

RECLAIM_KEY = "scenario_runs_reclaim_same_job"

CLEAN = "TRUNCATE scenario_runs, lease_reclaims, jobs CASCADE"


@pytest.fixture(scope="session")
def pool(test_database_url):
    test_pool = ConnectionPool(
        test_database_url,
        min_size=1,
        max_size=5,
        open=True,
        kwargs={"autocommit": True},
    )
    yield test_pool
    test_pool.close()


class TestPostgresScenarioRunRepositoryContract(
    ScenarioRunRepositoryContract,
):
    """
    The scenario_runs table refuses a record whose job or reclaim record
    is missing or is in another tenant. The base contract builds runs that
    point at nothing, so here _persist_dependencies persists the tenant,
    the job and the reclaim record that a run refers to.
    """

    @pytest.fixture
    def repository(self, pool):
        self._pool = pool
        self._created_tenants: list[UUID] = []

        with pool.connection() as conn:
            conn.execute(CLEAN)

        yield PostgresScenarioRunRepository(pool)

        with pool.connection() as conn:
            conn.execute(CLEAN)

            if self._created_tenants:
                conn.execute(
                    "DELETE FROM tenants WHERE id = ANY(%s)",
                    (self._created_tenants,),
                )

    def _persist_tenant(self, run: ScenarioRun) -> None:
        tenant = run.tenant_id.value

        if run.tenant_id == DEFAULT_TENANT_ID or tenant in self._created_tenants:
            return

        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO tenants (id, name, created_at) VALUES (%s, %s, now())",
                (tenant, f"tenant-{run.tenant_id}"),
            )

        self._created_tenants.append(tenant)

    def _persist_job(self, run: ScenarioRun) -> None:
        PostgresJobRepository(self._pool).save(
            make_job(id=run.job_id, tenant_id=run.tenant_id),
        )

    def _persist_reclaim(self, run: ScenarioRun) -> None:
        PostgresLeaseReclaimRepository(self._pool).save(
            LeaseReclaim(
                id=run.id,
                tenant_id=run.tenant_id,
                lease_id=run.lease_id,
                worker_id=WorkerId.new(),
                job_id=run.job_id,
                lease_acquired_at=run.lease_acquired_at,
                lease_expires_at=run.lease_expires_at,
                reclaimed_at=run.reclaimed_at,
                recovered_by=LeaseRecoveryPath.EXPIRED_LEASE,
            ),
        )

    def _persist_dependencies(self, run: ScenarioRun) -> None:
        self._persist_tenant(run)
        self._persist_job(run)
        self._persist_reclaim(run)

    def test_a_record_for_a_job_that_does_not_exist_is_refused(
        self,
        repository,
    ) -> None:
        base = self._run()
        run = replace(base, job_id=JobId.new())

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            repository.save(run)

        assert repository.get_for_job(run.job_id, run.tenant_id) is None

    def test_a_record_for_a_reclaim_record_that_does_not_exist_is_refused(
        self,
        repository,
    ) -> None:
        run = make_scenario_run()
        self._persist_tenant(run)
        self._persist_job(run)

        with pytest.raises(psycopg.errors.ForeignKeyViolation) as refused:
            repository.save(run)

        assert refused.value.diag.constraint_name == RECLAIM_KEY
        assert repository.get_for_job(run.job_id, run.tenant_id) is None

    def test_a_record_for_a_reclaim_record_of_another_tenant_is_refused(
        self,
        repository,
    ) -> None:
        in_a = self._run()
        in_b = make_scenario_run(
            tenant_id=TenantId.new(),
            lease_id=in_a.lease_id,
        )
        self._persist_tenant(in_b)
        self._persist_job(in_b)

        with pytest.raises(psycopg.errors.ForeignKeyViolation) as refused:
            repository.save(in_b)

        assert refused.value.diag.constraint_name == RECLAIM_KEY
        assert repository.get_for_job(in_b.job_id, in_b.tenant_id) is None

    def test_a_record_for_a_job_of_another_tenant_is_refused(
        self,
        repository,
    ) -> None:
        in_a = self._run()
        in_b = make_scenario_run(tenant_id=TenantId.new())
        self._persist_tenant(in_b)
        self._persist_job(in_b)
        run = replace(in_a, job_id=in_b.job_id)

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            repository.save(run)

        assert repository.get_for_job(in_a.job_id, in_a.tenant_id) is None

    def test_a_record_goes_when_its_job_goes(
        self,
        repository,
    ) -> None:
        run = self._run()
        repository.save(run)

        with self._pool.connection() as conn:
            conn.execute("DELETE FROM jobs WHERE id = %s", (str(run.job_id),))

        assert repository.get_for_job(run.job_id, run.tenant_id) is None

    def test_a_record_goes_when_its_reclaim_record_goes(
        self,
        repository,
    ) -> None:
        run = self._run()
        repository.save(run)

        with self._pool.connection() as conn:
            conn.execute(
                "DELETE FROM lease_reclaims WHERE tenant_id = %s AND lease_id = %s",
                (str(run.tenant_id.value), str(run.lease_id)),
            )

        assert repository.get_for_job(run.job_id, run.tenant_id) is None

    def test_a_record_for_another_job_than_the_reclaims_is_refused(
        self,
        repository,
    ) -> None:
        run = self._run()
        other_job = JobId.new()
        PostgresJobRepository(self._pool).save(
            make_job(id=other_job, tenant_id=run.tenant_id),
        )

        with pytest.raises(psycopg.errors.ForeignKeyViolation) as refused:
            repository.save(replace(run, job_id=other_job))

        assert refused.value.diag.constraint_name == RECLAIM_KEY
        assert repository.get_for_job(other_job, run.tenant_id) is None
        assert repository.get_for_job(run.job_id, run.tenant_id) is None

    def test_two_records_for_one_job_saved_at_once_keep_exactly_one(
        self,
        repository,
    ) -> None:
        first = self._run()
        second = replace(
            first,
            id=uuid4(),
            recorded_at=first.recorded_at + timedelta(seconds=1),
        )
        barrier = threading.Barrier(2)

        def attempt(run: ScenarioRun) -> None:
            barrier.wait(timeout=10)
            repository.save(run)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(attempt, run) for run in (first, second)]
            for future in futures:
                future.result(timeout=30)

        kept = repository.list_recent(first.tenant_id, 10)

        assert len(kept) == 1
        assert kept[0] in (first, second)
