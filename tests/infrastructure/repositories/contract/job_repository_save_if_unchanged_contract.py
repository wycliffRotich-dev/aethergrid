from __future__ import annotations

import copy
from datetime import UTC, datetime

import pytest

from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
from app.domain.exceptions.job_tenant_conflict_error import (
    JobTenantConflictError,
)
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.node_id import NodeId
from app.domain.value_objects.tenant_id import TenantId
from tests.support.jobs import make_job

# The fields save_if_unchanged compares (ADR 0128). Every backend must
# refuse a write when any one of them changed since the snapshot.
FENCED_LIFECYCLE_FIELDS = (
    "status",
    "retry_count",
    "assigned_node_id",
    "started_at",
    "completed_at",
    "exit_code",
    "cancellation_requested_at",
)

# Fields that identify the job or are fixed when it is created. No method
# on Job changes them, so a stale write carries the same values back.
UNFENCED_FIELDS = (
    "id",
    "tenant_id",
    "resources",
    "priority",
    "constraints",
    "max_retries",
    "execution_timeout",
    "submitted_at",
    "command",
)

# The fence's own token (ADR 0132). Every write advances it and every fenced
# write compares it, but no method on Job changes it, so it is neither a
# lifecycle field nor fixed at creation.
CONCURRENCY_TOKEN_FIELDS = ("version",)


