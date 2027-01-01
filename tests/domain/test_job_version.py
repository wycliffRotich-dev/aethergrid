"""
ADR 0132: a job's version is its concurrency token. It starts at 0, no
method on Job changes it, and it is not part of the job's value.
"""

from __future__ import annotations

import copy

from app.domain.value_objects.node_id import NodeId
from tests.support.jobs import make_job


def test_a_new_job_is_at_version_zero() -> None:
    assert make_job().version == 0


def test_the_version_is_not_part_of_the_jobs_value() -> None:
    job = make_job()
    other = copy.deepcopy(job)
    other.version = 7

    assert other == job


def test_no_command_changes_the_version() -> None:
    node = NodeId.new()
    job = make_job(max_retries=2)
    job.version = 3

    job.queue()
    job.assign_to(node)
    job.unschedule()
    job.assign_to(node)
    job.start()
    job.fail(exit_code=1)
    job.retry()
    job.assign_to(node)
    job.start()
    job.reclaim()
    job.assign_to(node)
    job.start()
    job.request_cancellation()
    job.confirm_cancelled(exit_code=-15)
    job.release_node()

    assert job.version == 3
