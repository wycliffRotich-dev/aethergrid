from __future__ import annotations

import pytest

from app.domain.enums.job_status import JobStatus
from app.domain.exceptions.invalid_job_transition import (
    InvalidJobTransition,
)
from app.domain.value_objects.node_id import NodeId
from tests.support.jobs import make_job


def test_a_cancelled_job_gives_up_its_node() -> None:
    """
    ADR 0130: clearing a cancelled job's node is how a release of its
    capacity is claimed. The job stays CANCELLED.
    """
    job = make_job()
    job.queue()
    job.assign_to(NodeId.new())
    job.cancel()

    job.release_node()

    assert job.assigned_node_id is None
    assert job.status == JobStatus.CANCELLED


@pytest.mark.parametrize("state", ["scheduled", "running"])
def test_only_a_cancelled_job_gives_up_its_node(state: str) -> None:
    """
    ADR 0130: a job that is still scheduled or running holds its node, and
    this method refuses to clear it.
    """
    node_id = NodeId.new()
    job = make_job()
    job.queue()
    job.assign_to(node_id)
    if state == "running":
        job.start()

    with pytest.raises(InvalidJobTransition):
        job.release_node()

    assert job.assigned_node_id == node_id
