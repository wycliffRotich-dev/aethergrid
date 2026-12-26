"""Every main navigation link opens a page at its top, never a section mid page (ADR 0123)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
NAV = [
    ("Home", "index.html"),
    ("Platform", "platform.html"),
    ("Solutions", "why.html"),
    ("Architecture", "architecture.html"),
    ("Reliability", "how.html"),
    ("Security", "security.html"),
    ("Open source", "proof.html"),
    ("About", "about.html"),
]
PAGES = [href for _, href in NAV]
SHARED = SITE / "assets" / "home.css"


def page(name: str) -> str:
    return (SITE / name).read_text(encoding="utf-8")


def section(html: str, opening: str) -> str:
    start = html.index(opening)
    return html[start : html.index("</section>", start) + len("</section>")]


def expected_nav(current: str) -> str:
    marker = ' aria-current="page"'
    links = [
        f'<a href="{href}"{marker if href == current else ""}>{label}</a>' for label, href in NAV
    ]
    return '<nav class="site-nav" id="site-menu" aria-label="Main" popover>\n' + "\n".join(links) + "\n</nav>"


@pytest.mark.parametrize("name", PAGES)
def test_every_page_offers_the_same_eight_pages_and_marks_only_itself(name: str) -> None:
    navs = re.findall(r'<nav class="site-nav" id="site-menu" aria-label="Main" popover>.*?</nav>', page(name), re.S)
    assert navs == [expected_nav(name)]


def test_the_platform_page_repeats_the_home_sections_word_for_word() -> None:
    home, platform = page("index.html"), page("platform.html")
    for opening in [
        '<section class="wrap" aria-labelledby="how-h">',
        '<section class="wrap" id="platform"',
    ]:
        assert section(platform, opening) == section(home, opening)


def test_the_about_page_repeats_the_founder_and_stack_sections_word_for_word() -> None:
    home, about = page("index.html"), page("about.html")
    founder = section(home, '<section class="wrap" id="about"')
    founder = founder.replace('id="about"', 'id="founder"')
    founder = founder.replace('loading="lazy"', 'loading="eager"')
    assert section(about, '<section class="wrap" id="founder"') == founder
    opening = '<section class="wrap" id="stack"'
    assert section(about, opening) == section(home, opening)


@pytest.mark.parametrize("name", ["platform.html", "about.html"])
def test_the_new_pages_are_built_like_the_rest(name: str) -> None:
    html = page(name)
    sheets = re.findall(r'<link rel="stylesheet" href="([^"]+)">', html)
    assert sheets == ["assets/tokens.css", "assets/home.css", "assets/architecture.css"]
    assert html.count('<script type="speculationrules">') == 1
    assert "display=optional" in html and "display=swap" not in html


def test_the_old_stylesheet_is_gone() -> None:
    assert not (SITE / "assets" / "site.css").exists()


def test_the_eight_links_stay_on_one_line_down_to_1024px() -> None:
    # Measured in Chrome: at 28px apart, eight links pushed the nav under the logo at 1024px
    # and onto two lines at 768px. At 20px they match the seven-link layout at every width.
    css = re.sub(r"/\*.*?\*/", "", SHARED.read_text(encoding="utf-8"), flags=re.S)
    rule = re.search(r"@media \(max-width: 1180px\)\s*\{\s*\.site-nav\s*\{([^}]*)\}", css)
    assert rule and re.search(r"column-gap:\s*20px;", rule.group(1))
