"""
The README index lists every ADR once, in number order, under its own
heading, and any status an entry states is the ADR's own (ADR 0136).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
ADR_DIR = ROOT / "docs" / "adr"

ENTRY_START = "- [**ADR "
ENTRY = re.compile(
    r"^- \[\*\*ADR (?P<number>\d{4}) - (?P<title>.+?)\*\*\]"
    r"\(docs/adr/(?P<file>[^)]+)\): (?P<summary>.+)$"
)
HEADING = re.compile(r"^# ADR (\d{4}): (.+)$")
STATUS_WORDS = ("Accepted", "Proposed", "Superseded", "Deprecated", "Rejected")


@dataclass(frozen=True)
class Entry:
    line: int
    number: int
    title: str
    file: str
    summary: str


@dataclass(frozen=True)
class Adr:
    number: int
    file: str
    heading: str
    status: str | None


def parse_entries(text: str) -> tuple[list[Entry], list[str]]:
    """The entries of the index, and the lines that start like one and do not parse."""
    entries: list[Entry] = []
    malformed: list[str] = []
    for index, line in enumerate(text.splitlines(), start=1):
        if not line.startswith(ENTRY_START):
            continue
        match = ENTRY.match(line)
        if match is None:
            malformed.append(f"line {index} does not parse: {line[:80]}")
            continue
        entries.append(
            Entry(
                index,
                int(match["number"]),
                match["title"],
                match["file"],
                match["summary"],
            )
        )
    return entries, malformed


def adr_status(text: str) -> str | None:
    """The first word of an ADR's status, after ## Status or in **Status:**."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        bold = re.match(r"^\*\*Status:\*\*\s*(\S+)", line)
        if bold:
            return bold.group(1).strip(".,;:")
        if line.strip() == "## Status":
            for following in lines[index + 1 :]:
                if not following.strip():
                    continue
                if following.startswith("#"):
                    return None
                return following.split()[0].strip(".,;:")
            return None
    return None


def stated_status(summary: str) -> str | None:
    """The status an entry states: its first word, when it is a status word."""
    words = summary.split()
    word = words[0].strip(".,;:") if words else ""
    return word if word in STATUS_WORDS else None


def read_adrs(directory: Path) -> list[Adr]:
    adrs: list[Adr] = []
    for path in sorted(directory.glob("[0-9][0-9][0-9][0-9]-*.md")):
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        heading = HEADING.match(lines[0]) if lines else None
        adrs.append(
            Adr(
                int(path.name[:4]),
                path.name,
                heading.group(2) if heading else "",
                adr_status(text),
            )
        )
    return adrs


def index_problems(entries: list[Entry], adrs: list[Adr]) -> list[tuple[str, str]]:
    """Every way the index disagrees with the ADRs, each with its kind."""
    problems: list[tuple[str, str]] = []
    by_number = {adr.number: adr for adr in adrs}
    files = {adr.file for adr in adrs}
    listed: set[int] = set()
    previous = 0
    for entry in entries:
        name = f"ADR {entry.number:04d}"
        if entry.number in listed:
            problems.append(("order", f"{name} is listed twice"))
        elif entry.number < previous:
            problems.append(("order", f"{name} comes after ADR {previous:04d}"))
        listed.add(entry.number)
        previous = max(previous, entry.number)
        if entry.file not in files:
            problems.append(
                ("file", f"{name} links docs/adr/{entry.file}, which does not exist")
            )
        elif int(entry.file[:4]) != entry.number:
            problems.append(
                ("file", f"{name} links the file of another ADR, {entry.file}")
            )
        adr = by_number.get(entry.number)
        if adr is None:
            continue
        if entry.title != adr.heading:
            problems.append(
                (
                    "title",
                    f"{name}: the index says {entry.title!r}, "
                    f"the heading says {adr.heading!r}",
                )
            )
        stated = stated_status(entry.summary)
        if stated is not None and stated != adr.status:
            said = adr.status if adr.status is not None else "no status"
            problems.append(
                ("status", f"{name}: the index says {stated}, the ADR says {said}")
            )
    for adr in adrs:
        if adr.number not in listed:
            problems.append(
                ("missing", f"ADR {adr.number:04d} ({adr.file}) has no entry in the index")
            )
    return problems


def real() -> tuple[list[Entry], list[str], list[Adr]]:
    entries, malformed = parse_entries(README.read_text(encoding="utf-8"))
    return entries, malformed, read_adrs(ADR_DIR)


def problems_of(kind: str) -> list[str]:
    entries, _, adrs = real()
    return [message for found, message in index_problems(entries, adrs) if found == kind]


def test_the_index_and_the_adrs_are_both_read() -> None:
    entries, _, adrs = real()
    assert len(entries) >= 90, len(entries)
    assert len(adrs) >= 90, len(adrs)


def test_every_entry_line_is_well_formed() -> None:
    _, malformed, _ = real()
    assert malformed == []


def test_every_adr_has_an_entry() -> None:
    assert problems_of("missing") == []


def test_every_entry_links_its_own_adr_file() -> None:
    assert problems_of("file") == []


def test_the_entries_are_in_number_order_and_each_is_listed_once() -> None:
    assert problems_of("order") == []


def test_every_title_is_the_heading_of_its_adr() -> None:
    assert problems_of("title") == []


def test_every_stated_status_is_the_status_of_its_adr() -> None:
    assert problems_of("status") == []


def adr(number: int, status: str | None = "Accepted") -> Adr:
    return Adr(number, f"{number:04d}-a-title.md", "A Title", status)


