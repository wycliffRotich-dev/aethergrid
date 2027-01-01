from __future__ import annotations

import pytest

from scripts import upgrade_rehearsal
from scripts.upgrade_rehearsal import Snapshot, compare_snapshots

WORKERS = "id,node_id,tenant_id\nw1,n1,t1\nw2,n1,t1\n"
NODES = "id,name\nn1,rehearsal-node\n"


def snapshot(workers: str = WORKERS, nodes: str = NODES) -> Snapshot:
    return {"nodes": nodes, "workers": workers}


def test_identical_snapshots_have_no_differences() -> None:
    assert compare_snapshots(snapshot(), snapshot()) == []


def test_a_changed_cell_is_named_with_both_values() -> None:
    after = snapshot(workers="id,node_id,tenant_id\nw1,n1,t2\nw2,n1,t1\n")

    assert compare_snapshots(snapshot(), after) == [
        "workers w1: tenant_id changed from 't1' to 't2'"
    ]


def test_a_removed_row_and_an_added_row_are_named() -> None:
    after = snapshot(workers="id,node_id,tenant_id\nw2,n1,t1\nw3,n1,t1\n")

    assert compare_snapshots(snapshot(), after) == [
        "workers w1: row removed",
        "workers w3: row added",
    ]


def test_a_column_added_before_an_existing_one_is_named() -> None:
    after = snapshot(
        workers="id,node_id,extra,tenant_id\nw1,n1,x,t1\nw2,n1,x,t1\n"
    )

    assert compare_snapshots(snapshot(), after) == [
        "workers: columns changed from ['id', 'node_id', 'tenant_id'] "
        "to ['id', 'node_id', 'extra', 'tenant_id']"
    ]


def test_a_dropped_column_is_named() -> None:
    after = snapshot(workers="id,node_id\nw1,n1\nw2,n1\n")

    assert compare_snapshots(snapshot(), after) == [
        "workers: columns changed from ['id', 'node_id', 'tenant_id'] "
        "to ['id', 'node_id']"
    ]


VERSIONED = "id,node_id,tenant_id,version\nw1,n1,t1,0\nw2,n1,t1,0\n"


def test_a_column_added_after_the_existing_ones_is_not_a_difference() -> None:
    after = snapshot(workers=VERSIONED)

    assert compare_snapshots(snapshot(), after) == []


def test_a_value_changed_next_to_an_added_column_is_named() -> None:
    after = snapshot(
        workers="id,node_id,tenant_id,version\nw1,n1,t2,0\nw2,n1,t1,0\n"
    )

    assert compare_snapshots(snapshot(), after) == [
        "workers w1: tenant_id changed from 't1' to 't2'"
    ]


def test_a_row_added_next_to_an_added_column_is_named() -> None:
    after = snapshot(workers=VERSIONED + "w3,n1,t1,0\n")

    assert compare_snapshots(snapshot(), after) == ["workers w3: row added"]


def test_an_added_column_with_two_values_is_named() -> None:
    after = snapshot(
        workers="id,node_id,tenant_id,version\nw1,n1,t1,0\nw2,n1,t1,1\n"
    )

    assert compare_snapshots(snapshot(), after) == [
        "workers: the added column version holds 2 values, expected one"
    ]


def test_a_column_added_to_an_empty_table_is_not_a_difference() -> None:
    before = {**snapshot(), "leases": "id,job_id\n"}
    after = {**snapshot(), "leases": "id,job_id,version\n"}

    assert compare_snapshots(before, after) == []


def test_a_table_missing_from_the_after_snapshot_is_named() -> None:
    assert compare_snapshots(snapshot(), {"nodes": NODES}) == [
        "workers: missing from the after snapshot"
    ]


def test_an_empty_table_created_by_the_upgrade_is_not_a_difference() -> None:
    after = {**snapshot(), "public.lease_reclaims": "id,tenant_id\n"}

    assert compare_snapshots(snapshot(), after) == []


def test_a_created_table_with_rows_is_named_with_its_row_count() -> None:
    after = {
        **snapshot(),
        "public.lease_refusals": "id,tenant_id\nr1,t1\n",
        "public.lease_reclaims": "id,tenant_id\nc1,t1\nc2,t1\n",
        "public.public_demo_scope": "tenant_id\n",
    }

    assert compare_snapshots(snapshot(), after) == [
        "public.lease_reclaims: created by the upgrade, rows: 2",
        "public.lease_refusals: created by the upgrade, rows: 1",
    ]


def test_a_created_table_with_no_header_is_an_error() -> None:
    after = {**snapshot(), "public.lease_reclaims": ""}

    with pytest.raises(ValueError, match="lease_reclaims: the export has no"):
        compare_snapshots(snapshot(), after)


