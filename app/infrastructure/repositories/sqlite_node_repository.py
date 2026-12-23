from __future__ import annotations

import builtins
import json
import sqlite3
from datetime import datetime
from uuid import UUID

from app.domain.entities.node import Node
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.exceptions.node_tenant_conflict_error import (
    NodeTenantConflictError,
)
from app.domain.repositories.node_repository import (
    NodeRepository,
)
from app.domain.value_objects.node_id import NodeId
from app.domain.value_objects.resource_requirements import (
    ResourceRequirements,
)
from app.domain.value_objects.tenant_id import TenantId
from app.infrastructure.repositories.sqlite_connection import (
    SerializedConnection,
)

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    capacity_cpu_cores INTEGER NOT NULL,
    capacity_memory_mib INTEGER NOT NULL,
    capacity_vram_mib INTEGER NOT NULL,
    available_cpu_cores INTEGER NOT NULL,
    available_memory_mib INTEGER NOT NULL,
    available_vram_mib INTEGER NOT NULL,
    labels TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    draining INTEGER NOT NULL,
    tenant_id TEXT NOT NULL
);
"""


class SqliteNodeRepository(NodeRepository):
    """
    SQLite-backed implementation of the node repository.

    Reconstructs Node entities from persisted rows. The stored
    available capacity is passed to the constructor, so the
    node's invariants are checked on every load.
    """

    def __init__(
        self,
        connection: SerializedConnection,
    ) -> None:
        self._connection = connection
        self._connection.execute(_CREATE_TABLE_SQL)
        self._upgrade_tenant_column()
        self._connection.commit()

    def _upgrade_tenant_column(self) -> None:
        """
        Bring a nodes table that predates tenancy up to date
        (ADR 0064).

        SQLite only accepts NOT NULL on an added column that has a
        default, and a default would let an insert that forgets the
        tenant land in the default tenant. So an upgraded file keeps
        a nullable column, while a fresh one is NOT NULL. The
        repository always writes the tenant, and ADR 0064 point 7
        makes no database-constraint claim for SQLite. The backfill
        runs on every start and is idempotent, so a crash between
        the two statements is repaired by the next start.
        """
        columns = {
            row["name"]
            for row in self._connection.execute(
                "PRAGMA table_info(nodes)",
            )
        }

        if "tenant_id" not in columns:
            self._connection.execute(
                "ALTER TABLE nodes ADD COLUMN tenant_id TEXT",
            )

        self._connection.execute(
            "UPDATE nodes SET tenant_id = ? WHERE tenant_id IS NULL",
            (str(DEFAULT_TENANT_ID),),
        )

    def save(
        self,
        node: Node,
    ) -> None:
        cursor = self._connection.execute(
            """
            INSERT INTO nodes (
                id,
                name,
                capacity_cpu_cores,
                capacity_memory_mib,
                capacity_vram_mib,
                available_cpu_cores,
                available_memory_mib,
                available_vram_mib,
                labels,
                last_seen_at,
                draining,
                tenant_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                capacity_cpu_cores = excluded.capacity_cpu_cores,
                capacity_memory_mib = excluded.capacity_memory_mib,
                capacity_vram_mib = excluded.capacity_vram_mib,
                available_cpu_cores = excluded.available_cpu_cores,
                available_memory_mib = excluded.available_memory_mib,
                available_vram_mib = excluded.available_vram_mib,
                labels = excluded.labels,
                last_seen_at = excluded.last_seen_at,
                draining = excluded.draining
            WHERE nodes.tenant_id = excluded.tenant_id
            """,
            (
                str(node.id),
                node.name,
                node.capacity.cpu_cores,
                node.capacity.memory_mib,
                node.capacity.vram_mib,
                node.available.cpu_cores,
                node.available.memory_mib,
                node.available.vram_mib,
                json.dumps(node.labels),
                node.last_seen_at.isoformat(),
                int(node.draining),
                str(node.tenant_id),
            ),
        )

        if cursor.rowcount == 0:
            raise NodeTenantConflictError(
                f"node {node.id} belongs to another tenant"
            )

        self._connection.commit()

    def list(
        self,
        tenant_id: TenantId,
    ) -> list[Node]:
        rows = self._connection.execute(
            "SELECT * FROM nodes WHERE tenant_id = ?",
            (str(tenant_id),),
        ).fetchall()

        return [self._row_to_node(row) for row in rows]

    def get_by_id(
        self,
        node_id: NodeId,
        tenant_id: TenantId,
    ) -> Node | None:
        row = self._connection.execute(
            "SELECT * FROM nodes WHERE id = ? AND tenant_id = ?",
            (str(node_id), str(tenant_id)),
        ).fetchone()

        if row is None:
            return None

        return self._row_to_node(row)

    def delete(
        self,
        node_id: NodeId,
        tenant_id: TenantId,
    ) -> None:
        self._connection.execute(
            "DELETE FROM nodes WHERE id = ? AND tenant_id = ?",
            (str(node_id), str(tenant_id)),
        )
        self._connection.commit()

    def get_by_id_across_tenants(
        self,
        node_id: NodeId,
    ) -> Node | None:
        row = self._connection.execute(
            "SELECT * FROM nodes WHERE id = ?",
            (str(node_id),),
        ).fetchone()

        if row is None:
            return None

        return self._row_to_node(row)

    def list_across_tenants(
        self,
    ) -> builtins.list[Node]:
        rows = self._connection.execute(
            "SELECT * FROM nodes",
        ).fetchall()

        return [self._row_to_node(row) for row in rows]

    def list_available_across_tenants(
        self,
    ) -> builtins.list[Node]:
        return [
            node
            for node in self.list_across_tenants()
            if node.is_alive() and not node.is_draining()
        ]

    def record_heartbeat(
        self,
        node_id: NodeId,
        tenant_id: TenantId,
        seen_at: datetime,
    ) -> bool:
        cursor = self._connection.execute(
            "UPDATE nodes SET last_seen_at = ? "
            "WHERE id = ? AND tenant_id = ?",
            (seen_at.isoformat(), str(node_id), str(tenant_id)),
        )
        self._connection.commit()

        return cursor.rowcount > 0

    def allocate(
        self,
        node_id: NodeId,
        tenant_id: TenantId,
        requirements: ResourceRequirements,
    ) -> bool:
        cursor = self._connection.execute(
            """
            UPDATE nodes
            SET available_cpu_cores = available_cpu_cores - ?,
                available_memory_mib = available_memory_mib - ?,
                available_vram_mib = available_vram_mib - ?
            WHERE id = ? AND tenant_id = ?
              AND available_cpu_cores >= ?
              AND available_memory_mib >= ?
              AND available_vram_mib >= ?
            """,
            (
                requirements.cpu_cores,
                requirements.memory_mib,
                requirements.vram_mib,
                str(node_id),
                str(tenant_id),
                requirements.cpu_cores,
                requirements.memory_mib,
                requirements.vram_mib,
            ),
        )
        self._connection.commit()

        return cursor.rowcount > 0

    def release(
        self,
        node_id: NodeId,
        tenant_id: TenantId,
        requirements: ResourceRequirements,
    ) -> bool:
        cursor = self._connection.execute(
            """
            UPDATE nodes
            SET available_cpu_cores = MIN(available_cpu_cores + ?, capacity_cpu_cores),
                available_memory_mib = MIN(available_memory_mib + ?, capacity_memory_mib),
                available_vram_mib = MIN(available_vram_mib + ?, capacity_vram_mib)
            WHERE id = ? AND tenant_id = ?
            """,
            (
                requirements.cpu_cores,
                requirements.memory_mib,
                requirements.vram_mib,
                str(node_id),
                str(tenant_id),
            ),
        )
        self._connection.commit()

        return cursor.rowcount > 0

    def _row_to_node(
        self,
        row: sqlite3.Row,
    ) -> Node:
        return Node(
            id=NodeId(value=UUID(row["id"])),
            capacity=ResourceRequirements(
                cpu_cores=row["capacity_cpu_cores"],
                memory_mib=row["capacity_memory_mib"],
                vram_mib=row["capacity_vram_mib"],
            ),
            tenant_id=TenantId(row["tenant_id"]),
            name=row["name"],
            labels=json.loads(row["labels"]),
            last_seen_at=datetime.fromisoformat(
                row["last_seen_at"],
            ),
            draining=bool(row["draining"]),
            available=ResourceRequirements(
                cpu_cores=row["available_cpu_cores"],
                memory_mib=row["available_memory_mib"],
                vram_mib=row["available_vram_mib"],
            ),
        )
