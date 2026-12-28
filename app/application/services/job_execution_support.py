from __future__ import annotations

import copy
from uuid import UUID

from app.domain.entities.job import Job
from app.domain.entities.node import Node
from app.domain.entities.worker import Worker
from app.domain.exceptions.invalid_job_transition import (
    InvalidJobTransition,
)
from app.domain.repositories.job_repository import JobRepository
from app.domain.repositories.lease_repository import (
    LeaseRepository,
)
from app.domain.repositories.node_repository import (
    NodeRepository,
)
from app.domain.repositories.worker_repository import (
    WorkerRepository,
)
from app.domain.value_objects.node_id import NodeId


def start_held_job(
    worker: Worker,
    job_repository: JobRepository,
) -> Job | None:
    """
    Start the job a worker holds, writing RUNNING only over the SCHEDULED
    job the worker read (ADR 0130).

    The jobs row must say RUNNING for the whole real execution, or a
    concurrent cancel reads a stale SCHEDULED row (ADR 0033). Every path
    that starts a job goes through here, so none of them writes RUNNING
    over a job cancelled since it was read.

    Worker.start would change the job in place, and in the in-memory
    repository that object is the stored job, so the change would show
    before any write. The start is applied to a copy and stored with
    save_if_unchanged. On success the worker is handed the job as stored
    and that job is returned. When the job the worker holds can no longer
    start, or the write is refused, nothing is written, the worker is
    unchanged, and None is returned.
    """
    job = worker.running_job

    if job is None:
        raise ValueError(
            "No assigned job."
        )

    expected = copy.deepcopy(job)
    candidate = copy.deepcopy(job)

    try:
        candidate.start()
    except InvalidJobTransition:
        return None

    if not job_repository.save_if_unchanged(candidate, expected):
        return None

    stored = job_repository.get_by_id(job.id, job.tenant_id)
    worker.running_job = stored if stored is not None else candidate

    return worker.running_job


def give_up_cancelled_assignment(
    worker: Worker,
    job: Job,
    lease_id: UUID,
    *,
    lease_repository: LeaseRepository,
    worker_repository: WorkerRepository,
    job_repository: JobRepository,
    node_repository: NodeRepository,
) -> bool:
    """
    Give up a worker's assignment to a job that was cancelled before it
    started (ADR 0130), in this order:

    1. The worker's own lease is deleted by id. That delete is the claim
       on the cleanup. When it removes nothing, recovery took the lease
       first and owns the cleanup, so nothing else is done here
       (ADR 0034).
    2. The worker goes IDLE with no job. The lease is already gone, so a
       new assignment to this worker cannot collide with it.
    3. The node capacity goes back through the capacity token, once.

    job must be CANCELLED. Returns True when this call gave up the
    assignment.
    """
    if not lease_repository.delete_by_id(lease_id, worker.tenant_id):
        return False

    worker.recover()
    worker_repository.save(
        worker,
    )

    release_held_capacity(
        job,
        worker.node.id,
        job_repository=job_repository,
        node_repository=node_repository,
    )

    return True


def release_held_capacity(
    job: Job,
    node_id: NodeId,
    *,
    job_repository: JobRepository,
    node_repository: NodeRepository,
) -> bool:
    """
    Return the capacity a CANCELLED job holds on node_id, exactly once
    (ADR 0130).

    The job holds its node's capacity while assigned_node_id is set. This
    clears it with a fenced write and returns the capacity only if that
    write lands. A job that no longer holds node_id returns nothing, and a
    refused write means another writer cleared the node first or changed
    the job since it was read, so this returns nothing either.

    The write comes before the release. A crash between the two leaves the
    capacity allocated, which under-reports free capacity instead of
    over-reporting it, the safe direction (ADR 0092).

    Returns True when this call returned the capacity.
    """
    if job.assigned_node_id != node_id:
        return False

    expected = copy.deepcopy(job)
    candidate = copy.deepcopy(job)
    candidate.release_node()

    if not job_repository.save_if_unchanged(candidate, expected):
        return False

    node_repository.release(
        node_id,
        job.tenant_id,
        job.resources,
    )

    return True


