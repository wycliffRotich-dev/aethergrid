from __future__ import annotations

import contextlib
import subprocess
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.infrastructure.migrations import runner
from scripts import upgrade_rehearsal

Migrations = dict[str, dict[str, str]]

SEEDED = {
    "public.nodes": "id,tenant_id\n1,a\n",
    "public.workers": "id,tenant_id\n1,a\n",
    "public.jobs": "id,tenant_id\n1,a\n",
    "public.leases": "id,tenant_id\n1,a\n",
}

MIGRATE = "compose new run --rm --no-deps migrate"


def migration(version: int, name: str, checksum: str) -> dict[str, str]:
    return {"version": str(version), "name": name, "checksum": checksum}


BEFORE: Migrations = {
    "3": migration(3, "three", "c3"),
    "4": migration(4, "four", "c4"),
}
AFTER: Migrations = {**BEFORE, "5": migration(5, "five", "c5")}
# The migration files the new release adds over the old one, by version
# (ADR 0135).
EXPECTED = {"5": "five"}


def test_a_run_that_adds_a_version_has_no_problems() -> None:
    assert upgrade_rehearsal.compare_migrations(BEFORE, AFTER, EXPECTED) == []


def test_a_run_that_adds_nothing_when_no_file_is_new_has_no_problems() -> None:
    assert upgrade_rehearsal.compare_migrations(BEFORE, BEFORE, {}) == []


def test_a_new_file_that_was_not_applied_is_named() -> None:
    assert upgrade_rehearsal.compare_migrations(BEFORE, BEFORE, EXPECTED) == [
        "schema_migrations 5: five is in the new release and was not applied"
    ]


def test_an_applied_version_with_no_new_file_is_named() -> None:
    assert upgrade_rehearsal.compare_migrations(BEFORE, AFTER, {}) == [
        "schema_migrations 5: applied by the upgrade and not in the new release"
    ]


def test_a_version_applied_under_another_name_is_named() -> None:
    expected = {"5": "0005_five.sql"}

    assert upgrade_rehearsal.compare_migrations(BEFORE, AFTER, expected) == [
        "schema_migrations 5: applied as 'five', the new release names it "
        "'0005_five.sql'"
    ]


def test_a_migrate_that_skips_one_of_two_new_files_is_named() -> None:
    expected = {"5": "five", "6": "six"}

    assert upgrade_rehearsal.compare_migrations(BEFORE, AFTER, expected) == [
        "schema_migrations 6: six is in the new release and was not applied"
    ]


def test_an_applied_version_missing_afterwards_is_named() -> None:
    after = {k: v for k, v in AFTER.items() if k != "3"}

    assert upgrade_rehearsal.compare_migrations(BEFORE, after, EXPECTED) == [
        "schema_migrations 3: applied before the upgrade and missing "
        "after it"
    ]


@pytest.mark.parametrize(
    ("column", "new"), [("name", "renamed"), ("checksum", "zzz")]
)
def test_a_changed_name_or_checksum_is_named(column: str, new: str) -> None:
    after = {
        **AFTER,
        "4": {**BEFORE["4"], column: new},
    }
    old = BEFORE["4"][column]

    assert upgrade_rehearsal.compare_migrations(BEFORE, after, EXPECTED) == [
        f"schema_migrations 4: {column} changed from {old!r} to {new!r}"
    ]


def test_every_problem_is_reported_not_only_the_first() -> None:
    after: Migrations = {"4": BEFORE["4"]}

    assert upgrade_rehearsal.compare_migrations(BEFORE, after, EXPECTED) == [
        "schema_migrations 3: applied before the upgrade and missing "
        "after it",
        "schema_migrations 5: five is in the new release and was not applied",
    ]


