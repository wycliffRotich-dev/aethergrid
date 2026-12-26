"""Below 1024px the main navigation folds behind a Menu button (ADR 0123).

Measured in Chrome on 2026-12-26: from 1024px up the eight links sit on one
line beside the logo and the header is 88px tall. Below that the nav drops
under the logo, then wraps to two lines and at 360px to three, and the header
grows to 172px. The button opens the same nav as a popover, which the browser
opens and closes by itself (Escape and a tap outside included), so no script
is added. A browser without popover support ignores the attribute and shows
the links as before.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
SHARED = SITE / "assets" / "home.css"
PAGES = [
    "index.html",
    "platform.html",
    "why.html",
    "architecture.html",
    "how.html",
    "security.html",
    "proof.html",
    "about.html",
]
NARROW = "(max-width: 1023px)"
BUTTON = '<button class="nav-toggle" type="button" popovertarget="site-menu">Menu</button>'
NAV_OPEN = '<nav class="site-nav" id="site-menu" aria-label="Main" popover>'


def header(name: str) -> str:
    html = (SITE / name).read_text(encoding="utf-8")
    return html[html.index('<header class="site-header">') : html.index("</header>")]


def css() -> str:
    return re.sub(r"/\*.*?\*/", "", SHARED.read_text(encoding="utf-8"), flags=re.S)


def split_media(text: str, query: str) -> tuple[str, str]:
    """Returns the body of the one @media block for query, and the CSS outside it."""
    opening = f"@media {query}"
    assert text.count(opening) == 1, f"expected exactly one '{opening}' block"
    start = text.index(opening)
    depth = 0
    for i in range(text.index("{", start), len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[text.index("{", start) + 1 : i], text[:start] + text[i + 1 :]
    raise AssertionError(f"'{opening}' is not closed")


def rule(text: str, selector: str) -> str:
    found = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", text)
    assert found, f"no rule for {selector}"
    return found.group(1)


@pytest.mark.parametrize("name", PAGES)
def test_every_page_puts_the_menu_button_right_before_the_nav(name: str) -> None:
    assert header(name).count(BUTTON + "\n" + NAV_OPEN) == 1


@pytest.mark.parametrize("name", PAGES)
def test_the_header_adds_no_script(name: str) -> None:
    head = header(name)
    assert "<script" not in head and " on" not in head.replace(" one", "")


def test_the_button_is_hidden_from_1024px_up() -> None:
    _, outside = split_media(css(), NARROW)
    assert re.search(r"display:\s*none", rule(outside, ".nav-toggle"))


def test_below_1024px_the_button_shows_and_the_nav_waits_to_be_opened() -> None:
    narrow, _ = split_media(css(), NARROW)
    assert not re.search(r"display:\s*none", rule(narrow, ".nav-toggle"))
    assert re.search(r"display:\s*none", rule(narrow, ".site-nav:not(:popover-open)"))


def test_each_link_in_the_open_menu_is_easy_to_tap() -> None:
    narrow, _ = split_media(css(), NARROW)
    assert re.search(r"min-height:\s*44px", rule(narrow, ".site-nav:popover-open a"))