def entry(
    number: int,
    title: str = "A Title",
    file: str | None = None,
    summary: str = "Accepted. It does a thing.",
) -> Entry:
    return Entry(0, number, title, file or f"{number:04d}-a-title.md", summary)


def test_a_clean_index_has_no_problem() -> None:
    assert index_problems([entry(1), entry(2)], [adr(1), adr(2)]) == []


def test_an_adr_with_no_entry_is_named() -> None:
    assert index_problems([entry(1)], [adr(1), adr(2)]) == [
        ("missing", "ADR 0002 (0002-a-title.md) has no entry in the index")
    ]


def test_an_entry_for_a_missing_file_is_named() -> None:
    assert index_problems([entry(1, file="0001-gone.md")], [adr(1)]) == [
        ("file", "ADR 0001 links docs/adr/0001-gone.md, which does not exist")
    ]


def test_an_entry_that_links_another_adr_is_named() -> None:
    problems = index_problems(
        [entry(1, file="0002-a-title.md"), entry(2)], [adr(1), adr(2)]
    )
    assert problems == [
        ("file", "ADR 0001 links the file of another ADR, 0002-a-title.md")
    ]


def test_an_entry_out_of_order_is_named() -> None:
    assert index_problems([entry(2), entry(1)], [adr(1), adr(2)]) == [
        ("order", "ADR 0001 comes after ADR 0002")
    ]


def test_an_entry_listed_twice_is_named() -> None:
    assert index_problems([entry(1), entry(1)], [adr(1)]) == [
        ("order", "ADR 0001 is listed twice")
    ]


def test_a_title_that_differs_from_the_heading_is_named() -> None:
    assert index_problems([entry(1, title="Short")], [adr(1)]) == [
        ("title", "ADR 0001: the index says 'Short', the heading says 'A Title'")
    ]


def test_a_stated_status_that_differs_is_named() -> None:
    assert index_problems([entry(1, summary="Proposed. It does a thing.")], [adr(1)]) == [
        ("status", "ADR 0001: the index says Proposed, the ADR says Accepted")
    ]


def test_an_entry_that_states_no_status_is_not_held_to_one() -> None:
    assert index_problems([entry(1, summary="It does a thing.")], [adr(1, None)]) == []


def test_a_status_stated_for_an_adr_with_none_is_named() -> None:
    assert index_problems([entry(1)], [adr(1, None)]) == [
        ("status", "ADR 0001: the index says Accepted, the ADR says no status")
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("# ADR 0001: T\n\n## Status\n\nAccepted.\n", "Accepted"),
        ("# ADR 0001: T\n\n## Status\nAccepted\n", "Accepted"),
        ("# ADR 0001: T\n\n**Status:** Accepted\n", "Accepted"),
        ("# ADR 0001: T\n\n## Status\n\nProposed. Slice 1 landed.\n", "Proposed"),
        ("# ADR 0001: T\n\n## Context\n\nNo status here.\n", None),
        ("# ADR 0001: T\n\n## Status\n\n## Context\n", None),
    ],
    ids=["blank-line", "no-blank-line", "bold", "first-word", "none", "empty-section"],
)
def test_the_status_of_an_adr_is_read_from_either_form(
    text: str, expected: str | None
) -> None:
    assert adr_status(text) == expected


def test_a_line_that_starts_like_an_entry_and_does_not_parse_is_reported() -> None:
    entries, malformed = parse_entries("- [**ADR 0001: T**](docs/adr/0001-t.md): x.\n")
    assert entries == []
    assert len(malformed) == 1


def test_an_entry_is_parsed_into_its_parts() -> None:
    line = (
        "- [**ADR 0007 - Reconciliation Loop**]"
        "(docs/adr/0007-reconciliation-loop.md): how it repairs.\n"
    )
    entries, malformed = parse_entries(line)
    assert malformed == []
    assert entries == [
        Entry(1, 7, "Reconciliation Loop", "0007-reconciliation-loop.md", "how it repairs.")
    ]


PRESENT = re.compile(
    r"\b(now|yet|so far|today|currently|for now|the next change)\b", re.IGNORECASE
)


def present_claims(entries: list[Entry]) -> list[str]:
    """Summaries that speak of the present, which goes stale (ADR 0137)."""
    found: list[str] = []
    for entry in entries:
        match = PRESENT.search(entry.summary)
        if match is not None:
            found.append(f"ADR {entry.number:04d} says {match.group(0)!r}")
    return found


def test_no_summary_makes_a_claim_about_the_present() -> None:
    entries, _, _ = real()
    assert present_claims(entries) == []


def test_a_summary_that_says_now_is_named() -> None:
    found = present_claims([entry(1, summary="It now does a thing.")])
    assert found == ["ADR 0001 says 'now'"]


def test_a_summary_that_says_yet_is_named() -> None:
    found = present_claims([entry(1, summary="Nothing does it yet.")])
    assert found == ["ADR 0001 says 'yet'"]


def test_a_summary_that_says_so_far_is_named() -> None:
    found = present_claims([entry(1, summary="It failed once so far.")])
    assert found == ["ADR 0001 says 'so far'"]


def test_a_capitalised_now_is_named() -> None:
    found = present_claims([entry(1, summary="Now it does a thing.")])
    assert found == ["ADR 0001 says 'Now'"]


def test_a_word_that_only_contains_now_is_not_named() -> None:
    assert present_claims([entry(1, summary="It is known and acknowledged.")]) == []
