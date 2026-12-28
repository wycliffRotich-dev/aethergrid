from __future__ import annotations

import copy
from collections.abc import Callable

from app.application.services.assign_worker_service import (
    AssignWorkerService,
)
from app.application.services.job_execution_support import (
    release_held_capacity,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.domain.entities.job import Job
from app.domain.enums.job_status import JobStatus
from app.domain.exceptions.invalid_job_transition import (
    InvalidJobTransition,
)
from app.domain.exceptions.no_available_node_error import (
    NoAvailableNodeError,
)
from app.domain.repositories.job_repository import (
    JobRepository,
)
from app.domain.repositories.node_repository import (
    NodeRepository,
)
from app.domain.services.scheduler import Scheduler


class SchedulerLoopService:
    """
    Application service responsible for scheduling queued jobs
    onto healthy nodes and assigning workers.
    """

    def __init__(
        self,
        job_repository: JobRepository,
        node_repository: NodeRepository,
        scheduler: Scheduler,
        assign_worker_service: AssignWorkerService | None = None,
        record_job_events_service: RecordJobEventsService | None = None,
    ) -> None:
        self._job_repository = job_repository
        self._node_repository = node_repository
        self._scheduler = scheduler
        self._assign_worker_service = assign_worker_service
        self._record_job_events_service = record_job_events_service

    def execute(
        self,
    ) -> None:
        """
        Schedule queued jobs in priority order.

        The queue is read once, at the top of the tick, so a job can be
        cancelled while the tick runs. Every job write is fenced by the
        state the tick read (ADR 0128), so the scheduler never writes
        over a cancel, and a job it does not schedule keeps no node
        capacity (ADR 0130).
        """
        nodes = self._node_repository.list_available_across_tenants()

        queued_jobs = sorted(
            (
                job
                for job in self._job_repository.list_across_tenants()
                if job.status == JobStatus.QUEUED
            ),
            key=lambda job: job.priority,
            reverse=True,
        )

        for queued in queued_jobs:
            job = queued

            while True:
                node = self._scheduler.select_node(
                    job,
                    nodes,
                )

                if node is None:
                    break

                allocated = self._node_repository.allocate(
                    node.id,
                    node.tenant_id,
                    job.resources,
                )

                if not allocated:
                    # The node's available capacity changed after the
                    # snapshot above was read (another writer allocated),
                    # so it cannot host this job now. Drop it for the
                    # rest of this tick and let the Scheduler choose
                    # again from the nodes that are left, as for a node
                    # with no idle worker below (ADR 0105, ADR 0127).
                    # Each pass removes one node, so the loop ends.
                    nodes = [
                        candidate
                        for candidate in nodes
                        if candidate.id != node.id
                    ]
                    continue

                # Refresh this node in the snapshot so later jobs in this
                # tick see its remaining capacity. Postgres and SQLite
                # rebuild nodes on every read, so the snapshot is stale
                # here, and a later job would otherwise be matched to a
                # node this one just filled (ADR 0105).
                refreshed = self._node_repository.get_by_id(
                    node.id,
                    node.tenant_id,
                )

                if refreshed is not None:
                    for index, candidate in enumerate(nodes):
                        if candidate.id == node.id:
                            nodes[index] = refreshed
                            break

                written = self._write(job, Job.assign_to, node.id)

                if written is None:
                    # Another writer changed the job after the queue was
                    # read, for example a cancel. It stays as stored, and
                    # the capacity allocated above goes back: the job was
                    # never stored on this node, so nothing else would
                    # return it (ADR 0130).
                    self._node_repository.release(
                        node.id,
                        node.tenant_id,
                        job.resources,
                    )
                    break

                if self._record_job_events_service is not None:
                    self._record_job_events_service.record_for_job(
                        written,
                        event_type="JobScheduled",
                    )

                # Carry on from the job as stored, not this tick's copy.
                # The in-memory repository keeps one object per job, and
                # a worker must hold that object. A job that is no longer
                # SCHEDULED was changed right after the write, for
                # example cancelled. It gets no worker, and a cancelled
                # job's capacity goes back through its node, which only
                # one writer can clear (ADR 0130).
                current = self._job_repository.get_by_id(
                    written.id,
                    written.tenant_id,
                )

                if current is None or current.status != JobStatus.SCHEDULED:
                    if current is None:
                        self._node_repository.release(
                            node.id,
                            node.tenant_id,
                            job.resources,
                        )
                    elif current.is_cancelled():
                        release_held_capacity(
                            current,
                            node.id,
                            job_repository=self._job_repository,
                            node_repository=self._node_repository,
                        )
                    break

                job = current

                if self._assign_worker_service is None:
                    break

                try:
                    self._assign_worker_service.execute(
                        job,
                    )
                    break
                except NoAvailableNodeError:
                    # The node had capacity, but no idle worker was
                    # registered on it yet (e.g. an agent hadn't
                    # finished starting up). The job was already
                    # saved as SCHEDULED above, which permanently
                    # removes it from this method's own QUEUED
                    # filter -- without this, it would never be
                    # revisited by any future tick, even once a
                    # worker does become available. Undo the
                    # scheduling decision and give the node's
                    # capacity back so the job is retried on the
                    # very next tick instead of being stranded.
                    unscheduled = self._write(job, Job.unschedule)

                    if unscheduled is None:
                        # The job was changed after it was scheduled,
                        # for example cancelled. It stays as stored, and
                        # a cancelled job's capacity goes back through
                        # its node, which only one writer can clear
                        # (ADR 0130).
                        changed = self._job_repository.get_by_id(
                            job.id,
                            job.tenant_id,
                        )

                        if changed is not None and changed.is_cancelled():
                            release_held_capacity(
                                changed,
                                node.id,
                                job_repository=self._job_repository,
                                node_repository=self._node_repository,
                            )
                        break

                    # The unschedule write cleared the job's node, so this
                    # tick owns the capacity and returns it.
                    self._node_repository.release(
                        node.id,
                        node.tenant_id,
                        job.resources,
                    )

                    job = unscheduled

                    if self._record_job_events_service is not None:
                        self._record_job_events_service.record_for_job(
                            job,
                            event_type="JobUnscheduled",
                        )

                    # A node has one worker (ADR 0030), and best fit
                    # (ADR 0043) prefers the node with the least room
                    # left, which is often the node whose worker is
                    # busy. If the loop gave up here, the job would
                    # go back to that same node on every tick while
                    # another node sat idle. The node has no idle
                    # worker for the rest of this tick, so remove it
                    # and let the Scheduler choose again from the
                    # nodes that are left (ADR 0018). Each pass
                    # removes one node, so the loop ends.
                    nodes = [
                        candidate
                        for candidate in nodes
                        if candidate.id != node.id
                    ]

    def _write(
        self,
        job: Job,
        change: Callable[..., None],
        *args: object,
    ) -> Job | None:
        """
        Apply change to a copy of job and store the copy only if the
        stored job still matches job, the state this tick read (ADR
        0128). Returns the copy as written, or None when another writer
        changed the job first, so the caller leaves it alone (ADR 0130).
        """
        expected = copy.deepcopy(job)
        candidate = copy.deepcopy(job)

        try:
            change(candidate, *args)
        except InvalidJobTransition:
            # The in-memory repository hands back the stored object, so
            # a cancel can already show on job itself.
            return None

        if not self._job_repository.save_if_unchanged(candidate, expected):
            return None

        return candidate
