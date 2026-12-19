"""Every page links tab icons that the site itself serves (ADR 0123)."""

import json
import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
PAGES = sorted(SITE.glob("*.html"))
LINK = re.compile(r"<link\b[^>]*>")
REL = re.compile(r'\brel="([^"]+)"')
HREF = re.compile(r'\bhref="([^"]+)"')


def links(page: Path, rel: str) -> list[str]:
    """Return the href of every link tag on the page whose rel holds the token."""
    found = []
    for tag in LINK.findall(page.read_text(encoding="utf-8")):
        rel_match = REL.search(tag)
        href_match = HREF.search(tag)
        if rel_match and href_match and rel in rel_match.group(1).split():
            found.append(href_match.group(1))
    return found


def served(href: str, base: Path = SITE) -> Path:
    """Map a link to the file the site would serve for it."""
    path = href.split("#")[0].split("?")[0]
    if path.startswith("/"):
        return SITE / path.lstrip("/")
    return base / path


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_each_page_links_a_tab_icon_the_site_serves(page: Path) -> None:
    hrefs = links(page, "icon")
    assert hrefs, f"{page.name}: no icon link"
    for href in hrefs:
        assert not href.startswith("data:"), f"{page.name}: inline icon {href[:40]}"
        assert served(href).is_file(), f"{page.name}: {href} is not served by the site"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_each_page_links_an_apple_touch_icon_the_site_serves(page: Path) -> None:
    hrefs = links(page, "apple-touch-icon")
    assert len(hrefs) == 1, f"{page.name}: expected one apple-touch-icon, got {hrefs}"
    assert served(hrefs[0]).is_file(), f"{page.name}: {hrefs[0]} is not served"


def test_the_site_root_serves_a_favicon_with_three_sizes() -> None:
    ico = SITE / "favicon.ico"
    assert ico.is_file(), "site/favicon.ico is missing"
    data = ico.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1), "site/favicon.ico is not an icon file"
    sizes = sorted(data[6 + 16 * index] or 256 for index in range(count))
    assert sizes == [16, 32, 48], f"site/favicon.ico holds {sizes}"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_each_page_links_a_manifest_whose_icons_are_served(page: Path) -> None:
    hrefs = links(page, "manifest")
    assert len(hrefs) == 1, f"{page.name}: expected one manifest, got {hrefs}"
    manifest = served(hrefs[0])
    assert manifest.is_file(), f"{page.name}: {hrefs[0]} is not served"
    icons = json.loads(manifest.read_text(encoding="utf-8"))["icons"]
    assert icons, f"{hrefs[0]} names no icons"
    for icon in icons:
        assert served(icon["src"], manifest.parent).is_file(), f"{icon['src']} is missing"
