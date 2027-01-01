"""
Which pull requests the upgrade rehearsal runs on, and which release it
upgrades from (ADR 0135). The workflow pipes git output into the two
commands of this file, so the rules are tested here and not in YAML.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable, Sequence
from typing import TextIO

# What goes into the image, or decides how the rehearsal runs. An entry
# that ends in / is a directory and matches every path under it. A test
# fails when a COPY source of the Dockerfile is not covered.
SCOPE: tuple[str, ...] = (
    "app/",
    "Dockerfile",
    ".dockerignore",
    "pyproject.toml",
    "requirements.lock",
    "requirements-build.lock",
    "docker-compose.yml",
    "scripts/upgrade_rehearsal.py",
    "scripts/bounded_http.py",
    "scripts/rehearsal_scope.py",
    ".github/workflows/upgrade-rehearsal.yml",
)

_RELEASE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def in_scope(path: str) -> bool:
    """True when a change to path can change the upgrade."""
    for entry in SCOPE:
        if entry.endswith("/"):
            if path.startswith(entry):
                return True
        elif path == entry:
            return True
    return False


def needs_rehearsal(paths: Iterable[str]) -> bool:
    """True when any changed path is in scope."""
    return any(in_scope(path) for path in paths)


def newest_release(tags: Iterable[str]) -> str:
    """
    The newest tag of the form vX.Y.Z, compared as numbers, so v0.10.0
    is newer than v0.9.0. Other tags are ignored. No release is an error.
    """
    releases: dict[tuple[int, int, int], str] = {}
    for tag in tags:
        name = tag.strip()
        match = _RELEASE.match(name)
        if match is not None:
            major, minor, patch = (int(part) for part in match.groups())
            releases[(major, minor, patch)] = name
    if not releases:
        raise ValueError("no release tag of the form vX.Y.Z")
    return releases[max(releases)]


def main(
    argv: Sequence[str] | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        description="Decide the scope and the old release of the upgrade rehearsal."
    )
    parser.add_argument("command", choices=("scope", "old-release"))
    args = parser.parse_args(argv)
    source = sys.stdin if stdin is None else stdin
    target = sys.stdout if stdout is None else stdout
    lines = [line.strip() for line in source if line.strip()]
    if args.command == "scope":
        print("true" if needs_rehearsal(lines) else "false", file=target)
        return 0
    try:
        print(newest_release(lines), file=target)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
