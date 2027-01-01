from __future__ import annotations

import copy
from collections.abc import Callable
from uuid import UUID

from app.domain.entities.job import Job
from app.domain.entities.node import Node
from app.domain.entities.worker import Worker
from app.domain.enums.job_status import JobStatus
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

    A job holds its node's capacity while assigned_node_id is set and it
    is SCHEDULED, RUNNING or CANCELLING, or CANCELLED with no cancel
    request (see Job.release_node). This clears the node with a fenced
    write and returns the capacity only if that
    write lands. A job that no longer holds node_id returns nothing, and a
    refused write means another writer cleared the node first or changed
    the job since it was read, so this returns nothing either.

    The write comes before the release. A crash between the two leaves the
    capacity allocated, which under-reports free capacity instead of
    over-reporting it, the safe direction (ADR 0092).

    A job that went through CANCELLING holds no capacity even when its node
    is still set: the outcome that confirmed the cancel credited the node,
    and a reclaim of a CANCELLING job clears the node itself. So such a job
    returns nothing here.

    Returns True when this call returned the capacity.
    """
    if job.assigned_node_id != node_id:
        return False

    if job.cancellation_requested_at is not None:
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


def unschedule_job(
    job: Job,
    node_id: NodeId,
    *,
    job_repository: JobRepository,
    node_repository: NodeRepository,
) -> Job | None:
    """
    Return a SCHEDULED job that no worker took to the queue, and give its
    node's capacity back (ADR 0130, ADR 0131).

    The scheduler calls this when no idle worker took the job, and the
    orphan sweep calls it for a SCHEDULED job that no lease and no worker
    hold, so both leave a job the same way. The job never ran, so no retry
    is used.

    The unschedule is applied to a copy of job, the state the caller read,
    and written with save_if_unchanged. When it lands, the write cleared the
    job's node, so the caller owns the capacity and it is released here.
    When it is refused, the job was changed first. A CANCELLED job returns
    its capacity through the capacity token, once. Anything else is left as
    stored.

    Returns the job as written, or None when the unschedule did not land.
    """
    expected = copy.deepcopy(job)
    candidate = copy.deepcopy(job)

    try:
        candidate.unschedule()
    except InvalidJobTransition:
        written = False
    else:
        written = job_repository.save_if_unchanged(candidate, expected)

    if written:
        node_repository.release(node_id, job.tenant_id, job.resources)
        return candidate

    changed = job_repository.get_by_id(job.id, job.tenant_id)

    if changed is not None and changed.is_cancelled():
        release_held_capacity(
            changed,
            node_id,
            job_repository=job_repository,
            node_repository=node_repository,
        )

    return None


# Within one assignment a job's status only moves forward, in this order.
# Recovery finishes a reclaim only while the job keeps moving along it.
_ASSIGNMENT_ORDER = {
    JobStatus.SCHEDULED: 0,
    JobStatus.RUNNING: 1,
    JobStatus.CANCELLING: 2,
}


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
    Reclaim a job abandoned by infrastructure failure: delete its lease,
    write the reclaimed job, then release its node's allocated resources.

    This sequence was reimplemented by hand three times
    (RecoverExpiredLeaseService, RecoverOfflineNodeService,
    CreateWorkerService) and shipped with a real bug in each. It lives
    here so the next recovery path does not rediscover it.

    Ordering matters and is deliberately not configurable:

    1. The lease is deleted first, before the job is touched. This closes
       the window where a worker's renewal could renew a lease that
       reconciliation already decided to reclaim (see
       RecoverExpiredLeaseService).
    2. The reclaimed job is written with save_if_unchanged, over the job
       recovery read, from a copy (ADR 0130). Job.reclaim never changes
       the caller's job before the write, which in the in-memory
       repository is the stored job.
    3. The node's resources are released last, and only after the write
       lands. A crash between the two leaves capacity allocated, which
       under-reports free capacity, the safe direction (ADR 0092).

    When the write is refused, another writer changed the job since
    recovery read it, and the job is read again:

    - A CANCELLED job returns its capacity through the capacity token,
      at most once, and False is returned.
    - A job that is still the assignment recovery took is reclaimed from
      the state just read. It is the same assignment when the retry count
      and the node are unchanged, no lease exists (recovery deleted the
      assignment's lease, so any lease is a new assignment's), and the
      status moved forward from SCHEDULED to RUNNING to CANCELLING. The
      status can only move forward, so this writes at most three times.
      It finishes a cancel that landed on a running job, which no other
      recovery path reaches once the lease and the worker are gone.
    - Anything else, a finished job, a job another recovery reclaimed
      first, or a new assignment, is left as stored, and False is
      returned. Its capacity is its own writer's.

    A job that cannot be reclaimed when first read returns False and is
    not credited, because a finished job released its capacity when its
    outcome was reported. A CANCELLED job is the exception: its capacity
    goes back through the capacity token.

    The lease is deleted in the job's tenant. A lease carries the tenant
    of its job (ADR 0075), so no other tenant's lease can be touched.

    node is passed in already resolved, since how to find it differs per
    caller. Pass None if there is nothing to release; this function then
    skips that step.

    Returns True when this call wrote the reclaimed job. The caller's job
    then holds the job as written, so the caller can tell a finished
    cancel (CANCELLED) from a reclaim (QUEUED or FAILED). False means
    there is nothing further for the caller to persist for this job. The
    lease is already deleted either way.

    Does not touch the worker or record any event; both remain the
    caller's responsibility.

    lease_already_deleted: pass True when the caller already deleted the
    lease itself, conditionally, via LeaseRepository.delete_if_expired,
    and confirmed it removed a row. See RecoverExpiredLeaseService.
    """
    if not lease_already_deleted:
        lease_repository.delete(
            job.id,
            job.tenant_id,
        )

    first = copy.deepcopy(job)
    current = job

    while True:
        expected = copy.deepcopy(current)
        candidate = copy.deepcopy(current)

        try:
            candidate.reclaim()
        except InvalidJobTransition:
            if current.is_cancelled() and node is not None:
                # The capacity goes back only if this call claims it, by
                # clearing the job's node in a fenced write (ADR 0130).
                release_held_capacity(
                    current,
                    node.id,
                    job_repository=job_repository,
                    node_repository=node_repository,
                )

            return False

        if job_repository.save_if_unchanged(candidate, expected):
            break

        stored = job_repository.get_by_id(job.id, job.tenant_id)

        if stored is None:
            return False

        if not stored.is_cancelled() and not _same_assignment(
            first,
            expected,
            stored,
            lease_repository,
        ):
            return False

        current = stored

    _adopt(job, candidate)

    if node is not None:
        node_repository.release(
            node.id,
            node.tenant_id,
            candidate.resources,
        )

    return True


