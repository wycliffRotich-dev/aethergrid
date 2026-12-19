"""
The public website names itself correctly and links only to what exists (ADR 0122).

site/ is served at the domain in site/CNAME. A canonical URL tells search
engines which address is the real one for a page, so a canonical that
names another host, or another page, moves that page out of search.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
PAGES = sorted(SITE.glob("*.html"))
DOMAIN = (SITE / "CNAME").read_text(encoding="utf-8").strip()

CANONICAL = re.compile(r'<link rel="canonical" href="([^"]+)"')
OG_URL = re.compile(r'<meta property="og:url" content="([^"]+)"')
TITLE = re.compile(r"<title>([^<]+)</title>")
LOCAL_HREF = re.compile(r'(?:href|src)="(?!https?:|mailto:|tel:|data:|#)([^"#?]+)')


def expected_url(page: Path) -> str:
    return f"https://{DOMAIN}/" if page.name == "index.html" else f"https://{DOMAIN}/{page.name}"


def only(pattern: re.Pattern[str], page: Path) -> str:
    found = pattern.findall(page.read_text(encoding="utf-8"))
    assert len(found) == 1, (
        f"{page.name}: expected one match for {pattern.pattern}, found {len(found)}"
    )
    return found[0]


def test_the_site_has_pages_and_a_domain() -> None:
    assert PAGES, "no pages in site/, so every check below would pass on nothing"
    assert DOMAIN and "/" not in DOMAIN


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_each_page_names_its_own_canonical_url(page: Path) -> None:
    assert only(CANONICAL, page) == expected_url(page)


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_each_page_shares_the_canonical_url_it_names(page: Path) -> None:
    assert only(OG_URL, page) == expected_url(page)


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_each_local_link_resolves(page: Path) -> None:
    text = page.read_text(encoding="utf-8")
    missing = [ref for ref in LOCAL_HREF.findall(text) if not (SITE / ref).exists()]

    assert missing == []


def test_every_page_has_its_own_title() -> None:
    titles = [only(TITLE, page) for page in PAGES]

    assert len(set(titles)) == len(titles)


OG_IMAGE = re.compile(r'<meta property="og:image" content="([^"]+)"')


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_each_page_shares_an_image_served_from_the_domain(page: Path) -> None:
    image = only(OG_IMAGE, page)

    assert image.startswith(f"https://{DOMAIN}/")
    assert (SITE / image.removeprefix(f"https://{DOMAIN}/")).is_file()