class JobRepositorySaveIfUnchangedContract:
    """
    The lifecycle-state-fenced write contract every JobRepository
    must satisfy (ADR 0128).
    """

    @pytest.fixture
    def repository(self):
        raise NotImplementedError(
            "Subclasses must provide a `repository` fixture."
        )

    @pytest.fixture
    def node_id(self) -> NodeId:
        return NodeId.new()

    @pytest.fixture
    def second_node_id(self) -> NodeId:
        return NodeId.new()

    @pytest.fixture
    def second_tenant_id(self) -> TenantId:
        return TenantId.new()

    def test_updates_when_stored_lifecycle_matches_expected(
        self,
        repository,
    ) -> None:
        job = make_job()
        job.queue()
        repository.save(job)

        expected = copy.deepcopy(job)
        updated = copy.deepcopy(expected)
        updated.cancel()
        wrote = repository.save_if_unchanged(updated, expected)

        assert wrote is True
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.status == JobStatus.CANCELLED

    def test_refuses_and_leaves_row_untouched_when_status_changed(
        self,
        repository,
        node_id: NodeId,
    ) -> None:
        job = make_job()
        job.queue()
        job.assign_to(node_id)
        job.start()
        repository.save(job)

        expected = copy.deepcopy(job)
        stale_cancel = copy.deepcopy(expected)
        stale_cancel.request_cancellation()

        settled = copy.deepcopy(job)
        settled.complete(exit_code=0)
        repository.save(settled)

        wrote = repository.save_if_unchanged(stale_cancel, expected)

        assert wrote is False
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.status == JobStatus.COMPLETED
        assert fetched.cancellation_requested_at is None
        assert fetched.exit_code == 0

    def test_refuses_stale_running_snapshot_after_retry_reenters_running(
        self,
        repository,
        node_id: NodeId,
        second_node_id: NodeId,
    ) -> None:
        job = make_job(max_retries=2)
        job.queue()
        job.assign_to(node_id)
        job.start()
        repository.save(job)

        expected_attempt_zero = copy.deepcopy(job)
        stale_cancel = copy.deepcopy(expected_attempt_zero)
        stale_cancel.request_cancellation()

        retried = copy.deepcopy(job)
        retried.fail(exit_code=1)
        retried.retry()
        retried.assign_to(second_node_id)
        retried.start()
        repository.save(retried)

        wrote = repository.save_if_unchanged(
            stale_cancel,
            expected_attempt_zero,
        )

        assert wrote is False
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.status == JobStatus.RUNNING
        assert fetched.retry_count == 1
        assert fetched.assigned_node_id == second_node_id
        assert fetched.cancellation_requested_at is None

    def test_returns_false_when_job_is_missing(
        self,
        repository,
    ) -> None:
        missing = make_job()
        missing.queue()
        expected = copy.deepcopy(missing)
        missing.cancel()

        assert (
            repository.save_if_unchanged(missing, expected) is False
        )
        assert (
            repository.get_by_id(missing.id, DEFAULT_TENANT_ID)
            is None
        )

    def test_raises_value_error_when_expected_has_different_identity(
        self,
        repository,
    ) -> None:
        job = make_job()
        job.queue()
        expected_other_id = make_job(id=JobId.new())
        expected_other_id.queue()

        updated = copy.deepcopy(job)
        updated.cancel()

        with pytest.raises(ValueError):
            repository.save_if_unchanged(updated, expected_other_id)

        expected_other_tenant = copy.deepcopy(job)
        expected_other_tenant.tenant_id = TenantId.new()

        with pytest.raises(ValueError):
            repository.save_if_unchanged(
                updated,
                expected_other_tenant,
            )

    def test_raises_tenant_conflict_when_id_belongs_to_another_tenant(
        self,
        repository,
        second_tenant_id: TenantId,
    ) -> None:
        job = make_job(priority=2)
        job.queue()
        repository.save(job)

        expected_impostor = copy.deepcopy(job)
        expected_impostor.tenant_id = second_tenant_id
        impostor = copy.deepcopy(expected_impostor)
        impostor.cancel()

        with pytest.raises(JobTenantConflictError):
            repository.save_if_unchanged(impostor, expected_impostor)

        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.status == JobStatus.QUEUED
        assert fetched.priority == 2

    def test_writes_a_running_job_whose_timestamps_are_set(
        self,
        repository,
        node_id: NodeId,
    ) -> None:
        # The success path with started_at and assigned_node_id set, read
        # back from storage the way CancelJobService reads it. A fence that
        # never matched a stored timestamp would pass every refusal test
        # and fail here (ADR 0128).
        job = make_job()
        job.queue()
        job.assign_to(node_id)
        job.start()
        repository.save(job)

        stored = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert stored is not None
        expected = copy.deepcopy(stored)
        candidate = copy.deepcopy(stored)
        candidate.request_cancellation()

        assert repository.save_if_unchanged(candidate, expected) is True
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.status == JobStatus.CANCELLING
        assert fetched.cancellation_requested_at is not None
        assert fetched.started_at == expected.started_at

    @pytest.mark.parametrize("field", FENCED_LIFECYCLE_FIELDS)
    def test_refuses_when_any_one_fenced_field_changed(
        self,
        repository,
        node_id: NodeId,
        second_node_id: NodeId,
        field: str,
    ) -> None:
        # Change one fenced field in storage and nothing else. The stale
        # write must be refused and the stored value kept (ADR 0128).
        job = make_job(max_retries=3)
        job.queue()
        job.assign_to(node_id)
        job.start()
        repository.save(job)

        changed = {
            "status": JobStatus.COMPLETED,
            "retry_count": 1,
            "assigned_node_id": second_node_id,
            "started_at": datetime(2026, 1, 1, tzinfo=UTC),
            "completed_at": datetime(2026, 1, 2, tzinfo=UTC),
            "exit_code": 7,
            "cancellation_requested_at": datetime(2026, 1, 3, tzinfo=UTC),
        }[field]
        stored = copy.deepcopy(job)
        setattr(stored, field, changed)
        repository.save(stored)

        expected = copy.deepcopy(job)
        stale = copy.deepcopy(job)
        stale.request_cancellation()

        assert repository.save_if_unchanged(stale, expected) is False
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert getattr(fetched, field) == changed

    def test_refuses_a_job_that_changed_and_changed_back(
        self,
        repository,
        node_id: NodeId,
    ) -> None:
        # ADR 0132: after the snapshot the job was unscheduled and scheduled
        # again on the same node. Its lifecycle fields read as before, so only
        # the version shows the change, and the stale write is refused.
        job = make_job()
        job.queue()
        job.assign_to(node_id)
        repository.save(job)
        expected = copy.deepcopy(job)
        stale = copy.deepcopy(job)
        stale.unschedule()

        other = copy.deepcopy(job)
        other.unschedule()
        repository.save(other)
        other.assign_to(node_id)
        repository.save(other)

        assert repository.save_if_unchanged(stale, expected) is False
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.status == JobStatus.SCHEDULED
        assert fetched.assigned_node_id == node_id

    def test_refuses_a_write_over_a_newer_version_alone(
        self,
        repository,
    ) -> None:
        # ADR 0132: another writer stored the job again with nothing
        # changed. Only the version moved, and the stale write is refused.
        job = make_job()
        job.queue()
        repository.save(job)
        expected = copy.deepcopy(job)
        stale = copy.deepcopy(job)
        stale.cancel()
        repository.save(copy.deepcopy(job))

        assert repository.save_if_unchanged(stale, expected) is False
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.status == JobStatus.QUEUED

    def test_save_writes_version_zero_then_one_more_each_time(
        self,
        repository,
    ) -> None:
        # ADR 0132: a new job is stored at version 0, and every later save
        # stores one more and sets it on the job.
        job = make_job()
        job.queue()
        repository.save(job)
        assert job.version == 0

        repository.save(job)

        assert job.version == 1
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.version == 1

    def test_a_landed_write_sets_the_next_version_on_the_job(
        self,
        repository,
    ) -> None:
        # ADR 0132: a caller goes on from the job it wrote, so a landed write
        # sets the stored version on that job.
        job = make_job()
        job.queue()
        repository.save(job)
        expected = copy.deepcopy(job)
        candidate = copy.deepcopy(job)
        candidate.cancel()

        assert repository.save_if_unchanged(candidate, expected) is True

        assert candidate.version == expected.version + 1
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.version == candidate.version

    def test_a_refused_write_changes_no_version(
        self,
        repository,
        node_id: NodeId,
    ) -> None:
        # ADR 0132: a refused write leaves the stored version and the
        # writer's job as they were.
        job = make_job()
        job.queue()
        repository.save(job)
        expected = copy.deepcopy(job)
        stale = copy.deepcopy(job)
        stale.cancel()
        moved = copy.deepcopy(job)
        moved.assign_to(node_id)
        repository.save(moved)

        assert repository.save_if_unchanged(stale, expected) is False

        assert stale.version == expected.version
        fetched = repository.get_by_id(job.id, DEFAULT_TENANT_ID)
        assert fetched is not None
        assert fetched.version == 1
