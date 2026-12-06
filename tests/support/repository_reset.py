from __future__ import annotations

import os
from typing import Any


def empty_repositories() -> None:
    """
    Empty the stores that the tests of tests/presentation share.

    dependencies.py builds its repositories once, at import, so state
    would leak from one test into the next. The fixture in
    tests/presentation/conftest.py calls this before and after each
    test, and a test calls it directly to show that it empties what
    it owns. The repositories are typed Any because each backend is
    reached through members that only its own class has: a pool, a
    connection, clear.
    """
    from app.presentation import dependencies

    job_repository: Any = dependencies._job_repository
    node_repository: Any = dependencies._node_repository
    worker_repository: Any = dependencies._worker_repository
    event_repository: Any = dependencies._event_repository
    backend = os.getenv("NEUROMESH_STORAGE_BACKEND", "memory").lower()

    if backend == "postgres":
        with job_repository._pool.connection() as conn:
            # DELETE in one statement, not TRUNCATE. TRUNCATE ... CASCADE
            # took about half a second per call and ran twice per
            # test. Every table it cleared is cleared here too, plus
            # events, which references jobs.
            conn.execute(
                "WITH e AS (DELETE FROM events), "
                "l AS (DELETE FROM leases), "
                "w AS (DELETE FROM workers), "
                "j AS (DELETE FROM jobs) "
                "DELETE FROM nodes"
            )
    elif backend == "sqlite":
        # No foreign keys join these tables, so the order is free.
        connection = job_repository._connection
        connection.execute("DELETE FROM events")
        connection.execute("DELETE FROM jobs")
        connection.execute("DELETE FROM nodes")
        connection.commit()
        worker_repository.clear()
    else:
        job_repository.clear()
        node_repository.clear()
        worker_repository.clear()
        # The in-memory event repository has no clear(), and a bulk delete
        # is not worth adding to a class the memory backend ships with.
        event_repository._events.clear()

    if backend != "postgres":
        # On PostgreSQL the foreign keys carry the delete of jobs, nodes and
        # workers through to the leases, reclaims, refusals and scenario runs.
        # Sqlite and memory keep those four in memory, with no key and no
        # clear(), so they are emptied here as the events are.
        lease_state: list[Any] = [
            dependencies._lease_repository._leases,
            dependencies._lease_reclaim_repository._records,
            dependencies._lease_refusal_repository._refusals,
            dependencies._scenario_run_repository._runs,
        ]
        for store in lease_state:
            store.clear()