def test_a_created_table_with_a_repeated_id_is_an_error() -> None:
    reclaims = "id,tenant_id\nc1,t1\nc1,t2\n"
    after = {**snapshot(), "public.lease_reclaims": reclaims}

    with pytest.raises(ValueError, match="c1 appears twice"):
        compare_snapshots(snapshot(), after)


def test_a_dropped_table_is_still_named_when_another_is_created() -> None:
    after = {"nodes": NODES, "public.lease_reclaims": "id,tenant_id\n"}

    assert compare_snapshots(snapshot(), after) == [
        "workers: missing from the after snapshot"
    ]


def test_the_tables_created_by_the_upgrade_are_listed_in_order() -> None:
    after = {
        **snapshot(),
        "public.lease_refusals": "id,tenant_id\n",
        "public.lease_reclaims": "id,tenant_id\nc1,t1\n",
    }

    assert upgrade_rehearsal.created_tables(snapshot(), after) == [
        "public.lease_reclaims",
        "public.lease_refusals",
    ]


def test_no_created_table_gives_an_empty_list() -> None:
    assert upgrade_rehearsal.created_tables(snapshot(), snapshot()) == []


def test_a_dropped_table_is_not_listed_as_created() -> None:
    after = {"nodes": NODES}

    assert upgrade_rehearsal.created_tables(snapshot(), after) == []


def test_a_quoted_comma_is_one_value_not_two() -> None:
    nodes = 'id,name\nn1,"a, b"\n'

    assert (
        compare_snapshots(snapshot(nodes=nodes), snapshot(nodes=nodes)) == []
    )
    assert compare_snapshots(
        snapshot(nodes=nodes),
        snapshot(nodes='id,name\nn1,"a, c"\n'),
    ) == ["nodes n1: name changed from 'a, b' to 'a, c'"]


def test_an_id_that_appears_twice_is_an_error_not_a_silent_overwrite() -> None:
    duplicated = snapshot(workers="id,node_id,tenant_id\nw1,n1,t1\nw1,n1,t2\n")

    with pytest.raises(ValueError, match="w1 appears twice"):
        compare_snapshots(snapshot(), duplicated)


def test_an_added_column_is_listed_with_its_value_and_row_count() -> None:
    after = snapshot(workers=VERSIONED)

    assert upgrade_rehearsal.added_columns(snapshot(), after) == [
        "the upgrade added the column workers.version, holding '0' in 2 rows"
    ]


def test_an_added_column_in_one_row_is_counted_in_the_singular() -> None:
    after = snapshot(nodes="id,name,version\nn1,rehearsal-node,0\n")

    assert upgrade_rehearsal.added_columns(snapshot(), after) == [
        "the upgrade added the column nodes.version, holding '0' in 1 row"
    ]


def test_an_added_column_of_nulls_is_listed_as_holding_null() -> None:
    after = snapshot(
        workers="id,node_id,tenant_id,note\nw1,n1,t1,\\N\nw2,n1,t1,\\N\n"
    )

    assert upgrade_rehearsal.added_columns(snapshot(), after) == [
        "the upgrade added the column workers.note, holding null in 2 rows"
    ]


def test_a_column_added_to_an_empty_table_is_listed_as_such() -> None:
    before = {**snapshot(), "leases": "id,job_id\n"}
    after = {**snapshot(), "leases": "id,job_id,version\n"}

    assert upgrade_rehearsal.added_columns(before, after) == [
        "the upgrade added the column leases.version to a table with no rows"
    ]


def test_the_added_columns_are_listed_by_table_then_export_order() -> None:
    nodes = "id,name,version\nn1,rehearsal-node,0\n"
    workers = (
        "id,node_id,tenant_id,version,note\n"
        "w1,n1,t1,0,\\N\n"
        "w2,n1,t1,0,\\N\n"
    )

    assert upgrade_rehearsal.added_columns(
        snapshot(), snapshot(workers=workers, nodes=nodes)
    ) == [
        "the upgrade added the column nodes.version, holding '0' in 1 row",
        "the upgrade added the column workers.version, holding '0' in 2 rows",
        "the upgrade added the column workers.note, holding null in 2 rows",
    ]


def test_no_added_column_gives_an_empty_list() -> None:
    assert upgrade_rehearsal.added_columns(snapshot(), snapshot()) == []


def test_a_created_table_is_not_listed_as_having_added_columns() -> None:
    after = {**snapshot(), "public.lease_reclaims": "id,tenant_id\n"}

    assert upgrade_rehearsal.added_columns(snapshot(), after) == []


def test_an_added_column_with_two_values_cannot_be_listed() -> None:
    workers = "id,node_id,tenant_id,version\nw1,n1,t1,0\nw2,n1,t1,1\n"

    with pytest.raises(ValueError, match="version holds 2 values, expected one"):
        upgrade_rehearsal.added_columns(snapshot(), snapshot(workers=workers))
