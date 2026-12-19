"""Moving between pages holds the header still and cross-fades the rest (ADR 0123)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "site" / "assets"
SHARED = ASSETS / "home.css"
REBUILT = ["index.html", "architecture.html", "security.html", "how.html", "proof.html", "why.html"]
RETIRING = {"site.css"}  # still loaded by the about page until it is rebuilt
LAYOUT_PROPERTIES = re.compile(r"\b(padding|margin|border(?!-radius)|height|line-height)[\w-]*\s*:")


def css(path: Path) -> str:
    return re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)


def blocks(text: str, selector_part: str) -> list[str]:
    """The declarations of every rule whose selector contains the given text."""
    return [
        body
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text)
        if selector_part in selector
    ]


@pytest.mark.parametrize("page", REBUILT)
def test_every_rebuilt_page_loads_the_shared_stylesheet(page: str) -> None:
    html = (ROOT / "site" / page).read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="assets/home.css">' in html


def test_navigation_between_pages_cross_fades() -> None:
    text = css(SHARED)
    assert re.search(r"@view-transition\s*\{\s*navigation:\s*auto;\s*\}", text)


def test_the_header_holds_still_across_the_transition() -> None:
    assert any(
        "view-transition-name: site-header" in body for body in blocks(css(SHARED), ".site-header")
    )


def test_readers_who_ask_for_less_motion_get_no_transition() -> None:
    reduced = re.search(
        r"@media \(prefers-reduced-motion: reduce\)\s*\{(.*?)\n\}", css(SHARED), re.S
    )
    assert reduced, "no reduced motion rule in the shared stylesheet"
    assert re.search(r"@view-transition\s*\{\s*navigation:\s*none;", reduced.group(1))


def test_the_page_behind_the_transition_is_never_white() -> None:
    html_rules = [
        body
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css(SHARED))
        if selector.strip() == "html"
    ]
    assert any("background: var(--bg)" in body for body in html_rules)
    assert any("scrollbar-gutter: stable" in body for body in html_rules)


@pytest.mark.parametrize(
    "sheet", sorted(p.name for p in ASSETS.glob("*.css") if p.name not in RETIRING)
)
def test_marking_the_current_page_does_not_move_the_nav(sheet: str) -> None:
    for body in blocks(css(ASSETS / sheet), 'aria-current="page"'):
        assert not LAYOUT_PROPERTIES.search(body), f"{sheet}: {body.strip()}"
