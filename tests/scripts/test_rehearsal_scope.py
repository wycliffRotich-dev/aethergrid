from __future__ import annotations

import io
from pathlib import Path

import pytest

from scripts import rehearsal_scope

ROOT = Path(__file__).resolve().parents[2]


def test_an_app_file_is_in_scope() -> None:
    assert rehearsal_scope.in_scope("app/domain/entities/job.py")


@pytest.mark.parametrize(
    "path",
    [
        "Dockerfile",
        ".dockerignore",
        "pyproject.toml",
        "requirements.lock",
        "requirements-build.lock",
        "docker-compose.yml",
    ],
)
def test_each_image_input_is_in_scope(path: str) -> None:
    assert rehearsal_scope.in_scope(path)


@pytest.mark.parametrize(
    "path",
    [
        "scripts/upgrade_rehearsal.py",
        "scripts/bounded_http.py",
        "scripts/rehearsal_scope.py",
        ".github/workflows/upgrade-rehearsal.yml",
    ],
)
def test_the_rehearsal_and_its_workflow_are_in_scope(path: str) -> None:
    assert rehearsal_scope.in_scope(path)


@pytest.mark.parametrize(
    "path",
    [
        "docs/adr/0135-rehearse.md",
        "site/index.html",
        "frontend/src/App.tsx",
        "tests/scripts/test_rehearsal_scope.py",
        "README.md",
        "scripts/publish_demo.sh",
    ],
)
def test_docs_site_frontend_and_tests_are_out_of_scope(path: str) -> None:
    assert not rehearsal_scope.in_scope(path)


def test_a_directory_is_matched_by_directory_not_by_name() -> None:
    assert not rehearsal_scope.in_scope("apps/x.py")
    assert not rehearsal_scope.in_scope("app.py")


def test_the_rehearsal_is_needed_when_any_path_is_in_scope() -> None:
    assert rehearsal_scope.needs_rehearsal(["docs/a.md", "app/x.py"])
    assert not rehearsal_scope.needs_rehearsal(["docs/a.md"])
    assert not rehearsal_scope.needs_rehearsal([])


def _copy_sources() -> list[str]:
    sources: list[str] = []
    for line in (ROOT / "Dockerfile").read_text().splitlines():
        words = line.split()
        if words[:1] == ["COPY"]:
            parts = [word for word in words[1:] if not word.startswith("--")]
            sources.extend(parts[:-1])
    return sources


def test_every_dockerfile_copy_source_is_in_scope() -> None:
    sources = _copy_sources()
    assert sources, "the Dockerfile has no COPY"
    for source in sources:
        probe = f"{source}/any_file" if (ROOT / source).is_dir() else source
        assert rehearsal_scope.in_scope(probe), source


def test_the_newest_release_is_chosen_by_version_not_by_text() -> None:
    assert rehearsal_scope.newest_release(["v0.9.0", "v0.10.0", "v0.8.0"]) == "v0.10.0"


def test_tags_that_are_not_releases_are_ignored() -> None:
    tags = ["v1.0.0-rc1", "latest", "v0.9", "v0.9.0"]

    assert rehearsal_scope.newest_release(tags) == "v0.9.0"


def test_no_release_tag_is_an_error() -> None:
    with pytest.raises(ValueError, match="no release tag"):
        rehearsal_scope.newest_release(["latest", "v1"])


def test_the_scope_command_prints_true_or_false() -> None:
    out = io.StringIO()
    assert rehearsal_scope.main(["scope"], io.StringIO("docs/a.md\napp/x.py\n"), out) == 0
    assert out.getvalue() == "true\n"

    out = io.StringIO()
    assert rehearsal_scope.main(["scope"], io.StringIO("docs/a.md\n"), out) == 0
    assert out.getvalue() == "false\n"


def test_the_old_release_command_prints_the_newest_tag() -> None:
    out = io.StringIO()
    tags = io.StringIO("v0.8.0\nv0.9.0\nlatest\n")

    assert rehearsal_scope.main(["old-release"], tags, out) == 0
    assert out.getvalue() == "v0.9.0\n"


def test_the_old_release_command_fails_without_a_release(
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = io.StringIO()

    assert rehearsal_scope.main(["old-release"], io.StringIO("latest\n"), out) == 1
    assert out.getvalue() == ""
    assert "no release tag" in capsys.readouterr().err
