"""
The build lock must agree with its input (ADR 0120).

requirements-build.lock is compiled from requirements-build.in (ADR
0100). Every install reads the lock, so an input changed without its
lock passes CI and leaves the repository saying two things about the
tools that install and build. Dependabot did exactly that in #632.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "requirements-build.in"
LOCK = ROOT / "requirements-build.lock"

REQUIREMENT = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"\s*(?:(?P<op>==|>=)\s*(?P<version>[^\s;,#]+))?\s*$"
)
LOCKED = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>\S+)", re.M)


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def locked_versions(lock: str) -> dict[str, str]:
    return {normalize(m.group("name")): m.group("version") for m in LOCKED.finditer(lock)}


def disagreements(source: str, lock: str) -> list[str]:
    locked = locked_versions(lock)
    found: list[str] = []

    for raw in source.splitlines():
        line = raw.split("#", 1)[0].strip()

        if not line:
            continue

        match = REQUIREMENT.match(line)

        if match is None:
            found.append(f"cannot read requirement: {line}")
            continue

        name = normalize(match.group("name"))
        op, wanted = match.group("op"), match.group("version")
        held = locked.get(name)

        if held is None:
            found.append(f"{name}: in the input, not in the lock")
        elif op == "==" and Version(held) != Version(wanted):
            found.append(f"{name}: input pins {wanted}, lock holds {held}")
        elif op == ">=" and Version(held) < Version(wanted):
            found.append(f"{name}: input needs >={wanted}, lock holds {held}")

    return found


LOCK_SAMPLE = (
    "# comment\n"
    "pip==26.3.1 \\\n"
    "    --hash=sha256:" + "a" * 64 + "\n"
    "    # via -r requirements-build.in\n"
    "setuptools==84.2.1 \\\n"
    "    --hash=sha256:" + "b" * 64 + "\n"
)


def test_the_files_exist() -> None:
    assert INPUT.is_file(), "no requirements-build.in, so the check below would pass on nothing"
    assert LOCK.is_file(), "no requirements-build.lock"


def test_the_build_lock_agrees_with_its_input() -> None:
    assert disagreements(INPUT.read_text(encoding="utf-8"), LOCK.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("pip==26.3.2\n", "pip: input pins 26.3.2, lock holds 26.3.1"),
        ("setuptools>=90\n", "setuptools: input needs >=90, lock holds 84.2.1"),
        ("wheel==0.45\n", "wheel: in the input, not in the lock"),
        ("pip~=26.3\n", "cannot read requirement: pip~=26.3"),
    ],
)
def test_a_disagreement_is_flagged(source: str, expected: str) -> None:
    assert disagreements(source, LOCK_SAMPLE) == [expected]


def test_agreement_passes() -> None:
    source = (
        "# the tools that install and build\n"
        "Setuptools>=70.1  # case and comments do not matter\n"
        "pip==26.3.1\n"
        "\n"
    )

    assert disagreements(source, LOCK_SAMPLE) == []


def test_names_are_compared_normalized() -> None:
    assert locked_versions("typing_extensions==4.16.0\n") == {"typing-extensions": "4.16.0"}
    assert disagreements("Typing.Extensions==4.16.0\n", "typing_extensions==4.16.0\n") == []
