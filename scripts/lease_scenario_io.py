"""
The parts of the lease scenario driver that touch the outside (ADR 0113).

The transport sends the key only to the loopback address. The key comes from
a file, and no error text carries it. The cluster file holds the ids made by
the one time setup. The result of a run is written as JSON.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from http.client import HTTPException, HTTPMessage
from pathlib import Path
from typing import IO

from scripts.lease_scenario import Cluster, Get, Post, RunResult, canonical_id
from scripts.lease_scenario_files import (
    FileTooLargeError,
    NotRegularFileError,
    UnsafeModeError,
    read_capped,
    refuse_repeated_key,
)
from scripts.upgrade_rehearsal import loopback_base

# A saved cluster file is a few hundred bytes. A test pins the cap to a multiple.
MAX_CLUSTER_BYTES = 1024
# A key is 43 characters and a line end. A test pins the cap to a multiple.
MAX_KEY_BYTES = 128


class KeyFileError(Exception):
    """The key file cannot be used. The message never holds the key."""


class ClusterFileError(Exception):
    """The cluster file cannot be written or read."""


def read_key_file(path: Path) -> str:
    try:
        raw = read_capped(path, MAX_KEY_BYTES, forbidden_mode=0o077)
    except UnsafeModeError:
        raise KeyFileError(
            "the key file can be read by others, set its mode to 600"
        ) from None
    except NotRegularFileError:
        raise KeyFileError("the key file is not a regular file") from None
    except FileTooLargeError:
        raise KeyFileError("the key file is too large") from None
    except OSError:
        raise KeyFileError("the key file cannot be read") from None
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise KeyFileError("the key file holds a character a key cannot have") from None
    value = text.removesuffix("\n")
    if not value:
        raise KeyFileError("the key file is empty")
    if any(not 33 <= ord(character) <= 126 for character in value):
        raise KeyFileError("the key file holds a space or a character a key cannot have")
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an answer like any other. It is never followed."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        return None


_TRANSPORT_FAILURES = (OSError, ValueError, HTTPException)


def _failure(error: Exception) -> tuple[int, str]:
    # Only the class name goes into the text. The message of an error from
    # the HTTP library can hold a header value, and the key is one.
    return 0, f"transport error: {type(error).__name__}"


def _send(
    opener: urllib.request.OpenerDirector,
    request: urllib.request.Request,
    timeout: float,
) -> tuple[int, str]:
    try:
        with opener.open(request, timeout=timeout) as response:
            return int(response.status), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        try:
            with error:
                return error.code, error.read().decode("utf-8")
        except _TRANSPORT_FAILURES as inner:
            return _failure(inner)
    except _TRANSPORT_FAILURES as error:
        return _failure(error)


def make_transport(
    base_url: str, key: str, *, timeout: float = 10.0
) -> tuple[Post, Get]:
    """
    A post and a get that send the key only to the loopback address. A
    redirect is not followed, no proxy is used, and a failure to reach the
    API is the status 0 with a fixed text, never an exception.
    """
    base = loopback_base(base_url)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _NoRedirect()
    )
    headers = {"Authorization": f"Bearer {key}"}

    def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
        request = urllib.request.Request(
            base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={**headers, "Content-Type": "application/json"},
            method="POST",
        )
        return _send(opener, request, timeout)

    def get(path: str) -> tuple[int, str]:
        request = urllib.request.Request(base + path, headers=headers, method="GET")
        return _send(opener, request, timeout)

    return post, get


def save_cluster(path: Path, cluster: Cluster) -> None:
    text = (
        json.dumps(
            {
                "node_a": cluster.node_a,
                "node_b": cluster.node_b,
                "worker_a": cluster.worker_a,
                "worker_b": cluster.worker_b,
            },
            indent=2,
        )
        + "\n"
    )
    try:
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError:
        raise ClusterFileError("the cluster file exists and is not overwritten") from None
    except OSError as error:
        raise ClusterFileError(
            f"the cluster file cannot be written: {type(error).__name__}"
        ) from None


def load_cluster(path: Path) -> Cluster:
    try:
        parsed = json.loads(
            read_capped(path, MAX_CLUSTER_BYTES).decode("utf-8"),
            object_pairs_hook=refuse_repeated_key,
        )
    except NotRegularFileError:
        raise ClusterFileError("the cluster file is not a regular file") from None
    except FileTooLargeError:
        raise ClusterFileError("the cluster file is too large") from None
    except (OSError, ValueError) as error:
        raise ClusterFileError(
            f"the cluster file cannot be read: {type(error).__name__}"
        ) from None
    fields = {"node_a", "node_b", "worker_a", "worker_b"}
    if (
        not isinstance(parsed, dict)
        or set(parsed) != fields
        or not all(canonical_id(value) is not None for value in parsed.values())
    ):
        raise ClusterFileError("the cluster file does not hold the four ids")
    return Cluster(
        node_a=parsed["node_a"],
        node_b=parsed["node_b"],
        worker_a=parsed["worker_a"],
        worker_b=parsed["worker_b"],
    )


def result_to_json(result: RunResult) -> str:
    return json.dumps(
        {
            "ok": result.ok,
            "failed_step": result.failed_step,
            "steps": [
                {"name": step.name, "at": step.at.isoformat(), "detail": dict(step.detail)}
                for step in result.steps
            ],
        },
        indent=2,
    )
