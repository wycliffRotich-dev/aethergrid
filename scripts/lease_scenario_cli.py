"""
The command line of the lease scenario driver (ADR 0113).

setup makes the two standing nodes and their workers once and saves their ids.
run reads them and plays one run. Every outside thing is an argument of main,
so a test runs it with no network and no wait.
record reads the result that run printed and sends four of its fields once.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from scripts.lease_scenario import Cluster, Get, Post, RunResult, Step, canonical_id, run_scenario
from scripts.lease_scenario_io import (
    ClusterFileError,
    KeyFileError,
    load_cluster,
    make_transport,
    read_key_file,
    result_to_json,
    save_cluster,
)
from scripts.lease_scenario_record import (
    DamagedResultError,
    FailedRunError,
    extract_record_request,
)
from scripts.lease_scenario_record_io import ResultFileError, read_result_file

Transport = Callable[[str, str], tuple[Post, Get]]

EXIT_OK = 0
EXIT_FAILED_RUN = 1
EXIT_USAGE = 2

WAIT_STEP = "wait_for_node_b_to_go_quiet"
WAIT_INTERVAL_SECONDS = 5.0
WAIT_LIMIT_SECONDS = 130.0

LOOPBACK_MESSAGE = "the key is only sent to the loopback address"
RECORD_PATH = "/scenario-runs"
# A refusal code is printed only when it is a short word of this kind.
CODE_PATTERN = re.compile(r"[a-z_]{1,64}")


NODE_PAYLOADS: tuple[Mapping[str, object], ...] = (
    {"cpu_cores": 4, "memory_mib": 8192, "vram_mib": 0, "name": "scenario-a"},
    {"cpu_cores": 2, "memory_mib": 2048, "vram_mib": 0, "name": "scenario-b"},
)


def _made(post: Post, path: str, payload: Mapping[str, object]) -> str | None:
    # Only the path and the status are printed. The body is the text of the API
    # and this script does not print text it does not control.
    status, body = post(path, payload)
    identifier: object = None
    if status == 201:
        try:
            parsed = json.loads(body)
        except (ValueError, RecursionError):
            parsed = None
        identifier = parsed.get("id") if isinstance(parsed, dict) else None
    made = canonical_id(identifier)
    if made is None:
        print(f"POST {path} was refused with status {status}", file=sys.stderr)
        return None
    return made


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the lease scenario of ADR 0113.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("setup", "make the two nodes and their workers once"),
        ("run", "play one run of the scenario"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--base-url", required=True, help="http://127.0.0.1:<port>")
        command.add_argument("--key-file", required=True, help="file that holds the key")
        command.add_argument("--cluster-file", required=True, help="file for the ids")
    record = commands.add_parser("record", help="record a saved run through the API")
    record.add_argument("--base-url", required=True, help="http://127.0.0.1:<port>")
    record.add_argument("--key-file", required=True, help="file that holds the key")
    record.add_argument("--result-file", required=True, help="file that holds a run result")
    return parser.parse_args(argv)


def setup(post: Post, cluster_file: Path) -> int:
    if cluster_file.exists():
        print("the cluster file exists and is not overwritten", file=sys.stderr)
        return EXIT_USAGE

    nodes: list[str] = []
    for payload in NODE_PAYLOADS:
        identifier = _made(post, "/nodes", payload)
        if identifier is None:
            return EXIT_FAILED_RUN
        nodes.append(identifier)

    workers: list[str] = []
    for node in nodes:
        identifier = _made(post, "/workers", {"node_id": node, "managed_by": "AGENT"})
        if identifier is None:
            return EXIT_FAILED_RUN
        workers.append(identifier)

    try:
        save_cluster(
            cluster_file,
            Cluster(node_a=nodes[0], node_b=nodes[1], worker_a=workers[0], worker_b=workers[1]),
        )
    except ClusterFileError as error:
        print(str(error), file=sys.stderr)
        return EXIT_FAILED_RUN
    print("the cluster is made and its ids are saved")
    return EXIT_OK


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _wait_failed(now: Callable[[], datetime], **detail: object) -> RunResult:
    step = Step(name=WAIT_STEP, at=now(), detail=detail)
    return RunResult(ok=False, failed_step=WAIT_STEP, steps=(step,))


def _node_b_state(get: Get, node_b: str) -> tuple[int, bool | None]:
    status, body = get(f"/nodes/{node_b}")
    if status != 200:
        return status, None
    try:
        parsed = json.loads(body)
    except (ValueError, RecursionError):
        return status, None
    alive = parsed.get("is_alive") if isinstance(parsed, dict) else None
    return status, alive if isinstance(alive, bool) else None


def _wait_for_node_b_to_go_quiet(
    post: Post,
    get: Get,
    cluster: Cluster,
    sleep: Callable[[float], None],
    now: Callable[[], datetime],
) -> RunResult | None:
    # The start check needs node A alive and node B not alive. After a run the
    # two are the other way round, so A is kept alive while B runs out its
    # minute. A failed answer ends the run as failed and is never retried.
    waited = 0.0
    while True:
        worker_status, _ = post(f"/workers/{cluster.worker_a}/heartbeat", {})
        node_status, _ = post(f"/nodes/{cluster.node_a}/heartbeat", {})
        if worker_status != 200 or node_status != 200:
            return _wait_failed(now, worker_status=worker_status, node_status=node_status)
        status, alive = _node_b_state(get, cluster.node_b)
        if alive is None:
            return _wait_failed(now, status=status)
        if not alive:
            return None
        if waited >= WAIT_LIMIT_SECONDS:
            return _wait_failed(now, waited_seconds=waited)
        sleep(WAIT_INTERVAL_SECONDS)
        waited += WAIT_INTERVAL_SECONDS


def run(
    post: Post,
    get: Get,
    cluster: Cluster,
    sleep: Callable[[float], None],
    now: Callable[[], datetime],
) -> int:
    result = _wait_for_node_b_to_go_quiet(post, get, cluster, sleep, now)
    if result is None:
        result = run_scenario(post, get, cluster, sleep=sleep, now=now)
    print(result_to_json(result))
    return EXIT_OK if result.ok else EXIT_FAILED_RUN


def _connect(
    transport: Transport | None, base_url: str, key: str
) -> tuple[Post, Get] | None:
    # The only ValueError the transport raises is the loopback check. The text
    # printed here is fixed, so it never holds the URL or the key.
    try:
        return (transport or make_transport)(base_url, key)
    except ValueError:
        print(LOOPBACK_MESSAGE, file=sys.stderr)
        return None


def _refusal_code(body: str) -> str | None:
    # The body is text of the API. Only a short word of lowercase letters and
    # underscores is ever printed from it. A body nested past the parser's
    # limit raises RecursionError, which is not a ValueError.
    try:
        parsed = json.loads(body)
    except (ValueError, RecursionError):
        return None
    detail = parsed.get("detail") if isinstance(parsed, dict) else None
    if isinstance(detail, str) and CODE_PATTERN.fullmatch(detail):
        return detail
    return None


def record(base_url: str, key: str, result_file: Path, transport: Transport | None) -> int:
    # Every file and shape check comes before the connection, so a run that
    # failed or a file that is damaged never reaches the network.
    try:
        request = extract_record_request(read_result_file(result_file))
    except FailedRunError as error:
        print(str(error), file=sys.stderr)
        return EXIT_FAILED_RUN
    except (ResultFileError, DamagedResultError) as error:
        print(str(error), file=sys.stderr)
        return EXIT_USAGE

    connection = _connect(transport, base_url, key)
    if connection is None:
        return EXIT_USAGE

    # One call, never retried. The route makes a repeat safe.
    status, body = connection[0](RECORD_PATH, request.as_payload())
    if status == 201:
        print("the run is recorded")
        return EXIT_OK
    if status == 200:
        print("the run was already recorded")
        return EXIT_OK
    if status == 422:
        code = _refusal_code(body)
        line = "the run was not recorded" if code is None else f"the run was not recorded: {code}"
        print(line, file=sys.stderr)
        return EXIT_FAILED_RUN
    print(f"POST {RECORD_PATH} was refused with status {status}", file=sys.stderr)
    return EXIT_FAILED_RUN


def main(
    argv: Sequence[str] | None = None,
    *,
    transport: Transport | None = None,
    sleep: Callable[[float], None] | None = None,
    now: Callable[[], datetime] | None = None,
) -> int:
    args = parse_args(argv)

    try:
        key = read_key_file(Path(args.key_file))
    except KeyFileError as error:
        print(str(error), file=sys.stderr)
        return EXIT_USAGE

    if args.command == "record":
        return record(args.base_url, key, Path(args.result_file), transport)

    if args.command == "setup":
        connection = _connect(transport, args.base_url, key)
        if connection is None:
            return EXIT_USAGE
        return setup(connection[0], Path(args.cluster_file))

    try:
        cluster = load_cluster(Path(args.cluster_file))
    except ClusterFileError as error:
        print(str(error), file=sys.stderr)
        return EXIT_USAGE
    connection = _connect(transport, args.base_url, key)
    if connection is None:
        return EXIT_USAGE
    post, get = connection
    return run(
        post,
        get,
        cluster,
        sleep if sleep is not None else time.sleep,
        now if now is not None else _utc_now,
    )


if __name__ == "__main__":
    raise SystemExit(main())
