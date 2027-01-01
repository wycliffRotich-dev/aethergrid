# ADR 0118: Replace the Limits Block With the Checks at the Lease

## Status

Accepted. Built in #621 (372e988) and released in v0.9.0. ADR 0124
amends its decision 2. Written before the change. It amends ADR 0115,
decision 6,
the part that has the page carry a block of its own about what it
leaves out. Related: ADR 0106, ADR 0108, ADR 0113, ADR 0115.

## Context

The page is a record of one run. Each of its panels can be checked
against the record or against the code. A block about what the page
leaves out can be checked against neither, and it uses the room of a
panel that can.

## Decision

1. The block of ADR 0115, decision 6, is replaced by a panel titled
   Checked at the lease, the wording of ADR 0106, item 10.
2. The panel states only what the code shows, read for this ADR.
   RenewLeaseService.execute and ReleaseLeaseService.execute each take
   the lease id the caller expects and read the lease on record for
   the worker. With none, the call is refused as
   LeaseRefusalReason.NO_ACTIVE_LEASE. With a lease of another id, it
   is refused as LeaseRefusalReason.LEASE_NOT_CURRENT.
3. The panel makes no claim of safety, delivery, ordering or scale,
   and it holds no link. It names where to check, ADR 0113 and the
   route GET /public/run, as plain text.
4. The copy deck loses the keys of the old block. The test that pinned
   its title now pins the new one.
5. The panels that ADR 0106, items 5, 6 and 7, describe stay unbuilt
   and are not drawn.
6. The summary under the headline no longer names the database of the
   run. It calls the run one recorded run of the lease scenario
   through the API (ADR 0113).

## Consequences

The page has one panel fewer about itself and one more about the lease.
Its text is a copy line, so the copy deck test covers it.

Not claimed: safe to expose.

## Progress

2026-12-12. Written before the change.

2026-12-12. The change is built, tests first. The page has the headline,
the run on one clock, the refusal as stored, the cluster and the job,
the event record and the panel Checked at the lease. The geometry of the
timeline and the view of the run are pure functions of the snapshot,
each with its own tests. Each rule of the view, of the geometry and of
the panel was shown able to fail on a changed copy of the code. The
panels that ADR 0106, items 5, 6 and 7, describe are not drawn.

Not claimed: safe to expose.

2027-01-01. Status changed to Accepted. The page was built in #621 (372e988), and ADR 0124 later amended
decision 2. The change is in
v0.9.0, released on 2027-01-01 at 93f63f9.