def test_versions_are_reported_in_numeric_order() -> None:
    before: Migrations = {
        "9": migration(9, "nine", "c9"),
        "10": migration(10, "ten", "c10"),
    }
    after: Migrations = {"11": migration(11, "eleven", "c11")}

    assert upgrade_rehearsal.compare_migrations(before, after, {"11": "eleven"})[:2] == [
        "schema_migrations 9: applied before the upgrade and missing "
        "after it",
        "schema_migrations 10: applied before the upgrade and missing "
        "after it",
    ]


def test_the_added_versions_are_listed_with_their_names() -> None:
    assert upgrade_rehearsal.added_migrations(BEFORE, AFTER) == ["5 five"]


def test_the_export_of_schema_migrations_is_read_by_version() -> None:
    text = "version,name,checksum\n3,three,c3\n4,four,c4\n"

    assert upgrade_rehearsal.read_migrations(text) == BEFORE


SCHEMA = "CREATE TABLE public.nodes (id uuid);"


class Recorder:
    def __init__(self) -> None:
        self.events: list[str] = []

    def compose(
        self,
        side: str,
        *args: str,
        check: bool = True,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        self.events.append(f"compose {side} {' '.join(args)}")
        stdout = "127.0.0.1:49153\n" if args[0] == "port" else ""
        return subprocess.CompletedProcess(list(args), 0, stdout, "")


def wire(
    monkeypatch: pytest.MonkeyPatch,
    migrations: list[Migrations],
    expected: Mapping[str, str] = EXPECTED,
) -> Recorder:
    recorder = Recorder()
    events = recorder.events
    snapshots = iter([SEEDED, SEEDED])
    reads = iter(migrations)

    @contextlib.contextmanager
    def fake_environment(old_ref: str, new_ref: str) -> Iterator[Recorder]:
        yield recorder

    def fake_snapshot(compose: object) -> dict[str, str]:
        events.append("snapshot")
        return next(snapshots)

    def fake_migrations(compose: object) -> Migrations:
        events.append("migrations")
        return next(reads)

    patches: dict[str, object] = {
        "rehearsal_environment": fake_environment,
        "issue_key": lambda runner: "k",
        "http_post": lambda base_url, key: "post",
        "seed_cluster": lambda post: SimpleNamespace(
            node="n", worker="w", job="j"
        ),
        "stage": lambda message: events.append(f"stage: {message}"),
        "at_rest": lambda compose: events.append("rest"),
        "stop_old_api": lambda compose, inspect: events.append("stop"),
        "snapshot": fake_snapshot,
        "fresh_schema": lambda old, new: SCHEMA,
        "schema_dump": lambda compose, database: SCHEMA,
        "start_new_api": lambda compose: 49153,
        "read_back": lambda get, ids, **extra: "held",
        "stop_new_api": lambda compose, inspect: None,
    }
    for name, fake in patches.items():
        monkeypatch.setattr(upgrade_rehearsal, name, fake)
    # raising=False lets these tests run, and fail for the right
    # reason, before the function exists.
    monkeypatch.setattr(
        upgrade_rehearsal, "applied_migrations", fake_migrations, raising=False
    )
    monkeypatch.setattr(
        upgrade_rehearsal,
        "expected_migrations",
        lambda environment: dict(expected),
        raising=False,
    )
    return recorder


def test_the_versions_are_read_before_and_after_the_migrate_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = wire(monkeypatch, [BEFORE, AFTER])

    assert upgrade_rehearsal.main(["--old", "v0.6.0"]) == 0

    events = recorder.events
    reads = [i for i, e in enumerate(events) if e == "migrations"]
    assert len(reads) == 2
    assert events.index("snapshot") < reads[0] < events.index(MIGRATE) < reads[1]


def test_the_added_versions_are_printed(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    wire(monkeypatch, [BEFORE, AFTER])

    assert upgrade_rehearsal.main(["--old", "v0.6.0"]) == 0

    assert "applied migration 5 five" in capsys.readouterr().out


def test_a_run_that_applies_nothing_passes_when_no_file_is_new(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wire(monkeypatch, [BEFORE, BEFORE], expected={})

    assert upgrade_rehearsal.main(["--old", "v0.9.0"]) == 0


def test_a_run_that_applies_nothing_fails_when_a_file_is_new(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wire(monkeypatch, [BEFORE, BEFORE])

    with pytest.raises(
        RuntimeError, match="schema_migrations 5: five is in the new release"
    ):
        upgrade_rehearsal.main(["--old", "v0.6.0"])


def test_a_run_that_skips_a_new_file_fails_and_names_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wire(monkeypatch, [BEFORE, AFTER], expected={"5": "five", "6": "six"})

    with pytest.raises(
        RuntimeError, match="schema_migrations 6: six is in the new release"
    ):
        upgrade_rehearsal.main(["--old", "v0.6.0"])


def test_a_missing_applied_version_ends_the_run_and_names_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    after = {k: v for k, v in AFTER.items() if k != "3"}
    wire(monkeypatch, [BEFORE, after])

    with pytest.raises(RuntimeError, match="schema_migrations 3"):
        upgrade_rehearsal.main(["--old", "v0.6.0"])


def test_a_changed_checksum_ends_the_run_and_names_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    after = {**AFTER, "4": {**BEFORE["4"], "checksum": "zzz"}}
    wire(monkeypatch, [BEFORE, after])

    with pytest.raises(RuntimeError, match="checksum changed"):
        upgrade_rehearsal.main(["--old", "v0.6.0"])


@dataclass(frozen=True)
class Trees:
    old_dir: Path
    new_dir: Path


def release(root: Path, *names: str) -> Path:
    directory = root / "app" / "infrastructure" / "migrations" / "versions"
    directory.mkdir(parents=True)
    for name in names:
        (directory / name).write_text("SELECT 1;\n")
    return root


def test_the_expected_migrations_are_the_files_only_the_new_release_has(
    tmp_path: Path,
) -> None:
    old = release(tmp_path / "old", "0001_a.sql", "0002_b.sql")
    new = release(
        tmp_path / "new", "0001_a.sql", "0002_b.sql", "0003_c.sql", "README.md"
    )

    assert upgrade_rehearsal.expected_migrations(Trees(old, new)) == {
        "3": "0003_c.sql"
    }


def test_no_new_file_gives_no_expected_migration(tmp_path: Path) -> None:
    old = release(tmp_path / "old", "0001_a.sql", "0002_b.sql")
    new = release(tmp_path / "new", "0001_a.sql", "0002_b.sql")

    assert upgrade_rehearsal.expected_migrations(Trees(old, new)) == {}


def test_a_file_the_new_release_lacks_is_an_error(tmp_path: Path) -> None:
    old = release(tmp_path / "old", "0001_a.sql", "0002_b.sql")
    new = release(tmp_path / "new", "0001_a.sql")

    with pytest.raises(
        ValueError, match="0002_b.sql is in the old release and not in the new one"
    ):
        upgrade_rehearsal.expected_migrations(Trees(old, new))


def test_a_misnamed_sql_file_is_an_error(tmp_path: Path) -> None:
    tree = release(tmp_path, "11_bad.sql")

    with pytest.raises(ValueError, match="11_bad.sql does not match NNNN_name.sql"):
        upgrade_rehearsal.migration_files(tree)


def test_a_repeated_version_is_an_error(tmp_path: Path) -> None:
    tree = release(tmp_path, "0001_a.sql", "0001_b.sql")

    with pytest.raises(ValueError, match="version 1 appears twice"):
        upgrade_rehearsal.migration_files(tree)


def test_a_tree_with_no_migrations_directory_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no migrations directory"):
        upgrade_rehearsal.migration_files(tmp_path)


def test_the_file_pattern_is_the_loaders() -> None:
    assert upgrade_rehearsal.MIGRATION_FILE.pattern == runner._FILE_NAME.pattern