def _same_assignment(
    first: Job,
    previous: Job,
    stored: Job,
    lease_repository: LeaseRepository,
) -> bool:
    """
    Whether stored is still the assignment recovery took when it read
    first, after a refused write over previous (ADR 0130).
    """
    if stored.retry_count != first.retry_count:
        return False

    if stored.assigned_node_id != first.assigned_node_id:
        return False

    if not _moved_forward(previous, stored):
        return False

    # Recovery deleted the assignment's lease, so a lease that exists now
    # belongs to a new assignment.
    return lease_repository.get_by_job_id(stored.id, stored.tenant_id) is None


def _moved_forward(
    previous: Job,
    stored: Job,
) -> bool:
    before = _ASSIGNMENT_ORDER.get(previous.status)
    after = _ASSIGNMENT_ORDER.get(stored.status)

    return before is not None and after is not None and after > before


def _adopt(
    target: Job,
    source: Job,
) -> None:
    """
    Copy the job as written onto the caller's job, so the caller reads
    the outcome of the reclaim from it.
    """
    if target is source:
        return

    for slot in Job.__slots__:
        setattr(target, slot, copy.deepcopy(getattr(source, slot)))


def store_outcome(
    held: Job,
    outcome: Callable[[Job], None],
    *,
    job_repository: JobRepository,
) -> Job | None:
    """
    Write a job's outcome over the job as stored, only while it is still
    the assignment that ran (ADR 0130).

    held is the job the worker ran, and outcome applies the finish to a
    job: complete, fail or confirm_cancelled. The job is read fresh, so a
    worker's own copy, which may carry a cancel request it stamped itself,
    never decides what is written.

    - The job must still have the retry count it ran with. Every new
      assignment after a running job comes through a reclaim or a retry,
      and both move the retry count, so a later assignment is never
      finished by this outcome.
    - The outcome is applied to a copy and written with save_if_unchanged.
      An outcome the job as stored cannot take, such as finishing a job
      recovery already failed, is not written: nothing overwrites a
      terminal job.
    - When the write is refused, the job is read again. ADR 0029 lets a
      finished job overwrite CANCELLING, so if the job moved from RUNNING
      to CANCELLING, the outcome is written once more over the CANCELLING
      job, which keeps the cancel request. Any other change ends it. Only
      that one move earns a second write, so there are at most two.

    Returns the job as written, or None when the outcome was not stored.
    The caller credits the node only when it gets a job back, so the
    outcome and recovery never both credit it.
    """
    previous: Job | None = None

    while True:
        current = job_repository.get_by_id(held.id, held.tenant_id)

        if current is None or current.retry_count != held.retry_count:
            return None

        if previous is not None and not (
            previous.is_running() and current.is_cancelling()
        ):
            return None

        seen = copy.deepcopy(current)
        finished = copy.deepcopy(current)

        try:
            outcome(finished)
        except InvalidJobTransition:
            return None

        if job_repository.save_if_unchanged(finished, seen):
            return finished

        previous = seen
