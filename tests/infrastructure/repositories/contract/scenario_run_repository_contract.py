from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.domain.entities.scenario_run import ScenarioRun
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.tenant_id import TenantId
from tests.support.scenario_runs import make_scenario_run


class ScenarioRunRepositoryContract:
    """
    Shared behavioral contract that every ScenarioRunRepository
    implementation must satisfy (ADR 0114).
    """

    @pytest.fixture
    def repository(self):
        raise NotImplementedError(
            "Subclasses must provide a `repository` fixture."
        )

    def _persist_dependencies(self, run: ScenarioRun) -> None:
        """
        An implementation whose store refuses a record for a job or a
        reclaim record that does not exist overrides this to persist what
        the run refers to. The in-memory one needs nothing.
        """

    def _run(self, **overrides: Any) -> ScenarioRun:
        run = make_scenario_run(**overrides)
        self._persist_dependencies(run)
        return run

    def test_save_and_get_for_job_round_trips_every_field(
        self,
        repository,
    ) -> None:
        run = self._run()

        repository.save(run)

        assert repository.get_for_job(run.job_id, run.tenant_id) == run

    def test_get_for_job_returns_none_for_an_unknown_job(
        self,
        repository,
    ) -> None:
        run = self._run()

        assert repository.get_for_job(run.job_id, run.tenant_id) is None

    def test_get_for_job_in_another_tenant_returns_none(
        self,
        repository,
    ) -> None:
        run = self._run()

        repository.save(run)

        assert repository.get_for_job(run.job_id, TenantId.new()) is None
        assert repository.get_for_job(run.job_id, run.tenant_id) == run

    def test_a_second_record_for_the_same_job_changes_nothing(
        self,
        repository,
    ) -> None:
        first = self._run()
        second = replace(
            first,
            id=uuid4(),
            lease_id=uuid4(),
            recorded_at=first.recorded_at + timedelta(seconds=5),
        )
        self._persist_dependencies(second)

        repository.save(first)
        repository.save(second)

        assert repository.get_for_job(first.job_id, first.tenant_id) == first
        assert repository.list_recent(first.tenant_id, 10) == [first]

    def test_the_answer_of_the_stale_renew_is_kept_exactly(
        self,
        repository,
    ) -> None:
        body = "caf\u00e9 \"quoted\" back\\slash\nnew line \u4e2d"
        run = self._run(stale_renew_body=body)

        repository.save(run)

        kept = repository.get_for_job(run.job_id, run.tenant_id)
        assert kept is not None
        assert kept.stale_renew_body == body

    def test_list_recent_returns_newest_first(
        self,
        repository,
    ) -> None:
        base = make_scenario_run().recorded_at
        oldest = self._run(recorded_at=base)
        middle = self._run(recorded_at=base + timedelta(seconds=1))
        newest = self._run(recorded_at=base + timedelta(seconds=2))

        for run in (middle, oldest, newest):
            repository.save(run)

        assert repository.list_recent(DEFAULT_TENANT_ID, 10) == [
            newest,
            middle,
            oldest,
        ]

    def test_list_recent_cuts_to_the_limit(
        self,
        repository,
    ) -> None:
        base = make_scenario_run().recorded_at
        oldest = self._run(recorded_at=base)
        middle = self._run(recorded_at=base + timedelta(seconds=1))
        newest = self._run(recorded_at=base + timedelta(seconds=2))

        for run in (oldest, middle, newest):
            repository.save(run)

        assert repository.list_recent(DEFAULT_TENANT_ID, 2) == [newest, middle]

    def test_list_recent_with_a_limit_above_the_count_returns_all(
        self,
        repository,
    ) -> None:
        base = make_scenario_run().recorded_at
        older = self._run(recorded_at=base)
        newer = self._run(recorded_at=base + timedelta(seconds=1))

        repository.save(older)
        repository.save(newer)

        assert repository.list_recent(DEFAULT_TENANT_ID, 50) == [newer, older]

    @pytest.mark.parametrize("limit", [0, -1])
    def test_list_recent_with_a_limit_below_one_returns_an_empty_list(
        self,
        repository,
        limit: int,
    ) -> None:
        first = self._run()
        second = self._run()
        repository.save(first)
        repository.save(second)

        assert repository.list_recent(first.tenant_id, limit) == []

    def test_list_recent_returns_only_the_records_of_the_tenant(
        self,
        repository,
    ) -> None:
        mine = self._run()
        theirs = self._run(tenant_id=TenantId.new())

        repository.save(mine)
        repository.save(theirs)

        assert repository.list_recent(mine.tenant_id, 10) == [mine]
        assert repository.list_recent(theirs.tenant_id, 10) == [theirs]

    def test_list_recent_returns_an_empty_list_for_a_tenant_with_none(
        self,
        repository,
    ) -> None:
        assert repository.list_recent(TenantId.new(), 10) == []

    def test_list_recent_orders_equal_times_by_id(
        self,
        repository,
    ) -> None:
        first = self._run(id=UUID(int=1))
        second = self._run(id=UUID(int=2))

        repository.save(second)
        repository.save(first)

        assert repository.list_recent(DEFAULT_TENANT_ID, 10) == [first, second]
