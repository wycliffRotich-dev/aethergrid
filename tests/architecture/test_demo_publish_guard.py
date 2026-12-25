"""The demo is published only after it renders in a browser (ADR 0126).

On 2026-12-25 a demo page that could only say "The record could not be
read." was published, because every check before and after the upload read
files and none ran the page (ADR 0125). These tests read the files as text.
They show that a browser check exists, that CI runs it on the demo it
builds, and that the publishing script runs it before and after the upload.
Running the check shows that it works.
"""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
LIVE = "https://demo.aethergrid.co.ke"


def _read(path: Path) -> str:
    assert path.is_file(), f"{path.relative_to(ROOT)} does not exist"
    return path.read_text(encoding="utf-8")


def _in_order(text: str, needles: list[str]) -> None:
    position = 0
    for needle in needles:
        found = text.find(needle, position)
        assert found != -1, f"{needle!r} is missing, or comes before the step it must follow"
        position = found + len(needle)


def test_the_demo_check_has_its_own_folder_and_config() -> None:
    config = _read(FRONTEND / "playwright.demo.config.ts")
    assert 'testDir: "./e2e-demo"' in config
    assert "vite preview --config vite.demo.config.ts" in config
    assert "DEMO_URL" in config
    # The console suite keeps its own folder, so neither suite runs the other.
    assert 'testDir: "./e2e"' in _read(FRONTEND / "playwright.config.ts")


def test_the_check_reads_what_the_page_shows() -> None:
    spec = _read(FRONTEND / "e2e-demo" / "demo-renders.spec.ts")
    for needle in [
        'ul[aria-label="events"] li',
        'data-kind="refusal"',
        "toHaveCount(11)",
        "hands the job to another worker",
        "The record could not be read.",
        "page.route(",
        '"pageerror"',
    ]:
        assert needle in spec, needle


def test_package_json_names_the_check() -> None:
    scripts = json.loads(_read(FRONTEND / "package.json"))["scripts"]
    assert scripts.get("check:demo") == "playwright test --config playwright.demo.config.ts"


def test_ci_runs_the_check_on_the_demo_it_builds() -> None:
    ci = _read(ROOT / ".github" / "workflows" / "ci.yml")
    assert "\n  frontend:\n" in ci and "\n  changes:\n" in ci
    job = ci.split("\n  frontend:\n", 1)[1].split("\n  changes:\n", 1)[0]
    _in_order(job, [
        "name: Build the demo",
        "npx playwright install --with-deps chromium",
        "npm run check:demo",
    ])


def test_the_publishing_script_checks_before_and_after_the_upload() -> None:
    path = ROOT / "scripts" / "publish_demo.sh"
    script = _read(path)
    assert script.startswith("#!/usr/bin/env bash\n")
    assert os.access(path, os.X_OK), "scripts/publish_demo.sh is not executable"
    _in_order(script, [
        "git status --porcelain",
        "origin/main",
        f"AETHERGRID_DEMO_API_ORIGIN={LIVE} npm run build:demo",
        "npm run check:demo",
        "pages deploy dist-demo --project-name aethergrid-demo --branch main",
        f"DEMO_URL={LIVE} npm run check:demo",
        "logout",
    ])
    assert "roll back" in script.lower()


def test_vitest_leaves_the_browser_check_to_playwright() -> None:
    # vitest would otherwise collect the Playwright spec and fail on it.
    assert '"**/e2e-demo/**"' in _read(FRONTEND / "vitest.config.ts")
