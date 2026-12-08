"""ADR 0114, slice 5: the cluster file is outside input and is read as such."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.lease_scenario import Cluster
from scripts.lease_scenario_io import (
    MAX_CLUSTER_BYTES,
    ClusterFileError,
    load_cluster,
    save_cluster,
)

IDS = {
    "node_a": "aaaaaaaa-0000-4000-8000-000000000001",
    "node_b": "bbbbbbbb-0000-4000-8000-000000000002",
    "worker_a": "cccccccc-0000-4000-8000-000000000003",
    "worker_b": "dddddddd-0000-4000-8000-000000000004",
}


def _padded(tmp_path: Path, size: int) -> Path:
    text = json.dumps(IDS)
    path = tmp_path / "cluster.json"
    path.write_text(text + " " * (size - len(text)))
    return path


def _refused(path: Path, message: str) -> None:
    with pytest.raises(ClusterFileError, match=message):
        load_cluster(path)


def test_a_file_of_1024_bytes_is_read(tmp_path: Path) -> None:
    assert load_cluster(_padded(tmp_path, 1024)).node_a == IDS["node_a"]


def test_a_file_of_1025_bytes_is_refused(tmp_path: Path) -> None:
    _refused(_padded(tmp_path, 1025), "is too large")


def test_a_link_to_a_good_file_is_refused(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(_padded(tmp_path, 300))

    _refused(link, "cannot be read")


def test_a_directory_is_refused(tmp_path: Path) -> None:
    _refused(tmp_path, "is not a regular file")


def test_a_named_pipe_with_no_writer_is_refused_without_blocking(tmp_path: Path) -> None:
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    code = (
        "import sys; from pathlib import Path; "
        "from scripts.lease_scenario_io import load_cluster; "
        "load_cluster(Path(sys.argv[1]))"
    )

    done = subprocess.run(
        [sys.executable, "-c", code, str(pipe)], capture_output=True, text=True, timeout=10
    )

    assert "the cluster file is not a regular file" in done.stderr


def test_a_repeated_key_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "cluster.json"
    path.write_text(json.dumps(IDS)[:-1] + ', "node_a": "' + IDS["node_a"] + '"}')

    _refused(path, "cannot be read")


def test_the_cap_is_between_two_and_eight_times_a_saved_file(tmp_path: Path) -> None:
    path = tmp_path / "cluster.json"
    save_cluster(path, Cluster(**IDS))
    size = path.stat().st_size

    assert 2 * size <= MAX_CLUSTER_BYTES <= 8 * size