def reclaim_job(
    job: Job,
    node: Node | None,
    *,
    lease_repository: LeaseRepository,
    node_repository: NodeRepository,
    job_repository: JobRepository,
    lease_already_deleted: bool = False,
) -> bool:
    """
    Reclaim a job abandoned by infrastructure failure: delete
    its lease, release its node's allocated resources, and
    transition the job itself via Job.reclaim().

    This exact three-step sequence, in this exact order, has
    now been independently reimplemented by hand three times
    (RecoverExpiredLeaseService, RecoverOfflineNodeService,
    CreateWorkerService) and shipped with a real bug in each
    of those three. The goal of naming it here, the same
    reasoning as start_held_job above, is that the next
    recovery path this codebase grows does not get a chance to
    rediscover it a fourth time.

    Ordering matters and is deliberately not configurable:

    1. The lease is deleted first, before the job is touched.
       This closes the window where a worker's background
       renewal thread could successfully renew a lease that
       reconciliation has already decided to reclaim -- see
       RecoverExpiredLeaseService's original docstring for the
       full race this prevents.
    2. Job.reclaim() runs next, and the job is saved only if
       reclaim() succeeds. A job that can no longer be reclaimed
       returns False here and is not credited to the node,
       because a job that already finished released its
       capacity when its outcome was reported, and crediting
       it again would make the node report capacity it does
       not have. A CANCELLED job is the exception: cancelling
       a job that has not started never releases its capacity,
       so it is released here, once.
    3. The node's resources are released and the node is saved
       last. The node is passed in already resolved, so
       Job.reclaim() clearing job.assigned_node_id does not
       affect it. A crash between the job save and the node save
       leaves capacity allocated, which under-reports free
       capacity instead of over-reporting it, the safe direction.

    The lease is deleted in the job's tenant. A lease carries the
    tenant of its job (ADR 0075), so no other tenant's lease can
    be touched.

    node is passed in already resolved, not looked up here,
    since how to find it genuinely differs per caller: some
    already hold it (Worker.node), others must look it up via
    job.assigned_node_id. Pass None if there is nothing to
    release, or if the caller has already determined the node
    no longer exists; this function will simply skip that step.

    Returns True if the job was successfully reclaimed, False
    if the job was no longer in a reclaimable state
    (Job.reclaim() raised InvalidJobTransition). The lease is
    already deleted either way; a False return means there is
    nothing further for the caller to persist for this job,
    not that anything failed. Callers that want to log or
    record an event only on success should check the return
    value.

    Does not touch the worker or record any event; both
    remain the caller's responsibility, since what "recovering
    the worker" or "which event to record" means differs by
    caller (for example, RecoverExpiredLeaseService records
    JobCancelled instead of JobReclaimed for a job that was
    already CANCELLING).

    lease_already_deleted: pass True when the caller has
    already deleted the lease itself, conditionally, via
    LeaseRepository.delete_if_expired -- and confirmed it
    actually removed a row. This exists so a caller whose
    reclaim decision depends on the lease still being expired
    at delete time (not just at an earlier snapshot read) can
    perform that fenced check before calling this function,
    rather than this function deleting unconditionally and
    silently reclaiming a job whose lease was legitimately
    renewed in between. See RecoverExpiredLeaseService.
    """
    if not lease_already_deleted:
        lease_repository.delete(
            job.id,
            job.tenant_id,
        )

    try:
        job.reclaim()
    except InvalidJobTransition:
        if job.is_cancelled() and node is not None:
            # The capacity goes back only if this call claims it, by
            # clearing the job's node in a fenced write (ADR 0130).
            release_held_capacity(
                job,
                node.id,
                job_repository=job_repository,
                node_repository=node_repository,
            )

        return False

    job_repository.save(
        job,
    )

    if node is not None:
        node_repository.release(
            node.id,
            node.tenant_id,
            job.resources,
        )

    return True
