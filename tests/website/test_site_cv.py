"""The Download CV button serves the approved CV and its label tells the truth (ADR 0123)."""

import hashlib
import re
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parents[2] / "site"
CV = SITE / "assets" / "Wycliffe_Kipleting_Rotich_CV.pdf"
PAGES = ["index.html", "about.html"]

# Changing the CV is a reviewed decision: update this hash in the same pull request.
APPROVED_SHA256 = "e6ee585b9d128e95d34a81272d122e2125354a4c2ac49106f87bf8fbb941be48"
CURRENT_ROLE = b"/Subject (Lead Engineer, Platform and Distributed Systems)"

LINK = re.compile(
    r'<a class="btn" href="assets/Wycliffe_Kipleting_Rotich_CV\.pdf" download '
    r'type="application/pdf">.*?Download CV <small>PDF, (\d+) KB</small></a>',
    re.S,
)


def page(name: str) -> str:
    return (SITE / name).read_text(encoding="utf-8")


def test_the_served_cv_is_the_approved_one() -> None:
    assert hashlib.sha256(CV.read_bytes()).hexdigest() == APPROVED_SHA256


def test_the_cv_states_the_current_role() -> None:
    assert CURRENT_ROLE in CV.read_bytes()


@pytest.mark.parametrize("name", PAGES)
def test_each_page_offers_the_cv_exactly_once(name: str) -> None:
    assert len(LINK.findall(page(name))) == 1


@pytest.mark.parametrize("name", PAGES)
def test_the_size_label_matches_the_file(name: str) -> None:
    (label,) = LINK.findall(page(name))
    assert int(label) == int(CV.stat().st_size / 1024 + 0.5)
