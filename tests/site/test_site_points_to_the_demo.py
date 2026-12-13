"""The pages of the site point at the recorded run of the demo (ADR 0119)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parents[2] / "site"
DEMO_URL = "https://demo.aethergrid.co.ke"
OLD_HOST = "aethergrid-dashboard.onrender.com"
LINKING = ("index.html", "how.html", "why.html", "proof.html")
PAGES = sorted(path.name for path in SITE.glob("*.html"))


def read(name: str) -> str:
    return (SITE / name).read_text(encoding="utf-8")


def test_the_pages_are_found_so_the_checks_cannot_pass_on_nothing() -> None:
    assert set(LINKING) <= set(PAGES)


@pytest.mark.parametrize("name", PAGES)
def test_no_page_links_the_old_dashboard(name: str) -> None:
    assert OLD_HOST not in read(name)


@pytest.mark.parametrize("name", PAGES)
def test_no_page_calls_the_demo_live_or_running(name: str) -> None:
    text = read(name)
    assert re.search(r"live dashboard|live demo", text, re.IGNORECASE) is None
    assert "See it running" not in text


@pytest.mark.parametrize("name", LINKING)
def test_these_pages_link_the_demo(name: str) -> None:
    assert f'href="{DEMO_URL}"' in read(name)


def test_every_link_to_the_demo_is_the_one_address() -> None:
    found = {
        link
        for name in PAGES
        for link in re.findall(r'href="([^"]*demo\.aethergrid[^"]*)"', read(name))
    }
    assert found == {DEMO_URL}
