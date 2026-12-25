"""Shell scripts under scripts/ are not hidden by .gitignore.

A blanket *.sh rule hid scripts/publish_demo.sh when it was added on
2026-12-25 (ADR 0126): git status did not list it, and a plain git add
would have left the publishing script out of its own pull request. A
file already tracked is no longer affected, so the check asks git about
the rules alone, with --no-index, and also asks about a script that does
not exist yet.
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _ignored(path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", path],
        cwd=ROOT,
        check=False,
    )
    assert result.returncode in (0, 1), f"git check-ignore failed for {path}"
    return result.returncode == 0


def test_the_tracked_scripts_are_not_ignored() -> None:
    for path in ["scripts/publish_demo.sh", "scripts/preflight_demo_check.sh"]:
        assert not _ignored(path), f"{path} is hidden by .gitignore"


def test_a_new_script_under_scripts_is_not_ignored() -> None:
    assert not _ignored("scripts/a_new_script.sh")


def test_the_exception_reaches_no_further_than_scripts() -> None:
    # The *.sh rule still hides shell files elsewhere, such as a local
    # helper at the root or the scripts that packages ship in node_modules.
    assert _ignored("a_local_helper.sh")
    assert _ignored("frontend/node_modules/playwright-core/bin/reinstall_chrome_stable_linux.sh")
